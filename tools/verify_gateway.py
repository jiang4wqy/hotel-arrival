"""Exercise the browser-facing API through its real gateway and save a demo report."""
import argparse
import os
from pathlib import Path
from urllib.parse import urlsplit

import requests

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Origin of the project demo")
    url = parser.parse_args().url.rstrip("/")
    target = urlsplit(url)
    if target.scheme != "https" and not (target.scheme == "http" and target.hostname in ("localhost", "127.0.0.1")):
        raise SystemExit("Use HTTPS for a remote demo account.")
    with requests.Session() as client:
        client.trust_env = False
        assert client.get(url + "/api/profile", timeout=12).status_code == 401
        client.auth = (os.environ["DEMO_USER"], os.environ["DEMO_PASSWORD"])
        client.headers.update({"Origin": url})
        def api(method, path, **kwargs):
            r = client.request(method, url + path, timeout=30, **kwargs)
            r.raise_for_status()
            return r.json()
        assert client.get(url + "/", timeout=12).ok
        selected = "City Hotel"
        assert api("PUT", "/api/profile", json={"hotel": selected})["hotel"] == selected
        with (ROOT / "data" / "demo.csv").open("rb") as sample:
            batch = api("POST", "/api/datasets", files={"file": ("demo.csv", sample, "text/csv")})
        assert batch["rows"] == 656
        report = api("POST", "/api/analysis/reports", json={"hotel": selected, "dataset_id": batch["id"]})
        day = next(d for d in report["days"] if d["arrival_date"] == "2017-08-10")
        assert day["bookings"] == 58 and day["actual"] == 57 and round(day["expected"], 1) == 56.9
        assert api("GET", "/api/analysis/reports/" + report["id"])["days"] == report["days"]
        assert client.put(url + "/api/profile", headers={"Origin": "https://outside.invalid"},
                          json={"hotel": "Resort Hotel"}, timeout=12).status_code == 403
        print("PASS: authenticated profile, CSV upload, live forecast, saved report and cross-origin rejection.")
        print("656 rows; City Hotel 2017-08-10: 58 bookings, 56.9 expected, 57 actual.")


if __name__ == "__main__":
    main()
