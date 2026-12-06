"""Exercise the three real HTTP services in isolation. Run: python tools/verify_platform.py"""
import csv
import io
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parents[1]
ROLES = ("profile", "datasets", "analysis")


class PlatformTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="hotel-e2e-")
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)
        self.client = requests.Session()
        self.client.trust_env = False
        self.addCleanup(self.client.close)
        self.auth = ("desk-test", secrets.token_hex(16))
        self.processes = {}
        self.urls = {}
        self.addCleanup(self.stop)
        self.start()

    def start(self):
        """Reserve three distinct ephemeral ports before launching any of the services."""
        reserved = {}
        try:
            for role in ROLES:
                sock = socket.socket()
                reserved[role] = sock
                sock.bind(("127.0.0.1", 0))
                self.urls[role] = f"http://127.0.0.1:{sock.getsockname()[1]}"
            for role in ROLES:
                env = {**os.environ, "ROLE": role, "DEMO_USER": self.auth[0], "DEMO_PASSWORD": self.auth[1],
                       "PORT": str(reserved[role].getsockname()[1]), "PYTHONDONTWRITEBYTECODE": "1",
                       "DATABASE_URL": f"sqlite:///{(self.scratch / (role + '.sqlite')).as_posix()}",
                       "DATASETS_URL": self.urls["datasets"], "FLASK_DEBUG": "0"}
                env.pop("HOTELARRIVAL_DEEPSEEK_API_KEY", None)
                env.pop("DEEPSEEK_API_KEY", None)
                reserved[role].close()
                log_file = self.scratch / (role + ".log")
                with log_file.open("ab") as log:
                    self.processes[role] = subprocess.Popen([sys.executable, "-B", str(ROOT / "app.py")],
                                                            cwd=ROOT, env=env, stdout=log, stderr=log)
        finally:
            for sock in reserved.values():
                sock.close()
        for role, process in self.processes.items():
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    r = self.client.get(self.urls[role] + "/health", timeout=1)
                    if r.ok and r.json() == {"role": role, "status": "ok"}:
                        break
                except (requests.RequestException, ValueError):
                    pass
                time.sleep(0.15)
            else:
                log = (self.scratch / (role + ".log")).read_text(encoding="utf-8", errors="replace")
                self.fail(f"{role} did not become healthy.\n{log[-1500:]}")

    def stop(self):
        for proc in self.processes.values():
            if proc.poll() is None:
                proc.terminate()
        for proc in self.processes.values():
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        self.processes.clear()

    def api(self, role, path, method="GET", status=200, **kwargs):
        response = self.client.request(method, self.urls[role] + path, timeout=25,
                                       auth=kwargs.pop("auth", self.auth), **kwargs)
        self.assertEqual(response.status_code, status, f"{method} {role}{path}: {response.text[:500]}")
        return response

    def upload(self, data, status=201):
        return self.api("datasets", "/api/datasets", "POST", status, files={"file": ("test.csv", data)}).json()

    def report(self, dataset_id, hotel):
        return self.api("analysis", "/api/analysis/reports", "POST", 201,
                        json={"dataset_id": dataset_id, "hotel": hotel}).json()

    def test_import_and_conversation_recovery(self):
        for template in ("booking-history", "arrival-snapshot"):
            download = self.api("profile", f"/templates/{template}.csv")
            self.assertIn("attachment", download.headers["Content-Disposition"])
            self.assertEqual(len(list(csv.reader(io.StringIO(download.text)))), 3)
        self.assertEqual(self.api("datasets", "/api/datasets").json()["datasets"], [])
        bad = self.upload(b"hotel;arrival_date;lead_time\nCity Hotel;2017-08-10;5\n", 422)
        self.assertIn("commas", bad["error"])
        name = "暑期酒店预订.csv"
        upload = self.api("datasets", "/api/datasets", "POST", 201,
                          files={"file": (name, download.content)}).json()
        self.assertEqual((upload["name"], upload["example"], upload["rows"]), (name, False, 2))
        example = self.api("datasets", "/api/datasets/examples/operations-summer.csv", "POST", 201).json()
        body = {"dataset_id": example["id"], "filters": {"hotel": "Resort Hotel"}}
        path = "/api/analysis/assistant"
        def ask(question, prior=None):
            return self.api("analysis", path, "POST", json={**body, "question": question, "previous_turn_id": prior}).json()
        first = ask("酒店明天预计多少认定了房间却不来的")
        self.assertEqual((first["status"], first["answer_id"]), ("clarify", None))
        self.assertIn("2017-08-31", first["answer"])
        second = ask("今天", first["turn_id"])
        self.assertNotEqual(first["answer"], second["answer"])
        self.assertTrue(second["suggestions"] and second["turn_id"])
        self.assertNotIn("continuation", second)
        self.api("analysis", "/api/analysis/business-reports", "POST", 400, json={**body, "answer_id": second["turn_id"]})
        done = ask("2017-08-31", second["turn_id"])
        self.assertTrue(done["answer_id"])
        evidence = next(tool["result"] for tool in done["tools"] if tool["result"].get("metric") == "expected_non_arrivals")
        self.assertEqual(evidence["scope"]["hotel"], "Resort Hotel")
        self.assertEqual(evidence["scope"]["date_from"], "2017-08-31")
        self.assertEqual(evidence["eligible"], 42)
        self.assertAlmostEqual(evidence["expected_non_arrivals"], evidence["eligible"] - evidence["expected"])
        for changed in ({"filters": {}}, {"dataset_id": upload["id"]}, {"previous_turn_id": "not-a-turn"}):
            stale = self.api("analysis", path, "POST", 409,
                             json={**body, "question": "今天", "previous_turn_id": done["turn_id"], **changed})
            self.assertEqual(stale.json()["code"], "conversation_changed")
        self.api("analysis", path, "POST", 400, json={**body, "question": "a" * 601})

    def test_platform(self):
        for role, path in zip(ROLES, ("/api/profile", "/api/datasets", "/api/analysis/reports")):
            self.api(role, path, auth=None, status=401)
            self.api(role, path, auth=("wrong", "password"), status=401)
        self.api("profile", "/", method="GET")
        hotel_preference = {"hotel": "Resort Hotel"}
        self.api("profile", "/api/profile", "PUT", json=hotel_preference)
        self.assertEqual(self.api("profile", "/api/profile").json(), hotel_preference)

        sample = self.api("profile", "/sample.csv").content
        self.assertEqual(sample, (ROOT / "data" / "demo.csv").read_bytes())
        self.upload(b"hotel,arrival_date,lead_time,previous_cancellations\nCity Hotel,2017-08-10,0,0\n", 422)
        self.assertEqual(self.api("datasets", "/api/datasets").json()["datasets"], [])
        example_path = "/api/datasets/examples/city-week.csv"
        example = self.api("datasets", example_path, "POST", 201).json()
        self.assertEqual(example, self.api("datasets", example_path, "POST").json())
        self.assertEqual((example["rows"], example["example"]), (418, True))
        batch = self.upload(sample)
        self.assertEqual(batch["rows"], 656)
        reader = csv.DictReader(io.StringIO(sample.decode("utf-8-sig")))
        with io.StringIO(newline="") as text:
            writer = csv.DictWriter(text, [key for key in reader.fieldnames if key != "actual_arrival"],
                                    extrasaction="ignore")
            writer.writeheader()
            writer.writerows(reader)
            blind = self.upload(text.getvalue().encode("utf-8"))

        evidence = json.loads((ROOT / "data" / "evaluation.json").read_text(encoding="utf-8"))
        saved = {}
        for example in evidence["demo_examples"].values():
            hotel = example["hotel"]
            replay = self.report(batch["id"], hotel)
            live = self.report(blind["id"], hotel)
            self.assertEqual(len(replay["days"]), 7)
            self.assertEqual(live["days"], [dict(d, actual=None) for d in replay["days"]])
            day = next(d for d in replay["days"] if d["arrival_date"] == example["arrival_date"])
            for key in ("actual", "bookings", "expected", "baseline"):
                self.assertAlmostEqual(day[key], example[key], places=8)
            self.assertIn(hotel, replay["summary"])
            saved[hotel] = replay

        self.assertEqual(len(saved), 2)
        self.assertEqual(sum(d["bookings"] for report in saved.values() for d in report["days"]), 656)
        self.stop()
        self.start()
        self.assertEqual(self.api("profile", "/api/profile").json(), hotel_preference)
        self.assertEqual(len(self.api("datasets", "/api/datasets/" + batch["id"]).json()["rows"]), 656)
        for hotel, report in saved.items():
            retrieved = self.api("analysis", "/api/analysis/reports/" + report["id"]).json()
            self.assertEqual(retrieved, report)
            indexed = self.api("analysis", "/api/analysis/reports", params={"hotel": hotel}).json()["reports"]
            self.assertTrue(all(item["hotel"] == hotel for item in indexed))
            self.assertIn(report["id"], [item["id"] for item in indexed])

    def test_operating_review_and_assistant(self):
        sample = (ROOT / "web" / "operations-summer.csv").read_bytes()
        meta = self.upload(sample)
        self.assertEqual(meta["kind"], "history")
        body = {"dataset_id": meta["id"], "filters": {}}
        stats = self.api("analysis", "/api/analysis/overview", "POST", json=body).json()
        self.assertEqual(stats["count"], 15885)
        for metric, value in {"bookings": 15885, "non_arrivals": 6239, "canceled": 6141,
                              "no_shows": 98, "eligible": 9357, "actual_arrivals": 9211}.items():
            self.assertEqual(stats["kpis"][metric], value)
        body["filters"] = {"hotel": "City Hotel", "date_from": "2017-08-10", "date_to": "2017-08-10"}
        daily = self.api("analysis", "/api/analysis/overview", "POST", json=body).json()
        self.assertEqual(daily["kpis"]["eligible"], 58)
        self.assertAlmostEqual(daily["kpis"]["expected"], 56.9415088757, places=7)
        self.assertEqual(daily["kpis"]["actual_arrivals"], 57)
        other = {**body, "filters": {"date_from": "2010-01-01", "date_to": "2010-01-02"}}
        self.assertEqual(self.api("analysis", "/api/analysis/overview", "POST", json=other).json()["count"], 0)
        self.api("analysis", "/api/analysis/business-reports", "POST", 422, json=other)
        self.api("analysis", "/api/analysis/overview", "POST", 400,
                 json={**body, "filters": {"date_from": "2017-02-31"}})
        reply = self.api("analysis", "/api/analysis/assistant", "POST",
                         json={**body, "question": "What is the expected arrival forecast for this date?"}).json()
        self.assertEqual(reply["mode"], "local")
        self.assertTrue(reply["answer"] and reply["tools"])
        self.api("analysis", "/api/analysis/business-reports", "POST", 400,
                 json={**body, "filters": {}, "answer_id": reply["answer_id"]})
        report = self.api("analysis", "/api/analysis/business-reports", "POST", 201,
                          json={**body, "answer_id": reply["answer_id"]}).json()
        self.assertEqual(report["assistant"]["tools"], reply["tools"])
        path = "/api/analysis/reports/" + report["id"]
        self.stop()
        self.start()
        self.assertEqual(self.api("analysis", path).json(), report)
        export = self.api("analysis", path + "/export")
        self.assertIn("attachment", export.headers["Content-Disposition"])
        self.assertIn(b"56.9", export.content)
        self.assertIn(b"Analyst question", export.content)
        self.assertIn(b"<h2>Limitations</h2><p>Daily forecasts", export.content)


if __name__ == "__main__":
    unittest.main(verbosity=2)
