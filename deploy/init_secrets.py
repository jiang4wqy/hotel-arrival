"""Create the named project's Kubernetes secrets once. Existing secrets are kept."""
import base64
import getpass
import json
import os
import secrets
import subprocess


NAMESPACE = "hotel-arrival"


def kubectl(*args, **kwargs):
    return subprocess.run(
        ["kubectl", "--namespace", NAMESPACE, *args], check=True, **kwargs
    )


def create_if_absent(name, make_values):
    found = kubectl("get", "secret", name, "--ignore-not-found", "-o", "name",
                    capture_output=True, text=True).stdout.strip()
    if found:
        print("Keeping", name)
        return
    values = make_values()
    manifest = {
        "apiVersion": "v1", "kind": "Secret", "type": "Opaque",
        "metadata": {"name": name, "namespace": NAMESPACE},
        "data": {k: base64.b64encode(v.encode()).decode() for k, v in values.items()},
    }
    kubectl("create", "-f", "-", input=json.dumps(manifest), text=True)


def demo_values():
    user = os.environ.get("DEMO_USER") or input("Demo username: ").strip()
    password = os.environ.get("DEMO_PASSWORD") or getpass.getpass("Demo password: ")
    if not user or not password or ":" in user:
        raise SystemExit("Choose a nonempty username without a colon and a nonempty password.")
    return {"DEMO_USER": user, "DEMO_PASSWORD": password,
            "HOTEL_SESSION_KEY": os.environ.get("HOTEL_SESSION_KEY") or secrets.token_urlsafe(48)}


def db_values(role):
    password = secrets.token_hex(32)
    name = "hotel_" + role
    url = f"mysql+pymysql://{name}:{password}@hotel-mysql:3306/{name}?charset=utf8mb4"
    return {"password": password, "DATABASE_URL": url}


if __name__ == "__main__":
    kubectl("get", "namespace", NAMESPACE, stdout=subprocess.DEVNULL)
    create_if_absent("hotel-demo-access", demo_values)
    if os.environ.get("HOTELARRIVAL_DEEPSEEK_API_KEY"):
        create_if_absent("hotel-analysis-deepseek", lambda: {
            "DEEPSEEK_API_KEY": os.environ["HOTELARRIVAL_DEEPSEEK_API_KEY"]
        })
    create_if_absent("hotel-mysql-admin", lambda: {"password": secrets.token_hex(32)})
    for service in ("profile", "datasets", "analysis"):
        create_if_absent("hotel-" + service + "-db", lambda: db_values(service))
