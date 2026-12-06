"""Hotel desk HTTP API. Run each role as an independent process or container."""
import csv
import hashlib
import hmac
import io
import os
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path
from urllib.parse import urlsplit

import requests
from flask import Flask, jsonify, make_response, redirect, render_template, request, send_from_directory
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from werkzeug.exceptions import BadRequest, HTTPException, NotFound, ServiceUnavailable, UnprocessableEntity

from bookings import HOTELS, MAX_FILE_BYTES, MAX_REQUEST_BYTES, iso_day, parse_bookings
from store import Store

ROOT = Path(__file__).resolve().parent
ROLE = os.environ["ROLE"]
if ROLE not in ("profile", "datasets", "analysis"):
    raise RuntimeError("Set ROLE to profile, datasets or analysis.")
USER, PASSWORD = os.environ["DEMO_USER"], os.environ["DEMO_PASSWORD"]
if not USER or not PASSWORD:
    raise RuntimeError("Configure nonempty demo credentials.")
SESSION_COOKIE = "hotel_class_session"
SESSION_AGE = 7 * 24 * 60 * 60
session_key = os.environ.get("HOTEL_SESSION_KEY")
if session_key and len(session_key) < 32:
    raise RuntimeError("Configure a shared session key of at least 32 characters.")
signer = URLSafeTimedSerializer(session_key, salt="hotel-class-login") if session_key else None
if ROLE == "analysis":
    from staff_planning import staff_plan
    from analysis_model import forecast, load_model
    from assistant import answer_question
    from operations import analyze, is_eligible, normalize_filters
    load_model()
if ROLE == "datasets":
    from operations import dataset_metadata

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES
db = Store(os.environ["DATABASE_URL"])


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def fail(message, status):
    return jsonify(error=message), status


def payload():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def recent(prefix):
    return sorted(db.list_prefix(prefix), key=lambda m: (m["created_at"], m["id"]), reverse=True)


def valid_id(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{32}", value))


def same_origin():
    origin = request.headers.get("Origin")
    return request.headers.get("Sec-Fetch-Site") != "cross-site" and (
        not origin or urlsplit(origin).netloc.lower() == request.host.lower())


def credentials_match(user, password):
    return (hmac.compare_digest((user or "").encode(), USER.encode())
            and hmac.compare_digest((password or "").encode(), PASSWORD.encode()))


def signed_in():
    if not signer:
        return False
    try:
        return signer.loads(request.cookies.get(SESSION_COOKIE, ""), max_age=SESSION_AGE) == USER
    except BadSignature:
        return False


def workspace_target(value):
    # Accept only the two local application shells and their hash routes.
    if value and re.fullmatch(r"/(?:desk\.html)?(?:#/[A-Za-z0-9?&=/%_.+~-]*)?", value):
        return value
    return "/#/overview"


def cacheable_asset():
    return (request.endpoint == "assets" and
            Path(request.view_args["asset"]).suffix in {".css", ".js", ".svg", ".webp", ".avif", ".woff2"})


@app.before_request
def guard():
    if request.method not in ("GET", "HEAD", "OPTIONS") and not same_origin():
        return fail("This request must originate from the hotel platform.", 403)
    if (request.path in ("/health", "/live", "/ready") or request.endpoint in {"home", "login", "logout"}
            or cacheable_asset() or (request.endpoint == "assets" and request.view_args["asset"] in
                                     {"desk.html", "index.html", "classroom-example.csv"})):
        return None
    auth = request.authorization
    if not (signed_in() or (auth and auth.type == "basic" and credentials_match(auth.username, auth.password))):
        response, status = fail("Sign in with the project demo account.", 401)
        if signer:
            response.headers["X-Hotel-Login"] = "/login"
        else:
            response.headers["WWW-Authenticate"] = 'Basic realm="Hotel arrival desk", charset="UTF-8"'
        return response, status


@app.after_request
def headers(response):
    if request.endpoint == "profile" and request.cookies.get(SESSION_COOKIE) and response.status_code == 200:
        response.headers["X-Hotel-Session"] = "1"
    response.headers["Cache-Control"] = ("public, max-age=300" if cacheable_asset() and
                                         response.status_code in (200, 206, 304) else "no-store")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


@app.errorhandler(HTTPException)
def http_error(error):
    if error.code == 413:
        return fail("The CSV exceeds 5 MiB. Split it into smaller booking batches.", 413)
    return fail(error.description, error.code)


@app.errorhandler(OperationalError)
def database_unavailable(error):
    return fail("The hotel database is temporarily unavailable. Please try again shortly.", 503)


@app.get("/live")
def live():
    return jsonify(role=ROLE, status="ok")


@app.get("/health")
@app.get("/ready")
def health():
    try:
        db.check_ready()
    except SQLAlchemyError:
        return fail("The hotel database is not ready.", 503)
    return jsonify(role=ROLE, status="ok")


if ROLE == "profile":
    @app.route("/login", methods=["GET", "POST"])
    def login():
        target = workspace_target(request.values.get("next"))
        if not signer:
            return redirect(target, code=303)
        if request.method == "GET" and signed_in():
            return redirect(target, code=303)
        if request.method == "POST":
            if credentials_match(request.form.get("username"), request.form.get("password")):
                response = redirect(target, code=303)
                local = urlsplit(request.host_url).hostname in {"localhost", "127.0.0.1", "::1"}
                response.set_cookie(SESSION_COOKIE, signer.dumps(USER), max_age=SESSION_AGE,
                                    secure=request.is_secure or not local, httponly=True, samesite="Lax")
                return response
            return render_template("login.html", target=target, error="Check your username and password."), 401
        return render_template("login.html", target=target)

    @app.post("/logout")
    def logout():
        response = redirect("/", code=303)
        response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="Lax",
                               secure=request.is_secure or urlsplit(request.host_url).hostname not in {"localhost", "127.0.0.1", "::1"})
        return response

    @app.route("/api/profile", methods=["GET", "PUT"])
    def profile():
        if request.method == "GET":
            return jsonify(db.read("default") or {"hotel": HOTELS[0]})
        hotel = payload().get("hotel")
        if hotel not in HOTELS:
            return fail("Select City Hotel or Resort Hotel.", 400)
        with db.transaction() as conn:
            db.write(conn, "default", {"hotel": hotel})
        return jsonify(hotel=hotel)

    @app.get("/")
    def home():
        return send_from_directory(ROOT / "web", "index.html")

    @app.get("/sample.csv")
    def sample():
        return send_from_directory(ROOT / "data", "demo.csv", as_attachment=True)

    @app.get("/templates/<filename>")
    def booking_template(filename):
        sources = {"booking-history.csv": "operations-summer.csv", "arrival-snapshot.csv": "city-week.csv"}
        if filename not in sources:
            raise NotFound("Template not found.")
        output = io.StringIO(newline="")
        with (ROOT / "web" / sources[filename]).open(encoding="utf-8-sig", newline="") as source:
            csv.writer(output).writerows(islice(csv.reader(source), 3))
        response = make_response(output.getvalue())
        response.headers["Content-Type"] = "text/csv; charset=utf-8"
        response.headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response

    @app.get("/<asset>")
    def assets(asset):
        return send_from_directory(ROOT / "web", asset, as_attachment=asset == "classroom-example.csv")


if ROLE == "datasets":
    def store_batch(key, name, rows, *, example=False):
        meta = {**dataset_metadata(rows), "id": key, "name": name, "rows": len(rows),
                "created_at": now(), "example": example}
        with db.transaction() as conn:
            db.write(conn, "meta:" + key, meta)
            db.write(conn, "rows:" + key, rows)
        return meta

    @app.post("/api/datasets/examples/<filename>")
    def import_example(filename):
        if filename not in {"operations-summer.csv", "city-week.csv", "resort-week.csv", "evaluation-2017.csv",
                            "classroom-example.csv"}:
            raise NotFound("Example not found.")
        raw = (ROOT / "web" / filename).read_bytes()
        key = hashlib.sha256(b"example:" + filename.encode() + b"\0" + raw).hexdigest()[:32]
        existing = db.read("meta:" + key)
        if existing:
            return jsonify(existing)
        return jsonify(store_batch(key, filename, parse_bookings(raw), example=True)), 201

    @app.route("/api/datasets", methods=["GET", "POST"])
    def datasets():
        if request.method == "GET":
            return jsonify(datasets=recent("meta:"))
        file = request.files.get("file")
        if file is None or not file.filename:
            return fail("Choose a booking CSV first.", 400)
        name = file.filename.replace("\\", "/").rsplit("/", 1)[-1]
        name = "".join(c for c in name if not unicodedata.category(c).startswith("C") and c not in '<>:"|?*').strip()
        if not name.lower().endswith(".csv"):
            return fail("Choose a .csv file. In Excel, save the sheet as CSV UTF-8 (comma delimited).", 422)
        name = (name[:-4].strip(". ")[:146] or "bookings") + name[-4:]
        raw = file.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            return fail("The CSV exceeds 5 MiB. Split it into smaller booking batches.", 413)
        try:
            rows = parse_bookings(raw)
        except (ValueError, csv.Error) as exc:
            return fail(str(exc), 422)
        key = uuid.uuid4().hex
        return jsonify(store_batch(key, name, rows)), 201

    @app.get("/api/datasets/<key>")
    def batch(key):
        if not valid_id(key):
            return fail("Batch not found.", 404)
        rows = db.read("rows:" + key)
        return jsonify(rows=rows, metadata=db.read("meta:" + key)) if rows is not None else fail("Batch not found.", 404)


if ROLE == "analysis":
    def read_batch(dataset_id):
        if not valid_id(dataset_id):
            raise BadRequest("Choose a valid booking batch.")
        url = os.environ["DATASETS_URL"].rstrip("/") + "/api/datasets/" + dataset_id
        try:
            with requests.Session() as client:
                client.trust_env = False
                response = client.get(url, auth=(USER, PASSWORD), timeout=(3, 20), allow_redirects=False)
            if response.status_code == 404:
                raise NotFound("Batch not found.")
            response.raise_for_status()
            data = response.json()
            return data["rows"], data.get("metadata") or {}
        except (requests.RequestException, ValueError, KeyError):
            raise ServiceUnavailable("The dataset service is unavailable. Please try again.") from None

    def clean_filters(raw):
        try:
            return normalize_filters(raw)
        except ValueError as exc:
            raise BadRequest(str(exc)) from None

    def analysis_context(body):
        dataset_id = body.get("dataset_id")
        filters = clean_filters(body.get("filters", {}))
        rows, meta = read_batch(dataset_id)

        def run_analysis(selected):
            selected = clean_filters(selected)
            for field, value in filters.items():
                if field not in selected:
                    selected[field] = value
                elif field == "date_from":
                    selected[field] = max(value, selected[field])
                elif field == "date_to":
                    selected[field] = min(value, selected[field])
                elif selected[field] != value:
                    raise ValueError("The requested selection exceeds the current filter.")
            if selected.get("date_from", "") > selected.get("date_to", "9999-12-31"):
                raise ValueError("The requested dates are outside the current selection.")
            return {**analyze(rows, selected), "dataset_id": dataset_id,
                    "dataset_name": meta.get("name", "Booking data"), "filters": selected}

        return run_analysis(filters), run_analysis

    @app.post("/api/analysis/overview")
    def dashboard():
        overview, _ = analysis_context(payload())
        return jsonify(overview)

    @app.post("/api/analysis/staff-plan")
    def planning():
        body = payload()
        hotel, day = body.get("hotel"), body.get("arrival_date")
        full_property = body.get("full_property", False)
        if hotel not in HOTELS or not isinstance(day, str) or type(full_property) is not bool:
            raise BadRequest("Choose a property, an arrival date and the coverage of your file.")
        filters = clean_filters(body.get("filters", {}))
        rows, _ = read_batch(body.get("dataset_id"))
        try:
            return jsonify(staff_plan(rows, hotel, iso_day(day, "arrival date"), filters, full_property))
        except ValueError as exc:
            raise BadRequest(str(exc)) from None

    @app.post("/api/analysis/assistant")
    def assistant_reply():
        body = payload()
        question = body.get("question")
        if not isinstance(question, str) or not question.strip():
            raise BadRequest("Enter a question about your selected bookings.")
        if len(question.strip()) > 600:
            raise BadRequest("Shorten your question to 600 characters and send it again.")
        if not body.get("dataset_id"):
            raise BadRequest("Import a booking CSV or choose a provided example before asking a question.")
        question = question.strip()
        previous = None
        previous_id = body.get("previous_turn_id")
        if previous_id is not None:
            previous = db.read("answer:" + previous_id) if valid_id(previous_id) else None
            if (not previous or previous["dataset_id"] != body["dataset_id"]
                    or previous["filters"] != clean_filters(body.get("filters", {}))):
                return jsonify(error="This conversation belongs to another selection. Ask again for the current batch and filters.",
                               code="conversation_changed"), 409
        overview, run = analysis_context(body)
        result = answer_question(question, overview, run, previous=previous)
        continuation = result.pop("continuation", None)
        backed = result.get("status") == "ok" and bool(result.get("tools"))
        keep_turn = backed or (result.get("status") in ("clarify", "no_data") and bool(continuation))
        key = uuid.uuid4().hex if keep_turn else None
        public = {**result, "turn_id": key, "answer_id": key if backed else None,
                  "dataset_id": overview["dataset_id"], "filters": overview["filters"], "created_at": now()}
        if key:
            public["question"] = question
            with db.transaction() as conn:
                db.write(conn, "answer:" + key, {**public, "continuation": continuation or {}})
        return jsonify(public)

    @app.post("/api/analysis/business-reports")
    def business_report():
        body = payload()
        overview, _ = analysis_context(body)
        if not overview["count"]:
            raise UnprocessableEntity("There are no bookings in this selection.")
        filters = overview["filters"]
        assistant_record = None
        if "answer_id" in body and body["answer_id"] is not None:
            answer_id = body["answer_id"]
            assistant_record = db.read("answer:" + answer_id) if valid_id(answer_id) else None
            if (not assistant_record or assistant_record["dataset_id"] != overview["dataset_id"]
                    or assistant_record["filters"] != filters or assistant_record.get("answer_id") != answer_id
                    or assistant_record.get("status") != "ok" or not assistant_record.get("tools")):
                raise BadRequest("Choose a completed analysis from this batch and filter selection.")
            assistant_record.pop("continuation", None)
        key = uuid.uuid4().hex
        hotel = filters.get("hotel") or "All hotels"
        meta = {"id": key, "type": "business", "dataset_id": overview["dataset_id"],
                "dataset_name": overview["dataset_name"], "hotel": hotel, "created_at": now()}
        kpi = overview["kpis"]
        summary = (f"{hotel} · {kpi['bookings']:,} bookings in the selection. "
                   f"{kpi['eligible']:,} bookings were active on the evening before arrival.")
        if kpi["expected"] is not None:
            summary += f" The model estimates {kpi['expected']:,.1f} arrivals from those bookings."
        if kpi["non_arrivals"] is not None:
            summary += f" Recorded cancellations and no-shows together account for {kpi['non_arrivals']:,} bookings."
        if overview["days"]:
            peak = max(overview["days"], key=lambda day: day["expected"] or 0)
            if peak["expected"]:
                summary += (f" Prepare for the largest expected arrival count at {peak['hotel']} "
                            f"on {peak['arrival_date']} ({peak['expected']:.1f} bookings).")
        days = [dict(day, bookings=day["eligible"]) for day in overview["days"] if day["eligible"]]
        report = {**meta, "summary": summary, "days": days, "analysis": overview, "assistant": assistant_record}
        with db.transaction() as conn:
            db.write(conn, "meta:" + key, meta)
            db.write(conn, "full:" + key, report)
        return jsonify(report), 201

    @app.route("/api/analysis/reports", methods=["GET", "POST"])
    def reports():
        if request.method == "GET":
            hotel = request.args.get("hotel")
            return jsonify(reports=[m for m in recent("meta:") if not hotel or hotel == m["hotel"]])
        body = payload()
        hotel, dataset_id = body.get("hotel"), body.get("dataset_id")
        if hotel not in HOTELS or not valid_id(dataset_id):
            return fail("Choose a valid hotel and batch.", 400)
        batch_rows, _ = read_batch(dataset_id)
        days = forecast([r for r in batch_rows if r["hotel"] == hotel and is_eligible(r)])
        if not days:
            return fail(f"This batch contains no bookings for {hotel}.", 422)
        total = sum(d["bookings"] for d in days)
        expected = sum(d["expected"] for d in days)
        peak = max(days, key=lambda d: d["expected"])
        summary = (f"{hotel} has {total:,} eligible bookings in this upload. "
                   f"An estimated {expected:,.1f} bookings will arrive across {len(days)} arrival date(s). "
                   f"Prepare for the heaviest desk workload on {peak['arrival_date']} "
                   f"({peak['expected']:.1f} expected bookings). "
                   "Same-day new bookings and numbers of guests are outside this estimate.")
        key = uuid.uuid4().hex
        meta = {"id": key, "dataset_id": dataset_id, "hotel": hotel, "created_at": now()}
        report = {**meta, "days": days, "summary": summary}
        with db.transaction() as conn:
            db.write(conn, "meta:" + key, meta)
            db.write(conn, "full:" + key, report)
        return jsonify(report), 201

    @app.get("/api/analysis/reports/<key>")
    def retrieve_report(key):
        report = db.read("full:" + key) if valid_id(key) else None
        return jsonify(report) if report is not None else fail("Report not found.", 404)

    @app.get("/api/analysis/reports/<key>/export")
    def export_report(key):
        report = db.read("full:" + key) if valid_id(key) else None
        if report is None:
            raise NotFound("Report not found.")
        response = make_response(render_template("report.html", report=report))
        response.headers["Content-Disposition"] = f'attachment; filename="hotel-report-{key}.html"'
        return response


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8000")), use_reloader=False)
