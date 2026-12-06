"""Download HK MySQL course backups using the verified Hong Kong SSH host key."""
import argparse
import gzip
import hashlib
import logging
import os
from pathlib import Path
import re
import sys
import tempfile

import paramiko


HOST = "47.243.69.145"
PRIVATE = Path(os.environ["USERPROFILE"]) / "AppData/Local/HotelArrivalDesk/HK-20261210"
LOCAL = PRIVATE / "backups"
REMOTE = "/root/hotel-arrival-hk/backups"
SCRIPT = "/root/hotel-arrival-hk/mysql-course-backup.sh"
NAME = re.compile(r"hotel-\d{8}T\d{6}Z\.sql\.gz")


def run(ssh, command):
    _, output, error = ssh.exec_command(command, timeout=180)
    result = output.read().decode().strip()
    if output.channel.recv_exit_status():
        raise RuntimeError(error.read().decode().strip()[-450:] or "Remote command failed")
    return result


def digest(path):
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def sync(ssh, new):
    if new:
        name = run(ssh, "bash " + SCRIPT)
        if not NAME.fullmatch(name):
            raise RuntimeError("Remote dump failed to return its filename")
    with ssh.open_sftp() as sftp:
        sftp.get_channel().settimeout(90)
        files = sorted(n for n in sftp.listdir(REMOTE) if NAME.fullmatch(n))
        if not files:
            raise RuntimeError("No completed database backup on the server")
        for name in files:
            local = LOCAL / name
            with sftp.open(REMOTE + "/" + name + ".sha256") as proof:
                expected, archived_name = proof.read().decode().split()
            if archived_name != name or not re.fullmatch(r"[0-9a-f]{64}", expected):
                raise RuntimeError("Invalid snapshot manifest")
            if not local.exists() or digest(local) != expected:
                with tempfile.NamedTemporaryFile(dir=LOCAL, suffix=".partial", delete=False) as f:
                    temp = Path(f.name)
                try:
                    sftp.get(REMOTE + "/" + name, str(temp))
                    if digest(temp) != expected:
                        raise RuntimeError("Downloaded snapshot failed SHA-256")
                    with gzip.open(temp, "rb") as member:
                        while member.read(1024 * 1024):
                            pass
                    temp.replace(local)
                finally:
                    temp.unlink(missing_ok=True)
            (LOCAL / (name + ".sha256")).write_text(expected + "  " + name + "\n", encoding="ascii")
            logging.info("%s  %s (%s bytes)", expected, name, local.stat().st_size)
        logging.info("Newest completed database backup is %s", files[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("snapshot", "sync"))
    args = parser.parse_args()
    LOCAL.mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
        handlers=[logging.FileHandler(LOCAL / "backup.log", encoding="utf-8"), logging.StreamHandler()])
    logging.getLogger("paramiko").setLevel(logging.ERROR)
    # The final Windows task can run after wake-up or run again after the ECS has expired.
    if args.mode == "sync":
        for p in LOCAL.glob("hotel-20261210T*.sql.gz"):
            if p.name >= "hotel-20261210T075400Z.sql.gz":
                proof = p.with_name(p.name + ".sha256")
                if proof.is_file() and proof.read_text().split()[0] == digest(p):
                    logging.info("Final scheduled snapshot already verified locally: %s", p.name)
                    return
    try:
        with paramiko.SSHClient() as ssh:
            ssh.load_host_keys(str(PRIVATE / "known_hosts.hk"))
            ssh.set_missing_host_key_policy(paramiko.RejectPolicy())
            key = paramiko.Ed25519Key.from_private_key_file(str(PRIVATE / "hotel-hk-ed25519"))
            ssh.connect(HOST, username="root", pkey=key, look_for_keys=False, allow_agent=False,
                        timeout=12, banner_timeout=12, auth_timeout=12)
            sync(ssh, args.mode == "snapshot")
    except Exception as err:
        logging.error("Backup failed: %s", err)
        sys.exit(1)


if __name__ == "__main__":
    main()

