"""Disposable MySQL migration check. Uses a private Docker network, no host ports."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
from contextlib import closing
import secrets
import sqlite3
import subprocess
import tarfile
import tempfile
import time
import uuid

import yaml


ROOT = Path(__file__).resolve().parents[1]
ROLES = ("profile", "datasets", "analysis")


def command(args, *, data=None, env=None, check=True):
    result = subprocess.run(args, cwd=ROOT, input=data, capture_output=True,
                            env={**os.environ, **(env or {})}, timeout=120)
    if check and result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace")[-1000:])
    return result


def output(result):
    return result.stdout.decode().strip()


def copy_file(container, name, body, directory, mode=0o444):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        item = tarfile.TarInfo(name)
        item.mode = mode
        item.size = len(body)
        archive.addfile(item, io.BytesIO(body))
    command(["docker", "cp", "-", container + ":" + directory], data=buffer.getvalue())


def snapshot(directory, name, records):
    path = directory / name
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE records (id VARCHAR(40) PRIMARY KEY, payload TEXT NOT NULL)")
        conn.executemany("INSERT INTO records VALUES (?, ?)", records)
    return path.read_bytes()


def run(helm, app_image):
    name = "hotel-migrate-check-" + uuid.uuid4().hex[:12]
    render = command([helm, "template", "hotel-arrival", "deploy/chart", "--set",
                      "images.profile=x,images.datasets=x,images.analysis=x,ingress.enabled=false"])
    manifests = list(yaml.safe_load_all(render.stdout))
    init = next(d for d in manifests if d["kind"] == "ConfigMap")
    mysql = next(d for d in manifests if d["kind"] == "StatefulSet")
    mysql_container = mysql["spec"]["template"]["spec"]["containers"][0]
    mysql_image = mysql_container["image"]
    # Use the exact executable mounted by the Helm chart.
    init_content = init["data"]["10-services.sh"].encode()
    passwords = {r: secrets.token_hex(32) for r in ROLES}
    db_environment = {"MYSQL_ROOT_PASSWORD": secrets.token_hex(32),
                      **{"HOTEL_" + r.upper() + "_PASSWORD": passwords[r] for r in ROLES}}
    net = output(command(["docker", "network", "create", "--internal", name]))
    created = []
    try:
        db_args = ["docker", "create", "--name", name + "-db", "--network", name,
                   "--network-alias", "hotel-mysql"]
        for variable in db_environment:
            db_args.extend(["--env", variable])
        db = output(command([*db_args, mysql_image, *mysql_container.get("args", [])],
                            env=db_environment))
        created.append(db)
        copy_file(db, "10-services.sh", init_content, "/docker-entrypoint-initdb.d", 0o555)
        command(["docker", "start", db])
        app = output(command(["docker", "create", "--name", name + "-app", "--network", name,
                              app_image, "python", "-c", "import time; time.sleep(1800)"]))
        created.append(app)
        command(["docker", "start", app])
        # TCP ensures we don't mistake the temporary socket-only init server for readiness.
        def sql(role, query, *, check=True):
            return command(["docker", "exec", "-i", "--env", "MYSQL_PWD", db, "mysql",
                            "-h127.0.0.1", "--protocol=tcp", "-uhotel_" + role, "-NB"],
                           data=query.encode(), env={"MYSQL_PWD": passwords[role]}, check=check)
        deadline = time.monotonic() + 120
        while sql("profile", "SELECT 1", check=False).returncode:
            if time.monotonic() > deadline:
                raise RuntimeError("MySQL service accounts did not become ready")
            time.sleep(2)

        large = json.dumps({"note": "房" * 32000}, ensure_ascii=False)
        digest = hashlib.sha256(large.encode()).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            regular = snapshot(directory, "regular.sqlite", [("large", large), ("small", "{}")])
            conflict = snapshot(directory, "conflict.sqlite", [("must-rollback", "[]"), ("small", "bad")])
            copy_file(app, "regular.sqlite", regular, "/tmp")
            copy_file(app, "conflict.sqlite", conflict, "/tmp")
            for role in ROLES:
                dbname = "hotel_" + role
                env = {"ROLE": role, "DATABASE_URL": f"mysql+pymysql://{dbname}:{passwords[role]}@hotel-mysql/{dbname}?charset=utf8mb4"}
                def migrate(filename, *, check=True):
                    return command(["docker", "exec", "--env", "ROLE", "--env", "DATABASE_URL", app,
                                    "python", "deploy/migrate.py", "/tmp/" + filename], env=env, check=check)
                assert "verified=2, inserted=2" in output(migrate("regular.sqlite"))
                assert "verified=2, inserted=0" in output(migrate("regular.sqlite"))
                bad = migrate("conflict.sqlite", check=False)
                assert bad.returncode and "target transaction rolled back" in bad.stderr.decode()
                assert output(sql(role, f"SELECT COUNT(*) FROM {dbname}.records")) == "2"
                assert output(sql(role, f"SELECT SHA2(payload,256) FROM {dbname}.records WHERE id='large'")) == digest
                print(f"{role}: 2 inserted, retry 0 inserted, conflict rolled back, UTF-8 SHA-256 matched")
        for role in ROLES:
            for other in ROLES:
                if role != other:
                    denied = sql(role, f"SELECT COUNT(*) FROM hotel_{other}.records", check=False)
                    assert denied.returncode and ("1142" in denied.stderr.decode() or "1044" in denied.stderr.decode())
        print(f"6 cross-database reads denied; actual payload size {len(large.encode())} bytes")
        print("MySQL version:", output(sql("profile", "SELECT VERSION()")))
    finally:
        for container in reversed(created):
            command(["docker", "rm", "-fv", container])
        command(["docker", "network", "rm", net])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--helm", default="helm")
    parser.add_argument("--app-image", default="hotel-arrival-datasets:local")
    args = parser.parse_args()
    run(args.helm, args.app_image)
