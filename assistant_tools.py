"""Read-only tools for the assistant. Only aggregate fields leave this module."""
import calendar
from datetime import date, timedelta


DIMENSIONS = {"hotel": "hotels", "market_segment": "market_segments",
              "distribution_channel": "distribution_channels", "customer_type": "customer_types"}
FILTERS = (*DIMENSIONS, "date_from", "date_to")
GROUP_METRICS = ("bookings", "non_arrivals", "non_arrival_rate", "canceled",
                 "cancellation_rate", "no_shows", "adr")
METRICS = (*GROUP_METRICS, "eligible", "expected", "expected_non_arrivals", "actual_arrivals")
GROUPS = (*DIMENSIONS, "lead_time")


def choice(values):
    return {"type": "string", "enum": list(values)}


def tool(name, description, fields, required=()):
    scope = {k: {"type": "string", "description": "Optional narrowing of current selection."}
             for k in FILTERS}
    scope["period"] = dict(choice(["latest_month"]), description=(
        "Trailing calendar month through the last observed date in the selected data."))
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": {**scope, **fields},
                           "required": list(required), "additionalProperties": False}}}


TOP = {"type": "integer", "minimum": 1, "maximum": 10}
TOOLS = [
    tool("booking_summary", "Get one metric or an overall booking summary. ADR means mean daily rate. "
         "cancellation_rate counts only status Canceled; non_arrival_rate includes cancellations and no-shows.",
         {"metric": choice(("overview", *METRICS))}, ["metric"]),
    tool("compare_groups", "Compare a metric by segment, channel, customer type, lead time or hotel. "
         "For '取消率' or 'cancellation rate' use cancellation_rate; for '未正常到店比例' use non_arrival_rate. "
         "Never set a single hotel when comparing both hotels.",
         {"dimension": choice(GROUPS), "metric": choice(GROUP_METRICS),
          "order": choice(["highest", "lowest"]), "limit": TOP}, ["dimension", "metric"]),
    tool("arrival_forecast", "Estimate arriving or non-arriving bookings among prior-evening eligible bookings. "
         "expected_non_arrivals includes both late cancellations and no-shows. For observed No-Show counts "
         "use booking_summary(metric=no_shows). For a specific date supply identical date_from and date_to.",
         {"metric": choice(["expected", "expected_non_arrivals"]), "order": choice(["highest", "lowest"]), "limit": TOP}),
]


class ScopeError(ValueError):
    """A proposed tool argument is invalid or exceeds the selected scope."""


def iso(value):
    try:
        day = date.fromisoformat(value)
        if day.isoformat() == value:
            return value
    except (TypeError, ValueError):
        pass
    raise ScopeError("date")


def bounds(overview):
    days = [row["arrival_date"] for row in overview.get("days", [])]
    return (min(days), max(days)) if days else (None, None)


def checked_filters(args, overview):
    base = {k: v for k, v in overview.get("filters", {}).items() if k in FILTERS and v}
    result = dict(base)
    for key in FILTERS:
        if key not in args:
            continue
        value = args[key]
        if not isinstance(value, str) or not value.strip():
            raise ScopeError("argument")
        if key in DIMENSIONS:
            if key in base and value != base[key]:
                raise ScopeError("outside")
            if value not in overview["options"].get(DIMENSIONS[key], []):
                raise ScopeError("category")
        else:
            iso(value)
            if (key == "date_from" and value < base.get(key, value)
                    or key == "date_to" and value > base.get(key, value)):
                raise ScopeError("outside")
        result[key] = value
    if result.get("date_from", "") > result.get("date_to", "9999-12-31"):
        raise ScopeError("date")
    return base, result


def metric_value(row, metric):
    if metric == "expected_non_arrivals":
        return row["eligible"] - row["expected"]
    if metric == "cancellation_rate":
        canceled, count = row.get("canceled"), row.get("bookings", 0)
        return canceled / count if canceled is not None and count else None
    return row.get(metric)


def execute_tool(name, args, overview, run_analysis):
    schema = next((t["function"]["parameters"] for t in TOOLS if t["function"]["name"] == name), None)
    if not schema or not isinstance(args, dict) or args.keys() - schema["properties"].keys():
        raise ScopeError("argument")
    if set(schema["required"]) - args.keys():
        raise ScopeError("argument")
    for field, value in args.items():
        allowed = schema["properties"][field].get("enum")
        if allowed and value not in allowed:
            raise ScopeError("argument")
    limit = args.get("limit", 5)
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ScopeError("argument")
    base, filters = checked_filters(args, overview)
    data = run_analysis(filters) if filters != base else overview
    if args.get("period") == "latest_month":
        if "date_from" in args or "date_to" in args:
            raise ScopeError("date")
        _, latest = bounds(data)
        if latest:
            end = date.fromisoformat(latest)
            start = date.min
            if end.replace(day=1) > date.min:
                prev = end.replace(day=1) - timedelta(days=1)
                prev = prev.replace(day=min(end.day, calendar.monthrange(prev.year, prev.month)[1]))
                start = prev + timedelta(days=1)
            filters["date_from"] = max(start.isoformat(), filters.get("date_from", ""))
            filters["date_to"] = latest
            data = run_analysis(filters)
    first, last = bounds(data)
    result = {"scope": {"dataset_id": overview.get("dataset_id"), **filters},
              "observed_from": first, "observed_to": last, "count": data["count"]}
    if not data["count"]:
        return result
    stats = data["kpis"]
    if name == "booking_summary":
        metric = args["metric"]
        result["metric"] = metric
        fields = METRICS if metric == "overview" else (metric,)
        result["values"] = {k: metric_value(stats, k) for k in fields}
        if metric == "expected_non_arrivals":
            result.update(eligible=stats["eligible"], expected=stats["expected"],
                          expected_non_arrivals=result["values"][metric])
        if metric == "cancellation_rate":
            result["canceled"] = stats.get("canceled")
        return result
    high = args.get("order", "highest") == "highest"
    if name == "compare_groups":
        dimension, metric = args["dimension"], args["metric"]
        rows = []
        for row in data["groups"].get(dimension, []):
            entry = {"label": row["label"], "bookings": row["bookings"], "value": metric_value(row, metric)}
            if metric == "cancellation_rate":
                entry["canceled"] = row.get("canceled")
            if metric == "non_arrival_rate":
                entry["non_arrivals"] = row.get("non_arrivals")
            rows.append(entry)
        result.update(dimension=dimension, metric=metric, groups=len(rows))
        rank_key = "value"
    else:
        fields = ("hotel", "arrival_date", "eligible", "expected", "baseline")
        rows = [{k: day.get(k) for k in fields} for day in data["days"] if day.get("eligible")]
        for row in rows:
            row["expected_non_arrivals"] = metric_value(row, "expected_non_arrivals")
        rank_key = args.get("metric", "expected")
        result.update(metric=rank_key, eligible=stats["eligible"], expected=stats["expected"],
                      expected_non_arrivals=metric_value(stats, "expected_non_arrivals"))
    rows.sort(key=lambda r: (r[rank_key] is None,
                             (-1 if high else 1) * (r[rank_key] or 0)))
    if name == "compare_groups" and rows and rows[0][rank_key] is not None:
        result["tied_for_first"] = sum(row[rank_key] == rows[0][rank_key] for row in rows)
    result.update(order="highest" if high else "lowest", rows=rows[:limit])
    return result
