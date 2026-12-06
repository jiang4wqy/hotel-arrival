"""Compare a frozen SQLite profile, batch and report with the live HTTPS responses."""
import argparse
import hashlib
import json
import re
import sqlite3
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from verify_uk_trial import authorization, check


def digest(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def stored(directory, role, key):
    uri = (directory / (role + ".sqlite")).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        row = db.execute("SELECT payload FROM records WHERE id=?", (key,)).fetchone()
    check(row is not None, f"Missing {role} record {key}")
    return json.loads(row[0])


def manifest(directory, report_id):
    check(re.fullmatch("[a-f0-9]{32}", report_id), "invalid report ID")
    report = stored(directory, "analysis", "full:" + report_id)
    check(report["id"] == report_id, "report ID mismatch")
    batch_id = report["dataset_id"]
    check(re.fullmatch("[a-f0-9]{32}", batch_id), "invalid dataset ID")
    metadata = stored(directory, "datasets", "meta:" + batch_id)
    rows = stored(directory, "datasets", "rows:" + batch_id)
    check(metadata["id"] == batch_id and metadata["rows"] == len(rows), "batch ID or count mismatch")
    profile = stored(directory, "profile", "default")
    return {
        "source": "SQLite",
        "profile_hotel": profile["hotel"],
        "dataset_id": batch_id,
        "dataset_name": metadata["name"],
        "booking_rows": len(rows),
        "report_id": report_id,
        "report_days": len(report["days"]),
        "sha256": {
            "profile": digest(profile),
            "dataset": digest({"metadata": metadata, "rows": rows}),
            "report": digest(report),
        },
    }


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def verify(url, expected, env_file):
    origin = urlsplit(url)
    check(origin.scheme == "https" and origin.hostname and not origin.username and not origin.password
          and origin.path in ("", "/") and not origin.query and not origin.fragment,
          "use the HTTPS origin of the hotel Ingress")
    batch_id, report_id = expected["dataset_id"], expected["report_id"]
    check(all(re.fullmatch("[a-f0-9]{32}", identifier) for identifier in (report_id, batch_id)), "invalid ID")
    headers = {"Authorization": authorization(env_file), "Accept": "application/json"}
    opener = urllib.request.build_opener(NoRedirect())
    endpoints = {"profile": "/api/profile", "dataset": "/api/datasets/" + batch_id,
                 "report": "/api/analysis/reports/" + report_id}
    for role, path in endpoints.items():
        req = urllib.request.Request(url.rstrip("/") + path, headers=headers)
        try:
            with opener.open(req, timeout=45) as response:
                check(response.status == 200, f"{path} returned HTTP {response.status}")
                value = json.load(response)
        except urllib.error.HTTPError as exc:
            raise SystemExit(f"FAIL: {path} returned HTTP {exc.code}") from None
        actual = digest(value)
        check(actual == expected["sha256"][role], f"{role} differs from SQLite")
        print(f"PASS {role}: HTTP 200, SHA-256 {actual}")
    print(f"Profile: {expected['profile_hotel']}; batch {batch_id}, {expected['booking_rows']} bookings")
    print(f"Report {report_id}, {expected['report_days']} days. {url.rstrip('/')}/#/reports/saved/{report_id}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    source = commands.add_parser("manifest", help="calculate expected digests from three frozen snapshots")
    source.add_argument("directory", type=Path)
    source.add_argument("report_id")
    source.add_argument("output", type=Path)
    live = commands.add_parser("verify", help="read original records through the deployed HTTPS Ingress")
    live.add_argument("origin")
    live.add_argument("manifest", type=Path)
    live.add_argument("--env-file", type=Path, help="hotel login file with DEMO_USER and DEMO_PASSWORD")
    args = parser.parse_args()
    if args.command == "manifest":
        result = json.dumps(manifest(args.directory, args.report_id), ensure_ascii=False, indent=2)
        with args.output.open("x", encoding="utf-8") as out:
            out.write(result + "\n")
        print(result)
    else:
        verify(args.origin, json.loads(args.manifest.read_text(encoding="utf-8")), args.env_file)


if __name__ == "__main__":
    main()
