'use strict';
(() => {
  if (!document.body.dataset.localPersonal) return;
  const dlg=$('#shopping-import'), text=$('#import-text'), list=$('#import-rows'), msg=$('#import-message');
  const P=ShoppingImport, MEM='sal-shopping-import-matches-v1';
  let rows=[], generation=0, nextId=0, busy=false, cart=null;
  const say=s=>{msg.textContent=s;};
  const readMemory=()=>{try{const m=JSON.parse(local.get(MEM)||'[]');return Array.isArray(m)?m.filter(x=>Array.isArray(x)&&typeof x[0]==='string'&&(typeof x[1]==='string'||(Array.isArray(x[1])&&x[1].length>0&&x[1].length<=20&&x[1].every(k=>typeof k==='string')))).slice(-200):[];}catch{return [];}};
  // Retain only explicitly approved individual source lines and product keys, never the complete pasted list.
  // Including the original line avoids reusing a match for a different constraint or brand.
  const signature=r=>P.normalize(r.raw).toLowerCase().slice(0,500);
  const get=id=>rows.find(r=>r.id===id);
  // Only propose a mode for a short list of clear common requests; no guessed brand substitution.
  const recommended=r=>r.queries?.length>1||/^(?:קמח(?: חיטה)? לבן|שמן קנולה|בצל לבן|בצל סגול|פלפל אדום|מלפפון|מלפפונים|עגבנייה|עגבניות|גזר|בטטה|חסה עגולה)(?:$|\s)/u.test(r.query||'');
  const init=r=>({...r,id:++nextId,hits:[],hit:null,matchMode:recommended(r)?'group':'single',candidates:[],equivalent:false,mode:'units',amount:r.qty,grams:'',seq:0,status:'טרם חופש'});
  const measurement=r=>[r.measure?`${r.measure.value} ${ {g:'גרם',kg:'ק״ג',l:'ליטר',ml:'מ״ל'}[r.measure.unit]}`:'',r.packCount?`מארז ${r.packCount} יח׳`:''].filter(Boolean).join(' · ');
  function desc(h) {
    const size=[h.quantity,h.unit].filter(v=>v!=null&&v!==''&&v!=='0').join(' ');
    return [h.name,h.manufacturer,size,h.is_weighted?'נמכר לפי ק״ג':'יחידה/אריזה',h.chain,h.code].filter(Boolean).join(' · ');
  }
  function problem(r){
    if(r.matchMode==='group'){
      if(!r.candidates.length)return r.hits.length?'סמן לפחות מוצר מתאים אחד ברשימת החלופות':r.status+' — נדרשת בחירת חלופות';
      if(new Set(r.candidates.map(h=>!!h.is_weighted)).size>1)return 'הסר מוצרים ביחידת מידה שונה (ק״ג לעומת אריזה)';
      if(!r.equivalent)return 'אשר שכל החלופות עומדות בדרישה ובאותו גודל אריזה/יחידת מידה';
    }
    if(!r.hit){
      if(r.hits.length)return 'בחר מוצר מדויק, או עבור למצב חלופות ואשר מוצרים מתאימים מתוך '+r.hits.length+' הצעות';
      return r.status==='טרם חופש'?'טרם חופש — המתן לחיפוש או לחץ חפש':r.status;
    }
    try{P.item(r.hit,r.mode,r.amount,r.grams,ProduceQty);return '';}
    catch(e){return e.message;}
  }
  const blockers=()=>rows.filter(r=>r.enabled).map(r=>({r,reason:problem(r)})).filter(x=>x.reason);
  function jump(id){
    const el=list.querySelector(`[data-import-id="${id}"]`);if(!el)return;
    const r=get(id), target=el.querySelector(r.matchMode==='group'&&!r.candidates.length?(r.hits.length?'[data-field=candidate]':'[data-field=query]'):r.matchMode==='group'&&new Set(r.candidates.map(h=>!!h.is_weighted)).size>1?'[data-field=candidate]':r.matchMode==='group'&&!r.equivalent?'[data-field=equivalent]':!r.hit?(r.hits.length?'[data-field=hit]':'[data-field=query]'):r.mode==='units'&&!(Number(r.grams)>=10)?'[data-field=grams]':'[data-field=amount]');
    el.scrollIntoView({block:'center'});target?.focus({preventScroll:true});
  }
  function summary(){
    const active=rows.filter(r=>r.enabled), bad=blockers(), ready=active.length-bad.length;
    $('#import-summary').textContent=`${rows.length} שורות · ${active.length} נבחרו · ${ready} מוכנות · ${bad.length} דורשות טיפול · ${rows.length-active.length} לא ייובאו`;
    const status=$('#import-ready'), details=$('#import-blocker-details');
    status.textContent=busy?'שומר את הסל המקומי…':!active.length?'לא נבחרו פריטים. סמן לפחות שורה אחת.':bad.length?`${bad.length} פריטים חוסמים את השמירה. ${ready} מוכנים. תקן אותם או הוצא אותם במפורש מהייבוא.`:`${ready} פריטים מוכנים לשמירה. ${rows.length-active.length} לא ייובאו.`;
    details.hidden=!bad.length; if(!bad.length)details.open=false;
    $('#import-blocker-title').textContent=`הצג ${bad.length} פריטים שדורשים טיפול`;
    const entries=$('#import-blocker-list');entries.replaceChildren();
    for(const {r,reason} of bad){
      const li=document.createElement('li'), button=document.createElement('button');
      button.type='button';button.className='ghost';button.textContent=`${r.raw||r.query||'פריט ידני'} — ${reason}`;
      button.disabled=busy;button.onclick=()=>jump(r.id);li.append(button);entries.append(li);
    }
    $('#import-jump').hidden=!bad.length;$('#import-jump').disabled=busy;
    $('#import-skip-blocked').hidden=!bad.length||!ready;$('#import-skip-blocked').disabled=busy;
    $('#import-commit').disabled=busy;
  }
  $('#import-jump').onclick=()=>{const first=blockers()[0];if(first)jump(first.r.id);};
  $('#import-skip-blocked').onclick=()=>{
    if(busy)return;const bad=blockers();if(!bad.length||!rows.some(r=>r.enabled&&!problem(r)))return;
    if(!window.confirm(`${bad.length} פריטים לא תקינים יוצאו מהייבוא ולא ייכללו במחיר הסל. להמשיך?`))return;
    bad.forEach(({r})=>{r.enabled=false;});render();say('הפריטים הוצאו מהייבוא. אפשר לסמן אותם שוב לפני השמירה.');
  };
  function rowHTML(r) {
    const weighted=!!r.hit?.is_weighted, selected=r.hit?.key, group=r.matchMode==='group';
    const candidates=r.candidates.map(h=>h.key);
    const reason=problem(r);
    const alternatives=r.queries?.length>1?r.queries.map(q=>`<button type="button" class="ghost" data-import-alt="${esc(q)}">${esc(q)}</button>`).join(' '):'';
    return `<article class="import-row" data-import-id="${r.id}">
      <div class="import-row-head"><label><input type="checkbox" data-field="enabled" ${r.enabled?'checked':''}> כלול בסל</label><span class="import-category">${esc(r.category)}</span><button class="ghost" type="button" data-import-action="remove">הסר</button></div>
      <details open><summary>מקור והערות</summary><div dir="auto" class="import-original">${esc(r.raw||'פריט ידני')}</div>${measurement(r)?`<p class="sheet-note">מאפיין שזוהה: ${esc(measurement(r))}. באריזה יש לבדוק התאמה לנפח/משקל בפועל.</p>`:''}${r.warnings.map(w=>`<p class="import-warning">${esc(w)}</p>`).join('')}</details>
      <p class="sheet-note">פוענח לחיפוש: ${esc(r.query||'לא זוהה שם מוצר')} · כמות מקורית: ${esc(r.qty)}${r.measure?' · '+esc(measurement(r)):''}. ${recommended(r)?'הצעה: דרישה כללית / חלופות (ניתן לשנות).':'בדוק האם מדובר במוצר מדויק או בדרישה כללית.'}</p>
      <div class="import-search"><label>חיפוש מוצר<input type="search" data-field="query" maxlength="200" value="${esc(r.query)}" dir="auto"></label><button class="ghost" type="button" data-import-action="search">חפש</button></div>
      ${alternatives?`<div class="import-actions">חלופות לחיפוש: ${alternatives}</div>`:''}
      <p class="import-status" role="status">${esc(r.status)}</p>
      <p class="import-validation-state" role="status">${!r.enabled?'לא ייובא':reason?'דורש טיפול: '+esc(reason):group?'מוכן: '+candidates.length+' חלופות מאושרות — מוצר אחד ייבחר בכל סניף':'מוכן: מוצר מדויק נבחר'}</p>
      <label>סוג התאמה<select data-field="matchMode"><option value="single" ${!group?'selected':''}>מוצר מדויק — אותו מוצר בכל רשת</option><option value="group" ${group?'selected':''}>דרישה כללית / חלופות — מוצר מתאים בכל סניף</option></select></label>
      ${group?`<div class="import-candidates"><p class="sheet-note">סמן רק מוצרים שעומדים בדרישה (מותג אם נדרש, גודל אריזה, אחוזים ואילוצים). אין צורך שכולם יהיו מאותו מותג. הצעות החיפוש אינן התאמות מאומתות.</p>
      ${r.hits.map(h=>`<label class="import-candidate"><input type="checkbox" data-field="candidate" value="${esc(h.key)}" ${candidates.includes(h.key)?'checked':''}> <span dir="auto">${esc(desc(h))}</span></label>`).join('')||'<p>אין הצעות עדיין. שנה את החיפוש או לחץ חפש.</p>'}
      ${r.candidates.filter(h=>!r.hits.some(x=>x.key===h.key)).map(h=>`<label class="import-candidate"><input type="checkbox" data-field="candidate" value="${esc(h.key)}" checked> <span dir="auto">${esc(desc(h))} (נבחר בחיפוש קודם)</span></label>`).join('')}
      <label><input type="checkbox" data-field="equivalent" ${r.equivalent?'checked':''}> אישרתי שכל החלופות מתאימות לדרישה, וניתן להשתמש באותה כמות (או משקל) בכל אחת</label><p class="sheet-note">עד 20 מוצרים. מחיר של מוצר אחד יחושב בכל סניף; אין הבטחת מלאי. שינוי חיפוש מאפשר להוסיף חלופות נוספות.</p></div>`: `
      <label>מוצר מהקטלוג<select data-field="hit"><option value="">בחר מוצר…</option>${r.hits.map(h=>`<option value="${esc(h.key)}" ${selected===h.key?'selected':''}>${esc(desc(h))}</option>`).join('')}</select></label>`}
      ${r.hit&&!group?`<div class="import-selected" dir="auto">${esc(desc(r.hit))}</div>`:''}
      <div class="import-quantity"><label>כמות<input type="number" data-field="amount" min="0.01" max="999" step="${r.mode==='kg'?'0.001':'1'}" value="${esc(r.amount)}"></label>
      <label>יחידת מידה<select data-field="mode">${!r.hit||weighted?`<option value="units" ${r.mode==='units'?'selected':''}>יחידות (המרה למשקל)</option><option value="kg" ${r.mode==='kg'?'selected':''}>ק״ג</option>`:''}${!r.hit||!weighted?`<option value="packs" ${r.mode==='packs'?'selected':''}>יחידות / אריזות</option>`:''}</select></label>
      ${r.mode==='units'&&weighted?`<label>גרם ליחידה<input type="number" data-field="grams" min="10" max="20000" step="1" value="${esc(r.grams)}" placeholder="משקל משוער"></label>`:''}</div>
      <p class="import-validation" role="status"></p></article>`;
  }
  function validate(r){
    const el=list.querySelector(`[data-import-id="${r.id}"] .import-validation`);if(!el)return;
    const state=el.closest('.import-row').querySelector('.import-validation-state'),reason=problem(r);state.textContent=!r.enabled?'לא ייובא':reason?'דורש טיפול: '+reason:r.matchMode==='group'?'מוכן: '+r.candidates.length+' חלופות מאושרות — מוצר אחד ייבחר בכל סניף':'מוכן: מוצר מדויק נבחר';state.classList.toggle('import-warning',r.enabled&&!!reason);
    try{const it=P.item(r.hit,r.mode,r.amount,r.grams,ProduceQty);el.textContent=r.hit.is_weighted?`משקל לסל: ${it.unit_count?'≈ ':''}${it.qty} ק״ג`:`כמות לסל: ${it.qty} אריזות/יחידות`;el.classList.remove('import-warning');}
    catch(e){el.textContent=r.enabled?e.message:'';el.classList.toggle('import-warning',r.enabled);}
  }
  function render(){list.innerHTML=rows.map(rowHTML).join('');rows.forEach(validate);summary();}
  function redraw(r){const el=list.querySelector(`[data-import-id="${r.id}"]`);if(el){el.outerHTML=rowHTML(r);validate(r);}summary();}
  function selectHit(r,h){r.hit=h||null;Object.assign(r,P.suggestion(r,h,ProduceQty));}
  async function search(r, auto=false, gen=generation){
    if(busy||!dlg.open||!rows.includes(r)||gen!==generation)return;
    const qs=(auto?r.queries:[r.query]).map(q=>String(q).trim().slice(0,200)).filter(Boolean).slice(0,3);
    if(!qs.length){r.status='הזן שם מוצר לחיפוש';redraw(r);return;}
    const seq=++r.seq;
    r.hits=[];if(r.matchMode!=='group')selectHit(r,null);r.status='מחפש בקטלוג המקומי…';redraw(r);
    const current=()=>gen===generation&&seq===r.seq&&dlg.open&&rows.includes(r);
    try{
      const hits=new Map();
      for(const q of qs){const got=await api('/api/search?q='+encodeURIComponent(q)+'&limit=50&all_codes=true',{quiet:true});if(!current())return;for(const h of got)if(!hits.has(h.key))hits.set(h.key,h);}
      if(!current())return;r.hits=[...hits.values()];r.status=r.hits.length?`${r.hits.length} הצעות מהקטלוג — בדוק התאמה לדרישה`:(r.candidates.length?'לא נמצאו הצעות נוספות — החלופות שסימנת נשמרו':'לא נמצאו מוצרים — שנה את החיפוש או בטל סימון');
      if(auto){
        const remembered=new Map(readMemory()).get(signature(r));
        if(Array.isArray(remembered)){
          r.matchMode='group';r.candidates=remembered.map(k=>hits.get(k)).filter(Boolean);r.equivalent=false;
          selectHit(r,r.candidates[0]);r.status=r.candidates.length===remembered.length?'חלופות שאישרת בעבר — אשר שוב את התאמתן':'חלק מהחלופות השמורות לא נמצאו בחיפוש הנוכחי — בדוק והוסף לפי הצורך';
        }else if(hits.has(remembered)){r.matchMode='single';selectHit(r,hits.get(remembered));r.status='התאמה שאישרת בעבר — בדוק שוב לפני הייבוא';}
      }
    }catch{if(!current())return;r.status='החיפוש נכשל. ניתן לנסות שוב.';}
    if(current())redraw(r);
  }
  async function autoSearch(gen){
    const work=rows.filter(r=>r.enabled&&r.query);let i=0;
    // Bounded concurrency; no polling, downloads or external queries.
    await Promise.all(Array.from({length:Math.min(3,work.length)},async()=>{while(gen===generation&&dlg.open&&i<work.length){const r=work[i++];if(r.seq===0&&r.enabled)await search(r,true,gen);}}));
  }
  $('#import-entry').hidden=false;
  $('#import-open').onclick=async()=>{
    if(busy||dlg.open)return;
    if(!S.cartsLoaded){toast('הסל עדיין נטען');return;}
    await flushCartSave();if(dlg.open)return;cart=S.cart;rows=[];text.value='';say('');$('#import-input').hidden=false;$('#import-review').hidden=true;
    for(const id of ['import-replace','import-merge','import-remember'])$('#'+id).checked=false;
    openSheet(dlg);text.focus();
  };
  $('#import-close').onclick=()=>{if(!busy)closeSheet(dlg);};
  dlg.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
  dlg.addEventListener('close',()=>{generation++;rows=[];cart=null;text.value='';list.textContent='';say('');});
  $('#import-parse').onclick=()=>{
    try{rows=P.parse(text.value).map(init);if(!rows.length)throw new Error('לא נמצאו פריטי קנייה');}
    catch(e){say(e.message);return;}
    say('');$('#import-input').hidden=true;$('#import-review').hidden=false;render();autoSearch(++generation);
  };
  $('#import-back').onclick=()=>{generation++;$('#import-review').hidden=true;$('#import-input').hidden=false;say('חזרה לטקסט. פענוח מחדש יחליף את העריכות במסך האישור.');};
  $('#import-add').onclick=()=>{const r=init(P.parseLine(''));rows.push(r);if(rows.length>P.MAX_ROWS){rows.pop();say('עד 400 פריטים');return;}list.insertAdjacentHTML('beforeend',rowHTML(r));validate(r);summary();list.lastElementChild.querySelector('[data-field=query]').focus();};
  $('#import-uncheck').onclick=()=>{rows.forEach(r=>{r.enabled=false;});render();};
  $('#import-forget').onclick=()=>{local.set(MEM,'[]');say('ההתאמות השמורות נמחקו.');};
  list.addEventListener('input',e=>{
    const r=get(+e.target.closest('[data-import-id]')?.dataset.importId), f=e.target.dataset.field;if(!r||!f)return;
    if(['amount','grams'].includes(f)){r[f]=e.target.value;validate(r);summary();}
    if(f==='query'){r.query=e.target.value;r.seq++;r.status='החיפוש השתנה — לחץ חפש';if(r.matchMode!=='group')r.hit=null;r.hits=[];const el=e.target.closest('.import-row');const picker=el.querySelector('[data-field=hit]');if(picker)picker.innerHTML='<option value="">בחר מוצר…</option>';el.querySelector('.import-selected')?.remove();el.querySelector('.import-status').textContent=r.status;validate(r);summary();}
  });
  list.addEventListener('change',e=>{
    const r=get(+e.target.closest('[data-import-id]')?.dataset.importId), f=e.target.dataset.field;if(!r||!f)return;
    if(f==='enabled'){r.enabled=e.target.checked;validate(r);summary();if(r.enabled&&r.seq===0&&r.query)search(r);}
    if(f==='matchMode'){
      r.matchMode=e.target.value;r.equivalent=false;r.candidates=[];selectHit(r,null);redraw(r);
    }
    if(f==='candidate'){
      const h=[...r.hits,...r.candidates].find(x=>x.key===e.target.value);if(!h)return;
      if(e.target.checked&&r.candidates.length>=20){say('עד 20 חלופות לכל דרישה');redraw(r);return;}
      const previous=r.candidates[0];r.candidates=e.target.checked?[...r.candidates,h]:r.candidates.filter(x=>x.key!==h.key);
      r.equivalent=false;if(previous!==r.candidates[0])selectHit(r,r.candidates[0]);redraw(r);
    }
    if(f==='equivalent'){r.equivalent=e.target.checked;validate(r);summary();}
    if(f==='hit'){selectHit(r,r.hits.find(h=>h.key===e.target.value));redraw(r);}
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
    if(b.dataset.importAction==='search')search(r);
    if(b.dataset.importAction==='remove'){r.enabled=false;redraw(r);say('השורה לא תיכלל בסל. אפשר לסמן אותה מחדש.');}
  });
  list.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.dataset.field==='query'){e.preventDefault();const r=get(+e.target.closest('[data-import-id]').dataset.importId);if(r)search(r);}});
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
      const added=selected.map(r=>{
        const it=P.item(r.hit,r.mode,r.amount,r.grams,ProduceQty);
        if(r.matchMode==='group'){it.candidate_keys=r.candidates.map(h=>h.key);it.name=r.raw||r.query;}
        return it;
      });
      const replace=$('#import-replace').checked;
      items=P.merge(replace?[]:cart.items,added,$('#import-merge').checked,ProduceQty);
      const skipped=rows.length-selected.length;
      // A clear second confirmation for destructive replacement or partial imports.
      if((skipped||replace)&&!window.confirm(`${replace?'החלפת תוכן הסל הקיים. ':''}${skipped?`${skipped} שורות לא ייכללו בסל. `:''}להמשיך?`))return;
    }catch(e){say(e.message);return;}
    busy=true;generation++;summary();say('שומר את הסל המקומי…');
    // Prevent changes to selections while the atomic cart write is in flight.
    const controls=[...dlg.querySelectorAll('button,input,select,textarea')].filter(e=>!e.disabled);controls.forEach(e=>e.disabled=true);
    try{
      await flushCartSave();if(S.cart!==cart)throw new Error('cart changed');
      const body={name:cart.name,items};
      const saved=await api(cart.id?`/api/carts/${cart.id}`:'/api/carts',{method:cart.id?'PUT':'POST',body});
      S.cart={id:saved.id,name:saved.name,items:saved.items};local.set('cart',saved.id);
      for(const r of selected){const h=r.hit;S.meta[h.key]={...S.meta[h.key],name:h.name,manufacturer:h.manufacturer,is_weighted:!!h.is_weighted,min:h.min_price,max:h.max_price,stores:h.store_count,img:h.img||S.meta[h.key]?.img};}
      if($('#import-remember').checked){const memory=new Map(readMemory());for(const r of selected){const k=signature(r);if(k){memory.delete(k);memory.set(k,r.matchMode==='group'?r.candidates.map(h=>h.key):r.hit.key);}}local.set(MEM,JSON.stringify([...memory].slice(-200)));}
      S.result=null;S.pin=null;S.sel=null;S.trend=null;renderBasket();loadCarts();compareNow();
      closeSheet(dlg);toast(`יובאו ${selected.length} שורות לסל`,null,null,'success');
    }catch(e){say('שמירת הסל נכשלה: '+(e.detail||'בדוק את החיבור המקומי ונסה שוב. הייבוא נשאר פתוח.'));}
    finally{busy=false;controls.forEach(e=>e.disabled=false);summary();}
  };
})();
