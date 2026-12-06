"""Exercise the real local desk in isolated desktop and mobile browser contexts.

Requires the app dependencies, Playwright for Python and Microsoft Edge.
Run from the project root with: python tools/verify_browser.py
"""
import logging
import math
import os
import queue
import re
import sys
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from local_demo import free_port, run
from bookings import FEATURES, HISTORY_FIELDS, parse_bookings


@contextmanager
def temporary_desk():
    """Capture the local gateway so the launcher can shut down its own service children."""
    port = free_port()
    servers = queue.Queue()

    def capture(*args, **kwargs):
        server = make_server(*args, **kwargs)
        serve = server.serve_forever
        def serve_ready():
            servers.put(server)
            serve()
        server.serve_forever = serve_ready
        return server

    with tempfile.TemporaryDirectory(prefix="hotel-browser-") as state:
        def launch():
            try:
                run(port, Path(state))
            except Exception as error:
                servers.put(error)

        with patch("werkzeug.serving.make_server", capture), patch.dict(os.environ, {
            "HOTELARRIVAL_DEEPSEEK_API_KEY": "", "DEEPSEEK_API_KEY": "",
        }):
            worker = threading.Thread(target=launch, daemon=True)
            worker.start()
            server = servers.get(timeout=120)
            if isinstance(server, Exception):
                raise RuntimeError("The temporary hotel services could not start.") from server
            try:
                yield f"http://127.0.0.1:{port}"
            finally:
                if worker.is_alive():
                    server.shutdown()
                worker.join(timeout=20)
                server.server_close()


LEDGER = """hotel,arrival_date,lead_time,previous_cancellations,status,status_date,adr,market_segment,distribution_channel,customer_type
City Hotel,2017-08-10,10,0,Check-Out,2017-08-11,80,Direct,Direct,Transient
City Hotel,2017-08-10,10,0,Canceled,2017-08-09,120,Corporate,Corporate,Contract
City Hotel,2017-08-10,0,0,Check-Out,2017-08-11,100,Direct,Direct,Transient
City Hotel,2017-08-11,5,0,No-Show,2017-08-11,110,Direct,Direct,Transient
Resort Hotel,2017-08-10,4,0,Check-Out,2017-08-12,150,Direct,Direct,Transient
"""
SNAPSHOT = """hotel,arrival_date,lead_time,previous_cancellations,actual_arrival
City Hotel,2017-08-10,2,0,
City Hotel,2017-08-10,4,0,1
"""


def check_width(page):
    viewport = page.viewport_size
    widths = (viewport["width"], 320) if viewport["width"] < 600 else (viewport["width"],)
    for width in widths:
        page.set_viewport_size({"width": width, "height": viewport["height"]})
        page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
        actual = page.evaluate("() => document.documentElement.scrollWidth")
        if actual > width + 1:
            outside = page.evaluate("""width => Array.from(document.querySelectorAll('body *'))
                .filter(e => e.getBoundingClientRect().right > width + 1 && !e.closest('.scroll-table, nav, .plot'))
                .slice(0, 15).map(e => [e.tagName, e.className, Math.ceil(e.getBoundingClientRect().right)])""", width)
            raise AssertionError(f"Page overflows at {page.url}: {actual}px on {width}px. Elements: {outside}")
    page.set_viewport_size(viewport)


def navigate(page, section):
    page.get_by_role("navigation", name="Workspace navigation").get_by_role("link", name=section, exact=True).click()
    title = "Dashboard Overview" if section == "Overview" else section
    expect(page.get_by_role("heading", name=title, exact=True, level=1)).to_be_visible()
    check_width(page)


def upload(page, name, csv):
    page.locator("#csv-file").set_input_files({"name": name, "mimeType": "text/csv", "buffer": csv.encode()})
    page.get_by_role("button", name="Import CSV").click()


def kpi(page, title):
    return page.locator(".metric").filter(has=page.get_by_text(title, exact=True)).locator("strong")


def datasets(page, url):
    response = page.request.get(url + "/api/datasets")
    assert response.ok, response.status
    return response.json()["datasets"]


def check_templates(page):
    for title, fields in (("Snapshot template", FEATURES), ("History template", HISTORY_FIELDS)):
        with page.expect_download() as downloading:
            page.get_by_role("link", name=title, exact=True).click()
        raw = downloading.value.path().read_bytes()
        assert set(fields) <= set(raw.decode("utf-8-sig").splitlines()[0].split(","))
        assert parse_bookings(raw), f"{title} must contain a usable example row"


def send_question(page, question=None, suggestion=None):
    entries = page.locator(".thread .chat-entry")
    previous_count = entries.count()
    if question is not None:
        page.locator("#question").fill(question)
    with page.expect_response(lambda response: response.url.endswith("/api/analysis/assistant")) as pending:
        if suggestion is None:
            page.get_by_role("button", name="Ask", exact=True).click()
        else:
            suggestion.click()
    response = pending.value
    assert response.ok, (response.status, response.text())
    expect(entries).to_have_count(previous_count + 1)
    return entries.last, response.json(), response.request.post_data_json


def check_chinese_follow_up(page):
    first_question = "酒店明天预计多少认定了房间却不来的"
    previous_id = None
    previous_text = None
    hotel_today = datetime.now(timezone(timedelta(hours=8))).date()
    for question, day in ((first_question, hotel_today + timedelta(days=1)), ("今天", hotel_today)):
        entry, reply, sent = send_question(page, question=question)
        assert sent.get("previous_turn_id") == previous_id
        previous_id = reply["turn_id"]
        assert previous_id and reply["status"] == "clarify" and reply["mode"] == "validation" and not reply["tools"], reply
        expect(entry.locator(".reply-author")).to_contain_text("Clarification")
        expect(entry.locator(".tool-results")).to_have_count(0)
        answer = entry.locator(".answer-text")
        for expected in (day.isoformat(), "2017-06-01", "2017-08-31"):
            expect(answer).to_contain_text(expected)
        assert answer.inner_text() != previous_text, "The two different requested dates got identical replies"
        previous_text = answer.inner_text()
    date_choice = entry.locator('[data-followup*="2017-08-31"]')
    entry, reply, sent = send_question(page, suggestion=date_choice)
    assert sent["previous_turn_id"] == previous_id
    assert reply["status"] == "ok" and reply["mode"] == "local"
    expect(entry.locator(".reply-author")).to_contain_text("Local analysis tools")
    expect(entry.locator(".reply-notice")).to_contain_text("未配置")
    expect(entry.locator(".answer-text")).to_contain_text("2017-08-31")
    expect(entry.locator(".answer-text")).to_contain_text("0.5")
    tool = next(t for t in reply["tools"] if t["name"] == "arrival_forecast")
    assert tool["source"] == "local"
    evidence = tool["result"]
    assert evidence["scope"]["hotel"] == "Resort Hotel"
    assert evidence["scope"]["date_from"] == evidence["scope"]["date_to"] == "2017-08-31"
    assert evidence["eligible"] == 42
    assert math.isclose(evidence["expected_non_arrivals"], 42 - 41.47674534301257, abs_tol=0.001)
    details = entry.locator(".tool-results details").first
    details.locator("summary").click()
    expect(details.locator("pre")).to_contain_text("expected_non_arrivals")
    check_width(page)


def exercise(page, url, width):
    errors = []
    writes = []
    page.on("request", lambda req: writes.append(req.url) if req.method != "GET" else None)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 500 else None)
    page.goto(url)
    expect(page.get_by_role("heading", level=1)).to_contain_text("Hotel Intelligence")
    check_width(page)
    page.get_by_role("link", name="Import booking CSV").first.click()
    expect(page.locator("#upload-form")).to_be_visible()
    expect(page.get_by_role("button", name="Use official example")).to_be_visible()
    assert not datasets(page, url) and not writes, f"First visit wrote data: {writes}"
    check_width(page)
    check_templates(page)
    page.get_by_role("button", name="Import CSV", exact=True).click()
    expect(page.locator(".validation.failed")).to_contain_text("Choose a booking CSV")
    upload(page, "spreadsheet.xlsx", LEDGER)
    expect(page.locator(".validation.failed")).to_contain_text(".csv file")
    upload(page, "empty.csv", "")
    expect(page.locator(".validation.failed")).to_contain_text("empty")
    assert not writes, f"Rejected files reached the server: {writes}"
    upload(page, "missing.csv", "hotel,arrival_date\nCity Hotel,2017-08-10\n")
    expect(page.locator(".validation.failed")).to_contain_text("lead_time, previous_cancellations")
    upload(page, "bad-date.csv", SNAPSHOT.replace("2017-08-10", "2017-08-40", 1))
    expect(page.locator(".validation.failed")).to_contain_text("CSV line 2")
    assert not datasets(page, url)

    label = f"酒店预订-{width}.csv"
    if width >= 600:
        upload(page, label, LEDGER)
        expect(kpi(page, "Total bookings")).to_have_text("4")
        expect(page.locator(".scope-caption").first).to_contain_text(label)
        expect(page.locator(".scope-caption").first).to_contain_text("Uploaded CSV")
        page.locator("#property").select_option("")
        expect(kpi(page, "Total bookings")).to_have_text("5")
        for plot in ("#trend-chart", "#channel-chart"):
            expect(page.locator(plot + " canvas").first).to_be_visible()
        expect(page.locator("#toast")).not_to_contain_text("Charts could not load")
        page.locator("#property").select_option("City Hotel")
        expect(kpi(page, "Total bookings")).to_have_text("4")
        navigate(page, "Reports & Data")
        page.locator('[data-example="0"]').click()
        expect(kpi(page, "Total bookings")).to_have_text("10,655")
    else:
        navigate(page, "AI Assistant")
        expect(page.locator("#question")).to_have_count(0)
        page.get_by_role("button", name="Use official example").click()
        expect(page.locator("#question")).to_be_editable()
    navigate(page, "Analytics")
    expect(kpi(page, "Total bookings")).to_have_text("10,655")
    expect(page.locator(".scope-caption").first).to_contain_text("Official example")
    expect(page.locator(".risk-rate")).to_have_count(10)
    expect(page.locator("#lead-chart canvas, #lead-chart svg").first).to_be_visible()
    navigate(page, "AI Assistant")
    page.locator("#property").select_option("Resort Hotel")
    expect(page.locator(".scope-caption").first).to_contain_text("Resort Hotel")
    check_chinese_follow_up(page)
    page.get_by_role("button", name="Save briefing").click()
    saved = page.locator(".saved-report")
    expect(saved).to_contain_text("operations-summer.csv")
    saved_link = "#" + page.url.split("#", 1)[1]

    navigate(page, "AI Assistant")
    expect(page.locator(".thread .chat-entry")).to_have_count(3)
    page.locator("#property").select_option("City Hotel")
    expect(page.locator(".scope-caption").first).to_contain_text("City Hotel")
    expect(page.locator(".thread .chat-entry")).to_have_count(0)
    _, _, sent = send_question(page, question="How many bookings are there?")
    assert not sent.get("previous_turn_id")
    if width >= 600:
        page.locator("#batch-picker").select_option(label=f"Uploaded CSV · {label}")
        expect(page.locator(".scope-caption").first).to_contain_text(label)
    else:
        navigate(page, "Reports & Data")
        upload(page, label, LEDGER)
        expect(page.locator(".validation")).to_contain_text(label)
        navigate(page, "AI Assistant")
    expect(page.locator(".thread .chat-entry")).to_have_count(0)
    _, reply, sent = send_question(page, question="How many bookings are there?")
    assert not sent.get("previous_turn_id") and reply["tools"][0]["result"]["count"] == 4
    page.reload()
    expect(page.locator("#batch-picker option:checked")).to_contain_text(label)
    navigate(page, "Reports & Data")
    page.locator(f'.row-actions a[href="{saved_link}"]').click()
    expect(saved.locator(".saved-scope")).to_contain_text("operations-summer.csv")
    expect(saved.locator(".reply-author")).to_contain_text("Local analysis tools")
    expect(saved.locator(".answer-text")).to_contain_text("0.5")
    with page.expect_download() as downloading:
        saved.get_by_role("link", name="Export HTML").click()
    exported = downloading.value.path().read_text(encoding="utf-8")
    for value in ("operations-summer.csv", "0.5", "Cancellation rate", "Distribution channels",
                  "Bookings ranked by non-arrival risk"):
        assert value in exported, value
    page.reload()
    expect(saved.locator(".answer-text")).to_contain_text("2017-08-31")
    check_width(page)

    navigate(page, "Analytics")
    expect(kpi(page, "Total bookings")).to_have_text("4")
    page.locator("#property").select_option("Resort Hotel")
    expect(kpi(page, "Total bookings")).to_have_text("1")
    page.locator("#property").select_option("City Hotel")
    expect(kpi(page, "Total bookings")).to_have_text("4")
    page.locator('[name="date_from"]').fill("2017-08-10")
    page.locator('[name="date_to"]').fill("2017-08-10")
    page.locator('[name="customer_type"]').select_option("Contract")
    page.locator('[name="distribution_channel"]').select_option("Direct")
    page.get_by_role("button", name="Apply filters").click()
    expect(kpi(page, "Total bookings")).to_have_text("0")
    expect(page.get_by_role("heading", name="No eligible reservations", exact=True)).to_be_visible()
    page.locator('[name="customer_type"]').select_option("")
    page.get_by_role("button", name="Apply filters").click()
    expect(kpi(page, "Total bookings")).to_have_text("2")
    expect(kpi(page, "Average daily rate")).to_contain_text("90.00")
    expect(page.locator(".risk-rate")).to_have_count(1)
    check_width(page)

    navigate(page, "AI Assistant")
    _, reply, sent = send_question(page, question="How many bookings are there?")
    assert not sent.get("previous_turn_id")
    assert reply["tools"][0]["result"]["count"] == 2
    expect(page.locator(".reply-author")).to_contain_text("Local analysis tools")
    expect(page.locator(".tool-results details").first).to_be_visible()
    check_width(page)

    navigate(page, "Reports & Data")
    page.locator("#property").select_option("Resort Hotel")
    expect(page.locator(".scope-caption").first).to_contain_text("Resort Hotel")
    blind = f"desk-{width}-snapshot.csv"
    upload(page, blind, SNAPSHOT)
    expect(page.locator(".validation")).to_contain_text(f"{blind} · 2 rows")
    navigate(page, "Overview")
    expect(kpi(page, "Total bookings")).to_have_text("2")
    expect(kpi(page, "Average daily rate")).to_have_text("—")
    page.get_by_role("button", name="Open daily briefing").click()
    expect(page.locator(".daily-brief")).to_contain_text("Complete recorded outcomes are unavailable")
    check_width(page)

    navigate(page, "Reports & Data")
    page.get_by_role("button", name=re.compile("A week in Lisbon")).click()
    expect(kpi(page, "Total bookings")).to_have_text("418")
    page.locator('button[data-day="2017-08-10"]').click()
    page.get_by_role("button", name="Reveal actuals").click()
    expect(kpi(page, "Actual arrivals")).to_have_text("57")
    page.get_by_role("button", name=re.compile("Open full-property replay")).click()
    expect(page.locator("#day-reveal")).to_be_visible()
    page.locator("#day-reveal").click()
    expect(page.locator("#actual")).to_have_text("57")
    check_width(page)
    assert not errors, errors
    print(f"{width}px: explicit data setup, Chinese follow-up, dated forecast, scope reset, filters, "
          "saved briefing, export and replay passed.", flush=True)


def main():
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    expect.set_options(timeout=12000)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            for width, height in [(1440, 1000), (390, 844)]:
                with temporary_desk() as url, browser.new_context(
                    viewport={"width": width, "height": height}, is_mobile=width < 600, has_touch=width < 600,
                ) as context:
                    page = context.new_page()
                    page.set_default_timeout(20000)
                    exercise(page, url, width)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
