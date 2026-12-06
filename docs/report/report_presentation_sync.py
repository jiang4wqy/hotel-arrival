"""Assemble the final edition from the course assistant's prose and project evidence."""
from pathlib import Path
from html import escape
from bs4 import BeautifulSoup
import json,re

def revise(pages, work, course, case, para, sheet, figure, tab, ref):
    draft=BeautifulSoup((work/'course-supplement.html').read_text(encoding='utf-8'),'html.parser')
    paragraphs={}
    for heading in draft.find_all('h2'):
        ps=[]
        for el in heading.find_next_siblings():
            if el.name=='h2': break
            if el.name=='p': ps.append(el.get_text(' ',strip=True))
        paragraphs[heading.get_text(strip=True)[0]]=ps
    assert set(paragraphs)==set('ABCD')
    evidence=course/'evidence'
    tool_results=json.loads((evidence/'hk-site/20261205T145027Z/verified.json').read_text(encoding='utf-8'))['assistant']
    assert tool_results[0]['tool_names']==['compare_groups'] and tool_results[1]['tool_names']==['arrival_forecast']
    assert all(x['verified'] for x in tool_results)
    assert all(x in tool_results[0]['answer'] for x in ('418','238','656'))
    text=lambda p: BeautifulSoup(p,'html.parser').get_text(' ',strip=True)
    def numbered_start(prefix): return next(i for i,p in enumerate(pages) if text(p).startswith(prefix))
    def append_at(prefix,addition):
        i=numbered_start(prefix); pages[i]=pages[i].replace('</section>',addition+'</section>')
    old=numbered_start('2. Business analytics')
    soup=BeautifulSoup(pages[old],'html.parser')
    soup.find_all('p')[-1].decompose()
    pages[old]=str(soup)
    # Proofread generated prose and label the two logged tools by their actual names.
    abrief=paragraphs['A'][0]
    abrief=abrief[abrief.index('A logistic model'):].replace('before summer','before June 2017').replace(', and the per-booking probabilities are summed.', '. The briefing adds these probabilities to estimate the next day’s workload from the open list.')
    a2='The 11 August analysis in Chapter 5 includes expected arrivals from reservations made after each cutoff. The two forecasts answer different questions: one concerns the current list, the other the full day’s workload.'
    talk=paragraphs['B'][0].replace('For the example question "How many bookings are there at each hotel?" in a 656-booking batch, the runtime assistant deepseek-flash selects a local analytical tool, which reads the current batch and filters through the application.', 'Asked to compare the hotels in a batch of 656 bookings, the DeepSeek assistant (deepseek-flash) called the local compare_groups tool with the selected batch and filters (DeepSeek, n.d.).').replace('reconciled to the uploaded 656','which sum to all 656 uploaded bookings')
    b2=paragraphs['B'][1].split(' This local test')[0].replace('asks about tomorrow on a historical batch: validation requests a specific date, without calling the provider or returning an invented forecast.', 'asked about “tomorrow” on a historical batch. The application requested a specific date before calling the provider. This prevents a past observation from being reported as tomorrow’s forecast.')
    pages.insert(old+1,sheet('2.1 Daily briefing and analytical assistant',
        '<h3>Expected arrivals from the current booking list</h3>'+para(abrief)+para(a2)+
        '<h3>Tracing an answer to the selected data</h3>'+para(talk)+para(b2)))
    # Move the assistant evidence beside the explanation.
    conc=numbered_start('6. Conclusions'); cs=BeautifulSoup(pages[conc],'html.parser'); ex=cs.find('figure').extract()
    ex.find('b').string='Figure 1a.'; ex.img['alt']='Hong Kong assistant response and tool record for the previous-evening City Hotel question.'
    ex.img['style']='max-height:155pt;object-fit:contain;object-position:left center'
    ex.find('figcaption').clear(); ex.find('figcaption').append(BeautifulSoup('<b>Figure 1a.</b> A separate City Hotel request called arrival_forecast. The tool returned 56.94 expected arrivals from 58 open bookings for 10 August 2017.','html.parser'))
    append_at('2.1 Daily briefing',str(ex))
    cl=cs.find_all('p')
    cl[1].string=cl[1].get_text().replace('This limits infrastructure costs but leaves a single point of failure. Savings were not measured.', 'One server carries the application, database and Ingress. A host or disk failure could interrupt all three services. The main costs are the ECS instance, its storage and outbound traffic. The tests did not measure an invoiced total or labour savings.')
    pages[conc]=str(cs)
    append_at('1. Problem introduction', '<p class="note"><b>Measures of success.</b> The analysis measures daily forecast error at each planning horizon. The workflow checks that all uploaded rows can be read back and that reopening a report preserves its figures.</p>')
    # Supporting figures receive letters to preserve cross-references in the original evidence set.
    ix=numbered_start('4.1 Container')
    pages.insert(ix+1,sheet('4.1.1 Registry and Kubernetes release',
        figure('4a','hk-acr/01-private-repositories.png','The Hangzhou ACR Personal Edition console lists the three private application repositories. Profile, analysis and datasets are deployed separately. The Hong Kong cluster pulls their versioned images.',(180,190,835,455))+
        figure('4b','hk-live/03-kubernetes-helm.png','Helm release and Kubernetes workload inspection during initial deployment. The later staff-planning release used revision 7 (Appendix B).') ))
    reg=numbered_start('4.1.1 Registry')
    s=BeautifulSoup(pages[reg],'html.parser')
    for im in s.find_all('img'): im['style']='max-height:185pt;object-fit:contain;object-position:left center'
    pages[reg]=str(s)
    c=numbered_start('5. Case study')
    soup=BeautifulSoup(pages[c],'html.parser'); first=soup.find('p')
    first.string='Waiting until Thursday evening leaves little time to arrange cover for Friday. This concern prompted the move to three planning evenings. Table 3 follows Resort Hotel’s bookings for Friday 11 August 2017. Each forecast includes expected arrivals from reservations still to be made. The recorded outcome was 30 arriving reservations.'
    last=soup.find_all('p')[-2]
    active=sorted(case['forecasts'],key=lambda x:-x['horizon'])
    differences=[v['total_expected']-case['observed_in_ledger'] for v in active]
    last.string=f'The estimates exceeded the recorded count by {differences[0]:.1f}, {differences[1]:.1f} and {differences[2]:.1f} bookings. A manager could keep a colleague available without committing to an extra shift. The ledger records daily totals, with no check-in times or minutes per booking. It cannot show how many clerks were needed or whether changing the rota would have reduced a queue.'
    pages[c]=str(soup)
    # Captions and original documentary evidence for report readback.
    append_at('Appendix A.', '<div class="tablecap"><b>Table A1.</b> Independent readback of the classroom report, both properties.</div>'+tab(['Read from','CSV rows','Eligible','Expected','Arrived'],[['Saved report','16','12','11.71','10'],['Reopened report','16','12','11.71','10']]))
    d0=paragraphs['D'][0].replace('replays from the submission ZIP using', 'can be reproduced from the source ZIP with').replace('Helm MySQL','Helm-managed MySQL').replace('its logical database','a separate logical database')
    deploy=sheet('Appendix B.1 Deployment and replay',
        para(d0)+'<h3>Local reproduction</h3>'+
        '<p>From the source root, set a local demo username and password as described in DEPLOY.md. With Docker Compose available (Docker, n.d.), run the commands below. Open the local site on port 8080, select a hotel, upload the classroom CSV, and reopen the saved report.</p>'+
        '<pre>docker compose config --quiet\ndocker compose up --build -d\ndocker compose ps</pre>'+
        '<h3>Hong Kong deployment</h3>'+
        '<p>Use deploy/hk/README.md for the host, ACR tags and secret prerequisites. The project chart installs the workloads, MySQL and its storage on K3s (Helm, n.d.; K3s Project Authors, 2026). On a fresh cluster, run cluster.sh from deploy/hk, then use the release script from the source root. Supply the SQLite snapshots before migration.</p>'+
        '<pre>bash deploy/hk/release.sh prepare\nbash deploy/hk/release.sh migrate\nbash deploy/hk/release.sh publish\nbash deploy/hk/release.sh status</pre>'+
        '<h3>Verification and cleanup</h3>'+
        '<p>Run <code>python tools/verify_staff_planning.py</code> to replay the three horizons. Confirm the same report ID and counts after reopening the classroom example. Before removing the release or its storage, export the final database and verify the backup. DEPLOY.md documents the cleanup sequence.</p>')
    pages.insert(numbered_start('Appendix C.'),deploy)
    appc=numbered_start('Appendix C.'); s=BeautifulSoup(pages[appc],'html.parser');s.table.insert_before(BeautifulSoup('<div class="tablecap"><b>Table C1.</b> Seven presentation and verification assignments.</div>','html.parser')); pages[appc]=str(s)
    rd=numbered_start('References'); s=BeautifulSoup(pages[rd],'html.parser')
    for candidate in [ref('Docker','n.d.','<i>Docker Compose</i>','Docker Docs.','https://docs.docker.com/compose/'),ref('Helm','n.d.','<i>Using Helm</i>','Helm Documentation.','https://helm.sh/docs/v3/intro/using_helm/'),ref('K3s Project Authors','2026','<i>K3s: Lightweight Kubernetes</i>','','https://docs.k3s.io/')]:
        s.section.append(BeautifulSoup(candidate,'html.parser').p)
    for entry in sorted(s.select('p.ref'),key=lambda x:x.get_text(' ',strip=True).casefold()): s.section.append(entry.extract())
    pages[rd]=str(s)
    fix=numbered_start('Appendix D.'); s=BeautifulSoup(pages[fix],'html.parser')
    pars=s.find_all('p')
    pars[0].string=pars[0].get_text().replace('The course assistant also drafted the revised planning sections', 'The course assistant also drafted the daily briefing, tool-use and deployment text, and the revised planning sections')
    pars[-1].string='The three planning horizons reflect a project requirement raised during design: the previous evening alone leaves too little time to arrange cover. The standby and handover decisions in Chapter 5 illustrate possible use. The project evidence records software tests and booking outcomes. Individual contributions are reported as assigned until each member confirms what they completed.'
    pages[fix]=str(s)
    # The absolute errors for the two components are measured on the same dates.
    scores=json.loads((course/'data/staff-evaluation.json').read_text(encoding='utf-8'))['horizons']
    parts=[('booked_mae','Open list','#283b42'),('pickup_mae','Later bookings','#8b6f42'),('total_mae','Full day','#71868b')]
    plot=['<svg xmlns="http://www.w3.org/2000/svg" width="600" height="194" viewBox="0 0 600 194" role="img" aria-label="Mean absolute error by source of arrivals">']
    for amount in range(6):
        y=148-amount*22
        plot.append(f'<line x1="41" x2="586" y1="{y}" y2="{y}" stroke="#dedbd4"/><text x="32" y="{y+4}" text-anchor="end" font-size="12">{amount}</text>')
    for group,horizon in enumerate((7,3,1)):
        left=72+group*183
        for j,(key,label,color) in enumerate(parts):
            value=scores[str(horizon)]['metrics']['boosted_trees'][key]; h=value*22; x=left+j*35
            plot.append(f'<rect x="{x}" y="{148-h}" width="26" height="{h}" fill="{color}"/><text x="{x+13}" y="{143-h}" text-anchor="middle" font-size="13">{value:.2f}</text>')
        plot.append(f'<text x="{left+46}" y="166" text-anchor="middle" font-size="14">{horizon} day'+('s' if horizon!=1 else '')+'</text>')
    for i,(_,label,color) in enumerate(parts):
        x=115+i*135;plot.append(f'<rect x="{x}" y="181" width="11" height="9" fill="{color}"/><text x="{x+16}" y="190" font-size="13">{label}</text>')
    plot.append('</svg>')
    append_at('6. Conclusions','<figure>'+''.join(plot)+'<figcaption><b>Figure 6.</b> Average absolute error in arriving reservations per hotel-day, June–August 2017. The later-booking estimate had the larger error at all three horizons. Errors with opposite signs can offset in the full-day total.</figcaption></figure>')
    # Preserve navigation to each figure even when the evidence takes a full page.
    numbers={'1':'1','1a':'2','2':'3','3':'4','4':'5','4a':'6','4b':'7','5':'8','6':'9','7':'10','8':'11','9':'12'}
    for i,page in enumerate(pages):
        s=BeautifulSoup(page,'html.parser')
        for cap in s.select('figcaption b, .caption b'):
            m=re.fullmatch(r'Figure (\d+[ab]?)\.',cap.get_text(strip=True))
            if m:
                num=numbers[m[1]];cap.string=f'Figure {num}.';cap.parent['id']='figure-'+num
        for node in s.find_all(string=True):
            v=str(node)
            if node.parent.name in ('b','style','script') or not any(k in v for k in ('Fig.','Figs.','Figure 9 records')): continue
            v=v.replace('Figs. 1–3 and 7–8','Figs. 1, 3–4 and 10–11')
            v=re.sub(r'Fig\. ([345])\b',lambda m:'Fig. '+numbers[m[1]],v)
            v=v.replace('Figure 9 records','Figure 12 records')
            node.replace_with(v)
        for a in s.find_all('td'):
            if 'evidence index' not in text(page) or a.parent.find_all('td')[0] is a: continue
            targets=['4','6','5','10','8']
            table=a.find_parent('table')
            if 'Evidence' not in table.thead.get_text(): continue
            tr=a.find_parent('tr'); first=tr.td.get_text(strip=True)
            if first[0] not in '12345':continue
            link=s.new_tag('a',href='#figure-'+targets[int(first[0])-1]);link.string='View figure';a.append(' ');a.append(link)
        h=s.find('h2')
        if h and h.get_text().startswith('4.1.1 Registry'): h.string='4.2 Registry and Kubernetes release'
        elif h and h.get_text().startswith('4.2 Availability'): h.string='4.3 Availability under measured load'
        pages[i]=str(s)
    return pages
