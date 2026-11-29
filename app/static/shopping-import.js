'use strict';
(() => {
  if (!document.body.dataset.localPersonal) return;
  const dlg=$('#shopping-import'), text=$('#import-text'), list=$('#import-rows'), msg=$('#import-message');
  const P=ShoppingImport, MEM='sal-shopping-import-matches-v1';
  let rows=[], generation=0, nextId=0, busy=false, cart=null, activeId=null;
  const DRAFT='sal-shopping-import-draft-v1';
  let draft=null, draftError='', session=false, opening=false;
  const draftNote=$('#import-draft-status'), discard=$('#import-discard');
  function readDraft(){
    try{const d=JSON.parse(local.get(DRAFT)||'null');
      if(d===null)return null;
      if(d.version!==1||typeof d.text!=='string'||d.text.length>P.MAX_TEXT||!d.options||typeof d.options!=='object'||!Array.isArray(d.rows)||d.rows.length>P.MAX_ROWS||!d.rows.every(r=>r&&Number.isInteger(r.id)&&Array.isArray(r.hits)&&Array.isArray(r.candidates)&&Array.isArray(r.sizes)&&Array.isArray(r.packOverrides)&&Array.isArray(r.warnings)&&Array.isArray(r.queries)&&Array.isArray(r.missing)))throw Error('invalid draft');
      return d;
    }catch{draftError='לא ניתן לקרוא את הטיוטה השמורה. אפשר למחוק אותה במפורש.';return null;}
  }
  function draftUI(){
    $('#import-open').textContent=draft||draftError?'המשך ייבוא (טיוטה)':'ייבוא רשימת קניות';
    discard.hidden=!(draft||draftError);
    draftNote.textContent=draftError||(draft?'טיוטה נשמרת אוטומטית במכשיר זה. אפשר לסגור ולחזור בכל עת.':'הטיוטה תישמר אוטומטית לאחר הזנת רשימה.');
    draftNote.classList.toggle('import-warning',!!draftError);
  }
  function saveDraft(){
    if(!session||!cart)return;
    if(!text.value.trim()&&!rows.length&&!draft)return;
    // Copy the complete editable state, including unapproved selections and Map fields.
    // No cart contents, network requests or additional external storage.
    try{
      const snapshot={version:1,cartId:cart.id??null,cartName:cart.name,text:text.value,
        review:!$('#import-review').hidden,activeId,scroll:dlg.open?dlg.scrollTop:(draft?.scroll||0),
        options:Object.fromEntries(['import-replace','import-merge','import-remember'].map(id=>[id,$('#'+id).checked])),
        rows:rows.map(r=>({...r,sizes:[...r.sizes],packOverrides:[...r.packOverrides]}))};
      const raw=JSON.stringify(snapshot);draft=JSON.parse(raw);
      local.set(DRAFT,raw);
      if(local.get(DRAFT)!==raw)throw Error('storage unavailable');
      draftError='';
    }catch{draftError='לא ניתן לשמור טיוטה בדפדפן — השינויים נשמרים בזיכרון החלון בלבד. אל תרענן או תסגור את הדפדפן.';}
    draftUI();
  }
  function clearDraft(){
    draft=null;draftError='';
    try{local.set(DRAFT,'null');if(local.get(DRAFT)!=='null')throw Error('storage unavailable');}
    catch{draftError='לא ניתן למחוק את הטיוטה מהאחסון המקומי. בדוק את הגדרות הדפדפן.';}
    draftUI();
  }
  draft=readDraft();draftUI();

  const say=s=>{msg.textContent=s;};
  const keyList=v=>Array.isArray(v)&&v.length>0&&v.length<=20&&v.every(k=>typeof k==='string');
  const readMemory=()=>{try{const m=JSON.parse(local.get(MEM)||'[]');return Array.isArray(m)?m.filter(x=>Array.isArray(x)&&typeof x[0]==='string'&&(typeof x[1]==='string'||keyList(x[1])||(x[1]&&keyList(x[1].keys)&&x[1].sizes&&typeof x[1].sizes==='object'&&Number.isFinite(x[1].kgPerCount)&&x[1].kgPerCount>0))).slice(-200):[];}catch{return [];}};
  // Retain only explicitly approved individual source lines and product keys, never the complete pasted list.
  // Including the original line avoids reusing a match for a different constraint or brand.
  const signature=r=>{
    let raw=P.normalize(r.raw).toLowerCase();
    // Strip only unambiguous purchase counts; preserve sizes, package counts and constraints.
    const parsed=P.parseLine(raw);
    if(parsed.explicit&&!parsed.warnings.some(w=>w.includes('מידות')||w.includes('יותר מכמות'))){
      const tail=/\s+[x×]\s*\d+\s*$/u;
      if(tail.test(raw))raw=raw.replace(tail,'');
      else if(!/[x×]\s*\d+/u.test(raw))raw=raw.replace(/^\d+\s+(?=[\p{L}])/u,'');
    }
    return P.normalize(raw).slice(0,500);
  };
  const rememberedFor=r=>{
    const m=readMemory(), exact=new Map(m).get(P.normalize(r.raw).toLowerCase().slice(0,500));
    if(exact)return exact;
    const matches=m.filter(([k])=>signature({raw:k})===signature(r)).map(([,v])=>v);
    return matches.length&&matches.every(v=>JSON.stringify(v)===JSON.stringify(matches[0]))?matches[0]:null;
  };
  function rememberRow(r){
    if(!$('#import-remember').checked||!r.enabled||!r.hit)return false;
    const k=signature(r);if(!k)return false;
    const memory=new Map(readMemory());
    for(const old of [...memory.keys()])if(signature({raw:old})===k)memory.delete(old);
    const keys=r.candidates.map(h=>h.key);
    memory.set(k,r.matchMode==='group'?(r.massMode?{keys,sizes:Object.fromEntries(r.candidates.map(h=>[h.key,specFor(r,h).grams])),kgPerCount:Number(r.targetKg)/r.qty}:keys):r.hit.key);
    try{local.set(MEM,JSON.stringify([...memory].slice(-200)));}
    catch{return false;}
    const saved=readMemory().find(([key])=>key===k);
    return !!saved&&JSON.stringify(saved[1])===JSON.stringify(memory.get(k));
  }
  const APPROVAL='נמצאה הצעה יחידה — בדוק אותה ולחץ סיים כדי לאשר';
  const MASS_APPROVAL='בדוק את החלופות והכמויות (כולל עודף אם מוצג) ולחץ סיים כדי לאשר';
  const isApproval=reason=>reason===APPROVAL||reason===MASS_APPROVAL;
  const get=id=>rows.find(r=>r.id===id);
  // Only propose a mode for a short list of clear common requests; no guessed brand substitution.
  const recommended=r=>r.queries?.length>1||/^(?:קמח(?: חיטה)? לבן|שמן קנולה|בצל לבן|בצל סגול|פלפל אדום|מלפפון|מלפפונים|עגבנייה|עגבניות|גזר|בטטה|חסה עגולה|בקר טחון|בשר בקר טחון|טחון בקר)(?:$|\s)/u.test(r.query||'');
  const init=r=>({...r,id:++nextId,hits:[],hit:null,matchMode:recommended(r)?'group':'single',massChosen:false,massMode:!!(r.measure&&['g','kg'].includes(r.measure.unit)&&!r.explicit),targetKg:r.measure&&['g','kg'].includes(r.measure.unit)?r.measure.value*r.qty/(r.measure.unit==='g'?1000:1):1,sizes:new Map(),packOverrides:new Map(),candidates:[],equivalent:false,mode:'units',amount:r.qty,grams:'',seq:0,filter:'',pending:!!(r.enabled&&r.query),missing:[],suggested:false,rememberedNow:false,status:'טרם חופש'});
  const measurement=r=>[r.measure?`${r.measure.value} ${ {g:'גרם',kg:'ק״ג',l:'ליטר',ml:'מ״ל'}[r.measure.unit]}`:'',r.packCount?`מארז ${r.packCount} יח׳`:''].filter(Boolean).join(' · ');
  function desc(h) {
    const size=[h.quantity,h.unit].filter(v=>v!=null&&v!==''&&v!=='0').join(' ');
    return [h.name,h.manufacturer,size,h.is_weighted?'נמכר לפי ק״ג':'יחידה/אריזה',h.chain,h.code].filter(Boolean).join(' · ');
  }
  const specFor=(r,h)=>({grams:h.is_weighted?0:r.sizes.has(h.key)?Number(r.sizes.get(h.key)||NaN):P.packGrams(h),...(!h.is_weighted&&r.packOverrides.get(h.key)?{packs:Number(r.packOverrides.get(h.key))}:{})});
  function massProblem(r){
    for(const h of r.candidates){try{P.purchase(r.targetKg,specFor(r,h));}catch(e){return h.name+' — '+e.message;}}
    return '';
  }
  const differingSizes=r=>new Set(r.candidates.map(P.packGrams).filter(x=>x!==null)).size>1;
  function planText(r,h){try{const spec=specFor(r,h),p=P.purchase(r.targetKg,spec);return `${spec.grams?p.qty+' אריזות':p.qty+' ק״ג'} · סה״כ ${p.grams} גרם${p.extra?' · עודף '+p.extra+' גרם':''}`;}catch(e){return e.message;}}
  function planEditor(r,h){
    if(!r.massMode||!r.candidates.some(c=>c.key===h.key))return '';
    const spec=specFor(r,h);
    return `<div class="import-pack-plan" data-plan-key="${esc(h.key)}">${h.is_weighted?'<span>נמכר לפי ק״ג</span>':`<label>גרם באריזה<input type="number" data-field="packGrams" data-key="${esc(h.key)}" min="1" max="999000" step="1" value="${esc(Number.isFinite(spec.grams)?spec.grams:'')}"></label><label>מספר אריזות (ריק = אוטומטי)<input type="number" data-field="packCount" data-key="${esc(h.key)}" min="1" max="999" step="1" value="${esc(r.packOverrides.get(h.key)||'')}"></label>`}<p class="sheet-note import-plan-preview" role="status">${esc(planText(r,h))}</p></div>`;
  }
  function problem(r){
    if(r.pending)return 'החיפוש המקומי טרם הסתיים';
    if(r.missing.length)return 'חלק מהחלופות הקודמות חסרות בתוצאות — חפש שוב או אשר הסרתן';
    if(r.matchMode==='group'){
      if(!r.candidates.length)return r.hits.length?'סמן לפחות מוצר מתאים אחד ברשימת החלופות':r.status+' — נדרשת בחירת חלופות';
      if(!r.massMode&&new Set(r.candidates.map(h=>!!h.is_weighted)).size>1)return 'הסר מוצרים ביחידת מידה שונה (ק״ג לעומת אריזה)';
      if(r.massMode){const err=massProblem(r);if(err)return err;}
      if(!r.equivalent)return r.massMode?'אשר את החלופות ואת הכמויות (כולל עודף אם מוצג)':'אשר שכל החלופות עומדות בדרישה ובאותו גודל אריזה/יחידת מידה';
    }
    if(!r.hit){
      if(r.hits.length)return 'בחר מוצר מדויק, או עבור למצב חלופות ואשר מוצרים מתאימים מתוך '+r.hits.length+' הצעות';
      return r.status==='טרם חופש'?'טרם חופש — המתן לחיפוש או לחץ חפש':r.status;
    }
    try{draftItem(r);return '';}
    catch(e){return e.message;}
  }
  function draftItem(r){
    if(r.matchMode==='group'&&r.massMode){const err=massProblem(r);if(err)throw new Error(err);return {key:r.hit.key,name:r.raw||r.query,qty:Number(r.targetKg),candidate_keys:r.candidates.map(h=>h.key),candidate_plan:Object.fromEntries(r.candidates.map(h=>[h.key,specFor(r,h)]))};}
    const it=P.item(r.hit,r.mode,r.amount,r.grams,ProduceQty);
    if(r.matchMode==='group'){it.candidate_keys=r.candidates.map(h=>h.key);it.name=r.raw||r.query;}
    return it;
  }
  function reviewProblems(){
    const bad=new Map(), active=rows.filter(r=>r.enabled);
    for(const r of active){const reason=problem(r);if(reason)bad.set(r.id,reason);}
    const seen=new Map(), merge=$('#import-merge').checked;
    if(!$('#import-replace').checked)for(const it of (cart?.items||[]))for(const k of it.candidate_keys||[it.key])seen.set(k,{it,r:null});
    for(const r of active){
      if(bad.has(r.id))continue;
      const it=draftItem(r);
      for(const k of it.candidate_keys||[it.key]){
        const prev=seen.get(k);
        if(prev&&(it.candidate_keys||prev.it.candidate_keys||!merge)){
          const reason=it.candidate_keys||prev.it.candidate_keys?'מוצר משותף לדרישה אחרת — שנה חלופות או הוצא כפילות':'מוצר כפול — אשר חיבור כמויות או שנה את הבחירה';
          bad.set(r.id,reason+' ('+prev.it.name+')');
          if(prev.r)bad.set(prev.r.id,reason+' ('+it.name+')');
        }
        if(!prev)seen.set(k,{it,r});
      }
    }
    for(const r of active)if(r.suggested&&!bad.has(r.id))bad.set(r.id,r.massMode&&r.matchMode==='group'?MASS_APPROVAL:APPROVAL);
    return bad;
  }
  const blockers=()=>{const bad=reviewProblems();return rows.filter(r=>bad.has(r.id)).map(r=>({r,reason:bad.get(r.id)}));};
  function activate(id,focus=true){
    activeId=id;render();const el=list.querySelector(`[data-import-id="${id}"]`);
    if(focus)el?.scrollIntoView({block:'nearest'});
    saveDraft();
  }
  function nextRow(r){
    const i=rows.indexOf(r),rest=rows.slice(i+1).concat(rows.slice(0,i));
    const problems=reviewProblems();const next=rest.find(x=>!x.pending&&problems.has(x.id));
    if(next)activate(next.id);else{activeId=null;render();$('#import-ready').scrollIntoView({block:'nearest'});}
  }
  function jump(id){
    activate(id,false);const el=list.querySelector(`[data-import-id="${id}"]`);if(!el)return;
    const r=get(id), target=el.querySelector(r.suggested&&!problem(r)?'[data-import-action=next]':r.matchMode==='group'&&!r.candidates.length?(r.hits.length?'[data-field=candidate]':'[data-field=query]'):r.matchMode==='group'&&!r.massMode&&new Set(r.candidates.map(h=>!!h.is_weighted)).size>1?'[data-field=candidate]':r.matchMode==='group'&&!r.equivalent?'[data-field=equivalent]':!r.hit?(r.hits.length?'[data-field=hit]':'[data-field=query]'):r.massMode&&r.matchMode==='group'?'[data-field=targetKg]':r.mode==='units'&&!(Number(r.grams)>=10)?'[data-field=grams]':'[data-field=amount]');
    el.scrollIntoView({block:'center'});target?.focus({preventScroll:true});
  }
  function summary(){
    const active=rows.filter(r=>r.enabled), bad=blockers(), ready=active.length-bad.length, pending=active.filter(r=>r.pending).length, needs=bad.length-pending;
    $('#import-summary').textContent=`${rows.length} שורות · ${active.length} נבחרו · ${ready} מוכנות · ${needs} דורשות טיפול${pending?' · '+pending+' בחיפוש':''} · ${rows.length-active.length} לא ייובאו`;
    const status=$('#import-ready'), details=$('#import-blocker-details');
    status.textContent=busy?'שומר את הסל המקומי…':!active.length?'לא נבחרו פריטים. סמן לפחות שורה אחת.':bad.length?`${needs} דורשים טיפול${pending?' · '+pending+' בחיפוש':''}. ${ready} מוכנים. תקן או הוצא במפורש את הפריטים הבעייתיים.`:`${ready} פריטים מוכנים לשמירה. ${rows.length-active.length} לא ייובאו.`;
    details.hidden=!bad.length; if(!bad.length)details.open=false;
    $('#import-blocker-title').textContent=`הצג ${bad.length} פריטים שדורשים טיפול`;
    const entries=$('#import-blocker-list');entries.replaceChildren();
    for(const {r,reason} of bad){
      const li=document.createElement('li'), button=document.createElement('button');
      button.type='button';button.className='ghost';button.textContent=`${r.raw||r.query||'פריט ידני'} — ${reason}`;
      button.disabled=busy;button.onclick=()=>jump(r.id);li.append(button);entries.append(li);
    }
    $('#import-jump').hidden=!needs;$('#import-jump').disabled=busy;
    $('#import-skip-blocked').hidden=!bad.length||!ready||active.some(r=>r.pending);$('#import-skip-blocked').disabled=busy;
    let preflight='';
    if(active.length&&!bad.length){try{P.merge($('#import-replace').checked?[]:cart?.items||[],active.map(draftItem),$('#import-merge').checked,ProduceQty);}catch(e){preflight=e.message;}}
    if(preflight)status.textContent=preflight;
    $('#import-commit').disabled=busy||!active.length||!!bad.length||!!preflight;
    const byId=new Map(bad.map(x=>[x.r.id,x.reason]));
    rows.forEach(r=>validate(r,byId.get(r.id)||''));
    saveDraft();
  }
  $('#import-jump').onclick=()=>{const first=blockers().find(x=>!x.r.pending);if(first)jump(first.r.id);};
  $('#import-skip-blocked').onclick=()=>{
    if(busy||rows.some(r=>r.enabled&&r.pending))return;const bad=blockers();if(!bad.length||!rows.some(r=>r.enabled&&!problem(r)))return;
    if(!window.confirm(`${bad.length} פריטים לא תקינים יוצאו מהייבוא ולא ייכללו במחיר הסל. להמשיך?`))return;
    bad.forEach(({r})=>{r.enabled=false;});activeId=null;render();say('הפריטים הוצאו מהייבוא. אפשר לסמן אותם שוב לפני השמירה.');
  };
  function rowHTML(r) {
    const weighted=!!r.hit?.is_weighted, selected=r.hit?.key, group=r.matchMode==='group';
    const candidates=r.candidates.map(h=>h.key);
    const expanded=activeId===r.id;
    const alternatives=r.queries?.length>1?r.queries.map(q=>`<button type="button" class="ghost" data-import-alt="${esc(q)}">${esc(q)}</button>`).join(' '):'';
    return `<article class="import-row" data-import-id="${r.id}">
      <div class="import-row-head"><label><input type="checkbox" data-field="enabled" ${r.enabled?'checked':''}> כלול</label><strong dir="auto">${esc(r.raw||r.query||'פריט ידני')}</strong><span class="import-category">${esc(r.category)}</span><button class="ghost" type="button" data-import-action="toggle" aria-expanded="${expanded}">${expanded?'סגור עריכה':'ערוך'}</button></div>
      <p class="import-validation-state" role="status"></p>
      <p class="import-compact-summary" dir="auto"></p>
      <div class="import-editor" ${expanded?'':'hidden'}>
      <details><summary>מקור והערות</summary><div dir="auto" class="import-original">${esc(r.raw||'פריט ידני')}</div>${measurement(r)?`<p class="sheet-note">מאפיין שזוהה: ${esc(measurement(r))}. באריזה יש לבדוק התאמה לנפח/משקל בפועל.</p>`:''}${r.warnings.map(w=>`<p class="import-warning">${esc(w)}</p>`).join('')}</details>
      <p class="sheet-note">פוענח לחיפוש: ${esc(r.query||'לא זוהה שם מוצר')} · כמות מקורית: ${esc(r.qty)}${r.measure?' · '+esc(measurement(r)):''}. ${recommended(r)?'הצעה: דרישה כללית / חלופות (ניתן לשנות).':'בדוק האם מדובר במוצר מדויק או בדרישה כללית.'}</p>
      <div class="import-search"><label>חיפוש מוצר<input type="search" data-field="query" maxlength="200" value="${esc(r.query)}" dir="auto"></label><button class="ghost" type="button" data-import-action="search">חפש</button></div>
      ${alternatives?`<div class="import-actions">חלופות לחיפוש: ${alternatives}</div>`:''}
      <p class="import-status" role="status">${esc(r.status)}</p>
      <label>סוג התאמה<select data-field="matchMode"><option value="single" ${!group?'selected':''}>מוצר מדויק — אותו מוצר בכל רשת</option><option value="group" ${group?'selected':''}>דרישה כללית / חלופות — מוצר מתאים בכל סניף</option></select></label>
      ${group?`<label>השווה חלופות לפי<select data-field="massMode"><option value="same" ${!r.massMode?'selected':''}>אותה כמות של אריזות / יחידות</option><option value="mass" ${r.massMode?'selected':''}>משקל כולל (אריזות בגדלים שונים)</option></select></label>${r.massMode?`<label>משקל כולל מבוקש (ק״ג)<input type="number" data-field="targetKg" min="0.01" max="999" step="0.001" value="${esc(r.targetKg)}"></label><p class="sheet-note">מספר האריזות מעוגל כלפי מעלה. ניתן לשנות אותו, לתקן את המשקל או להסיר חלופה עם עודף.</p>`:''}${r.missing.length?`<p class="import-warning">${r.missing.length} חלופות שאושרו בעבר לא נמצאו. הן לא יוסרו מהזיכרון ללא אישורך.</p><button type="button" class="ghost" data-import-action="drop-missing">הסר חלופות חסרות מדרישה זו</button>`:''}<label>סנן הצעות (שם, מותג, ברקוד או גודל אריזה)<input type="search" data-field="filter" value="${esc(r.filter)}" placeholder="למשל סוגת 1 קג" maxlength="200"></label><p class="import-filter-count" role="status"></p><div class="import-candidates"><p class="sheet-note">סמן רק מוצרים שעומדים בדרישה. חלופות מסומנות נשארות מוצגות גם בעת סינון. חיפוש בקטלוג למעלה יאפשר למצוא מוצרים נוספים.</p>
      ${r.hits.map(h=>`<label class="import-candidate"><input type="checkbox" data-field="candidate" value="${esc(h.key)}" ${candidates.includes(h.key)?'checked':''}> <span dir="auto">${esc(desc(h))}</span></label>${planEditor(r,h)}`).join('')||'<p>אין הצעות עדיין. שנה את החיפוש או לחץ חפש.</p>'}
      ${r.candidates.filter(h=>!r.hits.some(x=>x.key===h.key)).map(h=>`<label class="import-candidate"><input type="checkbox" data-field="candidate" value="${esc(h.key)}" checked> <span dir="auto">${esc(desc(h))} (נבחר בחיפוש קודם)</span></label>${planEditor(r,h)}`).join('')}
      <label ${r.candidates.length===1?'hidden':''}><input type="checkbox" data-field="equivalent" ${r.equivalent?'checked':''} ${r.candidates.length<2?'disabled':''}> ${r.massMode?'אישרתי את החלופות והכמויות, לרבות עודף אם מוצג':'אישרתי שכל החלופות מתאימות לדרישה, וניתן להשתמש באותה כמות (או משקל) בכל אחת'}</label><p class="sheet-note">עד 20 מוצרים. מחיר של מוצר אחד יחושב בכל סניף; אין הבטחת מלאי. שינוי חיפוש מאפשר להוסיף חלופות נוספות.</p></div>`: `
      <label>מוצר מהקטלוג<select data-field="hit"><option value="">בחר מוצר…</option>${r.hits.map(h=>`<option value="${esc(h.key)}" ${selected===h.key?'selected':''}>${esc(desc(h))}</option>`).join('')}</select></label>`}
      ${r.hit&&!group?`<div class="import-selected" dir="auto">${esc(desc(r.hit))}</div>`:''}
      <div class="import-quantity" ${group&&r.massMode?'hidden':''}><label>כמות<input type="number" data-field="amount" min="0.01" max="999" step="${r.mode==='kg'?'0.001':'1'}" value="${esc(r.amount)}"></label>
      <label>יחידת מידה<select data-field="mode">${!r.hit||weighted?`<option value="units" ${r.mode==='units'?'selected':''}>יחידות (המרה למשקל)</option><option value="kg" ${r.mode==='kg'?'selected':''}>ק״ג</option>`:''}${!r.hit||!weighted?`<option value="packs" ${r.mode==='packs'?'selected':''}>יחידות / אריזות</option>`:''}</select></label>
      ${r.mode==='units'&&weighted?`<label>גרם ליחידה<input type="number" data-field="grams" min="10" max="20000" step="1" value="${esc(r.grams)}" placeholder="משקל משוער"></label>`:''}</div>
      <p class="import-validation" role="status"></p><div class="import-actions"><button type="button" class="primary" data-import-action="next">סיים ועבור לפריט הבא</button><button class="ghost" type="button" data-import-action="remove">אל תייבא פריט זה</button></div></div></article>`;
  }
  function filterCandidates(r,el){
    const tokens=P.normalize(r.filter||'').toLowerCase().split(/\s+/).filter(Boolean);let shown=0,total=0;
    for(const label of el.querySelectorAll('.import-candidate')){
      const selected=label.querySelector('input').checked;
      const hay=P.normalize(label.textContent).toLowerCase();
      const visible=selected||tokens.every(t=>hay.includes(t));label.hidden=!visible;total++;if(visible)shown++;
    }
    const count=el.querySelector('.import-filter-count');if(count)count.textContent=`${shown} מתוך ${total} הצעות מוצגות · ${r.candidates.length} מסומנות`;
  }
  function validate(r,reason=problem(r)){
    const el=list.querySelector(`[data-import-id="${r.id}"]`);if(!el)return;
    const state=el.querySelector('.import-validation-state'), quantity=el.querySelector('.import-validation');
    state.textContent=!r.enabled?'לא ייובא':r.pending?'… מחפש בקטלוג':reason?'✱ דורש טיפול: '+reason:r.matchMode==='group'?'✓ מוכן: '+r.candidates.length+' חלופות מאושרות':'✓ מוכן: מוצר מדויק נבחר';
    state.classList.toggle('import-warning',r.enabled&&!r.pending&&!!reason);state.classList.toggle('import-needs-fix',r.enabled&&!r.pending&&!!reason);
    let amount='';try{const it=draftItem(r);amount=it.candidate_plan?`משקל מבוקש: ${it.qty} ק״ג`:r.hit.is_weighted?`משקל לסל: ${it.unit_count?'≈ ':''}${it.qty} ק״ג`:`כמות לסל: ${it.qty} אריזות/יחידות`;quantity.textContent=amount;quantity.classList.remove('import-warning');}
    catch(e){quantity.textContent=r.enabled?e.message:'';quantity.classList.toggle('import-warning',r.enabled);}
    el.querySelector('.import-compact-summary').textContent=[r.matchMode==='group'?`${r.candidates.length} חלופות`:r.hit?.name||'',amount,r.rememberedNow?'נשמר לייבואים הבאים':''].filter(Boolean).join(' · ');
    quantity.classList.toggle('import-needs-fix',r.enabled&&!r.pending&&!!reason);
    if(r.enabled&&reason){quantity.textContent=reason;quantity.classList.add('import-warning');}
    else if(r.rememberedNow&&r.enabled){quantity.textContent+=' · ההתאמה נשמרה לייבואים הבאים';}
    el.querySelector('[data-import-action=next]').disabled=busy||(r.enabled&&!!reason&&!isApproval(reason));
    for(const panel of el.querySelectorAll('[data-plan-key]')){const h=r.candidates.find(x=>x.key===panel.dataset.planKey);if(h)panel.querySelector('.import-plan-preview').textContent=planText(r,h);}
    filterCandidates(r,el);
  }
  function render(){list.innerHTML=rows.map(rowHTML).join('');summary();}
  function redraw(r){const el=list.querySelector(`[data-import-id="${r.id}"]`);if(el)el.outerHTML=rowHTML(r);summary();}
  function selectHit(r,h){r.hit=h||null;Object.assign(r,P.suggestion(r,h,ProduceQty));}
  async function search(r, auto=false, gen=generation){
    if(busy||!dlg.open||!rows.includes(r)||gen!==generation)return;
    const qs=(auto?r.queries:[r.query]).map(q=>String(q).trim().slice(0,200)).filter(Boolean).slice(0,3);
    if(!qs.length){r.pending=false;r.status='הזן שם מוצר לחיפוש';redraw(r);return;}
    const seq=++r.seq;r.pending=true;r.autoPending=auto;
    r.rememberedNow=false;r.hits=[];if(r.matchMode!=='group'){r.suggested=false;selectHit(r,null);}r.status='מחפש בקטלוג המקומי…';redraw(r);
    const current=()=>gen===generation&&seq===r.seq&&dlg.open&&rows.includes(r);
    try{
      const hits=new Map();
      for(const q of qs){const got=await api('/api/search?q='+encodeURIComponent(q)+'&limit=50&all_codes=true',{quiet:true});if(!current())return;for(const h of got)if(!hits.has(h.key))hits.set(h.key,h);}
      if(!current())return;r.hits=[...hits.values()];r.status=r.hits.length?`${r.hits.length} הצעות מהקטלוג — בדוק התאמה לדרישה`:(r.candidates.length?'לא נמצאו הצעות נוספות — החלופות שסימנת נשמרו':'לא נמצאו מוצרים — שנה את החיפוש או בטל סימון');
      if(auto){
        const remembered=rememberedFor(r);
        if(Array.isArray(remembered)||remembered?.keys){
          const keys=Array.isArray(remembered)?remembered:remembered.keys;
          if(!Array.isArray(remembered)){r.massChosen=true;r.massMode=true;r.targetKg=Math.round(remembered.kgPerCount*r.qty*1000)/1000;for(const k of keys)if(Number.isInteger(remembered.sizes[k]))r.sizes.set(k,remembered.sizes[k]);}
          r.matchMode='group';r.candidates=keys.map(k=>hits.get(k)).filter(Boolean);r.missing=keys.filter(k=>!hits.has(k));r.equivalent=r.candidates.length===keys.length&&(r.massMode||new Set(r.candidates.map(h=>!!h.is_weighted)).size===1);
          if(!r.massMode&&differingSizes(r)){r.equivalent=false;r.suggested=true;}
          if(r.massMode&&r.candidates.some(h=>{try{return P.purchase(r.targetKg,specFor(r,h)).extra>0;}catch{return false;}}))r.suggested=true;
          selectHit(r,r.candidates[0]);r.status=r.equivalent?'חלופות שאישרת בעבר — אפשר לערוך או להוסיף':'חלק מהחלופות השמורות לא נמצאו בחיפוש הנוכחי — בדוק והוסף לפי הצורך';
        }else if(hits.has(remembered)){r.matchMode='single';selectHit(r,hits.get(remembered));r.status='התאמה שאישרת בעבר';}
        else if(!remembered&&r.hits.length===1){
          const h=r.hits[0];if(r.matchMode==='group'){r.candidates=[h];r.equivalent=true;}
          selectHit(r,h);r.suggested=true;r.status=APPROVAL;
        }
      }else if(r.matchMode==='group'&&r.missing.length){
        const recovered=r.missing.filter(k=>hits.has(k));
        r.candidates.push(...recovered.map(k=>hits.get(k)));r.missing=r.missing.filter(k=>!hits.has(k));
        if(!r.hit&&r.candidates.length)selectHit(r,r.candidates[0]);if(r.candidates.length===1)r.equivalent=true;
      }else if(!r.hit&&!r.candidates.length&&r.hits.length===1){
        const h=r.hits[0];if(r.matchMode==='group'){r.candidates=[h];r.equivalent=true;}
        selectHit(r,h);r.suggested=true;r.status=APPROVAL;
      }
    }catch{if(!current())return;r.status='החיפוש נכשל. ניתן לנסות שוב.';}
    if(current()){r.pending=false;r.autoPending=false;redraw(r);}
  }
  async function autoSearch(gen){
    const work=rows.filter(r=>r.enabled&&r.query);let i=0;
    // Bounded concurrency; no polling, downloads or external queries.
    await Promise.all(Array.from({length:Math.min(3,work.length)},async()=>{while(gen===generation&&dlg.open&&i<work.length){const r=work[i++];if(r.seq===0&&r.enabled)await search(r,true,gen);}}));
  }
  // Keep the paste step and the review step short; advanced import options stay accessible.
  $('#import-review > .sheet-note').textContent='בדוק את השורות המסומנות בכוכבית. פתח מוצר אחד לעריכה, סיים והמשך. מוצרים מוכנים אינם דורשים בחירה מחדש.';
  $('#import-summary').after($('#import-blockers'));
  const options=dlg.querySelector('.import-options'), more=document.createElement('details'), caption=document.createElement('summary');
  // Make the per-import opt-out visible before the first individual approval.
  const remember=$('#import-remember'), rememberLabel=remember.closest('label');
  rememberLabel.replaceChildren(remember,document.createTextNode(' זכור התאמות שאישרתי לייבואים הבאים (מיד בסיום כל פריט, במכשיר זה)'));
  $('#import-summary').after(rememberLabel);
  caption.textContent='אפשרויות ייבוא נוספות (החלפה, איחוד, מחיקת זיכרון)';more.append(caption);options.before(more);more.append(options);
  $('#import-entry').hidden=false;
  function resetEditor(){
    rows=[];activeId=null;nextId=0;text.value='';text.disabled=false;$('#import-parse').disabled=false;say('');list.textContent='';$('#import-input').hidden=false;$('#import-review').hidden=true;
    for(const id of ['import-replace','import-merge'])$('#'+id).checked=false;
    $('#import-remember').checked=true;dlg.scrollTop=0;
  }
  $('#import-open').onclick=async()=>{
    if(busy||opening||dlg.open)return;
    if(!S.cartsLoaded){toast('הסל עדיין נטען');return;}
    opening=true;
    try{
      await flushCartSave();if(dlg.open)return;
      cart=S.cart;resetEditor();session=true;
      if(draft){
        if((cart.id??null)!==draft.cartId||(cart.id==null&&cart.name!==draft.cartName)){
          if(!window.confirm(`הטיוטה שייכת לסל ${draft.cartName||'אחר'}. להעביר אותה לסל הנוכחי? אפשר גם לבטל ולחזור לסל המקורי.`)){session=false;cart=null;return;}
          draft.options['import-replace']=false;draft.options['import-merge']=false;
        }
        const d=draft;text.value=d.text;
        for(const id of ['import-replace','import-merge','import-remember'])$('#'+id).checked=!!d.options[id];
        rows=d.rows.map(r=>({...r,sizes:new Map(r.sizes),packOverrides:new Map(r.packOverrides)}));
        nextId=Math.max(0,...rows.map(r=>r.id));activeId=rows.some(r=>r.id===d.activeId)?d.activeId:null;
        const restart=[];
        for(const r of rows)if(r.pending){r.pending=false;if(r.enabled&&(r.seq===0||r.autoPending)){r.seq=0;r.pending=true;restart.push(r);}else{r.status='חיפוש נקטע — לחץ חפש כדי לנסות שוב';}r.autoPending=false;}
        $('#import-input').hidden=d.review;$('#import-review').hidden=!d.review;
        openSheet(dlg);if(d.review){render();dlg.scrollTop=d.scroll||0;const gen=++generation;
          // Only restart untouched automatic searches, never overwrite a manual selection.
          (async()=>{let i=0;await Promise.all(Array.from({length:Math.min(3,restart.length)},async()=>{while(gen===generation&&dlg.open&&i<restart.length){const r=restart[i++];if(r.seq===0&&r.enabled)await search(r,true,gen);}}));})();
        }else text.focus();
        say('הטיוטה הקודמת שוחזרה.');saveDraft();
      }else{openSheet(dlg);if(draftError){session=false;say('מחק את הטיוטה הפגומה לפני תחילת ייבוא חדש.');text.disabled=true;$('#import-parse').disabled=true;}else text.focus();draftUI();}
    }finally{opening=false;}
  };
  $('#import-close').onclick=()=>{if(!busy){saveDraft();closeSheet(dlg);}};
  // The shared dialog code also handles Escape/backdrop/swipe. Do not close during an API write.
  dlg.addEventListener('cancel',e=>{if(busy){e.preventDefault();e.stopImmediatePropagation();}},true);
  dlg.addEventListener('click',e=>{if(busy&&e.target===dlg){e.preventDefault();e.stopImmediatePropagation();}},true);
  dlg.addEventListener('close',()=>{if(session)saveDraft();session=false;generation++;rows=[];cart=null;activeId=null;text.value='';list.textContent='';say('');draftUI();});
  discard.onclick=()=>{if(busy||!window.confirm('למחוק את הטיוטה ואת העריכות שטרם נשמרו בסל? התאמות שאושרו לייבואים הבאים יישארו.'))return;generation++;session=false;clearDraft();resetEditor();session=true;text.focus();};
  text.addEventListener('input',saveDraft);
  dlg.addEventListener('scroll',saveDraft,{passive:true});
  window.addEventListener('pagehide',saveDraft);
  document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden')saveDraft();});
  remember.addEventListener('change',saveDraft);
  $('#import-parse').onclick=()=>{
    try{if(rows.length&&!window.confirm('פענוח מחדש יחליף את העריכות בטיוטה. להמשיך?'))return;const parsed=P.parse(text.value);if(!parsed.length)throw new Error('לא נמצאו פריטי קנייה');rows=parsed.map(init);}
    catch(e){say(e.message);return;}
    say('');activeId=null;$('#import-input').hidden=true;$('#import-review').hidden=false;render();autoSearch(++generation);
  };
  $('#import-back').onclick=()=>{generation++;$('#import-review').hidden=true;$('#import-input').hidden=false;say('חזרה לטקסט. פענוח מחדש יחליף את העריכות במסך האישור.');saveDraft();};
  $('#import-add').onclick=()=>{const r=init(P.parseLine(''));rows.push(r);if(rows.length>P.MAX_ROWS){rows.pop();say('עד 400 פריטים');return;}activate(r.id);list.lastElementChild.querySelector('[data-field=query]').focus();};
  $('#import-uncheck').onclick=()=>{rows.forEach(r=>{r.enabled=false;});render();};
  $('#import-forget').onclick=()=>{local.set(MEM,'[]');say('ההתאמות השמורות נמחקו.');};
  list.addEventListener('input',e=>{
    const r=get(+e.target.closest('[data-import-id]')?.dataset.importId), f=e.target.dataset.field;if(!r||!f)return;
    if(f==='filter'){r.filter=e.target.value;filterCandidates(r,e.target.closest('.import-row'));saveDraft();return;}
    if(['targetKg','packGrams','packCount'].includes(f)){if(f==='targetKg'){r.targetKg=e.target.value;r.packOverrides.clear();for(const input of e.target.closest('.import-row').querySelectorAll('[data-field=packCount]'))input.value='';}else if(f==='packGrams'){r.sizes.set(e.target.dataset.key,e.target.value);r.packOverrides.delete(e.target.dataset.key);const panel=e.target.closest('[data-plan-key]');panel.querySelector('[data-field=packCount]').value='';}else r.packOverrides.set(e.target.dataset.key,e.target.value);r.rememberedNow=false;r.suggested=true;validate(r);summary();return;}
    if(['amount','grams'].includes(f)){r[f]=e.target.value;validate(r);summary();}
    if(f==='query'){r.rememberedNow=false;r.query=e.target.value;r.seq++;r.pending=false;r.autoPending=false;r.status='החיפוש השתנה — לחץ חפש';if(r.matchMode!=='group'){r.hit=null;r.hits=[];}const el=e.target.closest('.import-row');const picker=el.querySelector('[data-field=hit]');if(picker)picker.innerHTML='<option value="">בחר מוצר…</option>';el.querySelector('.import-selected')?.remove();el.querySelector('.import-status').textContent=r.status;validate(r);summary();}
  });
  list.addEventListener('change',e=>{
    const r=get(+e.target.closest('[data-import-id]')?.dataset.importId), f=e.target.dataset.field;if(!r||!f)return;
    if(f==='enabled'){r.enabled=e.target.checked;validate(r);summary();if(r.enabled&&r.seq===0&&r.query)search(r,true);}
    if(f==='massMode'){if(!r.massMode&&e.target.value==='mass'&&!r.measure&&!r.massChosen){const g=P.packGrams(r.candidates[0]||{});if(g>0)r.targetKg=Math.round(g*r.qty)/1000;}r.massChosen=true;r.massMode=e.target.value==='mass';r.equivalent=r.candidates.length===1;r.suggested=true;r.rememberedNow=false;redraw(r);}
    if(f==='matchMode'){
      r.suggested=false;r.rememberedNow=false;r.matchMode=e.target.value;r.equivalent=false;r.candidates=[];r.missing=[];selectHit(r,null);redraw(r);
    }
    if(f==='candidate'){
      const h=[...r.hits,...r.candidates].find(x=>x.key===e.target.value);if(!h)return;
      if(e.target.checked&&r.candidates.length>=20){say('עד 20 חלופות לכל דרישה');redraw(r);return;}
      const previous=r.candidates[0];r.candidates=e.target.checked?[...r.candidates,h]:r.candidates.filter(x=>x.key!==h.key);
      if(!r.massChosen&&!r.massMode&&differingSizes(r)){r.massMode=true;const g=P.packGrams(r.candidates[0]);if(!r.measure&&g>0)r.targetKg=Math.round(g*r.qty)/1000;}
      r.suggested=false;r.rememberedNow=false;if(r.candidates.length===1)r.equivalent=true;else if(e.target.checked||!r.candidates.length)r.equivalent=false;if(previous!==r.candidates[0]){const same=previous&&r.candidates[0]&&!!previous.is_weighted===!!r.candidates[0].is_weighted;if(same)r.hit=r.candidates[0];else selectHit(r,r.candidates[0]);}redraw(r);
    }
    if(f==='equivalent'){r.equivalent=r.candidates.length===1||(r.candidates.length>1&&e.target.checked);r.rememberedNow=false;validate(r);summary();}
    if(f==='hit'){r.suggested=false;r.rememberedNow=false;selectHit(r,r.hits.find(h=>h.key===e.target.value));redraw(r);}
    if(f==='mode'){
      const next=e.target.value;
      if(next==='kg'&&r.mode==='units'&&Number(r.grams)>0)r.amount=ProduceQty.roundKg(Number(r.amount)*Number(r.grams)/1000);
      if(next==='units'&&r.mode==='kg'){r.amount=r.qty;r.grams=ProduceQty.grams(r.hit)??'';}
      r.mode=next;redraw(r);
    }
  });
  list.addEventListener('click',e=>{
    const b=e.target.closest('button'),r=get(+b?.closest('[data-import-id]')?.dataset.importId);if(!r)return;
    if(b.dataset.importAlt!==undefined){r.query=b.dataset.importAlt;search(r);return;}
    if(b.dataset.importAction==='toggle'){if(activeId===r.id){activeId=null;render();}else activate(r.id);}
    if(b.dataset.importAction==='next'){
      const reason=reviewProblems().get(r.id);
      if(r.enabled&&reason&&!isApproval(reason))return;
      if(r.enabled){
        r.suggested=false;
        r.rememberedNow=rememberRow(r);
        r.status=r.rememberedNow?'ההתאמה נשמרה לייבואים הבאים':'ההתאמה אושרה לייבוא הנוכחי';
      }
      nextRow(r);
      if(r.enabled)say(r.rememberedNow?'ההתאמה נשמרה לייבואים הבאים, גם לפני שמירת הסל.':$('#import-remember').checked?'ההתאמה אושרה, אך לא ניתן היה לשמור אותה בזיכרון המקומי.':'ההתאמה אושרה לייבוא הנוכחי בלבד.');
    }
    if(b.dataset.importAction==='drop-missing'){if(window.confirm('להסיר את החלופות החסרות מדרישה זו?')){r.missing=[];if(r.candidates.length===1)r.equivalent=true;redraw(r);}}
    if(b.dataset.importAction==='search'){r.filter='';search(r);}
    if(b.dataset.importAction==='remove'){r.enabled=false;nextRow(r);say('השורה לא תיכלל בסל. אפשר לסמן אותה מחדש.');}
  });
  list.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.dataset.field==='query'){e.preventDefault();const r=get(+e.target.closest('[data-import-id]').dataset.importId);if(r)search(r);}});
  for(const id of ['import-replace','import-merge'])$('#'+id).addEventListener('change',summary);
  $('#import-commit').onclick=async()=>{
    if(busy||dlg.classList.contains('closing'))return;
    if(S.cart!==cart){say('הסל השתנה. פתח את הייבוא מחדש.');return;}
    const selected=rows.filter(r=>r.enabled), bad=blockers();
    if(!selected.length||bad.length){
      summary();if(bad.length)$('#import-blocker-details').open=true;
      $('#import-ready').scrollIntoView({block:'center'});$('#import-ready').focus({preventScroll:true});return;
    }
    let items;
    try{
      const added=selected.map(draftItem);
      const replace=$('#import-replace').checked;
      items=P.merge(replace?[]:cart.items,added,$('#import-merge').checked,ProduceQty);
      const skipped=rows.length-selected.length;
      // A clear second confirmation for destructive replacement or partial imports.
      if((skipped||replace)&&!window.confirm(`${replace?'החלפת תוכן הסל הקיים. ':''}${skipped?`${skipped} שורות לא ייכללו בסל. `:''}להמשיך?`))return;
    }catch(e){say(e.message);return;}
    busy=true;dlg.dataset.preventClose='1';generation++;summary();say('שומר את הסל המקומי…');
    // Prevent changes to selections while the atomic cart write is in flight.
    const controls=[...dlg.querySelectorAll('button,input,select,textarea')].filter(e=>!e.disabled);controls.forEach(e=>e.disabled=true);
    try{
      await flushCartSave();if(S.cart!==cart)throw new Error('cart changed');
      const body={name:cart.name,items};
      const saved=await api(cart.id?`/api/carts/${cart.id}`:'/api/carts',{method:cart.id?'PUT':'POST',body});
      // Only the confirmed server write completes the draft. Later UI errors must not resurrect it.
      session=false;clearDraft();delete dlg.dataset.preventClose;
      S.cart={id:saved.id,name:saved.name,items:saved.items};local.set('cart',saved.id);
      for(const r of selected){const h=r.hit;S.meta[h.key]={...S.meta[h.key],name:h.name,manufacturer:h.manufacturer,is_weighted:!!h.is_weighted,min:h.min_price,max:h.max_price,stores:h.store_count,img:h.img||S.meta[h.key]?.img};}
      for(const r of selected)rememberRow(r);
      S.result=null;S.pin=null;S.sel=null;S.trend=null;renderBasket();loadCarts();compareNow();
      closeSheet(dlg);toast(`יובאו ${selected.length} שורות לסל`,null,null,'success');
    }catch(e){if(!session){closeSheet(dlg);toast('הסל נשמר, אך רענון התצוגה נכשל. רענן את הדף.');}else say('שמירת הסל נכשלה: '+(e.detail||'בדוק את החיבור המקומי ונסה שוב. הייבוא נשאר פתוח.'));}
    finally{busy=false;delete dlg.dataset.preventClose;controls.forEach(e=>e.disabled=false);summary();}
  };
})();
