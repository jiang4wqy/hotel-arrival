"""Generate report figures from the recorded run. No cloud credentials are required."""
import csv
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
rows = list(csv.DictReader((BASE / "trace.csv").open(encoding="utf-8")))
summary = json.loads((BASE / "summary.json").read_text(encoding="utf-8"))
elapsed = [float(r["elapsed_s"])/60 for r in rows]
cut = summary["load_cut_elapsed_s"]/60
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"svg.fonttype":"none"})
fig, axes = plt.subplots(3,1,figsize=(11.2,7.2),sharex=True)
fig.subplots_adjust(left=.10,right=.97,top=.83,bottom=.11,hspace=.40)
fig.suptitle("Analysis service under classroom traffic",x=.10,y=.965,ha="left",fontsize=22)
fig.text(.10,.888, "Hong Kong ECS  |  Trusted HTTPS through Traefik  |  656 bookings per successful overview",fontsize=10,color="#3e5062")
palette=("#234a78","#be542d","#078372")
for ax in axes:
    ax.spines[["top","right"]].set_visible(False)
    ax.spines[["left","bottom"]].set_color("#b3c1ca")
    ax.grid(axis="y",alpha=.22)
    ax.axvline(cut,color="#62717d",ls=":",lw=1.2)
axes[0].step(elapsed,[float(r["completed_rps"]) for r in rows],where="pre",color=palette[0],lw=2)
axes[0].set_ylabel("Requests / s")
axes[0].set_ylim(bottom=0)
axes[0].text(cut+.07,axes[0].get_ylim()[1]*.80,"Test traffic stopped",fontsize=9,color="#53636f")
axes[1].plot(elapsed,[float(r["hpa_cpu_pct_of_request"]) if r["hpa_cpu_pct_of_request"] else float("nan") for r in rows],color=palette[1],lw=2,marker=".",ms=4)
axes[1].axhline(65,ls="--",lw=1,color="#795e52",label="HPA target 65%")
axes[1].legend(frameon=False,loc="upper right")
axes[1].set_ylabel("CPU / request (%)")
axes[1].set_ylim(bottom=0)
axes[2].step(elapsed,[int(r["hpa_desired"]) for r in rows],where="post",color="#a95530",ls="--",lw=2,label="HPA desired")
axes[2].step(elapsed,[int(r["analysis_ready"]) for r in rows],where="post",color=palette[2],lw=2.3,label="Deployment ready")
axes[2].set_ylim(.78,3.32);axes[2].set_yticks([1,2,3])
axes[2].legend(frameon=False,loc="upper right")
axes[2].set_ylabel("Replicas")
axes[2].set_xlabel("Minutes from the first sample")
fig.text(.10,.025, "CPU is relative to each analysis container's 100m request. RPS is completed test requests per measured interval. Source: trace.csv.",fontsize=8.5,color="#566871")
fig.savefig(BASE/"05-hpa-traffic-cpu-replicas.png",dpi=165)
plt.close(fig)

# Raw kubectl snapshots rendered as real browser screenshots. The .txt files remain available unchanged.
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel="msedge",headless=True)
    for p in sorted(BASE.glob("[0-9][0-9]-*.txt")):
        page=browser.new_page(viewport={"width":1620,"height":700},device_scale_factor=1.2)
        page.goto(p.as_uri())
        page.add_style_tag(content="body{margin:26px 32px;background:white;color:#142531} pre{font:15px/1.65 Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere}")
        page.locator("pre").screenshot(path=str(p.with_suffix(".png")))
        page.close()
    browser.close()

