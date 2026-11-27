'use strict';
// Separate module to keep upstream edits small. Uses existing API, styles and account preferences.
(() => {
  const dlg = $('#personal-settings'), rows = $('#personal-rows'), err = $('#personal-error');
  let draft = {}, chains = [];
  const defaultRule = () => ({kind:'pct', value:0, minimum:0, cap:0, channel:'store', stack:'unknown', until:'', label:''});
  const empty = () => ({club:false, credit:false, credit_ids:[], rules:[], stack_pairs:[]});
  const opt = (value, label, selected) => `<option value="${value}"${value===selected?' selected':''}>${label}</option>`;
  const ruleHtml = (r,i) => `<div data-rule="${i}" class="personal-rule">
    <label>תיאור <input data-r="label" value="${esc(r.label)}" maxlength="100"></label>
    <label>סוג <select data-r="kind">${opt('pct','אחוזים',r.kind)}${opt('fixed','שקלים',r.kind)}</select></label>
    ${[['value','גובה ההנחה'],['minimum','מינימום קנייה (₪)'],['cap','תקרת הנחה (₪; 0 = ללא תקרה)']].map(([k,l])=>`<label>${l} <input data-r="${k}" type="number" min="0" step="0.01" value="${esc(r[k])}"></label>`).join('')}
    <label>ערוץ <select data-r="channel">${opt('store','סניף',r.channel)}${opt('delivery','אונליין',r.channel)}${opt('both','שניהם',r.channel)}</select></label>
    <label>כפל עם מבצע מוצר <select data-r="stack">${opt('unknown','לא ידוע — אפשרי בלבד',r.stack)}${opt('yes','מותר — בדקתי',r.stack)}${opt('no','אסור',r.stack)}</select></label>
    <label>עד תאריך <input data-r="until" type="date" value="${esc(r.until)}"></label>
    <button type="button" class="ghost" data-remove="${i}">מחק הטבה</button></div>`;
  function render() {
    const q = $('#personal-filter').value.trim().toLowerCase();
    rows.innerHTML = chains.map(c => {
      const p = draft[c.chain_id] || (draft[c.chain_id] = empty());
      return `<details class="personal-chain" data-chain="${esc(c.chain_id)}" ${q && !(c.name.toLowerCase().includes(q)||c.chain_id.includes(q))?'hidden':''}>
        <summary>${esc(c.name)} <small>${p.club?'מועדון ✓ ':''}${p.credit?'אשראי ✓':''}</small></summary>
        <div class="personal-rule"><label><input type="checkbox" data-p="club" ${p.club?'checked':''}> חבר מועדון רגיל</label>
        <label><input type="checkbox" data-p="credit" ${p.credit?'checked':''}> מחזיק אשראי הרשת</label>
        <label>מזהי אשראי מאומתים (ClubId, מופרדים בפסיק) <input data-p="credit_ids" value="${esc(p.credit_ids.join(','))}" placeholder="לא לנחש מזהים"></label>
        <button type="button" class="ghost" data-candidates>בדוק מזהים במאגר</button><p data-candidate-output></p>
        <label>כפל מוצר שאומת: זוגות מזהי מבצע (בסיס, אחוז נוסף), זוג אחד בכל שורה<textarea data-p="stack_pairs" rows="2" placeholder="בסיס,תוספת">${esc(p.stack_pairs.map(x=>x.join(',')).join('\n'))}</textarea></label>
        <p class="sheet-note">אימות זוג מציין שהאחוז חל על המחיר המוזל, ללא מגבלת יחידות. אסור לאשר זוג אם התנאים אינם ידועים.</p>
        </div><div data-rules>${p.rules.map(ruleHtml).join('')}</div><button class="ghost" type="button" data-add>+ הטבת אשראי ידנית</button>
      </details>`;
    }).join('');
  }
  rows.addEventListener('input', e=>{
    const el=e.target, detail=el.closest('[data-chain]'); if(!detail)return;
    const p=draft[detail.dataset.chain], key=el.dataset.p, rk=el.dataset.r;
    if(key==='club'||key==='credit')p[key]=el.checked;
    if(key==='credit_ids')p[key]=el.value.split(',').map(x=>x.trim()).filter(Boolean);
    if(key==='stack_pairs')p[key]=el.value.split('\n').filter(x=>x.trim()).map(x=>x.split(',').map(y=>y.trim()));
    if(rk){const r=p.rules[+el.closest('[data-rule]').dataset.rule];r[rk]=['value','minimum','cap'].includes(rk)?Number(el.value):el.value;}
    detail.querySelector('summary small').textContent=(p.club?'מועדון ✓ ':'')+(p.credit?'אשראי ✓':'');
  });
  rows.addEventListener('click',async e=>{
    const b=e.target.closest('button'), d=b?.closest('[data-chain]');if(!d)return;
    const p=draft[d.dataset.chain], wrap=d.querySelector('[data-rules]');
    if(b.hasAttribute('data-add')&&p.rules.length<20){p.rules.push(defaultRule());wrap.innerHTML=p.rules.map(ruleHtml).join('');}
    if(b.hasAttribute('data-remove')){p.rules.splice(+b.dataset.remove,1);wrap.innerHTML=p.rules.map(ruleHtml).join('');}
    if(b.hasAttribute('data-candidates')){
      const out=d.querySelector('[data-candidate-output]');out.textContent='טוען…';
      try{const data=await api('/api/personal/credit-candidates?chain_id='+encodeURIComponent(d.dataset.chain));out.textContent=data.length?data.map(x=>`${x.ids}: ${x.example||''}`).join('\n'):'אין מועמדים במאגר המקומי';}catch(e){out.textContent='לא ניתן לטעון מזהים';}
    }
  });
  const sourceStatus={ok:'עדכני',pending:'טרם נבדק',stale:'לא עדכני',error:'הגישה נכשלה',unrecognised:'לא זוהו תנאים בתבנית הנתמכת'};
  let sourceTimer=null;
  async function loadSources(){
    const out=$('#personal-sources');
    try{const sources=await api('/api/personal/public-benefits');
      out.innerHTML=sources.map(s=>`<div class="personal-rule"><div><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.title)}</a> · ${esc(sourceStatus[s.status]||s.status)}${s.checked? ' · '+esc(new Date(s.checked*1000).toLocaleString('he-IL')):''}</div>${(s.offers||[]).map(b=>`<p>${esc(b.label)}${b.value!=null?' — '+esc(b.value)+'%':''}. ${esc(b.reason)}</p>`).join('')}</div>`).join('');
    }catch(e){out.textContent='לא ניתן לקרוא את מצב המקורות';}
  }
  $('#personal-refresh').onclick=async()=>{
    const b=$('#personal-refresh');b.disabled=true;
    try{await api('/api/personal/public-benefits/refresh',{method:'POST',body:{}});b.textContent='בקשת רענון נשלחה';await loadSources();}
    catch(e){b.textContent='רענון לא זמין';}
    finally{setTimeout(()=>{b.disabled=false;b.textContent='רענן הטבות ציבוריות';},60000);}
  };
  dlg.addEventListener('close',()=>{clearInterval(sourceTimer);sourceTimer=null;});
  $('#personal-filter').oninput=e=>{const q=e.target.value.toLowerCase();rows.querySelectorAll('[data-chain]').forEach(d=>d.hidden=!d.textContent.toLowerCase().includes(q)&&!d.dataset.chain.includes(q));};
  $('#open-personal').onclick=async()=>{
    try{const s=await api('/api/settings');chains=s.personal_chains||[];draft=JSON.parse(JSON.stringify(s.prefs.personal||{}));
      for(const c of chains){draft[c.chain_id]={...empty(),...draft[c.chain_id]};}
      if(!chains.length){err.textContent='יש להמתין להורדת רשימת הרשתות.';}else err.textContent='';
      $('#personal-filter').value='';render();dlg.showModal();loadSources();clearInterval(sourceTimer);sourceTimer=setInterval(loadSources,5000);}catch(e){toast('לא ניתן לטעון הגדרות',null,null,'error');}
  };
  $('#personal-close').onclick=()=>dlg.close();
  $('#personal-save').onclick=async()=>{
    const b=$('#personal-save');b.disabled=true;err.textContent='';
    try{
      const saved=Object.fromEntries(Object.entries(draft).filter(([,p])=>p.club||p.credit||p.rules.length||p.stack_pairs.length));
      await api('/api/settings',{method:'PUT',body:{prefs:{personal:saved,club:false}}});
      const s=await api('/api/settings');Object.assign(S.prefs,s.prefs);applyPrefsUI();lists.clear();S.result=null;S.sel=null;S.trip=null;if(document.body.dataset.view==='basket')compareNow();else if(document.body.dataset.view==='home')dealRows();else if(document.body.dataset.view==='product' && S.product)openProduct(S.product.p.key);else if(document.body.dataset.view==='browse')openBrowse();dlg.close();
    }catch(e){err.textContent='השמירה נכשלה. בדוק מזהים, תאריכים וערכי הנחות.';}finally{b.disabled=false;}
  };
})();
