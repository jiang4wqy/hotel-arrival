"""Booking outcomes for the whole ledger, and a forecast for its prior-evening subset."""
import heapq
from collections import defaultdict
from datetime import date, timedelta
from statistics import mean

from analysis_model import forecast, load_model, predict_probability
from bookings import DIMENSIONS, MAX_CATEGORY_LENGTH, iso_day


FILTER_FIELDS = ("hotel", *DIMENSIONS, "date_from", "date_to")
LEAD_BANDS = ("Same day", "1–7 days", "8–30 days", "31–90 days", "91+ days")


def is_eligible(row):
    """A booking must exist and still be open at the end of the previous date."""
    if row.get("as_of_date"):
        return (date.fromisoformat(row["arrival_date"]) - date.fromisoformat(row["as_of_date"])).days == 1
    return row["lead_time"] >= 1 and (
        "status" not in row or row["status"] == "Check-Out" or row["status_date"] >= row["arrival_date"]
    )


def dataset_metadata(rows):
    dates = {row["arrival_date"] for row in rows}
    options = {"min_date": min(dates, default=None), "max_date": max(dates, default=None)}
    for name in ("hotel", *DIMENSIONS):
        options[name + "s"] = sorted({row[name] for row in rows if name in row})
    return {"kind": "history" if rows and "status" in rows[0] else "snapshot", "options": options}


def normalize_filters(filters):
    if filters is None:
        return {}
    if not isinstance(filters, dict) or any(k not in FILTER_FIELDS for k in filters):
        raise ValueError("Use the hotel, market segment, distribution channel, customer type and date filters.")
    result = {}
    for key, value in filters.items():
        if value is None:
            continue
        if not isinstance(value, str):
            raise ValueError(f"{key} must be text")
        value = value.strip()
        if not value:
            continue
        if len(value) > MAX_CATEGORY_LENGTH:
            raise ValueError(f"{key} must fit in {MAX_CATEGORY_LENGTH} characters")
        result[key] = iso_day(value, key) if key in ("date_from", "date_to") else value
    if "date_from" in result and "date_to" in result and result["date_from"] > result["date_to"]:
        raise ValueError("date_from must be on or before date_to")
    return result


def lead_band(days):
    if days == 0:
        return LEAD_BANDS[0]
    for maximum, label in zip((7, 30, 90), LEAD_BANDS[1:4]):
        if days <= maximum:
            return label
    return LEAD_BANDS[-1]


def outcomes(rows, history):
    count = len(rows)
    if history:
        canceled = sum(row["status"] == "Canceled" for row in rows)
        no_shows = sum(row["status"] == "No-Show" for row in rows)
        non_arrivals = canceled + no_shows
    else:
        canceled = no_shows = None
        non_arrivals = None if any(row.get("actual_arrival") is None for row in rows) else sum(
            row["actual_arrival"] == 0 for row in rows)
    adr = mean(row["adr"] for row in rows) if history and count else None
    return {"bookings": count, "non_arrivals": non_arrivals, "canceled": canceled, "no_shows": no_shows,
            "non_arrival_rate": non_arrivals / count if count and non_arrivals is not None else None, "adr": adr}


def analyze(rows, filters=None):
    metadata = dataset_metadata(rows)
    history = metadata["kind"] == "history"
    filters = normalize_filters(filters)
    start, end = filters.get("date_from"), filters.get("date_to")
    matches = {k: v for k, v in filters.items() if k in ("hotel", *DIMENSIONS)}
    scoped, eligible = [], []
    by_day = defaultdict(list)
    by_dimension = {key: defaultdict(list) for key in (*DIMENSIONS, "lead_time", "hotel")}
    for index, row in enumerate(rows, 1):
        day = row["arrival_date"]
        if (start and day < start) or (end and day > end) or any(row.get(k) != v for k, v in matches.items()):
            continue
        scoped.append(row)
        by_day[day, row["hotel"]].append(row)
        for field, buckets in by_dimension.items():
            label = lead_band(row[field]) if field == "lead_time" else row.get(field)
            if label is not None:
                buckets[label].append(row)
        if is_eligible(row):
            eligible.append((index, row))

    forecast_days = {(d["arrival_date"], d["hotel"]): d for d in forecast([r for _, r in eligible])}
    days = []
    for (date, hotel), records in sorted(by_day.items()):
        prediction = forecast_days.get((date, hotel), {"bookings": 0, "expected": 0., "baseline": 0., "actual": 0})
        days.append({"hotel": hotel, "arrival_date": date, **outcomes(records, history),
                     "eligible": prediction["bookings"], "expected": prediction["expected"],
                     "baseline": prediction["baseline"], "actual": prediction["actual"]})

    groups = {}
    for field, buckets in by_dimension.items():
        labels = ([label for label in LEAD_BANDS if label in buckets] if field == "lead_time"
                  else sorted(buckets, key=lambda s: (-len(buckets[s]), s)))
        groups[field] = [{"label": label, **outcomes(buckets[label], history)} for label in labels]

    model = load_model()
    ranked = heapq.nlargest(10, ((1 - predict_probability(model, r), -i, r) for i, r in eligible))
    risk = [{"row": -neg_index, "hotel": r["hotel"], "arrival_date": r["arrival_date"],
             "probability": prob, "lead_time": r["lead_time"]} for prob, neg_index, r in ranked]
    kpis = {**outcomes(scoped, history), "eligible": len(eligible), "expected": sum(d["expected"] for d in days),
            "baseline": sum(d["baseline"] for d in days),
            "actual_arrivals": None if any(d["actual"] is None for d in days) else sum(d["actual"] for d in days)}
    notes = [
        "Expected and actual arrivals cover bookings active the evening before the scheduled arrival.",
        "Risk ranks up to ten eligible bookings by estimated probability of non-arrival. Row numbers start at 1 after the CSV header."
    ]
    if history:
        notes.append("Non-arrivals include canceled bookings and no-shows across the selected ledger. ADR is the mean recorded daily rate per booking, including canceled bookings.")
    else:
        notes.append("This snapshot already contains eligible bookings. Outcomes require complete labels; cancellation reasons, ADR and commercial segments are unavailable.")
    return {**metadata, "count": len(scoped), "filters": filters, "kpis": kpis,
            "days": days, "groups": groups, "risk": risk, "notes": notes}
