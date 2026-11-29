'use strict';
// Local-only control strip. Polls the local server, not external services.
(() => {
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
  const t = (he,en) => document.documentElement.lang === 'en' ? en : he;
  const mb = n => n == null ? '—' : `${(n / 1e6).toLocaleString(undefined,{maximumFractionDigits:1,minimumFractionDigits:1})} MB`;
  const bar = el('aside','sal-local-control'); bar.setAttribute('aria-label','Sal-Kal local controls');
  const line = el('div','sal-local-line');
  line.tabIndex=0; line.setAttribute('role','group');
  line.setAttribute('aria-label',t('סטטוס ועדכון — רחף או העבר מיקוד כדי לראות פירוט','Status and update — hover or focus to see details'));
  const extra = el('div','sal-local-extra');
  const status = el('strong','sal-local-status','IDLE'); status.setAttribute('role','status');
  const update = el('button','sal-local-update'); update.type='button';
  const exit = el('button','sal-local-exit'); exit.type='button';
  const size = el('div','sal-local-size'); const path = el('code','sal-local-path'); path.dir='ltr';
  const downloads = el('div','sal-local-downloads');
  const downloadsLabel = el('span'); const downloadsPath = el('code'); downloadsPath.dir='ltr';
  downloads.append(downloadsLabel,downloadsPath);
  const last = el('div','sal-local-last'); const detail = el('details','sal-local-details');
  const summary = el('summary'); const rows = el('div','sal-local-rows'); detail.append(summary,rows);
  const activity=el('div','sal-local-activity');
  const outcome=el('div','sal-local-result'); const missingDetail=el('details','sal-local-missing');
  const missingSummary=el('summary'); const missingRows=el('div','sal-local-rows'); missingDetail.append(missingSummary,missingRows);
  line.append(status,update,exit,size);
  extra.append(activity,path,downloads,last,outcome,missingDetail,detail);
  bar.append(line,extra); document.body.append(bar);
  document.body.classList.add('sal-local-present');
  let pending=false, closing=false, active=false, seen=false, requestInFlight=false, previousFinished=0, wasActive=false;
  const step = {queued:['ממתין','Queued'],browser:['התקנת רכיב הורדה','Browser'],stores:['סניפים','Stores'],map:['מיקומים','Locations'],prices:['מחירים ומבצעים','Prices and offers'],index:['בניית קטלוג','Indexing'],deals:['מבצעים','Deals'],benefits:['הטבות אשראי','Credit benefits'],storage:['ניקוי אחסון','Storage cleanup']};
  async function api(url,method='GET') { const r=await fetch(url,{method,cache:'no-store'}); if(!r.ok) throw Error(r.status); return r.json(); }
  let activityState=null;
  function renderActivity() {
    activity.replaceChildren();
    if (!activityState) return;
    const s=activityState, a=s.activity||{};
    const chip=(label,value,busy=false,error=false)=>{
      const node=el('span','sal-local-activity-chip',`${label}: ${value}`);
      node.dataset.busy=String(busy); node.dataset.error=String(error);
      activity.append(node);
    };
    const quiet=t('לא פעיל','Inactive');
    chip(t('עדכון נתונים','Data update'),s.running?t('פעיל','Running'):quiet,!!s.running);
    const pending=Number(a.photo_pending)||0, photos=Number(a.photos)||0;
    chip(t('תמונות','Photos'),pending||photos?`${pending} ${t('בטיפול','pending')} · ${photos} ${t('בקשות פעילות','active requests')}`:quiet,!!(pending||photos));
    const m=document.documentElement.dataset.salMapActivity||'none';
    chip(t('מפה (לשונית זו)','Map (this tab)'),({loading:t('טוענת','Loading'),ready:t('נטענה','Loaded'),error:t('שגיאת טעינה','Load error'),none:t('לא נטענה','Not loaded')})[m]||quiet,m==='loading',m==='error');
    for(const [key,he,en] of [['routes','מסלולים','Routes'],['addresses','כתובות','Addresses'],['hours','שעות פתיחה','Store hours']]) {
      const count=Number(a[key])||0;
      chip(t(he,en),count?`${count} ${t('בקשות פעילות','active requests')}`:quiet,!!count);
    }
    activity.title=t('פעילות שירותים מוכרים בזמן אמת; לא ניטור כל תעבורת הרשת','Live known service activity; not a full network monitor');
  }
  document.addEventListener('sal-map-activity',renderActivity);
  function render(s) {
    activityState=s; renderActivity();
    seen=true; active=!!s.running;
    update.textContent=t('עדכן','Update'); exit.textContent=t('יציאה','Exit'); summary.textContent=t('פירוט קבצים ותיקיות','Files and folders');
    update.disabled=pending||active||s.closing||closing; exit.disabled=closing||s.closing;
    const p=s.progress||{}, label=step[p.step];
    status.textContent=s.closing||closing?t('סוגר…','Closing…'):active?`${t('מעדכן','UPDATING')}${label?' · '+t(...label):''}${p.total?' '+(p.done||0)+' / '+p.total:''}`:'IDLE';
    status.dataset.active=String(active);
    size.textContent=`${t('אחסון','Storage')}: ${mb(s.disk?.total)} · ${t('נתונים','Data')}: ${mb(s.disk?.used)} · ${t('פנוי','Free')}: ${mb(s.disk?.free)}`;
    path.textContent=s.disk?.root||s.folder||''; path.title=path.textContent;
    const raw=s.disk?.downloads;
    downloadsLabel.textContent=`${t('קובצי הורדה גולמיים','Raw downloads')} (${mb(raw?.bytes)}): `;
    downloadsPath.textContent=raw?.path||'—'; downloadsPath.title=downloadsPath.textContent;
    const date=s.last_run?new Date(s.last_run*1000).toLocaleString():t('טרם בוצע','Not yet');
    const coverage=s.expected_files!=null?` · ${t('קבצים שנקלטו לתאריך','Files indexed for date')} ${s.update_day}: ${s.current_files}/${s.expected_files}`:'';
    last.textContent=p.error?`${t('שגיאת עדכון','Update error')}: ${p.error}`:p.needs_area?t('בחר נקודת מוצא ואז לחץ עדכן','Choose a shopping location, then Update'):`${t('עדכון אחרון','Last update')}: ${date}${coverage}`;
    const result=s.price_result;
    outcome.textContent=result?`${t('תוצאת עדכון מחירים','Price update result')} (${result.day}): ${result.status==='complete'?t('מלא','Complete'):result.status==='partial'?t('חלקי','Partial'):t('נכשל','Failed')} · ${result.current}/${result.expected} · ${result.expected-result.current} ${t('חסרים','missing')}`:'';
    outcome.dataset.result=result?.status||'';
    const missing=result?.missing||[];
    missingDetail.hidden=!missing.length;
    missingSummary.textContent=t('פירוט קבצים חסרים — ניסיון נוסף יתמקד בחוסרים מהיום','Missing files — retry targets today’s missing files');
    missingRows.replaceChildren();
    for(const f of missing) {
      missingRows.append(el('div','',`${f.chain_name} · ${f.name||f.store}${f.city?' · '+f.city:''} · ${f.kind==='pricefull'?t('מחירים','Prices'):t('מבצעים','Offers')}`));
    }
    rows.replaceChildren();
    for(const item of [...(s.disk?.folders||[]),...(s.disk?.files||[])]) {
      const r=el('div','sal-local-file'); const name=el('code','',item.path);name.dir='ltr';r.append(name,el('span','',mb(item.bytes)));rows.append(r);
    }
    if(wasActive && !active && p.finished && p.finished!==previousFinished && !p.error && s.phase==='ready') {
      last.textContent+=' · '+t('לרענון התצוגה לחץ F5','Press F5 to refresh the view');
      document.dispatchEvent(new Event('sal-local-update-finished'));
    }
    if(p.finished)previousFinished=p.finished;
    wasActive=active;
  }
  async function tick() {
    if(requestInFlight)return; requestInFlight=true;
    try { const s=await api('/api/local/state'); if(closing && !s.closing && s.progress?.error)closing=false; render(s); }
    catch { if(seen){ activityState=null; renderActivity(); status.textContent=closing?t('החיבור נסגר — להפעלה לחץ על הסמל בשולחן העבודה','Connection closed — use the desktop shortcut to reopen'):t('אין חיבור לשרת המקומי','Local server unavailable'); update.disabled=exit.disabled=true; } }
    finally { requestInFlight=false; }
  }
  update.addEventListener('click',async()=>{
    if(pending||active||closing)return; pending=true;update.disabled=true;
    try { if(location.pathname==='/setup')sessionStorage.setItem('sal-update-setup','1'); render(await api('/api/local/start','POST')); }
    catch { last.textContent=t('לא ניתן להתחיל עדכון','Could not start update'); }
    finally { pending=false; await tick(); }
  });
  exit.addEventListener('click',async()=>{
    if(closing)return;
    if(!confirm(active?t('לעצור את העדכון ולצאת? נתונים שנשמרו יישארו.','Stop update and exit? Saved data is retained.'):t('לכבות את Sal-Kal?','Shut down Sal-Kal?')))return;
    exit.disabled=update.disabled=true;
    try { await api('/api/local/exit','POST'); closing=true;status.textContent=t('סוגר…','Closing…'); }
    catch { last.textContent=t('בקשת היציאה נכשלה','Exit request failed'); }
    await tick();
  });
  update.textContent=t('עדכן','Update');exit.textContent=t('יציאה','Exit'); update.disabled=exit.disabled=true;
  if(typeof ResizeObserver!=='undefined') {
    // Reserve only the compact row, never the expanded overlay.
    new ResizeObserver(()=>{
      const style=getComputedStyle(bar);
      const chrome=['paddingTop','paddingBottom','borderTopWidth','borderBottomWidth']
        .reduce((sum,key)=>sum+(parseFloat(style[key])||0),0);
      document.body.style.setProperty('--sal-local-control-height',`${Math.ceil(line.getBoundingClientRect().height+chrome)+16}px`);
    }).observe(line);
  }
  tick(); setInterval(tick,3000);
})();
