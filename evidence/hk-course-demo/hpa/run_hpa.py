"""Classroom autoscaling demonstration. Run on the Hong Kong ECS as a cluster reader.
Usage: source /root/hotel-arrival-hk/private/hotel.env; python3 run_hpa.py <new results directory>
Only the existing aggregate /api/analysis/overview operation receives test requests.
"""
import base64
import collections
import csv
import http.client
import json
import os
from pathlib import Path
import socket
import ssl
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone, timedelta

HOST = "hotel.47.243.69.145.sslip.io"
NS = "hotel-arrival"
METRIC = "hotel-analysis"
PATH = "/api/analysis/overview"
BATCH = "6ecc606cc8254c55bd0eb765da79ad38"
BODY = json.dumps({"dataset_id": BATCH, "filters": {}}).encode()
AUTH = "Basic " + base64.b64encode((os.environ["DEMO_USER"] + ":" + os.environ["DEMO_PASSWORD"]).encode()).decode()
OUT = Path(sys.argv[1])
OUT.mkdir(mode=0o700, exist_ok=False)
TZ = timezone(timedelta(hours=8))
MAX_WORKERS = 8
STOP = threading.Event()
lock = threading.Lock()
rows = []
errors = []
requests_done = collections.Counter()
latencies = []
phase = "baseline"
rate = 0
next_release = 0.0
ctx = ssl.create_default_context()


class HotelHTTPS(http.client.HTTPSConnection):
    def connect(self):
        raw = socket.create_connection(("127.0.0.1", 443),timeout=self.timeout)
        self.sock = ctx.wrap_socket(raw, server_hostname=HOST)


def timehk():
    return datetime.now(TZ).isoformat(timespec="seconds")


def kubectl(*args):
    p = subprocess.run(["kubectl", "-n", NS, *args], capture_output=True, text=True, timeout=12, check=True)
    return p.stdout.strip()


def hpa():
    h = json.loads(kubectl("get", "hpa", METRIC, "-o", "json"))
    d = json.loads(kubectl("get", "deploy", "analysis", "-o", "json"))
    cpu = next((m.get("resource", {}).get("current", {}).get("averageUtilization") for m in h["status"].get("currentMetrics",[]) if m.get("resource",{}).get("name")=="cpu"),None)
    current, desired, ready = h["status"].get("currentReplicas",0), h["status"].get("desiredReplicas",0), d["status"].get("readyReplicas",0)
    return cpu,current,desired,ready


def capture(name):
    with (OUT/(name+".txt")).open("w") as f:
        f.write("Hong Kong  "+timehk()+"\n")
        for args in (("get","hpa",METRIC),("get","deploy","analysis"),("get","pods","-l","app=hotel-analysis","-o","wide"),("top","pods","-l","app=hotel-analysis"),("get","events","--field-selector","involvedObject.name="+METRIC,"--sort-by=.lastTimestamp")):
            f.write("\n$ kubectl -n "+NS+" "+" ".join(args)+"\n")
            try: f.write(kubectl(*args)+"\n")
            except subprocess.CalledProcessError: f.write("Metric unavailable at capture time\n")


def worker():
    global next_release
    conn = None
    try:
        while not STOP.is_set():
            with lock:
                now = time.monotonic()
                if rate > 0 and now >= next_release:
                    next_release = now + 1 / rate
                    requests_done["started"] += 1
                    allowed=True
                else: allowed=False
            if not allowed:
                STOP.wait(.02)
                continue
            start=time.monotonic()
            ok=False
            failure=""
            try:
                if conn is None: conn = HotelHTTPS(HOST,timeout=7)
                conn.request("POST",PATH,body=BODY,headers={"Content-Type":"application/json","Authorization":AUTH})
                resp=conn.getresponse()
                data=resp.read()
                if resp.status != 200:
                    failure="HTTP "+str(resp.status)
                elif json.loads(data)["kpis"]["bookings"] != 656:
                    failure="sample count mismatch"
                else:
                    ok=True
            except Exception as error:
                failure=type(error).__name__
            if not ok and conn:
                conn.close()
                conn=None
            with lock:
                requests_done["ok" if ok else "failed"]+=1
                if failure: errors.append(failure)
                latencies.append(time.monotonic()-start)
    finally:
        if conn: conn.close()


def set_load(value,label):
    global rate, phase, next_release
    with lock:
        rate=value
        phase=label
        next_release=time.monotonic()


def test():
    cpu,current,desired,ready=hpa()
    if (current,desired,ready)!=(1,1,1):
        raise RuntimeError("Need an undisturbed 1/1/1 baseline")
    capture("01-idle")
    target=json.loads(kubectl("get","hpa",METRIC,"-o","json"))
    (OUT/"hpa-config.json").write_text(json.dumps(target["spec"],indent=2))
    threads=[threading.Thread(target=worker,daemon=True) for _ in range(MAX_WORKERS)]
    for t in threads:t.start()
    start=time.monotonic(); previous=start
    pre_counts=collections.Counter()
    peak=1; peak_at=None; load_at=None; off_at=None; down_at=None
    columns=["time_hk","elapsed_s","interval_s","stage","target_rps","started","ok","failed","completed_rps","latency_median_ms","hpa_cpu_pct_of_request","hpa_current","hpa_desired","analysis_ready"]
    (OUT/"trace.csv").write_text("")
    with (OUT/"trace.csv").open("w",newline="",buffering=1) as f:
        writer=csv.DictWriter(f,fieldnames=columns);writer.writeheader()
        try:
            while True:
                cpu,current,desired,ready=hpa()
                now=time.monotonic(); elapsed=now-start; dt=now-previous
                with lock:
                    counts=requests_done.copy();durations=list(latencies);latencies.clear();stage=phase;limit=rate
                inc=counts-pre_counts
                n=inc["ok"]+inc["failed"]
                row=dict(zip(columns,[timehk(),round(elapsed,1),round(dt,2),stage,limit,inc["started"],inc["ok"],inc["failed"],round(n/dt,2),round(1000*statistics.median(durations)) if durations else "",cpu,current,desired,ready]))
                writer.writerow(row);rows.append(row);print(" ".join(str(i) for i in row.values()),flush=True)
                previous=now;pre_counts=counts
                if inc["failed"] >= 4 or (n>=8 and inc["failed"]/n>.15) or (len(durations)>=8 and statistics.median(durations)>3.5):
                    set_load(0,"guard-stop");raise RuntimeError("Guard stopped test: errors or elevated median latency")
                if elapsed>=22 and load_at is None:
                    set_load(2,"ramp");load_at=now
                if load_at and off_at is None:
                    active=now-load_at
                    if ready>peak:
                        peak=ready;peak_at=now
                        capture("02-ready-"+str(ready))
                    if ready>=3 and peak_at and now-peak_at>=20 or (ready>=2 and active>=160) or active>=215:
                        set_load(0,"cooldown");off_at=now
                        capture("03-withdrawn")
                    elif active>=50 and rate<10: set_load(10,"steady")
                    elif active>=18 and rate<6: set_load(6,"ramp")
                if off_at and now-off_at>15 and peak>=2 and current==desired==ready==1:
                    if down_at is None: down_at=now
                    if now-down_at>=8:
                        capture("04-returned-to-one");break
                else: down_at=None
                if off_at and (peak<2 or now-off_at>700): raise RuntimeError("No completed autoscaling cycle observed within the observation window")
                STOP.wait(7)
        finally:
            set_load(0,"done");STOP.set()
            for t in threads:t.join(timeout=8)
            summary={"target_host":HOST,"entry":"local TCP 127.0.0.1:443 with real hostname SNI and trusted TLS through Traefik; external WAN bandwidth excluded","workload":PATH,"booking_rows_per_success":656,"started_at_hk":rows[0]["time_hk"] if rows else None,"last_sample_hk":timehk(),"max_workers":MAX_WORKERS,"started":requests_done["started"],"succeeded":requests_done["ok"],"failed":requests_done["failed"],"peak_ready":peak,"load_cut_elapsed_s":round(off_at-start,1) if off_at else None,"first_baseline_ready_observed_after_withdrawal_s":round(down_at-off_at,1) if down_at and off_at else None,"errors":dict(collections.Counter(errors))}
            (OUT/"summary.json").write_text(json.dumps(summary,indent=2))
    return peak
if __name__=="__main__":
    print("Observed complete cycle at peak",test())

