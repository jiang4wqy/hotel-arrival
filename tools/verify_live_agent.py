"""Verify three real DeepSeek answers through a local Compose loopback gateway."""
import argparse
import json
import math
import re
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path

from verify_uk_trial import authorization, check


CITY, RESORT = "City Hotel", "Resort Hotel"
# Counts come from web/operations-summer.csv; the forecast is the held-out
# City Hotel example in data/evaluation.json (demo_examples.closest_prediction).
QUESTIONS = (
    ("2017-08-10，City Hotel 预计有多少笔预订到店？",
     "arrival_forecast", "expected", CITY, "2017-08-10", 103),
    ("比较整个样本中两家酒店的严格取消率，列出各自的取消笔数和总预订数。",
     "compare_groups", "cancellation_rate", None, None, 15885),
    ("2017-08-31，Resort Hotel 实际记录为 No-Show 的预订有几笔？",
     "booking_summary", "no_shows", RESORT, "2017-08-31", 55),
)


def verify(case, dataset_id, turn):
    question, name, metric, hotel, day, count = case
    records = turn.get("tools", [])
    check(turn.get("status") == "ok" and turn.get("mode") == "deepseek" and turn.get("model")
          and turn.get("answer_id") and turn.get("answer") and records
          and all(t.get("source") == "deepseek" for t in records),
          f"{question} status={turn.get('status')}, mode={turn.get('mode')}, notice={turn.get('notice')}")
    matches = [t for t in records if t["name"] == name and t["result"].get("metric") == metric]
    check(len(matches) == 1, f"{question} expected one {name}/{metric} result")
    result = matches[0]["result"]
    scope = {"dataset_id": dataset_id}
    if day:
        scope.update(hotel=hotel, date_from=day, date_to=day)
    check(result["scope"] == scope and result["count"] == count, f"{question} incorrect sample")
    if name == "arrival_forecast":
        check(result["eligible"] == 58 and math.isclose(result["expected"], 56.941508875706795, abs_tol=1e-8),
              "City forecast differs from the held-out reference")
    elif name == "compare_groups":
        check(result["dimension"] == "hotel" and len(result["rows"]) == 2, "expected two hotel groups")
        rows = {r["label"]: r for r in result["rows"]}
        for label, canceled, bookings in ((CITY, 4189, 10655), (RESORT, 1952, 5230)):
            row = rows.get(label, {})
            check(row.get("canceled") == canceled and row.get("bookings") == bookings
                  and math.isclose(row["value"], canceled / bookings), f"{label} strict cancellation rate differs")
    else:
        check(result["values"].get("no_shows") == 2, "Resort observed No-Show count differs")
    return {"question": question, "answer": turn["answer"], "model": turn["model"], "mode": turn["mode"],
            "partial": turn.get("partial"), "interpretation_source": turn.get("interpretation_source"),
            "tools": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="http://127.0.0.1:PORT")
    parser.add_argument("--env-file", type=Path, help="Compose file containing the demo credentials")
    parser.add_argument("--save-report", action="store_true", help="save and read back the verified City Hotel briefing")
    args = parser.parse_args()
    target = re.fullmatch(r"http://127\.0\.0\.1(?::(\d{1,5}))?/?", args.url)
    check(target, "use the loopback origin http://127.0.0.1:PORT")
    port = int(target.group(1) or 80)
    check(1 <= port <= 65535, "invalid gateway port")
    headers = {"Authorization": authorization(args.env_file), "Content-Type": "application/json"}

    def request(method, path, body=None):
        with closing(HTTPConnection("127.0.0.1", port, timeout=110)) as conn:
            conn.request(method, path, body=json.dumps(body).encode() if body else None, headers=headers)
            response = conn.getresponse()
            check(response.status in (200, 201), f"{method} {path} returned HTTP {response.status}")
            return json.loads(response.read())

    batch = request("POST", "/api/datasets/examples/operations-summer.csv")
    check(batch["rows"] == 15885 and batch["example"] is True, "unexpected summer dataset")
    for index, case in enumerate(QUESTIONS):
        save = args.save_report and index == 0
        selection = {"dataset_id": batch["id"]}
        if save:
            selection["filters"] = {"hotel": case[3], "date_from": case[4], "date_to": case[4]}
        turn = request("POST", "/api/analysis/assistant", {**selection, "question": case[0]})
        evidence = verify(case, batch["id"], turn)
        if save:
            report = request("POST", "/api/analysis/business-reports", {**selection, "answer_id": turn["answer_id"]})
            key = report["id"]
            check(isinstance(key, str) and re.fullmatch(r"[0-9a-f]{32}", key), "invalid report ID")
            saved = request("GET", "/api/analysis/reports/" + key)
            check(saved["id"] == key and saved["type"] == "business" and saved["dataset_id"] == batch["id"]
                  and saved["analysis"]["filters"] == selection["filters"] and saved["assistant"] == turn,
                  "saved report differs from the verified answer, scope or tool evidence")
            evidence.update(report_id=key, report_route="/#/reports/saved/" + key)
        print(json.dumps(evidence, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
