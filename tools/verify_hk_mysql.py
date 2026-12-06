"""Record the Hong Kong MySQL data, service-account isolation and bound PVC."""
import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


ROLES = ("profile", "datasets", "analysis")
NS = "hotel-arrival"

# Runs within each application container using only its existing service account.
CHECK_DB = r"""
import hashlib, json, os
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.engine import make_url
role = os.environ["ROLE"]
roles = ("profile", "datasets", "analysis")
assert role in roles
name = "hotel_" + role
url = make_url(os.environ["DATABASE_URL"])
assert url.get_backend_name() == "mysql" and url.database == name
engine = create_engine(url)
with engine.connect() as db:
    db.execute(text("START TRANSACTION READ ONLY"))
    database, account = db.execute(text("SELECT DATABASE(), CURRENT_USER()")).one()
    assert database == name and account == name + "@%"
    grants = list(db.scalars(text("SHOW GRANTS")))
    scopes = [g.split(" ON ", 1)[1].split(" TO ", 1)[0].replace(chr(96), "") for g in grants]
    assert len(scopes) == 2 and sorted(scopes) == sorted(["*.*", name + ".*"])
    assert all("WITH GRANT OPTION" not in g for g in grants)
    assert any(g.startswith("GRANT USAGE ON *.* TO ") for g in grants)
    missing = []
    for other in roles:
        if other != role:
            try:
                db.execute(text("SELECT 1 FROM hotel_" + other + ".records LIMIT 0"))
            except DBAPIError as exc:
                if exc.orig.args[0] not in (1044, 1142):
                    raise
                missing.append(other)
            else:
                raise RuntimeError("Cross-database read was allowed")
    checksum = hashlib.sha256()
    count = 0
    for key, inner_hash in db.execute(text("SELECT id, SHA2(payload,256) FROM records ORDER BY BINARY id")):
        checksum.update(json.dumps([key, inner_hash], separators=(",", ":")).encode() + b"\n")
        count += 1
    assert count == db.scalar(text("SELECT COUNT(*) FROM records"))
print(json.dumps({"role": role, "database": database, "records": count,
    "records_sha256": checksum.hexdigest(), "cross_database_reads_denied": sorted(missing)}))
"""


def kubectl(*args, stdin=None):
    result = subprocess.run(["kubectl", "-n", NS, *args], input=stdin, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError("kubectl " + " ".join(args[:3]) + " failed")
    return json.loads(result.stdout)


def capture():
    pod = kubectl("get", "pod", "hotel-mysql-0", "-o", "json")
    if not any(c["type"] == "Ready" and c["status"] == "True" for c in pod["status"]["conditions"]):
        raise ValueError("hotel-mysql-0 must be Ready")
    claim = next(v["persistentVolumeClaim"]["claimName"] for v in pod["spec"]["volumes"] if v["name"] == "mysql-data")
    pvc = kubectl("get", "pvc", claim, "-o", "json")
    if pvc["status"]["phase"] != "Bound":
        raise ValueError("MySQL PVC must be Bound")
    snapshot = {"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "namespace": NS,
        "mysql_pod_uid": pod["metadata"]["uid"], "pvc": {"name": claim, "uid": pvc["metadata"]["uid"],
        "phase": "Bound", "pv": pvc["spec"]["volumeName"], "capacity": pvc["status"]["capacity"]["storage"],
        "class": pvc["spec"]["storageClassName"]}, "services": {}}
    for role in ROLES:
        facts = kubectl("exec", "-i", "deploy/" + role, "--", "python", "-", stdin=CHECK_DB)
        if facts["role"] != role:
            raise ValueError("Service role mismatch")
        snapshot["services"][role] = facts
    return snapshot


def compare(before, after):
    if before["namespace"] != NS or after["namespace"] != NS:
        raise ValueError("Unexpected namespace")
    if before["mysql_pod_uid"] == after["mysql_pod_uid"]:
        raise ValueError("The MySQL pod has not been replaced")
    if before["pvc"] != after["pvc"] or after["pvc"]["phase"] != "Bound":
        raise ValueError("The MySQL bound claim or volume changed")
    for role in ROLES:
        facts = after["services"][role]
        if before["services"][role] != facts or not facts["records"] or facts["cross_database_reads_denied"] != sorted(set(ROLES) - {role}):
            raise ValueError("Record contents, count or isolation check differ: " + role)
        print(f"PASS {role}: {facts['records']} records unchanged, two cross-schema reads denied")
    print("PASS replacement MySQL Pod uses the same Bound PVC and PV")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("snapshot").add_argument("output", type=Path)
    compare_args = commands.add_parser("compare")
    compare_args.add_argument("before", type=Path)
    compare_args.add_argument("after", type=Path)
    args = parser.parse_args()
    if args.command == "snapshot":
        result = capture()
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
        print(json.dumps(result, indent=2))
    else:
        compare(json.loads(args.before.read_text()), json.loads(args.after.read_text()))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError) as exc:
        sys.exit(str(exc))
