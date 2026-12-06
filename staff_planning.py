"""Estimate arrivals from bookings visible on a given planning evening."""
import math
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache
import json
from pathlib import Path

HORIZONS = (1, 3, 7)


@lru_cache(maxsize=1)
def load_staff_model():
    path = Path(__file__).parent / "data" / "staff-model.json"
    return json.loads(path.read_text(encoding="utf-8"))


def visible_at(row, horizon, cutoff):
    if row["lead_time"] < horizon:
        return False
    if "status" not in row:
        return row["as_of_date"] == cutoff if row.get("as_of_date") else horizon == 1
    return row["status"] == "Check-Out" or row["status_date"] > cutoff


def booking_features(hotel, day, lead, previous, segment, channel, customer):
    angle = 2 * math.pi * (day.month - 1) / 12
    return (int(hotel == "City Hotel"), math.log1p(lead), math.log1p(previous),
            math.sin(angle), math.cos(angle), day.weekday(),
            *(int(segment == v) for v in ("Online TA", "Offline TA/TO", "Direct", "Groups", "Corporate")),
            *(int(channel == v) for v in ("TA/TO", "Direct", "Corporate")),
            *(int(customer == v) for v in ("Transient", "Transient-Party", "Group", "Contract")))


def arrival_probability(model, features):
    score = model["intercept"]
    for tree in model["trees"]:
        i = 0
        while len(tree[i]) > 1:
            field, threshold, left, right = tree[i]
            i = left if features[field] <= threshold else right
        score += tree[i][0]
    return 1.0 / (1.0 + math.exp(-score))


def late_estimate(model, hotel, day):
    return model["pickup"][hotel][day.month - 1][day.weekday()]


def staff_plan(rows, hotel, arrival_date, filters, full_property):
    target = date.fromisoformat(arrival_date)
    history = bool(rows and "status" in rows[0])
    if filters.get("hotel", hotel) != hotel or not (filters.get("date_from", "") <= arrival_date <= filters.get("date_to", "9999-12-31")):
        raise ValueError("Choose a hotel and arrival date in the selected scope.")
    dimensions = {k: v for k, v in filters.items() if k not in ("hotel", "date_from", "date_to")}
    selected = [(i, r) for i, r in enumerate(rows, 1)
                if r["arrival_date"] == arrival_date and r["hotel"] == hotel and all(r.get(k) == v for k, v in dimensions.items())]
    if not selected:
        raise ValueError("This batch has no records for the selected hotel and arrival date.")
    models = load_staff_model()["models"]
    result = []
    stamp = selected[0][1].get("as_of_date")
    horizons = HORIZONS if history else ((target - date.fromisoformat(stamp)).days if stamp else 1,)
    for h in horizons:
        cutoff = (target - timedelta(days=h)).isoformat()
        model = models[str(h)]
        active = [(i, r) for i, r in selected if visible_at(r, h, cutoff)]
        def inputs(r):
            return (r["lead_time"], r["previous_cancellations"], r.get("market_segment", ""),
                    r.get("distribution_channel", ""), r.get("customer_type", ""))
        counts = Counter(inputs(r) for _, r in active)
        probs = {}
        for key in counts:
            features = booking_features(hotel, target, *key)
            if history:
                probs[key] = arrival_probability(model, features)
            else:
                basic = model["snapshot_logistic"]
                score = basic["intercept"] + sum(a*b for a,b in zip(basic["weights"], features[:5]))
                probs[key] = 1 / (1 + math.exp(-score))
        expected = sum(counts[key] * p for key, p in probs.items())
        late = late_estimate(model, hotel, target) if full_property and not dimensions else None
        risk = sorted(((1 - probs[inputs(r)], i, r["lead_time"]) for i,r in active),
                      key=lambda item: (-item[0], item[1]))[:10]
        result.append({"horizon": h, "as_of": cutoff, "active": len(active), "booked_expected": expected,
                       "later_expected": late, "total_expected": expected + late if late is not None else None,
                       "risk": [{"row": i, "lead": lead, "risk": p} for p, i, lead in risk]})
    observed = sum(r["status"] == "Check-Out" for _, r in selected) if history else None
    return {"hotel": hotel, "arrival_date": arrival_date, "history": history,
            "observed_in_ledger": observed, "forecasts": result}
