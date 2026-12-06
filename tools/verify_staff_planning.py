"""Regression checks for point-in-time eligibility, uploaded snapshots and planning totals."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bookings import parse_bookings
from operations import analyze
from staff_planning import staff_plan

BASE = "hotel,arrival_date,lead_time,previous_cancellations"
HEADER = BASE + ",status,status_date,adr,market_segment,distribution_channel,customer_type\n"


class StaffPlanningTests(unittest.TestCase):
    def test_evening_boundaries_and_pending_cancellations(self):
        lines = [(10,"Canceled","2017-08-03"), (7,"Canceled","2017-08-04"), (3,"Check-Out","2017-08-12"),
                 (1,"No-Show","2017-08-10"), (0,"Check-Out","2017-08-11")]
        raw = HEADER + "".join(f"City Hotel,2017-08-10,{lead},0,{status},{day},100,Direct,Direct,Transient\n"
                               for lead,status,day in lines)
        rows = parse_bookings(raw.encode())
        forecast = staff_plan(rows, "City Hotel", "2017-08-10", {}, True)
        self.assertEqual([f["active"] for f in forecast["forecasts"]], [2,1,1])
        self.assertEqual([f["as_of"] for f in forecast["forecasts"]], ["2017-08-09","2017-08-07","2017-08-03"])
        self.assertEqual([v["row"] for v in forecast["forecasts"][2]["risk"]], [2])
        self.assertEqual(forecast["observed_in_ledger"], 2)
        for f in forecast["forecasts"]:
            self.assertAlmostEqual(f["total_expected"], f["booked_expected"] + f["later_expected"])
        segment_plan = staff_plan(rows, "City Hotel", "2017-08-10", {"market_segment":"Direct"}, True)
        self.assertIsNone(segment_plan["forecasts"][0]["later_expected"])
        # Changing a possible future outcome cannot change that same evening's forecast.
        rows[1].update(status="Check-Out",status_date="2017-08-12")
        self.assertEqual(staff_plan(rows,"City Hotel","2017-08-10",{},True)["forecasts"][2],forecast["forecasts"][2])

    def test_new_and_legacy_snapshot_horizons(self):
        raw = BASE + ",as_of_date\nCity Hotel,2017-08-10,7,0,2017-08-03\n"
        rows = parse_bookings(raw.encode())
        result = staff_plan(rows,"City Hotel","2017-08-10",{},False)
        self.assertEqual([f["horizon"] for f in result["forecasts"]], [7])
        self.assertIsNone(result["forecasts"][0]["total_expected"])
        self.assertIsNone(result["observed_in_ledger"])
        self.assertEqual(analyze(rows)["kpis"]["eligible"],0)
        with self.assertRaises(ValueError):
            parse_bookings(raw.replace(",7,0,",",6,0,").encode())
        legacy = parse_bookings((BASE+"\nCity Hotel,2017-08-10,21,0\n").encode())
        self.assertEqual([f["horizon"] for f in staff_plan(legacy,"City Hotel","2017-08-10",{},False)["forecasts"]],[1])


if __name__ == "__main__":
    unittest.main()
