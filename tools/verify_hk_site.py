"""Verify the confirmed HK HTTPS host, its migrated data and optional real assistant turns."""
import argparse
import base64
import ipaddress
import json
import math
import os
import socket
import ssl
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from verify_hk_migration import digest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "evidence/hk-migration-source/manifest.json"
QUESTIONS = (
    "Compare the booking counts by hotel for this entire batch. Give the count for each hotel.",
    "For City Hotel on 2017-08-10, how many bookings were expected to arrive?",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_origin(origin, ip):
    target = urlsplit(origin)
    require(target.scheme == "https" and target.hostname and target.port in (None, 443)
            and target.netloc == target.hostname and not target.query and not target.fragment
            and target.path in ("", "/"), "Supply the confirmed HTTPS origin without credentials or port.")
    require(ipaddress.ip_address(ip).version == 4 and ipaddress.ip_address(ip).is_global,
            "Supply the confirmed public IPv4 address of the Hong Kong ECS.")
    addresses = {a[4][0] for a in socket.getaddrinfo(target.hostname, 443, type=socket.SOCK_STREAM)}
    require(addresses == {ip}, "DNS does not resolve exclusively to the confirmed Hong Kong IP.")
    with socket.create_connection((ip, 443), timeout=20) as connection:
        with ssl.create_default_context().wrap_socket(connection, server_hostname=target.hostname) as tls:
            cert = tls.getpeercert()
            details = {"host": target.hostname, "ip": ip, "tls": tls.version(), "expires": cert["notAfter"],
                       "issuer": dict(pair for rdn in cert["issuer"] for pair in rdn).get("commonName")}
    return target.hostname, details


def classroom_login():
    user, password = os.environ.get("DEMO_USER"), os.environ.get("DEMO_PASSWORD")
    if user or password:
        require(user and password, "Set both DEMO_USER and DEMO_PASSWORD.")
        return user, password
    from win32crypt import CryptUnprotectData
    path = Path(os.environ["USERPROFILE"]) / "AppData/Local/HotelArrivalDesk/HK-20261210/class-web-v2.dpapi"
    values = json.loads(CryptUnprotectData(path.read_bytes(), None, None, None, 1)[1])
    return values["DEMO_USER"], values["DEMO_PASSWORD"]


def read_records(client, origin, source):
    endpoints = {"profile": "/api/profile", "dataset": "/api/datasets/" + source["dataset_id"],
                 "report": "/api/analysis/reports/" + source["report_id"]}
    checks = {}
    for role, path in endpoints.items():
        response = client.get(origin + path, max_redirects=0)
        require(response.status == 200, f"{path} returned HTTP {response.status}.")
        value = response.json()
        result = digest(value)
        require(result == source["sha256"][role], f"Migrated {role} differs from the frozen SQLite snapshot.")
        if role == "dataset":
            require(len(value["rows"]) == source["booking_rows"] == 656, "Incorrect number of migrated bookings.")
        checks[role] = {"path": path, "http": response.status, "sha256": result}
    return checks


def ask(page, question, index, dataset):
    entry = page.locator(".chat-entry")
    previous = entry.count()
    page.locator("#question").fill(question)
    with page.expect_response(lambda r: r.url.endswith("/api/analysis/assistant"), timeout=120000) as pending:
        page.get_by_role("button", name="Ask", exact=True).click()
    response = pending.value
    require(response.ok, f"Assistant returned HTTP {response.status}.")
    turn = response.json()
    expect(entry).to_have_count(previous + 1)
    tools = turn.get("tools") or []
    evidence = {"question": question, "status": turn.get("status"), "mode": turn.get("mode"),
                "model": turn.get("model"), "answer": turn.get("answer"),
                "tool_names": [t.get("name") for t in tools], "verified": False}
    results = [t["result"] for t in tools if t.get("source") == "deepseek"
               and t.get("result", {}).get("scope", {}).get("dataset_id") == dataset]
    if index == 0:
        match = next((r for r in results if r.get("dimension") == "hotel" and r.get("metric") == "bookings"
                      and {v["label"]: v["bookings"] for v in r.get("rows", [])}
                      == {"City Hotel": 418, "Resort Hotel": 238}), None)
    else:
        match = next((r for r in results if r.get("scope", {}).get("hotel") == "City Hotel"
                      and r["scope"].get("date_from") == r["scope"].get("date_to") == "2017-08-10"
                      and r.get("eligible") == 58 and math.isclose(r.get("expected", 0), 56.9, abs_tol=0.05)), None)
    evidence["verified"] = bool(turn.get("status") == "ok" and turn.get("mode") == "deepseek"
                                and turn.get("model") and turn.get("answer_id") and match)
    if match:
        evidence["result"] = match
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="Confirmed HK HTTPS origin")
    parser.add_argument("--ip", required=True, help="Verified Alibaba Cloud Hong Kong ECS public IPv4")
    parser.add_argument("--ask", action="store_true", help="Ask two real questions. The service records each turn.")
    args = parser.parse_args()
    origin = args.origin.rstrip("/")
    host, tls = check_origin(origin, args.ip)
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    record = {"checked_at": datetime.now(timezone.utc).isoformat(), "origin": origin, "transport": tls}
    folder = ROOT / "evidence/hk-site" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(parents=True, exist_ok=False)
    with sync_playwright() as pw:
        probe = pw.request.new_context()
        home = probe.get(origin + "/", max_redirects=0)
        require(home.status == 200 and "www-authenticate" not in home.headers, "Expected a public homepage.")
        record["anonymous_home_http"] = home.status
        probe_response = probe.get(origin + "/api/profile", max_redirects=0)
        require(probe_response.status == 401 and "www-authenticate" not in probe_response.headers
                and probe_response.headers.get("x-hotel-login") == "/login", "Expected a form sign-in response.")
        record["anonymous_profile_http"] = probe_response.status
        user, password = classroom_login()
        basic = base64.b64encode(f"{user}:{password}".encode()).decode()
        api = probe.get(origin + "/api/profile", headers={"Authorization": "Basic " + basic}, max_redirects=0)
        require(api.status == 200, "Existing authenticated API clients cannot read the profile.")
        record["basic_api_http"] = api.status
        probe.dispose()
        browser = pw.chromium.launch(channel="msedge", headless=True,
                                     args=["--host-resolver-rules=MAP " + host + " " + args.ip])
        ctx = browser.new_context(viewport={"width": 1520, "height": 960},
                                  reduced_motion="reduce", service_workers="block")
        page = ctx.new_page()
        page.set_default_timeout(20000)
        allowed_posts = {"/api/analysis/overview", "/login"}
        if args.ask:
            allowed_posts.add("/api/analysis/assistant")
        def restrict(route):
            uri = urlsplit(route.request.url)
            allowed = (uri.scheme == "https" and uri.netloc == host and
                       (route.request.method in ("GET", "HEAD") or
                        (route.request.method == "POST" and uri.path in allowed_posts)))
            route.continue_() if allowed else route.abort()
        page.route("**/*", restrict)
        page.goto(origin + "/login")
        page.get_by_label("Username").fill(user)
        page.get_by_label("Password").fill(password)
        with page.expect_response(lambda r: r.url == origin + "/login" and r.request.method == "POST") as form:
            page.get_by_role("button", name="Enter workspace").click()
        require(form.value.status == 303, "Classroom form sign-in failed.")
        record["form_login_http"] = form.value.status
        record["migration"] = read_records(ctx.request, origin, source)
        page.goto(origin + "/#/overview")
        picker = page.locator("#batch-picker")
        expect(picker).to_be_enabled()
        picker.select_option(source["dataset_id"])
        expect(page.locator("#property")).to_be_enabled()
        page.locator("#property").select_option("")
        expect(page.locator(".metric").filter(has_text="Total bookings").locator("strong")).to_have_text("656")
        page.screenshot(path=folder / "01-dashboard-656.png", animations="disabled")
        page.goto(origin + "/#/reports/saved/" + source["report_id"])
        expect(page.get_by_role("heading", name="Saved arrival forecast", exact=True)).to_be_visible()
        expect(page.locator(".report-summary").first).to_be_visible()
        page.screenshot(path=folder / "02-saved-report.png", animations="disabled")
        if args.ask:
            page.goto(origin + "/#/assistant")
            expect(page.locator("#question")).to_be_visible()
            page.locator("#property").select_option("")
            record["assistant"] = []
            for i, question in enumerate(QUESTIONS):
                record["assistant"].append(ask(page, question, i, source["dataset_id"]))
                (folder / "verified.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            page.locator(".chat-entry").last.screenshot(path=folder / "03-assistant-tools.png", animations="disabled")
        logout = ctx.request.post(origin + "/logout", max_redirects=0)
        require(logout.status == 303 and ctx.request.get(origin + "/api/profile", max_redirects=0).status == 401,
                "The classroom session remained active after sign-out.")
        record["logout_http"] = logout.status
        browser.close()
    (folder / "verified.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Verified public HTTPS, authentication, 656 bookings and saved report. Evidence: {folder}")
    if args.ask:
        for turn in record["assistant"]:
            print(f"Assistant {turn['mode']} tools={turn['tool_names']} verified={turn['verified']}")
        require(all(t["verified"] for t in record["assistant"]), "One or more live answers did not match the dataset.")


if __name__ == "__main__":
    main()
