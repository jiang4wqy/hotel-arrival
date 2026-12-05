"""Fixed, out-of-time hotel arrival model. Inference uses only Python's standard library."""
import json
import math
from datetime import date
from functools import lru_cache
from pathlib import Path


HOTELS = ("City Hotel", "Resort Hotel")
FEATURES = ("city_hotel", "log_lead_days", "log_previous_cancellations", "month_sin", "month_cos")
MODEL_FILE = Path(__file__).resolve().parent / "data" / "model.json"


@lru_cache(maxsize=1)
def load_model():
    model = json.loads(MODEL_FILE.read_text(encoding="utf-8"))
    if tuple(model["features"]) != FEATURES or len(model["coefficients"]) != len(FEATURES):
        raise ValueError("Model feature contract does not match this version.")
    return model


def features(row):
    hotel = row["hotel"]
    if hotel not in HOTELS:
        raise ValueError(f"Unknown hotel: {hotel}")
    day = date.fromisoformat(row["arrival_date"])
    lead = int(row["lead_time"])
    previous = int(row["previous_cancellations"])
    if lead < 1 or previous < 0:
        raise ValueError("An evening snapshot requires lead_time >= 1 and previous_cancellations >= 0.")
    angle = 2 * math.pi * (day.month - 1) / 12
    return [float(hotel == "City Hotel"), math.log1p(lead), math.log1p(previous),
            math.sin(angle), math.cos(angle)]


def predict_probability(model, row):
    score = model["intercept"] + sum(a * b for a, b in zip(model["coefficients"], features(row)))
    if score < 0:
        e = math.exp(score)
        return e / (1 + e)
    return 1 / (1 + math.exp(-score))


def aggregate(model, rows):
    groups = {}
    for row in rows:
        hotel, day = row["hotel"], row["arrival_date"]
        probability = predict_probability(model, row)
        group = groups.setdefault((hotel, day), dict(hotel=hotel, arrival_date=day, bookings=0,
                                                     expected=0.0, baseline=0.0, actual=0))
        group["bookings"] += 1
        group["expected"] += probability
        group["baseline"] = group["bookings"] * model["baseline_by_hotel"][hotel]
        raw_actual = row.get("actual_arrival")
        if raw_actual in (None, ""):
            group["actual"] = None
        elif str(raw_actual) not in ("0", "1"):
            raise ValueError("actual_arrival must be 0, 1, or empty.")
        elif group["actual"] is not None:
            group["actual"] += int(raw_actual)
    return sorted(groups.values(), key=lambda group: (group["arrival_date"], group["hotel"]))


def forecast(rows):
    """Return daily estimates; actual is None for any group with an unrevealed label."""
    return aggregate(load_model(), rows)
