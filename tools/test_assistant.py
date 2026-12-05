"""Offline assistant contract tests. Run with py -3.12 -B tools/test_assistant.py."""
import json
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import requests

from assistant import answer_question
from operations import analyze


def booking(hotel, day, status, rate, segment):
    return {"hotel": hotel, "arrival_date": day, "lead_time": 5, "previous_cancellations": 0,
            "actual_arrival": int(status == "Check-Out"), "status": status, "status_date": day,
            "adr": rate, "market_segment": segment, "distribution_channel": "Direct",
            "customer_type": "Transient"}


CITY, RESORT = "City Hotel", "Resort Hotel"
ROWS = [booking(CITY, "2017-07-10", "Canceled", 500, "Corporate"),
        booking(CITY, "2017-08-10", "Check-Out", 100, "Corporate"),
        booking(CITY, "2017-08-31", "No-Show", 200, "Online TA"),
        booking(RESORT, "2017-08-31", "Check-Out", 250, "Online TA")]


def dataset(filters=None):
    return {**analyze(ROWS, filters), "dataset_id": "local-batch-identifier"}


def response(message):
    value = Mock(status_code=200)
    value.json.return_value = {"choices": [{"message": message}]}
    return value


class AssistantTests(unittest.TestCase):
    def setUp(self):
        # A configured developer machine must never contact a provider from this suite.
        self.env = patch.dict(os.environ, {"DEEPSEEK_API_KEY": "", "DEEPSEEK_MODEL": ""})
        self.env.start()
        self.addCleanup(self.env.stop)

    def ask(self, question, filters=None):
        return answer_question(question, dataset(filters), dataset)

    def test_strict_cancellation_and_combined_outcomes(self):
        cancel = self.ask("比较两家酒店的取消率，并说明样本量")
        self.assertEqual(cancel["mode"], "local")
        self.assertIn("未配置", cancel["notice"])
        row = cancel["tools"][0]["result"]["rows"][0]
        self.assertEqual((row["value"], row["canceled"], row["bookings"]), (1/3, 1, 3))
        segments = self.ask("哪个市场细分的未正常到店比例最高？")
        self.assertEqual(segments["tools"][0]["result"]["dimension"], "market_segment")
        self.assertEqual({r["value"] for r in segments["tools"][0]["result"]["rows"]}, {0.5})

    def test_scoped_days_recent_month_and_absent_records(self):
        for question in ("预计 2017年8月10日城市酒店会有多少笔到店？",
                         "How many bookings are expected at City Hotel on August 10, 2017?"):
            day = self.ask(question)["tools"][0]["result"]
            self.assertEqual(day["scope"]["date_from"], "2017-08-10")
            self.assertEqual((day["count"], day["rows"][0]["hotel"]), (1, CITY))
        self.assertEqual(self.ask("这个酒店最近一个月的平均房价？")["status"], "clarify")
        month = self.ask("这个酒店最近一个月的平均房价？", {"hotel": CITY})["tools"][0]["result"]
        self.assertEqual(month["scope"]["date_from"], "2017-08-01")
        self.assertEqual(month["values"]["adr"], 150)
        missing = self.ask("2017年9月1日的预计到店量？")
        self.assertEqual((missing["status"], missing["tools"][0]["result"]["count"]), ("no_data", 0))
        self.assertEqual(self.ask("明天预计有几笔到店？")["status"], "clarify")
        self.assertEqual(self.ask("2017-02-30 的预计到店量？")["status"], "clarify")
        self.assertEqual(self.ask("Average room rate for last week?")["status"], "clarify")
        self.assertEqual(self.ask("Average room rate at City Hotel?", {"hotel": RESORT})["status"], "clarify")

    def test_missing_metrics_and_draft(self):
        rows = [{k: v for k, v in ROWS[1].items() if k in
                 ("hotel", "arrival_date", "lead_time", "previous_cancellations", "actual_arrival")}]
        def snapshot(filters=None):
            return {**analyze(rows, filters), "dataset_id": "snapshot-id"}
        no_status = answer_question("What is the cancellation rate?", snapshot(), snapshot)
        self.assertEqual(no_status["status"], "no_data")
        self.assertIsNone(no_status["tools"][0]["result"]["values"]["cancellation_rate"])
        self.assertIn("snapshot", no_status["answer"])
        self.assertTrue(no_status["suggestions"])
        draft = self.ask("根据这批数据写一份交班报告")
        self.assertTrue(draft["draft"])
        self.assertEqual([t["name"] for t in draft["tools"]], ["booking_summary", "arrival_forecast"])
        self.assertIn("草稿", draft["answer"])

    @patch("assistant_dates.today", return_value=date(2026, 12, 5))
    @patch("assistant.requests.Session")
    def test_historical_conversation_recovers_without_pretending_to_query_cloud(self, session, _today):
        resort = dataset({"hotel": RESORT})
        first = answer_question("酒店明天预计多少认定了房间却不来的", resort, dataset)
        second = answer_question("今天", resort, dataset, first)
        for turn, wanted in ((first, "2026-12-06"), (second, "2026-12-05")):
            self.assertEqual((turn["status"], turn["mode"], turn["tools"]), ("clarify", "validation", []))
            self.assertIn("未到店", turn["answer"])
            self.assertIn(wanted, turn["answer"])
            self.assertIn(RESORT, turn["answer"])
            self.assertEqual([s["label"] for s in turn["suggestions"]], ["查 2017-08-31"])
        self.assertIn("导入", second["answer"])
        for followup in (second["suggestions"][0]["question"], "那8月31日呢", "8/31", "31号", "2017-08-31"):
            with self.subTest(followup=followup):
                turn = answer_question(followup, resort, dataset, second)
                self.assertEqual((turn["status"], turn["mode"]), ("ok", "local"))
                evidence = turn["tools"][0]["result"]
                self.assertEqual(evidence["scope"]["date_from"], "2017-08-31")
                self.assertAlmostEqual(evidence["expected_non_arrivals"], evidence["eligible"] - evidence["expected"])
                self.assertIn("临时取消", turn["answer"])
                self.assertIn("笔预订", turn["answer"])
                strict = answer_question(turn["suggestions"][0]["question"], resort, dataset, turn)
                self.assertEqual(strict["tools"][0]["result"]["scope"]["date_from"], "2017-08-31")
                self.assertEqual(strict["tools"][0]["result"]["values"], {"no_shows": 0})
        session.assert_not_called()

    @patch("assistant_dates.today", return_value=date(2026, 12, 5))
    def test_relative_days_with_real_imported_bookings(self, _today):
        rows = [booking(RESORT, "2026-12-05", "No-Show", 150, "Corporate"),
                booking(RESORT, "2026-12-06", "Check-Out", 180, "Online TA")]
        def fresh(filters=None):
            return analyze(rows, filters)
        first = answer_question("明天酒店订了房却不来的有多少？", fresh(), fresh)
        second = answer_question("那今天呢？", fresh(), fresh, first)
        for turn, day in ((first, "2026-12-06"), (second, "2026-12-05")):
            self.assertEqual(turn["status"], "ok")
            r = turn["tools"][0]["result"]
            self.assertEqual((r["scope"]["date_from"], r["scope"]["date_to"], r["metric"]),
                             (day, day, "expected_non_arrivals"))
        strict = answer_question(second["suggestions"][0]["question"], fresh(), fresh)
        self.assertEqual(strict["tools"][0]["result"]["values"], {"no_shows": 1})

    def test_incomplete_and_unrelated_questions_get_actionable_choices(self):
        for question, status in (("预计明天天气怎么样？", "unsupported"), ("asdfghjkl", "unsupported"),
                                 ("酒店呢", "clarify"), ("2017-02-30 预计到店多少笔？", "clarify")):
            turn = self.ask(question)
            self.assertEqual((turn["status"], turn["tools"], turn["mode"]), (status, [], "validation"))
            self.assertTrue(turn["suggestions"])
        gap = self.ask("2017-08-11 Corporate 预计到店多少笔？", {"hotel": CITY})
        self.assertEqual(gap["status"], "no_data")
        self.assertEqual([s["label"] for s in gap["suggestions"]], ["查 2017-08-10", "查 2017-07-10"])
        for choice in gap["suggestions"]:
            self.assertEqual(self.ask(choice["question"], {"hotel": CITY})["status"], "ok")

    def test_followup_after_range_preserves_both_endpoints_and_actual_definition(self):
        forecast = self.ask("2017-07-10 到 2017-08-31 预计多少笔预订不会到店？", {"hotel": CITY})
        question = forecast["suggestions"][0]["question"]
        actual = self.ask(question, {"hotel": CITY})["tools"][0]["result"]
        self.assertEqual((actual["scope"]["date_from"], actual["scope"]["date_to"]), ("2017-07-10", "2017-08-31"))
        self.assertEqual(actual["values"], {"no_shows": 1})

    def test_yearless_date_with_two_observed_years_prompts_for_year(self):
        rows = [booking(RESORT, f"{year}-08-31", "Check-Out", 180, "Online TA") for year in (2016, 2017)]
        def annual(filters=None):
            return analyze(rows, filters)
        ambiguous = answer_question("8月31日预计未到店多少笔？", annual(), annual)
        self.assertEqual((ambiguous["status"], ambiguous["tools"]), ("clarify", []))
        self.assertIn("年份", ambiguous["answer"])
        self.assertEqual({s["label"] for s in ambiguous["suggestions"]}, {"查 2016-08-31", "查 2017-08-31"})

    @patch("assistant.requests.Session")
    def test_model_can_choose_an_equivalent_aggregate_tool_for_non_arrival_forecast(self, session):
        os.environ["DEEPSEEK_API_KEY"] = "unit-test-only-secret"
        client = session.return_value.__enter__.return_value
        tool = {"id": "c", "type": "function", "function": {"name": "booking_summary",
                "arguments": '{"metric":"expected_non_arrivals"}'}}
        tip = "Check the active booking list before assigning front-desk staff."
        client.post.side_effect = [response({"tool_calls": [tool]}), response({"content": json.dumps(
            {"evidence": "T1", "interpretation": tip})})]
        turn = self.ask("How many bookings are expected not to arrive on 2017-08-31?")
        self.assertEqual((turn["status"], turn["mode"], turn["partial"]), ("ok", "deepseek", False))
        self.assertEqual((turn["tools"][0]["source"], turn["tools"][0]["name"]), ("deepseek", "booking_summary"))
        r = turn["tools"][0]["result"]
        self.assertAlmostEqual(r["expected_non_arrivals"], r["eligible"] - r["expected"])

    @patch("assistant.requests.Session")
    def test_tool_round_trip_hides_rows_credentials_and_rejects_generated_numbers(self, session):
        os.environ.update(DEEPSEEK_API_KEY="unit-test-only-secret", DEEPSEEK_MODEL="selected-model")
        client = session.return_value.__enter__.return_value
        tool = {"id": "call_1", "type": "function", "function": {"name": "compare_groups",
                "arguments": json.dumps({"dimension": "hotel", "metric": "cancellation_rate"})}}
        tip = "Compare group sample sizes before using the cancellation rates to guide a follow-up."
        client.post.side_effect = [response({"tool_calls": [tool]}), response({"content": json.dumps(
            {"evidence": "T1", "interpretation": tip, "answer": "Fabricated 99999"})})]
        result = self.ask("Compare cancellation rates for both hotels.")
        self.assertEqual((result["mode"], result["model"]), ("deepseek", "selected-model"))
        self.assertEqual(client.post.call_count, 2)
        body = client.post.call_args_list[1].kwargs["json"]
        serialized = json.dumps(body)
        for forbidden in ("unit-test-only-secret", "local-batch-identifier", "previous_cancellations",
                          '"risk"', '"probability"', '"status_date"'):
            self.assertNotIn(forbidden, serialized)
        evidence = json.loads(next(m["content"] for m in body["messages"] if m["role"] == "tool"))
        self.assertEqual(evidence["rows"], result["tools"][0]["result"]["rows"])
        self.assertNotIn("99999", result["answer"])
        self.assertIn("33.3%", result["answer"])
        self.assertIn(tip, result["answer"])
        self.assertFalse(result["partial"])
        self.assertEqual(result["interpretation_source"], "deepseek")

    @patch("assistant.requests.Session")
    def test_timeout_or_unverified_second_round_retains_real_tool_evidence(self, session):
        os.environ["DEEPSEEK_API_KEY"] = "unit-test-only-secret"
        client = session.return_value.__enter__.return_value
        tool = {"id": "c", "type": "function", "function": {"name": "booking_summary", "arguments": '{"metric":"adr"}'}}
        for final in (requests.Timeout(), response({"content":
                '{"evidence":"T1","interpretation":"Consider an ADR increase of 500%."}'})):
            client.post.side_effect = [response({"tool_calls": [tool]}), final]
            result = self.ask("What is the average daily rate?")
            self.assertEqual(result["mode"], "deepseek")
            self.assertTrue(result["partial"])
            self.assertEqual(result["interpretation_source"], "server")
            self.assertEqual(result["tools"][0]["source"], "deepseek")
            self.assertEqual(result["tools"][0]["result"]["values"]["adr"], 262.5)
            self.assertNotIn("500%", result["answer"])

    @patch("assistant.requests.Session")
    def test_timeout_invalid_tool_or_sensitive_input(self, session):
        os.environ["DEEPSEEK_API_KEY"] = "unit-test-only-secret"
        client = session.return_value.__enter__.return_value
        client.post.side_effect = requests.Timeout()
        result = self.ask("What is the average daily rate?")
        self.assertEqual(result["mode"], "local")
        self.assertIn("timed out", result["notice"])
        client.post.side_effect = None
        client.post.return_value = response({"tool_calls": [{"id": "c", "type": "function", "function":
            {"name": "booking_summary", "arguments": '{"metric":"adr","hotel":"Resort Hotel"}'}}]})
        scoped = self.ask("What is the average daily rate?", {"hotel": CITY})
        self.assertEqual(scoped["mode"], "local")
        self.assertEqual(scoped["tools"][0]["result"]["scope"]["hotel"], CITY)
        client.post.reset_mock()
        self.assertEqual(self.ask("How many bookings for person@example.org?")["status"], "invalid")
        client.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
