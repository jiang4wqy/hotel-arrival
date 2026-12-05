"""Rebuild the fixed model and evaluation from the authors' original H1/H2 CSV archive."""
import argparse
import calendar
import csv
import hashlib
import io
import json
import statistics
import sys
import zipfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import sklearn
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analysis_model import FEATURES, HOTELS, aggregate, features, predict_probability
from bookings import HISTORY_FIELDS


ARCHIVE_SHA = "6db57d635b9edec05f1cf9616ba6473e864909e4fc34819fa21cff58d518ee6a"
ORIGINAL = "https://ars.els-cdn.com/content/image/1-s2.0-S2352340918315191-mmc2.zip"
SOURCES = {"H1.csv": ("Resort Hotel", 40060), "H2.csv": ("City Hotel", 79330)}
MONTHS = {name: n for n, name in enumerate(calendar.month_name) if n}
CUTOFF = "2017-06-01"
DEMO_START = date(2017, 8, 7)
COLUMNS = ("hotel", "arrival_date", "lead_time", "previous_cancellations", "actual_arrival")


def read_data(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != ARCHIVE_SHA:
        raise ValueError("Unexpected archive checksum; use the original publication CSV supplement.")
    counts, train, test, history = {}, [], [], []
    with zipfile.ZipFile(path) as archive:
        for filename, (hotel, expected_count) in SOURCES.items():
            n = Counter()
            with archive.open(filename) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as src:
                for row in csv.DictReader(src):
                    n["raw"] += 1
                    arrival = date(int(row["ArrivalDateYear"]), MONTHS[row["ArrivalDateMonth"].strip()],
                                   int(row["ArrivalDateDayOfMonth"])).isoformat()
                    final_day = row["ReservationStatusDate"]
                    status = row["ReservationStatus"].strip()
                    arrived = int(row["IsCanceled"]) == 0
                    if status not in ("Canceled", "No-Show", "Check-Out") or arrived != (status == "Check-Out"):
                        raise ValueError("Outcome fields disagree.")
                    lead = int(row["LeadTime"])
                    if CUTOFF <= arrival <= "2017-08-31":
                        history.append(dict(hotel=hotel, arrival_date=arrival, lead_time=lead,
                                            previous_cancellations=int(row["PreviousCancellations"]),
                                            status=status, status_date=final_day, adr=row["ADR"].strip(),
                                            market_segment=row["MarketSegment"].strip(),
                                            distribution_channel=row["DistributionChannel"].strip(),
                                            customer_type=row["CustomerType"].strip()))
                    if lead < 1:
                        n["not_yet_booked_at_cutoff"] += 1
                        continue
                    if not arrived and final_day < arrival:
                        n["already_closed_at_cutoff"] += 1
                        continue
                    record = dict(hotel=hotel, arrival_date=arrival, lead_time=lead,
                                  previous_cancellations=int(row["PreviousCancellations"]), actual_arrival=int(arrived))
                    if arrival >= CUTOFF:
                        n["test"] += 1
                        test.append(record)
                    elif final_day < CUTOFF:
                        n["train"] += 1
                        train.append(record)
                    else:
                        n["unresolved_at_training_cutoff"] += 1
            if n["raw"] != expected_count:
                raise ValueError(f"Expected {expected_count} rows for {hotel}, found {n['raw']}.")
            counts[hotel] = dict(n)
    return counts, train, test, history


def train_model(train):
    x = np.asarray([features(row) for row in train], dtype=float)
    y = np.asarray([row["actual_arrival"] for row in train])
    estimator = LogisticRegression(max_iter=500, tol=1e-9, random_state=7).fit(x, y)
    rates = {hotel: statistics.mean(r["actual_arrival"] for r in train if r["hotel"] == hotel)
             for hotel in HOTELS}
    model = {"model": "binary logistic regression for next-day arrival", "features": list(FEATURES),
             "intercept": float(estimator.intercept_[0]), "coefficients": estimator.coef_[0].tolist(),
             "baseline_by_hotel": rates, "training_outcomes_known_before": CUTOFF}
    sampled = train[::200]
    reference = estimator.predict_proba([features(row) for row in sampled])[:, 1]
    np.testing.assert_allclose(reference, [predict_probability(model, row) for row in sampled],
                               rtol=1e-12, atol=1e-12)
    return model


def write_json(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_bookings(path, rows, columns=COLUMNS):
    with path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=columns)
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: (r["arrival_date"], r["hotel"])))


def evaluation(model, test):
    daily = aggregate(model, test)
    for day in daily:
        day["model_error"] = abs(day["expected"] - day["actual"])
        day["baseline_error"] = abs(day["baseline"] - day["actual"])
    def metrics(days):
        return {"hotel_days": len(days), "bookings": sum(r["bookings"] for r in days),
                "actual_arrivals": sum(r["actual"] for r in days),
                "daily_mae_model": statistics.mean(r["model_error"] for r in days),
                "daily_mae_baseline": statistics.mean(r["baseline_error"] for r in days)}
    all_dates = {r["arrival_date"] for r in daily}
    calendar_days = (date.fromisoformat(max(all_dates)) - date.fromisoformat(min(all_dates))).days + 1
    demo_end = DEMO_START + timedelta(days=7)
    demo_days = [row for row in daily if DEMO_START.isoformat() <= row["arrival_date"] < demo_end.isoformat()]
    if len(demo_days) != 14:
        raise ValueError("Demo week is missing an entire hotel/day.")
    summary = {"first_test_day": min(all_dates), "last_test_day": max(all_dates),
               "test_calendar_days": calendar_days, "empty_hotel_days": calendar_days * 2 - len(daily),
               "all": metrics(daily),
               "by_hotel": {h: metrics([r for r in daily if r["hotel"] == h]) for h in HOTELS},
               "demo_first_day": DEMO_START.isoformat(), "demo_last_day": (demo_end - timedelta(days=1)).isoformat(),
               "demo_examples": {"closest_prediction": min(demo_days, key=lambda r: r["model_error"]),
                                 "largest_error": max(demo_days, key=lambda r: r["model_error"])}}
    return summary, demo_end


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path, help="Original publishers' mmc2.zip (H1.csv, H2.csv)")
    args = p.parse_args()
    counts, train, test, history = read_data(args.archive)
    model = train_model(train)
    summary, demo_end = evaluation(model, test)
    summary.update(source_url=ORIGINAL, source_archive_sha256=ARCHIVE_SHA,
                   source_counts=counts, sklearn_version=sklearn.__version__, numpy_version=np.__version__)
    out = ROOT / "data"
    out.mkdir(exist_ok=True)
    write_json(out / "model.json", model)
    demo = [r for r in test if DEMO_START.isoformat() <= r["arrival_date"] < demo_end.isoformat()]
    write_bookings(out / "demo.csv", demo)
    for hotel, filename in (("City Hotel", "city-week.csv"), ("Resort Hotel", "resort-week.csv")):
        write_bookings(ROOT / "web" / filename, [row for row in demo if row["hotel"] == hotel])
    write_bookings(ROOT / "web" / "evaluation-2017.csv", test)
    write_bookings(ROOT / "web" / "operations-summer.csv", history, HISTORY_FIELDS)
    summary["demo_rows"] = len(demo)
    write_json(out / "evaluation.json", summary)
    print(json.dumps({"source_counts": counts, "test": summary["all"], "demo_rows": len(demo)}, indent=2))


if __name__ == "__main__":
    main()
