"""Read either a previous-evening snapshot or a historical booking ledger."""
import csv
import io
import math
import re
from datetime import date

HOTELS = ("City Hotel", "Resort Hotel")
FEATURES = ("hotel", "arrival_date", "lead_time", "previous_cancellations")
LABEL = "actual_arrival"
DIMENSIONS = ("market_segment", "distribution_channel", "customer_type")
HISTORY_FIELDS = (*FEATURES, "status", "status_date", "adr", *DIMENSIONS)
STATUSES = ("Check-Out", "Canceled", "No-Show")
MAX_ROWS = 25000
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_REQUEST_BYTES = MAX_FILE_BYTES + 64 * 1024
MAX_CATEGORY_LENGTH = 120


def iso_day(value, field):
    try:
        if date.fromisoformat(value).isoformat() == value:
            return value
    except ValueError:
        pass
    raise ValueError(f"use YYYY-MM-DD for {field}")


def integer(value, field, minimum):
    if not re.fullmatch(r"[0-9]{1,7}", value) or int(value) < minimum:
        raise ValueError(f"{field} must be a whole number of at least {minimum}")
    return int(value)


def parse_bookings(raw):
    try:
        csv_text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Save the CSV with UTF-8 encoding.") from exc
    if "\x00" in csv_text:
        raise ValueError("Upload a text CSV file.")
    reader = csv.DictReader(io.StringIO(csv_text, newline=""), strict=True)
    headers = [h.strip() for h in reader.fieldnames or []]
    if not headers:
        raise ValueError("The CSV is empty. Add the template header and at least one booking.")
    if len(headers) == 1 and any(separator in headers[0] for separator in (";", "\t")):
        raise ValueError("The columns must be separated by commas. Save the sheet as CSV UTF-8 (comma delimited).")
    if len(set(headers)) != len(headers):
        repeated = next(h for i, h in enumerate(headers) if h in headers[:i])
        raise ValueError(f"Duplicate column '{repeated[:80]}'. Give each column one header using the CSV template.")
    reader.fieldnames = headers
    stamped = "as_of_date" in headers
    fields = set(headers) - {LABEL, "as_of_date"}
    history = fields == set(HISTORY_FIELDS)
    if history and stamped:
        raise ValueError("Use as_of_date only with active booking snapshots.")
    if not history and fields != set(FEATURES):
        expected = HISTORY_FIELDS if fields.intersection(set(HISTORY_FIELDS) - set(FEATURES)) else FEATURES
        missing = [h for h in expected if h not in fields]
        extra = [h[:80] or "(blank)" for h in headers if h not in (*expected, LABEL)]
        details = []
        if missing:
            details.append("Missing columns: " + ", ".join(missing))
        if extra:
            details.append("Unrecognized columns: " + ", ".join(extra[:8]))
        raise ValueError(". ".join(details) + ". Match the header in the booking history or arrival snapshot template.")
    rows = []
    for row in reader:
        if len(rows) >= MAX_ROWS:
            raise ValueError(f"Upload at most {MAX_ROWS:,} bookings in one batch.")
        try:
            if None in row or any(v is None for v in row.values()):
                raise ValueError("check the number of columns")
            row = {field: value.strip() for field, value in row.items()}
            if row["hotel"] not in HOTELS:
                raise ValueError("hotel must be City Hotel or Resort Hotel")
            row["arrival_date"] = iso_day(row["arrival_date"], "arrival_date")
            row["lead_time"] = integer(row["lead_time"], "lead_time", 0 if history else 1)
            if stamped:
                stamp = iso_day(row["as_of_date"], "as_of_date")
                days = (date.fromisoformat(row["arrival_date"]) - date.fromisoformat(stamp)).days
                if days not in (1, 3, 7) or row["lead_time"] < days:
                    raise ValueError("arrival_date must be 1, 3 or 7 days after as_of_date and the booking must already exist then")
                if rows and rows[0]["as_of_date"] != stamp:
                    raise ValueError("Use one as_of_date per snapshot file; upload other evenings separately")
            row["previous_cancellations"] = integer(row["previous_cancellations"], "previous_cancellations", 0)
            label = row.get(LABEL, "")
            if label not in ("", "0", "1"):
                raise ValueError("actual_arrival must be 0, 1, or blank")
            row[LABEL] = int(label) if label else None
            if history:
                if row["status"] not in STATUSES:
                    raise ValueError("status must be Check-Out, Canceled, or No-Show")
                row["status_date"] = iso_day(row["status_date"], "status_date")
                if row["status"] == "Check-Out" and row["status_date"] < row["arrival_date"]:
                    raise ValueError("a check-out cannot precede arrival_date")
                arrived = int(row["status"] == "Check-Out")
                if row[LABEL] is not None and row[LABEL] != arrived:
                    raise ValueError("actual_arrival disagrees with status")
                row[LABEL] = arrived
                try:
                    row["adr"] = float(row["adr"])
                    if not math.isfinite(row["adr"]):
                        raise ValueError
                except ValueError:
                    raise ValueError("adr must be a finite number") from None
                for field in DIMENSIONS:
                    if not row[field]:
                        raise ValueError(f"{field} is required for booking history")
                    if len(row[field]) > MAX_CATEGORY_LENGTH:
                        raise ValueError(f"{field} must fit in {MAX_CATEGORY_LENGTH} characters")
            rows.append(row)
        except ValueError as exc:
            raise ValueError(f"CSV line {reader.line_num}: {exc}.") from exc
    if not rows:
        raise ValueError("Include at least one booking.")
    return rows
