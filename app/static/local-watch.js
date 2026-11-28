'use strict';
// Personal price watch is local, and uses the existing catalogue/history rather than
// downloading or materialising another copy of the public price board.
(() => {
  if (!document.body.dataset.localPersonal) return;
  const dlg = $('#local-watch'), list = $('#watch-list'), msg = $('#watch-message'), results = $('#watch-results');
  let epoch = 0, searchSeq = 0, busy = false;
  const say = s => { msg.textContent = s; };
  const amount = v => v == null ? '—' : money(v);
  const dateLabel = d => `${String(d).slice(6,8)}.${String(d).slice(4,6)}.${String(d).slice(0,4)}`;
  function itemHtml(p) {
    const target = p.target != null ? String(p.target) : '';
    const hit = p.near && p.target != null && p.near.price <= p.target;
    return `<article class="watch-item" data-watch-key="${esc(p.key)}">
      <strong dir="auto">${esc(p.name || p.key)}</strong>
      <p class="sheet-note">${p.near ? `מחיר מדף מאומת באזור: <b>${amount(p.near.price)}</b>${p.is_weighted ? ' לק״ג' : ''} · ${esc(cn(p.near.chain))} · ${esc(p.near.km)} ק״מ` : 'אין מחיר מדף עדכני ומאומת באזור'}${hit ? ' · מחיר היעד הושג ✓' : ''}</p>
      <form class="watch-target-form"><label>מחיר יעד (₪) <input aria-label="מחיר יעד" type="number" min="0.01" max="100000" step="0.01" value="${esc(target)}" placeholder="ללא יעד"></label><button class="ghost" type="submit">שמור יעד</button></form>
      <div class="watch-actions"><button class="ghost" type="button" data-watch-history>היסטוריית מחירים</button><button class="ghost" type="button" data-watch-cart ${p.name == null ? 'disabled' : ''}>הוסף לסל</button><button class="ghost" type="button" data-watch-remove>הסר ממעקב</button></div>
      <div class="watch-history" hidden></div></article>`;
  }
  async function reload() {
    const e = ++epoch;
    try {
      const data = await api('/api/personal/watch');
      if (e !== epoch || !dlg.open) return;
      $('#watch-scope').textContent = data.has_location ? `מחיר מדף נוכחי: ${data.scope==='polygon' ? 'סניפים באזור המותאם' : `סניפים ברדיוס ${data.radius} ק״מ מנקודת המוצא (לא מסלול)`}. ${data.items.length}/${data.limit} מוצרים במעקב.` : 'בחר נקודת מוצא בהגדרות כדי לקבל מחיר באזור שלך.';
      list.innerHTML = data.items.map(itemHtml).join('') || '<p>אין עדיין מוצרים במעקב. חפש מוצר או הוסף אותו מכרטיס המוצר.</p>';
      for (const p of data.items) if(p.name != null) S.hits[p.key] = {...S.hits[p.key], ...p};
    } catch { if (e === epoch) say('לא ניתן לטעון את רשימת המעקב.'); }
  }
  function open() {
    if (dlg.open) return;
    say(''); results.textContent = ''; $('#watch-query').value = ''; openSheet(dlg); reload();
  }
  window.openLocalWatch = open;
  document.addEventListener('sal-local-update-finished', () => { if (dlg.open) reload(); });
  $('.pw-tag').addEventListener('click', e => { e.preventDefault(); open(); });
  $('#watch-close').onclick = () => closeSheet(dlg);
  dlg.addEventListener('close', () => { epoch++; searchSeq++; if(location.hash === '#/watch') history.replaceState(null,'', '#/'); });
  async function save(key, target, hasTarget=false) {
    if (busy) return;
    busy = true;
    try {
      await api('/api/personal/watch', {method:'PUT', body:hasTarget ? {key,target} : {key}});
      if (dlg.open) { await reload(); say(hasTarget ? 'מחיר היעד נשמר' : 'המוצר נוסף למעקב'); }
      else toast('המוצר נוסף למעקב מחירים');
    } catch { if(dlg.open) say('השמירה נכשלה. בדוק את מחיר היעד או את מגבלת 100 המוצרים.'); else toast('לא ניתן להוסיף למעקב',null,null,'error'); }
    finally {busy=false;}
  }
  document.addEventListener('click', e => { const b=e.target.closest('[data-watch-add]'); if(b) {e.preventDefault(); save(b.dataset.watchAdd); } });
  $('#watch-search').onsubmit = async e => {
    e.preventDefault(); const q=$('#watch-query').value.trim(), seq=++searchSeq; if(!q)return;
    results.textContent='מחפש במאגר המקומי…';
    try {
      const rows=await api('/api/search?q='+encodeURIComponent(q)+'&limit=20');
      if(seq!==searchSeq || !dlg.open)return;
      results.innerHTML=rows.map(p=>`<div class="watch-search-row"><span dir="auto">${esc(p.name)} · ${esc(p.code)}</span><button type="button" class="ghost" data-watch-add="${esc(p.key)}">+ הוסף למעקב</button></div>`).join('') || '<p>לא נמצאו מוצרים</p>';
    } catch {if(seq===searchSeq)results.textContent='החיפוש נכשל';}
  };
  list.addEventListener('submit', e => {
    const f=e.target.closest('.watch-target-form'); if(!f)return; e.preventDefault();
    const raw=f.querySelector('input').value; save(f.closest('[data-watch-key]').dataset.watchKey, raw===''?null:Number(raw),true);
  });
  // Plot recorded changes only; no interpolation across missed updates, no invented daily samples.
  function historyHtml(h) {
    const chains=h.chains||[];
    if(!chains.some(c=>c.points.length))return '<p>עדיין אין היסטוריית מחירים זמינה למוצר.</p>';
    return `<p class="sheet-note">מחירי מדף היסטוריים לפי רשת (כל הסניפים שנכללו במאגר, לא רק האזור שלך). נקודות מציגות שינויי מחיר שמורים, לא מדידה בכל יום. אין כאן הטבות אישיות.</p>`+chains.map(c=>{
      const pts=c.points.filter(p=>p.length>=3 && Number.isFinite(p[1]) && Number.isFinite(p[2])); if(!pts.length)return '';
      const lo=Math.min(...pts.map(p=>p[1])), hi=Math.max(...pts.map(p=>p[2])), last=pts.at(-1), prev=pts.at(-2);
      const mn=Math.min(...pts.map(p=>p[1])), mx=Math.max(...pts.map(p=>p[1]));
      const avg=pts.reduce((a,p)=>a+p[1],0)/pts.length;
      const date=d=>Date.UTC(Math.floor(d/10000),Math.floor(d/100)%100-1,d%100);
      const start=date(pts[0][0]), end=date(last[0]);
      const x=d=>24+(date(d)-start)/Math.max(end-start,86400000)*272;
      const y=v=>88-(v-lo)/Math.max(hi-lo,0.01)*66;
      const dots=pts.map(p=>`<line x1="${x(p[0])}" x2="${x(p[0])}" y1="${y(p[1])}" y2="${y(p[2])}" stroke="currentColor" opacity=".4"/><circle cx="${x(p[0])}" cy="${y(p[1])}" r="3" fill="currentColor"><title>${esc(dateLabel(p[0]))}: ${esc(amount(p[1]))}</title></circle>`).join('');
      return `<details class="personal-chain"><summary>${esc(cn(c.chain))} · ${c.ended?'הסדרה הסתיימה':'מחיר אחרון שמור: '+amount(last[1])}${!c.ended&&prev&&last[1]<prev[1]?' · ירידה לעומת השינוי הקודם':''}</summary>
        <svg class="watch-chart" viewBox="0 0 320 108" role="img" aria-label="נקודות מחירי מדף שמורים">${dots}<text x="24" y="104" font-size="9" fill="currentColor">${esc(dateLabel(pts[0][0]))}</text><text x="296" y="104" font-size="9" text-anchor="end" fill="currentColor">${esc(dateLabel(last[0]))}</text></svg>
        <p>מינימום: ${amount(mn)} · מקסימום מחיר מינימלי: ${amount(mx)} · ממוצע נקודות שינוי: ${amount(avg)}</p>
        <p class="sheet-note">טווח מחירים שנרשם: ${amount(lo)}–${amount(hi)}. ${pts.length} נקודות.</p>
        <table class="watch-table"><thead><tr><th>תאריך</th><th>מינ׳</th><th>מקס׳</th></tr></thead><tbody>${pts.slice().reverse().map(p=>`<tr><td>${esc(dateLabel(p[0]))}</td><td>${amount(p[1])}</td><td>${amount(p[2])}</td></tr>`).join('')}</tbody></table></details>`;
    }).join('');
  }
  list.addEventListener('click', async e => {
    const b=e.target.closest('button'), row=b?.closest('[data-watch-key]'); if(!row)return;
    const key=row.dataset.watchKey;
    if(b.hasAttribute('data-watch-history')) {
      const out=row.querySelector('.watch-history'); if(!out.hidden){out.hidden=true;return;}
      out.hidden=false; if(out.dataset.loaded)return;
      out.textContent='טוען היסטוריה מקומית…';
      try{out.innerHTML=historyHtml(await api('/api/history?key='+encodeURIComponent(key)));out.dataset.loaded='1';}
      catch{out.textContent='לא ניתן לטעון היסטוריה';} return;
    }
    if(b.hasAttribute('data-watch-cart')) { if(S.hits[key]?.name) {addToCart(S.hits[key]);say('נוסף לסל הנוכחי');}return; }
    if(b.hasAttribute('data-watch-remove')&&!busy){busy=true;try{await api('/api/personal/watch?key='+encodeURIComponent(key),{method:'DELETE'});await reload();say('המוצר הוסר ממעקב');}catch{say('ההסרה נכשלה');}finally{busy=false;}}
  });
})();
