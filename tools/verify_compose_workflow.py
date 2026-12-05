"""Verify a running Compose gateway. Each run saves one demo upload and report."""
import argparse
import base64
import json
import math
import os
import re
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from pathlib import Path
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]


def check(condition, message):
    if not condition:
        raise SystemExit("FAIL: " + message)


def authorization(env_file):
    names = ("DEMO_USER", "DEMO_PASSWORD")
    values = {}
    if env_file:
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            key, separator, raw = line.partition("=")
            if separator and key.strip() in names:
                value = raw.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                    value = value[1:-1]
                values[key.strip()] = value
    user, password = (os.environ.get(name, values.get(name)) for name in names)
    check(user and password, "set DEMO_USER and DEMO_PASSWORD or pass --env-file")
    return "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode("ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="http://127.0.0.1:PORT")
    parser.add_argument("--env-file", type=Path, help="Compose file containing the demo credentials")
    args = parser.parse_args()
    target = re.fullmatch(r"http://127\.0\.0\.1(?::(\d{1,5}))?/?", args.url)
    check(target, "use the loopback origin http://127.0.0.1:PORT")
    port = int(target.group(1) or 80)
    check(1 <= port <= 65535, "invalid gateway port")
    auth = authorization(args.env_file)

    def request(method, path, *, data=None, content_type=None, authenticated=True, statuses=(200,)):
        headers = {"Authorization": auth} if authenticated else {}
        if isinstance(data, dict):
            content_type, data = "application/json", json.dumps(data).encode()
        if content_type:
            headers["Content-Type"] = content_type
        with closing(HTTPConnection("127.0.0.1", port, timeout=110)) as conn:
            conn.request(method, path, body=data, headers=headers)
            response = conn.getresponse()
            check(response.status in statuses, f"{method} {path} returned HTTP {response.status}")
            body = response.read()
            return json.loads(body) if path.startswith("/api/") else body

    request("GET", "/", authenticated=False, statuses=(401,))
    check(b"Hotel Intelligence Platform" in request("GET", "/"), "unexpected home page")
    boundary = uuid4().hex
    form = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="demo.csv"\r\n'
            'Content-Type: text/csv\r\n\r\n').encode()
    form += (ROOT / "data" / "demo.csv").read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    batch = request("POST", "/api/datasets", data=form, statuses=(201,),
                    content_type=f"multipart/form-data; boundary={boundary}")
    check(batch["rows"] == 656 and batch["example"] is False, "expected a 656-row CSV upload")
    reports = "/api/analysis/reports"
    report = request("POST", reports, data={"hotel": "City Hotel", "dataset_id": batch["id"]}, statuses=(201,))
    day = next((d for d in report["days"] if d["arrival_date"] == "2017-08-10"), {})
    check(day.get("bookings") == 58 and day["actual"] == 57 and round(day["expected"], 1) == 56.9,
          "City Hotel report differs from the 656-row reference")
    check(request("GET", reports + "/" + report["id"]) == report, "saved report differs from its readback")
    print(f"PASS homepage auth, 656-row upload and saved report readback. report_id={report['id']}", flush=True)

    summer = request("POST", "/api/datasets/examples/operations-summer.csv", statuses=(200, 201))
    check(summer["rows"] == 15885 and summer["example"] is True, "expected the 15,885-row official summer example")
    selection = {"dataset_id": summer["id"], "filters": {"hotel": "Resort Hotel"}}
    prior = None

    def ask(question):
        return request("POST", "/api/analysis/assistant",
                       data={**selection, "question": question, "previous_turn_id": prior})

    historical = "2017-08-31"
    for question, offset in (("明天预计有多少订了房却不来的？", 1), ("今天", 0)):
        today = datetime.now(timezone(timedelta(hours=8))).date()
        turn = ask(question)
        wanted = (today + timedelta(days=offset)).isoformat()
        check(turn["status"] == "clarify" and turn["turn_id"] and not turn["tools"] and wanted in turn["answer"]
              and any(historical in s["label"] for s in turn["suggestions"]), "date clarification lost its context")
        prior = turn["turn_id"]
    turn = ask(historical)
    mode = turn["mode"]
    check(turn["status"] == "ok" and mode in ("deepseek", "local") and turn["answer_id"], "missing assistant answer")
    record = next((t for t in turn["tools"] if t["result"].get("metric") == "expected_non_arrivals"), None)
    check(record and record["name"] in ("arrival_forecast", "booking_summary") and record["source"] == mode,
          "missing forecast tool evidence")
    result = record["result"]
    scope = {"dataset_id": summer["id"], "hotel": "Resort Hotel", "date_from": historical, "date_to": historical}
    check(all(result["scope"].get(k) == v for k, v in scope.items()), "forecast tool used another selection")
    eligible, expected, missed = result["eligible"], result["expected"], result["expected_non_arrivals"]
    check(result["count"] == 55 and eligible == 42 and round(expected, 2) == 41.48
          and math.isclose(missed, eligible - expected, abs_tol=1e-8), "forecast differs from the official sample")
    print(f"PASS 15885-row example, tomorrow/today -> {historical}; {mode}/{record['name']}: "
          f"{eligible} eligible - {expected:.2f} expected arrivals = {missed:.2f} expected non-arrivals.")


if __name__ == "__main__":
    main()
