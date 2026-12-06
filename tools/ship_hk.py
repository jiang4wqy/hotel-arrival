"""Prepare the Hong Kong release locally, or transfer it to a pinned SSH host."""
import argparse
import base64
import hashlib
import io
import json
import os
import secrets
import shlex
import stat
import tarfile
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PRIVATE = Path(os.environ["USERPROFILE"]) / "AppData/Local/HotelArrivalDesk/HK-20261210"
REMOTE = "/root/hotel-arrival-hk"
LOGIN = "demo-login.dpapi"
ARCHIVE = "hotel-hk-release.tar.gz"
FILES = {
    "": "Dockerfile .dockerignore requirements.txt app.py analysis_model.py assistant.py assistant_dates.py "
        "assistant_tools.py bookings.py operations.py staff_planning.py store.py",
    "data": "demo.csv model.json evaluation.json staff-model.json",
    "templates": "report.html login.html",
    "web": "app.js booking-mix.css booking-mix.js city-week.csv classroom-example.csv desk-display-italic.woff2 desk-display-OFL.txt "
           "desk-display.woff2 desk-sans-OFL.txt desk-sans.woff2 desk.html echarts-LICENSE.txt echarts-NOTICE.txt "
           "echarts.common.min.js evaluation-2017.csv icons.svg index.html lobby.webp lobby-800.avif lobby-1280.avif lucide-LICENSE.txt "
           "operations-summer.csv platform-charts.js platform.css platform.js resort-week.csv style.css",
    "deploy": "init_secrets.py migrate.py",
    "deploy/hk": "cluster.sh release.sh",
    "deploy/chart": "Chart.yaml values.yaml",
    "deploy/chart/templates": "apps.yaml hpa.yaml ingress.yaml mysql.yaml",
    "tools": "verify_hk_mysql.py",
    "evidence/hk-migration-source": "profile.sqlite datasets.sqlite analysis.sqlite manifest.json",
}


def private_values(create=False):
    from win32crypt import CryptProtectData, CryptUnprotectData

    if not PRIVATE.is_dir():
        raise ValueError("Hong Kong private directory is missing")
    acr = json.loads((PRIVATE / "acr-pull.json").read_text(encoding="utf-8-sig"))["auths"]
    if len(acr) != 1 or not next(iter(acr.values())).get("auth"):
        raise ValueError("Expected one ACR credential")
    encrypted_key = bytes.fromhex((PRIVATE.parent / "deepseek-key.dpapi").read_text(encoding="utf-8-sig").strip())
    api_key = CryptUnprotectData(encrypted_key, None, None, None, 1)[1].decode("utf-16-le")
    if not api_key.startswith("sk-") or not api_key.isascii() or not api_key.isprintable():
        raise ValueError("DeepSeek credential unavailable")
    login = PRIVATE / LOGIN
    if create and not login.exists():
        data = json.dumps({"DEMO_USER": "hotelclass", "DEMO_PASSWORD": secrets.token_urlsafe(18),
                           "HOTEL_SESSION_KEY": secrets.token_urlsafe(48)}).encode()
        encrypted = CryptProtectData(data, "Hotel HK demo login", None, None, None, 1)
        with login.open("xb") as out:
            out.write(encrypted)
    saved = json.loads(CryptUnprotectData(login.read_bytes(), None, None, None, 1)[1])
    if not saved.get("DEMO_USER") or not saved.get("DEMO_PASSWORD"):
        raise ValueError("Invalid demo login")
    saved["HOTELARRIVAL_DEEPSEEK_API_KEY"] = api_key
    return saved, {"auths": acr}


def prepare():
    env, acr = private_values(create=True)
    registry_auth = next(iter(acr["auths"].values()))["auth"].encode()
    _, sep, registry_password = base64.b64decode(registry_auth, validate=True).partition(b":")
    if not sep or not registry_password:
        raise ValueError("Invalid ACR login format")
    sensitive = [env["DEMO_PASSWORD"].encode(), env["HOTELARRIVAL_DEEPSEEK_API_KEY"].encode(),
                 registry_auth, registry_password]
    if env.get("HOTEL_SESSION_KEY"):
        sensitive.append(env["HOTEL_SESSION_KEY"].encode())
    target = PRIVATE / ARCHIVE
    total = 0
    with tempfile.NamedTemporaryFile(dir=PRIVATE, suffix=".tmp", delete=False) as tmp:
        temporary = Path(tmp.name)
    try:
        with tarfile.open(temporary, "w:gz") as archive:
            for parent, names in FILES.items():
                for name in names.split():
                    relative = (Path(parent) / name).as_posix()
                    path = ROOT / relative
                    if not path.resolve().is_relative_to(ROOT) or path.is_symlink() or not path.is_file():
                        raise ValueError("Invalid release input: " + relative)
                    data = path.read_bytes()
                    if any(value in data for value in sensitive):
                        raise ValueError("Credential found in release input: " + relative)
                    if relative.endswith(".sh"):
                        data = data.replace(b"\r\n", b"\n")
                    info = tarfile.TarInfo(relative)
                    info.size = len(data)
                    info.mode = 0o755 if relative.endswith(".sh") else 0o644
                    archive.addfile(info, io.BytesIO(data))
                    total += 1
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"Prepared {target} ({total} files, SHA256 {hashlib.sha256(target.read_bytes()).hexdigest()})")
    print("Hong Kong site login protected with current-user DPAPI; ACR and DeepSeek available.")


def send(host, port, known_hosts):
    import paramiko

    hostname = host if port == 22 else f"[{host}]:{port}"
    env, acr = private_values()
    package = (PRIVATE / ARCHIVE).read_bytes()
    ssh = paramiko.SSHClient()
    ssh.load_host_keys(str(known_hosts))
    if not ssh.get_host_keys().lookup(hostname):
        raise ValueError("SSH target is absent from the verified known_hosts file")
    ssh.set_missing_host_key_policy(paramiko.RejectPolicy())
    key = paramiko.Ed25519Key.from_private_key_file(str(PRIVATE / "hotel-hk-ed25519"))
    files = {
        REMOTE + "/" + ARCHIVE: package,
        REMOTE + "/private/hotel.env": "".join(f"export {k}={shlex.quote(v)}\n" for k, v in env.items()).encode(),
        REMOTE + "/private/acr-pull.json": json.dumps(acr).encode(),
    }
    with ssh:
        ssh.connect(host, port=port, username="root", pkey=key, look_for_keys=False, allow_agent=False,
                    timeout=15, banner_timeout=15, auth_timeout=15)
        with ssh.open_sftp() as sftp:
            for directory in (REMOTE, REMOTE + "/private"):
                try:
                    meta = sftp.lstat(directory)
                except FileNotFoundError:
                    sftp.mkdir(directory, 0o700)
                    meta = sftp.lstat(directory)
                if not stat.S_ISDIR(meta.st_mode) or meta.st_uid != 0:
                    raise ValueError("Expected root-owned directory: " + directory)
                sftp.chmod(directory, 0o700)
            for final, data in files.items():
                temp = final + "." + secrets.token_hex(8) + ".tmp"
                with sftp.open(temp, "wx") as f:
                    try:
                        sftp.chmod(temp, 0o600)
                        f.write(data)
                    except BaseException:
                        sftp.remove(temp)
                        raise
                try:
                    with sftp.open(temp, "rb") as f:
                        if hashlib.sha256(f.read()).digest() != hashlib.sha256(data).digest():
                            raise RuntimeError("SFTP integrity check failed for " + final)
                    sftp.posix_rename(temp, final)
                except BaseException:
                    sftp.remove(temp)
                    raise
    print("Transferred release, web login environment and ACR config to " + REMOTE + ".")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("prepare", help="build the allowlisted archive and create the independent Hong Kong login")
    upload = sub.add_parser("send", help="transfer to the exact SSH host already verified in known_hosts")
    upload.add_argument("--host", required=True)
    upload.add_argument("--port", type=int, default=22)
    upload.add_argument("--known-hosts", type=Path, default=PRIVATE / "known_hosts.hk")
    args = parser.parse_args()
    if args.action == "prepare":
        prepare()
    else:
        send(args.host, args.port, args.known_hosts)


if __name__ == "__main__":
    main()
