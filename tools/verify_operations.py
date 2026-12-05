"""Run the ledger, snapshot and historical replay checks from the project root."""
import csv
import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis_model import forecast
from bookings import HISTORY_FIELDS, parse_bookings
from operations import analyze


def history_row(**changes):
    return dict(dict(hotel="City Hotel", arrival_date="2017-08-10", lead_time="7", previous_cancellations="0",
                     status="Check-Out", status_date="2017-08-11", adr="100", market_segment="Online TA",
                     distribution_channel="TA/TO", customer_type="Transient"), **changes)


def history_csv(rows, fields=HISTORY_FIELDS):
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, fields)
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode()


class OperationsTest(unittest.TestCase):
    def test_reconstruct_snapshot_without_using_outcomes_as_predictors(self):
        records = [history_row(status="Canceled", status_date="2017-08-09"),
                   history_row(status="Canceled", status_date="2017-08-10"),
                   history_row(status="No-Show", status_date="2017-08-10"),
                   history_row(lead_time="0"), history_row(),
                   history_row(hotel="Resort Hotel", distribution_channel="Direct")]
        rows = parse_bookings(history_csv(records))
        result = analyze(rows, {"date_from": "2017-08-10", "date_to": "2017-08-10", "distribution_channel": " TA/TO "})
        kpis = result["kpis"]
        self.assertEqual((kpis["bookings"], kpis["canceled"], kpis["no_shows"], kpis["eligible"],
                          kpis["actual_arrivals"], kpis["non_arrival_rate"]), (5, 2, 1, 3, 1, .6))
        self.assertEqual(result["groups"]["hotel"][0]["canceled"], 2)
        self.assertEqual(result["days"][0]["adr"], 100)
        self.assertEqual(result["options"]["distribution_channels"], ["Direct", "TA/TO"])
        self.assertEqual([r["row"] for r in result["risk"]], [2, 3, 5])
        self.assertEqual(len({r["probability"] for r in result["risk"]}), 1)
        self.assertAlmostEqual(kpis["expected"], (1 - result["risk"][0]["probability"]) * 3)
        empty = analyze(rows, {"hotel": "Resort Hotel", "market_segment": "Corporate"})
        self.assertEqual((empty["count"], empty["days"], empty["risk"]), (0, [], []))
        self.assertIsNone(empty["kpis"]["non_arrival_rate"])
        self.assertIsNone(empty["kpis"]["adr"])
        with self.assertRaisesRegex(ValueError, "on or before"):
            analyze(rows, {"date_from": "2017-08-11", "date_to": "2017-08-10"})
        with self.assertRaisesRegex(ValueError, "120 characters"):
            analyze(rows, {"distribution_channel": "a" * 121})

    def test_legacy_snapshot_outcomes(self):
        rows = parse_bookings(b"hotel,arrival_date,lead_time,previous_cancellations,actual_arrival\n"
                              b"City Hotel,2017-08-10,8,0,0\nCity Hotel,2017-08-10,2,0,\n")
        result = analyze(rows)
        self.assertEqual(result["kind"], "snapshot")
        self.assertEqual(result["days"][0]["expected"], forecast(rows)[0]["expected"])
        self.assertEqual(result["kpis"]["eligible"], 2)
        for field in ("actual_arrivals", "non_arrivals", "non_arrival_rate", "canceled", "no_shows", "adr"):
            self.assertIsNone(result["kpis"][field], field)
        self.assertEqual(result["groups"]["market_segment"], [])
        self.assertEqual(result["groups"]["lead_time"][1]["non_arrival_rate"], 1)

    def test_source_validation(self):
        for fields in ({"adr": "NaN"}, {"status": "pending"}, {"status_date": "32/08/2017"},
                       {"customer_type": ""}, {"status_date": "2017-08-09"}, {"lead_time": "-1"}):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "CSV line 2"):
                parse_bookings(history_csv([history_row(**fields)]))
        with self.assertRaisesRegex(ValueError, "disagrees"):
            parse_bookings(history_csv([history_row(actual_arrival="0")], (*HISTORY_FIELDS, "actual_arrival")))
        with self.assertRaisesRegex(ValueError, "Missing columns|Unrecognized columns"):
            parse_bookings(b"hotel,arrival_date,lead_time,previous_cancellations,status\n")

    def test_published_summer_replays_all_hotel_days(self):
        rows = parse_bookings((ROOT / "web" / "operations-summer.csv").read_bytes())
        result = analyze(rows)
        metrics = json.loads((ROOT / "data" / "evaluation.json").read_text())["all"]
        self.assertEqual(result["kind"], "history")
        self.assertEqual(result["count"], 15885)
        self.assertEqual((result["kpis"]["canceled"], result["kpis"]["no_shows"]), (6141, 98))
        self.assertEqual(result["kpis"]["eligible"], metrics["bookings"])
        self.assertEqual(result["kpis"]["actual_arrivals"], metrics["actual_arrivals"])
        frozen = forecast(parse_bookings((ROOT / "web" / "evaluation-2017.csv").read_bytes()))
        self.assertEqual(len(result["days"]), len(frozen))
        for day, reference in zip(result["days"], frozen):
            self.assertEqual((day["hotel"], day["arrival_date"], day["eligible"]),
                             (reference["hotel"], reference["arrival_date"], reference["bookings"]))
            for field in ("expected", "baseline", "actual"):
                self.assertEqual(day[field], reference[field])
        for groups in result["groups"].values():
            self.assertEqual(sum(g["bookings"] for g in groups), result["count"])
            self.assertEqual(sum(g["non_arrivals"] for g in groups), 6239)


if __name__ == "__main__":
    unittest.main(verbosity=2)
