from pathlib import Path
from html import escape
import base64,io,json,re,sys
from bs4 import BeautifulSoup
from PIL import Image
from playwright.sync_api import sync_playwright
work=Path(__file__).resolve().parent
course=work.parents[1]
repo=course
ev=repo/"evidence"
public="https://hotel.47.243.69.145.sslip.io/"
planning_url=public+"#/planning?example=0&date=2017-08-11"
members=[
 ("Yihang GONG","2330036027","Profile and preferences","Save the Resort Hotel preference, reopen the corporate batch and check that eight bookings appear.","Before-and-after view of the saved preference."),
 ("Jiajun GUO","2330036028","CSV import","Upload the 16-row example and compare the retrieved booking rows with the source file.","Import check showing the batch ID and matched row count."),
 ("Haoran JIANG","2330036047","Dashboard and reports","Save the all-property report and reopen it from the library. Compare its ID and totals with the saved version.","Side-by-side comparison of the saved and reopened report."),
 ("Xinyu LU","2330036099","Arrival forecast","Check the three planning evenings for 11 August against the hotel ledger. Explain how the projected workload changes.","Case table with forecast changes and the recorded arrival count."),
 ("Xin WU","2330036159","Cloud deployment","Trace a dashboard request through Ingress to the application. Match the running image tags to the private registry.","Request-path diagram with the deployed image tags."),
 ("Yanchen ZHU","2330036212","MySQL persistence","Compare record digests before and after MySQL Pod replacement and identify the volume used by both Pods.","Recovery check showing the volume and matching digests."),
 ("Zelin ZHU","2330036213","Autoscaling","Follow the load trace from one ready replica to three and back to one. Match the changes to traffic and CPU.","Scaling chart annotated with the scale-out and return times.")]
def esc(s):return escape(str(s),quote=True)
def tab(head,rows,cls=""):
 return '<table class="'+cls+'"><thead><tr>'+''.join('<th>'+esc(h)+'</th>' for h in head)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(cell)+'</td>' for cell in row)+'</tr>' for row in rows)+'</tbody></table>'
def shot(rel,crop=None):
 with Image.open(ev/rel) as im:
  if crop:im=im.crop(crop)
  im.thumbnail((1570,1250))
  b=io.BytesIO(); im.convert("RGB").save(b,format="JPEG",quality=92,optimize=True)
 return "data:image/jpeg;base64,"+base64.b64encode(b.getvalue()).decode()
def figure(num,rel,caption,crop=None):
 return '<figure><img src="'+shot(rel,crop)+'" alt="'+esc(caption)+'"><figcaption><b>Figure '+str(num)+'.</b> '+esc(caption)+'</figcaption></figure>'
def table_with(num,title,cols,rows):
 return '<div class="tablecap"><b>Table '+str(num)+'.</b> '+esc(title)+'</div>'+tab(cols,rows)
def sheet(title,body,cls=""):
 return '<section class="sheet '+cls+'"><h2>'+esc(title)+'</h2>'+body+'</section>'
sections={}
for f in sorted(work.glob("course-assistant-*.html")):
 s=BeautifulSoup(f.read_bytes(),"html.parser")
 for h in s.find_all("h2"):
  num=h.get_text(strip=True)[0];paras=[]
  for x in h.next_siblings:
   if x.name=="h2":break
   if x.name=="p":paras.append(x.get_text(" ",strip=True))
  sections[num]=paras
assert len(sections)==6
edits={
 "After the preceding evening's cutoff, two figures can be handed over for the next day. The first is every eligible reservation that should stay on the arrivals list. The second is the expected number of those bookings that will actually check in, which helps anticipate registration workload. A booking can cover several guests, so the count is of bookings rather than people.":"The evening handover pairs the full arrivals list with an estimate of how many of its bookings will check in. One booking can cover several guests.",
 "On 10 August 2017 at City Hotel there were 58 eligible bookings, an expected 56.94, and 57 actually arrived. Keeping all 58 on the list ensures every booking can be found, and nobody can be singled out for removal from this estimate.":"For 10 August 2017, City Hotel could prepare for about 57 check-ins (forecast 56.94) and keep all 58 eligible bookings on the list. The estimate gives no basis for crossing out a particular reservation. In the event, 57 arrived.",
 "The baseline forecast of 23.57 was marginally closer, with absolute errors of 1.73 against 1.57. A possible shift example is leaving routine paperwork for a quiet spell once the actual queue eases. No real hotel actions were observed, so these remain illustrative options rather than a business recommendation.":"The simple baseline (23.57) was slightly closer, with an error of 1.57 bookings compared with 1.73 for the model. A supervisor could leave routine paperwork until the queue eases. The dataset does not record staffing decisions.",
 "No-shows and same-day demand are different, and same-day bookings fall outside the prior-evening forecast. A daily figure cannot distinguish a busload arriving at once from arrivals spread over hours. Staffing would also require check-in times and minutes per booking, and no labour savings have been measured.":"Same-day bookings fall outside the previous evening’s count. The same total could arrive within one hour or across a whole day. Choosing how many clerks to roster would require arrival times and minutes per check-in. The study measured no labour savings.",
 "The 16-row corporate upload for 4 to 6 June 2017 in Appendix A tests upload and report retrieval separately. It had 12 eligible bookings, an expected 11.71, and 10 of those arrived. These figures are kept apart from the two all-segment August dates. The two examples illustrate different outcomes rather than average accuracy, which covers 184 hotel-days in Table 1.":"The June workflow test (Appendix A) used a separate file of 16 corporate bookings. Twelve qualified at the cutoff, 11.71 were expected and ten arrived. Table 3 shows two individual days. Table 1 reports average error across 184 hotel-days.",
 "The unit of work is a reservation, not guests, staffing hours or occupancy.":"The unit of work is one reservation.",
 "It counts incoming CSV files.":"It compares the number of rows in an uploaded CSV with the number of bookings retrieved.",
 "The CSV count shows how many uploads the team has processed.":"",
 "The data covers":"The data cover",
 "Antonio, de Almeida and Nunes (2019), which provides":"the data published by Antonio et al. (2019), which contain",
 "This yields 61,184 eligible training records":"Applying the same decision cutoff to historical training dates yielded 61,184 eligible records",
 "A logistic regression predicts":"A logistic regression fitted with scikit-learn (Pedregosa et al., 2011) predicts",
 "The actual agent is DeepSeek deepseek-flash.":"The analysis service uses DeepSeek’s deepseek-flash model to select analytical tools (DeepSeek, n.d.).",
 "The two results should not be conflated.":"",
 " As an example for future use, the desk could prepare a handover for about 57 arrivals while retaining the full list of 58 bookings, and keep some duties flexible when actuals fall below the estimate.":"",
 "Task 1 provided a Docker profile. Task 2 provided an ACR and Kubernetes profile. Task 3 migrated the store from SQLite to MySQL through Helm. Task 4 ran datasets and analysis on the same deployment behind an authenticated API and Ingress.":"The profile service was containerised, pushed to ACR and deployed on Kubernetes. Helm installed MySQL, and the migration script copied the SQLite records. Datasets and analysis run as separate Deployments behind the Ingress.",
 " The training dataset predates the 2017 summer ledger used for the case study.":"",
 "On Dec 6 the final workflow":"On 6 December the classroom workflow",
 "The stored Resort Hotel preference shows 8 on that batch.":"The stored Resort Hotel preference selected eight of its bookings.",
 "with min 1 and max 3":"with a minimum of one and a maximum of three replicas (Kubernetes, n.d.)",
 "current=desired=ready=1":"the current, desired and ready counts all returned to one",
 "Hong Kong host over real TLS ingress loopback":"Hong Kong server over its loopback interface through the TLS Ingress",
 "These two days show small gaps between estimate and outcome at the property level.":"The model was closer on the city example. On the resort example the baseline was closer by 0.16 bookings.",
 "The sample differs in population from the two property days, so the figures are not directly comparable.":"The June upload contains only corporate bookings. The August comparisons use all eligible bookings for each property-day.",
 "As an example for future use, a handover could be prepared for about 57 arrivals while the full list of 58 bookings is retained, and some duties could stay flexible when actuals fall below the estimate. This example was not performed and no staffing heads were calculated.":"One possible handover would keep all 58 city bookings on the list and prepare for about 57 arrivals. On a day like the resort example, keeping some duties flexible would allow the desk to respond to fewer arrivals. These are operating options for future evaluation. The data do not specify the number of staff needed.",
 " These are potential tests, not the group authors' own evaluation or actions already taken.":"",
 "Historical data covers":"Historical data cover",
 "No savings, pricing or uptime claims are made, because none are supported by the supplied evidence.":"The single-node design limits the number of machines to pay for. Compute time, persistent disk, outbound traffic and model calls can incur charges. The project did not measure a reduction in operating costs."}
for n,ps in sections.items():
 for i,s in enumerate(ps):
  for old,new in edits.items():s=s.replace(old,new)
  ps[i]=" ".join(s.split())
def para(s):return '<p>'+esc(s)+'</p>'
def prose(n):return "".join(para(p) for p in sections[n])
# Edited from the course assistant revision kept in staff-planning-course-draft.html and the measured outputs below.
sections["1"]=[
 "The front desk plans an arrival day seven days out, checks relief arrangements three days out and briefs the next shift a day ahead. At each decision point, the supervisor needs an estimate of how many reservations will result in a check-in. Some of the guests who will arrive have yet to book. One reservation can cover a family.",
 "The Hotel Intelligence Platform follows the same arrival date from all three positions. Staff select a property and a date, compare the forecasts, and later compare them with recorded arrivals. The separate operations dashboard tracks bookings and cancellations. CSV readback and the retrieval of a saved report test whether the cloud services preserve the figures the desk sees."
]
sections["2"]=[
 "Antonio et al. (2019) published 40,060 resort and 79,330 city hotel bookings. For each arrival day, the planner reconstructs the list open at the close of business seven, three and one day earlier. A booking enters only after it has been made and leaves once its cancellation is known.",
 "For complete ledgers, a separate gradient-boosted tree classifier at each horizon estimates the arrival probability of every open booking (Pedregosa et al., 2011). Inputs include the property, lead time, previous cancellations, arrival month and weekday, market segment, channel and customer type. Adding the probabilities gives expected arrivals from the open list. A full-property forecast also allows for later bookings that will arrive, using past counts for that hotel, month and weekday. Sparse groups borrow information from the same weekday across months.",
 "Training used outcomes known before 25 May 2017. Testing covered 92 later arrival dates at each hotel. Table 1 compares the daily totals against recorded arrivals. Both models received the same allowance for later bookings. The tree model had slightly smaller errors one and three days ahead. Logistic regression was slightly closer seven days ahead. A basic uploaded snapshot uses a logistic model for its recorded horizon. Recovering all three horizons requires a booking history.",
 "The DeepSeek assistant is a separate tool interface. In a live test it requested counts by hotel and returned 418 city and 238 resort bookings (DeepSeek, n.d.)."
]
sections["6"]=[
 "The resort case shows why the timing of a forecast matters. A week ahead, the desk had to allow for reservations still to come. By the last evening most of the projected workload was already on the books. Across both hotels, the average total-arrival error fell from 3.92 bookings at seven days to 2.10 at one day. These are averages over one summer; a particular shift can miss its estimate by more.",
 "The cloud tests verified the three services, database isolation, saved-report recovery and application scaling on a single Hong Kong machine. This limits infrastructure costs but leaves a single point of failure. Savings were not measured. Before extending the method to another property, compare both models against that hotel’s arrivals from a later season. Hourly arrivals, check-in duration and queue lengths would also let a supervisor evaluate staffing decisions. The historical ledger lacks those measures and records only one value for each booking’s commercial fields."
]
sys.path.insert(0,str(repo))
from bookings import parse_bookings
from staff_planning import staff_plan
case=staff_plan(parse_bookings((repo/"web"/"operations-summer.csv").read_bytes()),
                "Resort Hotel","2017-08-11",{},True)
results=json.loads((repo/"data"/"staff-evaluation.json").read_text(encoding="utf-8"))["horizons"]
validation_rows=[]
for h in (7,3,1):
 record=results[str(h)]
 scores=record["metrics"]
 validation_rows.append([f"{h} day" if h==1 else f"{h} days",f'{record["test_bookings"]:,}',
                         f'{scores["boosted_trees"]["total_mae"]:.2f}',f'{scores["logistic"]["total_mae"]:.2f}'])
release=json.loads((ev/"hk-staff-planning"/"kubernetes-release.json").read_text(encoding="utf-8"))
public_case=json.loads((ev/"hk-staff-planning"/"public-check.json").read_text(encoding="utf-8"))
assert public_case["url"] == planning_url and public_case["http_status"] == 200
assert public_case["actual_bookings"] == case["observed_in_ledger"]
for local,live in zip(case["forecasts"],public_case["forecasts"],strict=True):
 assert all(local[k]==v for k,v in live.items())
image_rows=[[role.title(), "hotel-"+role, release["roles"][role]["image"].rsplit(":",1)[1]] for role in ("profile","datasets","analysis")]
case_rows=[]
for row in reversed(case["forecasts"]):
 day=int(row["as_of"].split("-")[-1])
 case_rows.append([f'{day} Aug ({row["horizon"]}d)',row["active"],f'{row["booked_expected"]:.2f}',
                   f'{row["later_expected"]:.2f}',f'{row["total_expected"]:.1f}'])
def author_data():
 return tab(["Member","Student ID"],[(n,i) for n,i,_,_,_ in members],"roster")
pages=[]
pages.append('<section class="sheet cover"><div class="course">BA3073 · Mobile and Cloud Computing</div><h1>Hotel Intelligence Platform</h1><div class="subtitle">Front-desk planning one, three and seven days before arrival</div><p class="meta">Group C &nbsp;·&nbsp; Section 1001 &nbsp;·&nbsp; 6 December 2026</p>'+author_data()+'<p class="site">Service URL<br><a href="'+public+'">'+public+'</a></p></section>')
pages.append(sheet("1. Problem introduction",prose("1")+figure(1,"hk-course-demo/workflow-final/04-dashboard-all-properties.png","The all-property dashboard for the corporate example. Sixteen uploaded bookings yield a mean daily room rate of €81.75. Twelve bookings qualify for the prior-evening forecast.",(202,48,1519,474))))
pages.append(sheet("2. Business analytics","".join(map(para,sections["2"][:3]))+table_with(1,"June–August 2017. Mean absolute error (MAE) in total arriving reservations per hotel-day, across 184 hotel-days at each horizon.",["Time ahead","Active test bookings","Boosted trees MAE","Logistic MAE"],validation_rows)+para(sections["2"][3])))
pages.append(sheet("3. Architecture and design",prose("3")+'''<div class="diagram"><div>Browser · Public DNS · HTTPS</div><div class="arrow">↓</div><div>Hong Kong ECS · Single-node K3s · Traefik Ingress</div><div class="arrow">↓</div><div class="grid"><span>Profile<br>/api/profile</span><span>Datasets<br>/api/datasets</span><span>Analysis<br>/api/analysis</span></div><div class="arrow">↓</div><div>MySQL · hotel_profile &nbsp;|&nbsp; hotel_datasets &nbsp;|&nbsp; hotel_analysis</div></div><div class="caption"><b>Figure 2.</b> Request path and data ownership. Analysis obtains bookings through the datasets API. Each service accesses its own database. The cluster pulls the three images from Hangzhou ACR at deployment time.</div>'''))
pages.append(sheet("4. Implementation and validation",prose("4")))
pages.append(sheet("4.1 Container deployment and database migration",figure(3,"hk-live/06-acr-running-images.png","Kubernetes reports separate images for profile, datasets and analysis. This capture records the initial deployment. Appendix B lists the image tags after the classroom updates.",(26,30,1480,700))+figure(4,"hk-live/07-mysql-recovery.png","After MySQL Pod replacement the data digests matched, all six cross-schema access checks were denied, and the replacement used the same storage claim.",(36,34,1412,436))))
pages.append(sheet("4.2 Availability under measured load",figure(5,"hk-course-demo/hpa/05-hpa-traffic-cpu-replicas.png","Completed requests per second, mean CPU relative to the Pod request, and analysis replicas on the same timeline. CPU crossed the 65% target; the ready count rose from one to three and returned to one after traffic stopped.")+table_with(2,"Observed changes in ready analysis replicas. Times are Hong Kong time on 6 December 2026.",["Time","Observed condition","Ready replicas"],[["00:00:17","First two replicas ready","2"],["00:00:47","Peak ready count","3"],["00:01:10","Generator stops sending new requests","3"],["00:06:26","First sample back at the baseline","1"],["00:06:41","Current, desired and ready counts agree","1"]])))
pages.append(sheet("5. Case study: Resort Hotel, 11 August 2017",
 para("On Friday 11 August, Resort Hotel recorded "+str(case["observed_in_ledger"])+" arriving reservations. Table 3 follows that Friday as the front desk would have seen it on three earlier evenings. At each cutoff the target stays the same: total bookings that will arrive on Friday, including bookings made after that evening.")+
 table_with(3,"Three planning evenings for the same arrival date. Each total is rounded after addition.",
            ["Planning evening","Open bookings","Expected from open bookings","Expected from later bookings","Expected total"],case_rows)+
 para("On 4 August the list already held 29 bookings. About 28 of them were expected to arrive, with another 7.6 likely from bookings yet to be made. A supervisor could provisionally plan for about 36 check-ins and identify a colleague available to help if a queue formed.")+
 para("By 8 August the expected total had fallen to about 33. The supervisor could check whether relief was still needed before committing an extra shift. On 10 August the list again held 29 bookings, but the allowance for later arrivals had fallen to 2.8. The handover would keep all 29 bookings on the list and prepare for about 31 to 32 check-ins.")+
 para("The last forecast was about 1.5 bookings above the recorded count. The ledger gives no arrival times or minutes per check-in, so the figures support a workload discussion but do not determine how many clerks to schedule. The staffing choices here illustrate how a supervisor could use the forecast.")+
 '<p class="note"><a href="'+esc(planning_url)+'">Open the 11 August case in Staff planning.</a> Figure 9 records the public replay.</p>'))
pages.append(sheet("6. Conclusions and recommendations",prose("6")+figure(6,"hk-site/20261205T145027Z/03-assistant-tools.png","A separate assistant test for City Hotel on 10 August used the previous-evening arrival_forecast tool. Staff planning uses the multi-day calculation in Table 3.")))
def ref(author,date,title,src,url):
 return '<p class="ref">'+esc(author)+' ('+esc(date)+'). '+title+'. '+esc(src)+' <a href="'+esc(url)+'">'+esc(url)+'</a></p>'
pages.append(sheet("References",ref("Antonio, N., de Almeida, A., & Nunes, L.","2019","Hotel booking demand datasets","Data in Brief, 22, 41–49.","https://doi.org/10.1016/j.dib.2018.11.126")+ref("Beijing Normal-Hong Kong Baptist University","2026","<i>BA3073 Mobile and Cloud Computing group assignment guidelines</i>","iSpace.","https://ispace.bnbu.edu.cn/mod/assign/view.php?id=393099")+ref("DeepSeek","n.d.","<i>Function calling</i>","DeepSeek API Docs.","https://api-docs.deepseek.com/guides/function_calling")+ref("Kubernetes","n.d.","<i>Horizontal Pod Autoscaling</i>","Kubernetes Documentation.","https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/")+'<p class="ref">Pedregosa, F., Varoquaux, G., Gramfort, A., Michel, V., Thirion, B., Grisel, O., Blondel, M., Prettenhofer, P., Weiss, R., Dubourg, V., Vanderplas, J., Passos, A., Cournapeau, D., Brucher, M., Perrot, M., &amp; Duchesnay, É. (2011). Scikit-learn: Machine learning in Python. <i>Journal of Machine Learning Research, 12</i>, 2825–2830. <a href="https://www.jmlr.org/papers/v12/pedregosa11a.html">https://www.jmlr.org/papers/v12/pedregosa11a.html</a></p>'))
pages.append(sheet("Appendix A. End-to-end workflow",figure(7,"hk-course-demo/workflow-final/03-import-confirmed.png","CSV import confirmed. The datasets endpoint accepted the file and created a new batch.",(214,269,1520,795))+figure(8,"hk-course-demo/workflow-final/08-reopened-same-report.png","The saved business report reopened from the report library. Its batch, figures and complete persisted response matched the saved version.",(224,261,1522,789))+'<p class="note">Classroom recording and offline HTML export accompany the evidence set. <a href="'+public+'#/reports/saved/8cb87e39c1cd4c118bd629db5caeccca">Open the saved classroom report.</a></p>'))
pages.append(sheet("Appendix B. Deployment and evidence index",'<p class="small">Hong Kong single-node K3s, Helm release hotel-arrival, revision '+str(release["helm_revision"])+'. All three application Deployments and MySQL had one ready replica, and the database claim remained bound. Appendix A records the earlier CSV and report-retrieval test. Figure 9 records the staff planner after this release. The private ACR registry is in Hangzhou.</p>'+table_with(4,"Image versions in the staff-planning release.",["Service","ACR repository","Deployed tag"],image_rows)+table_with(5,"Technical tasks and evidence locations in the deployment evidence ZIP.",["Task","Evidence"],[["1 · Containerise profile","Source Dockerfile and compose.yaml. Runtime image in Fig. 3."],["2 · ACR and Kubernetes","Fig. 3; directories 02-ACR/ and 01-ECS-Kubernetes/."],["3 · Helm and MySQL","Fig. 4; 03-Migration/ records SQLite and MySQL checks."],["4 · Other services and Ingress","Figs. 1–3 and 7–8; 06-New-CSV-and-HPA/workflow-final/."],["5 · Scaling and recovery","Fig. 5; 06-New-CSV-and-HPA/hpa/ and recovery/."],["6 · Two IPs under one name","Outside the demonstrated configuration. One Hong Kong IP."]])+figure(9,"hk-staff-planning/2017-08-11-front-desk.png","Staff planning on the public Hong Kong HTTPS site. The three forecasts and the revealed total of 30 matched the local replay for 11 August.")))
pages.append(sheet("Appendix C. Member work allocation",'<p>Each of the seven members is assigned one check, one item of evidence and equal time to explain the result in the demonstration. The table records planned work. Individual contributions still require confirmation.</p>'+tab(["Member and area","Check to perform and explain","Evidence to prepare"],[(n+" · "+area,task,evidence) for n,_,area,task,evidence in members],"allocation")))
pages.append(sheet("Appendix D. AI use and verification",'<p>The BA3073 take-home AI Learning Assistant generated the English chapter drafts from public dataset facts and measured project results. Codex assisted with planning, implementation, debugging, test automation, evidence organisation, factual corrections, citations and PDF typesetting. The course assistant also drafted the revised planning sections from the 11 August case and the three-horizon backtest. The totals were checked against the source ledger and public response. The project also used DeepSeek as a runtime tool-calling component in the hotel application.</p><p>Verification compared the saved report with its database readback, all 16 dataset rows with the uploaded CSV, the two forecast methods on the same test dates and the HPA chart with the sampled cluster metrics. The three forecasts shown by the public HTTPS endpoint for 11 August matched a replay of the source ledger. References, version identifiers, figure captions and page layout were checked separately.</p><p>The handover options in Chapter 5 are examples for discussion. They were not implemented by a hotel. Independent business interpretation and critical evaluation by the group, together with confirmation of the responsibilities in Appendix C, remain outstanding.</p>'))
css="""@page{size:A4;margin:25.4mm}
*{box-sizing:border-box}body{font-family:"Times New Roman",serif;font-size:12pt;line-height:2;margin:0;color:#151515}h1,h2{font-family:inherit;line-height:1.23;color:#171717}h2{font-size:17pt;margin:0 0 13pt}h1{font-size:29pt;margin:27pt 0 7pt}.sheet{break-before:page}.sheet:first-child{break-before:auto}p{margin:0 0 8pt;orphans:2;widows:2}p:last-child{margin-bottom:0}table{width:100%;border-collapse:collapse;font-size:11pt;line-height:1.26;break-inside:avoid;margin-bottom:12pt}thead{border-top:1.25pt solid #333;border-bottom:.75pt solid #555}tbody tr:last-child{border-bottom:.75pt solid #555}td,th{padding:4.2pt 5pt;vertical-align:top;text-align:left}td{border-bottom:.35pt solid #ddd}figure{margin:9pt 0 11pt;break-inside:avoid}figure img{width:100%;height:auto;display:block}figcaption,.caption,.tablecap{font-size:10.8pt;line-height:1.32;margin:4pt 0 8pt}.tablecap{margin-top:11pt}a{color:#233848;text-decoration:underline;overflow-wrap:anywhere}.cover .course{font-size:13pt;margin-top:20pt}.subtitle{font-size:17pt;line-height:1.3}.meta{margin:21pt 0}.roster{width:79%;font-size:12pt}.roster td,.roster th{padding:5pt 0}.site{margin-top:17pt;line-height:1.5}.diagram{margin:13pt 0 6pt;text-align:center;line-height:1.25;font-size:11pt}.diagram>div:not(.arrow){border:1px solid #666;padding:7pt}.diagram .arrow{line-height:1.1}.grid{display:flex;justify-content:space-around}.grid span{width:33%;border-right:1px solid #999}.grid span:last-child{border:0}.small{font-size:12pt}.note{font-size:11pt;line-height:1.5}.ref{padding-left:18pt;text-indent:-18pt;margin:0 0 11pt}.tasks td:first-child{width:19%}.tasks td:nth-child(2){width:23%}"""
css+=".allocation{table-layout:fixed}.allocation th:first-child{width:24%}.allocation th:nth-child(2){width:45%}.allocation th:nth-child(3){width:31%}.allocation td{padding-top:7pt;padding-bottom:7pt}"
from report_presentation_sync import revise
pages=revise(pages,work,course,case,para,sheet,figure,tab,ref)
css+="h3{font-size:12pt;margin:7pt 0 3pt;line-height:1.4}pre{font:10.5pt/1.4 Consolas,monospace;margin:0 0 8pt 8pt}code{font:9.8pt Consolas,monospace}"
body='<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Hotel Intelligence Platform | BA3073 Group C</title><style>'+css+'</style></head><body>'+''.join(pages)+'</body></html>'
html=work/"GroupC_Report_editable.html";html.write_text(body,encoding="utf-8")
pdf=course/"submission"/"GroupC_Report.pdf"
with sync_playwright() as pw:
 browser=pw.chromium.launch(channel="msedge",headless=True)
 page=browser.new_page()
 page.goto(html.as_uri(),wait_until="load")
 page.emulate_media(media="print")
 page.pdf(path=str(pdf),prefer_css_page_size=True,print_background=True,display_header_footer=True,header_template="<span></span>",footer_template='<div style="width:100%;text-align:center;font-family:Times New Roman;font-size:9pt;color:#555"><span class="pageNumber"></span></div>')
 browser.close()
print(pdf,len(pages),pdf.stat().st_size,flush=True)

