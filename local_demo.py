"""Start a local-only demo of the three services using private, persistent SQLite files."""
import argparse
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests
from flask import Flask, Response, request
from bookings import MAX_REQUEST_BYTES

ROOT = Path(__file__).resolve().parent


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run(port, state):
    state.mkdir(parents=True, exist_ok=True)
    roles = ("profile", "datasets", "analysis")
    ports = {}
    for role in roles:
        while (child_port := free_port()) == port or child_port in ports.values():
            continue
        ports[role] = child_port
    user, password = "desk", secrets.token_urlsafe(32)
    base = {role: f"http://127.0.0.1:{p}" for role, p in ports.items()}
    children = []
    gateway = Flask("hotel-local-gateway", static_folder=None)
    gateway.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES

    @gateway.errorhandler(413)
    def too_large(_error):
        return {"error": "The CSV exceeds 5 MiB. Split it into smaller booking batches."}, 413

    @gateway.route("/", defaults={"path": ""})
    @gateway.route("/<path:path>", methods=["GET", "POST", "PUT"])
    def proxy(path):
        allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if request.host.lower() not in allowed_hosts:
            return "Local requests only.", 403
        origin = request.headers.get("Origin")
        if origin and urlsplit(origin).netloc.lower() != request.host.lower():
            return "Open the desk directly on localhost.", 403
        if request.headers.get("Sec-Fetch-Site") == "cross-site" and request.method not in ("GET", "HEAD"):
            return "Cross-site updates are disabled.", 403
        role = "datasets" if path.startswith("api/datasets") else "analysis" if path.startswith("api/analysis") else "profile"
        headers = {"Content-Type": request.content_type} if request.content_type else {}
        with requests.Session() as client:
            client.trust_env = False
            r = client.request(request.method, base[role] + "/" + path,
                               params=list(request.args.items(multi=True)), data=request.get_data(),
                               headers=headers, auth=(user, password),
                               timeout=(2, 95 if path == "api/analysis/assistant" else 35), allow_redirects=False)
        return Response(r.content, status=r.status_code,
                        headers={k: v for k, v in r.headers.items() if k.lower() in
                                 ("content-type", "cache-control", "content-disposition", "x-content-type-options")})

    try:
        # Binding the public-facing port first prevents accidentally starting a duplicate desk.
        from werkzeug.serving import make_server
        server = make_server("127.0.0.1", port, gateway, threaded=True)
        for role in roles:
            env = dict(os.environ, ROLE=role, PORT=str(ports[role]), DEMO_USER=user, DEMO_PASSWORD=password,
                       DATASETS_URL=base["datasets"], DATABASE_URL="sqlite:///" + (state / (role + ".sqlite")).as_posix(),
                       PYTHONDONTWRITEBYTECODE="1")
            project_key = env.pop("HOTELARRIVAL_DEEPSEEK_API_KEY", None)
            env.pop("DEEPSEEK_API_KEY", None)
            if role == "analysis" and project_key:
                env["DEEPSEEK_API_KEY"] = project_key
            out = (state / (role + ".log")).open("ab")
            try:
                children.append(subprocess.Popen([sys.executable, "-B", str(ROOT / "app.py")], env=env, stdout=out, stderr=out))
            finally:
                out.close()
        with requests.Session() as client:
            client.trust_env = False
            for role, child in zip(roles, children):
                end = time.monotonic() + 35
                while time.monotonic() < end and child.poll() is None:
                    try:
                        if client.get(base[role] + "/health", timeout=1).ok:
                            break
                    except requests.ConnectionError:
                        pass
                    time.sleep(0.15)
                else:
                    raise RuntimeError(f"{role} did not start; see {state / (role + '.log')}")
        print(f"Hotel arrival desk: http://127.0.0.1:{port}", flush=True)
        server.serve_forever()
    finally:
        for child in children:
            child.terminate()
        for child in children:
            child.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    root = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_STATE_HOME") or tempfile.gettempdir())
    parser.add_argument("--state-dir", type=Path, default=root / "HotelArrivalDesk")
    args = parser.parse_args()
    run(args.port, args.state_dir.resolve())
