"""Fit three booking curves and compare their daily desk totals on later dates."""
import argparse
import calendar
import csv
from collections import Counter, defaultdict
from datetime import date, timedelta
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import zipfile

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from staff_planning import HORIZONS, arrival_probability, booking_features, late_estimate, visible_at
from train_model import ARCHIVE_SHA, SOURCES

TRAIN_CUTOFF = "2017-05-25"  # Before the first seven-day planning evening for June arrivals.
TEST_START = "2017-06-01"


def read_ledger(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != ARCHIVE_SHA:
        raise ValueError("The archive does not match the published training data.")
    groups = defaultdict(list)
    months = {name: i for i, name in enumerate(calendar.month_name) if i}
    with zipfile.ZipFile(path) as archive:
        for filename, (hotel, expected) in SOURCES.items():
            with archive.open(filename) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig") as f:
                n = 0
                for r in csv.DictReader(f):
                    day = date(int(r["ArrivalDateYear"]), months[r["ArrivalDateMonth"].strip()], int(r["ArrivalDateDayOfMonth"]))
                    groups[hotel, day].append({"lead_time": int(r["LeadTime"]), "previous_cancellations": int(r["PreviousCancellations"]),
                                               "status": r["ReservationStatus"].strip(), "status_date": r["ReservationStatusDate"],
                                               "market_segment": r["MarketSegment"].strip(), "distribution_channel": r["DistributionChannel"].strip(),
                                               "customer_type": r["CustomerType"].strip()})
                    n += 1
                assert n == expected
    return groups


def fit_pickup(days):
    # Counts per hotel-day, including days with zero late arrivals. Shrink small cells.
    sums, counts = Counter(), Counter()
    for hotel, day, count in days:
        for key in ((hotel,), (hotel,day.weekday()), (hotel,day.month,day.weekday())):
            sums[key] += count
            counts[key] += 1
    def estimate(hotel, month, weekday):
        k = (hotel, weekday)
        overall = sums[hotel,] / counts[hotel,]
        weekly = (sums[k] + 8 * overall) / (counts[k] + 8)
        k = (hotel, month, weekday)
        return (sums[k] + 8 * weekly) / (counts[k] + 8)
    return {hotel: [[estimate(hotel,m,w) for w in range(7)] for m in range(1,13)] for hotel,_ in SOURCES.values()}


def export_trees(estimator, x):
    prior = float(estimator.init_.class_prior_[1])
    trees = []
    for item in estimator.estimators_[:,0]:
        t = item.tree_
        nodes = []
        for i, left in enumerate(t.children_left):
            if left < 0:
                nodes.append([float(t.value[i,0,0]) * estimator.learning_rate])
            else:
                nodes.append([int(t.feature[i]), float(t.threshold[i]), int(left), int(t.children_right[i])])
        trees.append(nodes)
    model = {"intercept": math.log(prior / (1-prior)), "trees": trees}
    # sklearn trees compare float32 inputs. The discrete feature grid must reproduce predictions.
    probe = x[::31]
    np.testing.assert_allclose([arrival_probability(model,f) for f in probe], estimator.predict_proba(probe)[:,1], atol=1e-10, rtol=0)
    return model


def fit_horizon(groups, h):
    train_x, train_y, test_x, test_y, pickup_days, test_days = [], [], [], [], [], []
    for (hotel, day), rows in sorted(groups.items()):
        if TRAIN_CUTOFF <= day.isoformat() < TEST_START:
            continue
        train = day.isoformat() < TRAIN_CUTOFF
        cutoff = (day - timedelta(days=h)).isoformat()
        actual_total = sum(r["status"] == "Check-Out" for r in rows)
        if train and all(r["status_date"] < TRAIN_CUTOFF for r in rows):
            late = sum(r["status"] == "Check-Out" and r["lead_time"] < h for r in rows)
            pickup_days.append((hotel, day, late))
        start = len(test_y)
        for r in rows:
            if (train and r["status_date"] >= TRAIN_CUTOFF) or not visible_at(r,h,cutoff):
                continue
            (train_x if train else test_x).append(booking_features(hotel, day, r["lead_time"], r["previous_cancellations"],
                                                                  r["market_segment"], r["distribution_channel"], r["customer_type"]))
            (train_y if train else test_y).append(int(r["status"] == "Check-Out"))
        if not train:
            test_days.append((hotel,day,start,len(test_y),actual_total))
    x, y = np.asarray(train_x), np.asarray(train_y)
    xt, yt = np.asarray(test_x), np.asarray(test_y)
    tree = GradientBoostingClassifier(n_estimators=70, max_depth=2, min_samples_leaf=100,
                                      learning_rate=0.075, random_state=7).fit(x,y)
    logistic = LogisticRegression(max_iter=500, tol=1e-9, random_state=7).fit(x[:,:5], y)
    model = export_trees(tree, xt)
    model["snapshot_logistic"] = {"intercept": float(logistic.intercept_[0]), "weights": logistic.coef_[0].tolist()}
    model["pickup"] = fit_pickup(pickup_days)
    predictions = {"boosted_trees":tree.predict_proba(xt)[:,1], "logistic":logistic.predict_proba(xt[:,:5])[:,1]}
    metrics = {}
    for name, p in predictions.items():
        booked_errors, total_errors, late_errors = [], [], []
        for hotel, day, start, end, actual_total in test_days:
            booked = float(p[start:end].sum())
            actual_booked = int(yt[start:end].sum())
            late = late_estimate(model,hotel,day)
            booked_errors.append(abs(booked - actual_booked))
            total_errors.append(abs(booked + late - actual_total))
            late_errors.append(abs(late - (actual_total - actual_booked)))
        metrics[name] = {"booked_mae":float(np.mean(booked_errors)), "total_mae":float(np.mean(total_errors)),
                         "pickup_mae":float(np.mean(late_errors)), "brier":float(np.mean((p-yt)**2))}
    return model, {"training_bookings":len(y),"test_bookings":len(yt),"hotel_days":len(test_days),"metrics":metrics}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path)
    args = parser.parse_args()
    groups = read_ledger(args.archive)
    models, results = {}, {}
    for h in HORIZONS:
        models[h], results[h] = fit_horizon(groups,h)
    for filename, payload in (("staff-model.json", {"training_outcomes_before":TRAIN_CUTOFF,"models":models}),
                              ("staff-evaluation.json", {"training_outcomes_before":TRAIN_CUTOFF, "test_start":TEST_START, "test_end":"2017-08-31","horizons":results})):
        (ROOT / "data" / filename).write_text(json.dumps(payload, ensure_ascii=True,allow_nan=False, separators=(",",":"))+"\n", encoding="utf-8")
    print(json.dumps(results,indent=2))
