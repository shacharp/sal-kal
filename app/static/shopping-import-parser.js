'use strict';
// Pure parser: no I/O. Preserve original lines; numbers in product descriptions are
// not quantities unless an explicit count syntax or recognized measurement is present.
const ShoppingImport = (() => {
  const MAX_ROWS = 400, MAX_TEXT = 60000, MAX_LINE = 500;
  const num = '(?:[0-9]+(?:[.,][0-9]+)?)';
  const weight = /(?:^|\s)(\d+(?:[.,]\d+)?)\s*(ק["״']?ג|קילו(?:גרם)?|גרמים|גרם|גר["׳']?|ג["׳']?|ליטרים|ליטר|מ["״']?ל|מל|ל)(?=$|\s|[),;])/gu;
  const countWords = /(?:^|\s)(\d+)\s*(יחידות|יח[׳']?|אריזות|חבילות|טבלאות|בקבוקים|גביעים)(?=$|\s|[),;])/u;
  const aliases = [ [/גבנ["״']?צ/g, 'גבינה צהובה'], [/תפו["״']?א/g, 'תפוח אדמה'], [/מלפלפונים/g, 'מלפפונים'], [/ביצות/g, 'ביצים'], [/נוזל כלים/g, 'נוזל כלים'], [/פול אפס/g, 'Pull Ups'] ];
  const normalize = s => String(s).normalize('NFKC').replace(/[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g,'').replace(/[\u00a0\u202f]/g,' ').replace(/\s+/g,' ').trim();
  const number = s => Number(String(s).replace(',','.'));
  function parseLine(raw, category='') {
    let text = normalize(raw).replace(/^\s*(?:[-*•]\s+|\d+[.)]\s+)/,'').trim();
    const marked = /^(?:\[[xX✓✔]\]|☑|✓|✔)\s*/u.test(text);
    text = text.replace(/^(?:\[[ xX✓✔]\]|[☐☑✓✔])\s*/u,'');
    let qty = 1, explicit = false, measure = null, packCount = null, countUnit = 'units', warnings = [];
    const dimensions = new RegExp(`${num}\\s*[xX×]\\s*${num}(?:\\s*[xX×]\\s*${num})?`, 'u');
    const hasDimensions = dimensions.test(text) && !/^(?:אשל|יוגורט|חלב|דנונה|גבינה)\s+[^%]*\d+[.,]\d+\s+[xX×]\s*\d+$/u.test(text);
    // Do not mistake 25×25 or 31x10x5.5 dimensions for counts. A trailing
    // separate multiplier (25×25 × 3) is deliberately left for manual review.
    if (hasDimensions) warnings.push('מידות או מכפלה לא חד־משמעית — בדוק כמות');
    const counts = [...text.matchAll(/(?:^|\s)[xX×]\s*(\d+)(?=$|\s|[),;])/gu)].filter(m => !/^\s*(?:גרם|גרמים|גר[׳']?|ג|ק["״']?ג|קילו|מ["״']?ל|מל|ליטר|ל)(?=$|\s|[),;])/u.test(text.slice(m.index+m[0].length)));
    if (counts.length && !hasDimensions) {
      qty = number(counts[0][1]); explicit = true;
      if(counts.length > 1) warnings.push('יותר מכמות אחת — בדוק ידנית');
      text = text.slice(0, counts[0].index) + ' ' + text.slice(counts[0].index+counts[0][0].length);
    }
    const lead = text.match(/^(\d+)\s+(?=[\p{L}])/u);
    if (lead && !explicit && !hasDimensions && !/^(?:גרמים|גרם|גר[׳']?|ג|ק["״']?ג|קילו(?:גרם)?|ליטר|מ["״']?ל|מל|ל)(?=$|\s)/u.test(text.slice(lead[0].length))) {qty=number(lead[1]); explicit=true; text=text.slice(lead[0].length);}
    const cw = text.match(countWords);
    if (cw) {
      if (explicit) {packCount=number(cw[1]);} // 60 units ×2: 2 packs, not 60 packs
      else if (/^(?:אריזות|חבילות|טבלאות|בקבוקים|גביעים)$/u.test(cw[2]) || /\s(?:יחידות|יח[׳']?)$/u.test(text) && number(cw[1]) <= 10) {
        qty=number(cw[1]); explicit=true; countUnit='packs'; text=text.replace(cw[0],' ');
      } else {packCount=number(cw[1]); warnings.push('מספר יחידות עשוי להיות גודל אריזה');}
    }
    const fraction = text.match(/(?:^|\s)(חצי|רבע)\s*(ק["״']?ג|קילו(?:גרם)?|ליטר)(?=$|\s)/u);
    const ms = [...text.matchAll(weight)];
    if(fraction && !ms.length) {
      measure={value:fraction[1]==='חצי'?.5:.25, unit:fraction[2]==='ליטר'?'l':'kg'};
      text=text.replace(fraction[0],' ');
    } else if(ms.length) {
      const m=ms[0], u=m[2];
      measure={value:number(m[1]), unit:/^(ק|קילו)/u.test(u)?'kg':/^ג/u.test(u)?'g':/^ל/u.test(u)?'l':'ml'};
      // retain other measurements in the raw text; avoid guessing their purpose
      if(ms.length>1) warnings.push('מספר משקלים/נפחים — בדוק ידנית');
      text=text.slice(0,m.index)+' '+text.slice(m.index+m[0].length);
      text=text.replace(/(?:^|\s)[xX×]\s*(?=$|\s)/gu,' ');
    }
    if(!explicit && /(?:שמינייה|שמיניה)/u.test(text)) packCount=8;
    if(!explicit && /(?:^|\s)חבילה(?:$|\s)/u.test(text)) countUnit='packs';
    if(/(?:^|\s)(?:לא|ללא|בלי|בעדיפות|עדיף|כשיש|במבצע|כמה שיותר|או)(?:$|\s)|[()/!?]/u.test(text)) warnings.push('יש חלופות, אילוצים או הערות — בדוק את המוצר');
    if(!explicit && /(?:^|\s)(?:חצי|רבע|שתיים|שניים|שלוש|לפחות)(?:$|\s)/u.test(text)) warnings.push('כמות מילולית או חלקית — בדוק כמות');
    if(!Number.isInteger(qty)||qty<1||qty>999) warnings.push('כמות מחוץ לטווח 1–999');
    // Search text is editable. Remove parenthetical comments, not the original.
    let query=text.replace(/\([^)]*\)/g,' ').replace(/\s*[-–—]\s*(?:בעדיפות|דבר איתי|כמה שיותר).*$/u,' ')
      .replace(/(?:^|\s)(?:לא|ללא|בלי)\s+[^\s]+/gu,' ').replace(/(?:^|\s)(?:חבילה|שמינייה|שמיניה)(?=$|\s)/gu,' ');
    for(const [rx,rep] of aliases) query=query.replace(rx,rep);
    query=normalize(query).replace(/^[*\s]+|[*\s]+$/g,'');
    const queries=query.split(/\s*\/\s*|\s+או\s+/u).map(normalize).filter(Boolean);
    if(!queries.length) warnings.push('לא זוהה שם לחיפוש');
    return {raw,category,query:queries[0]||'',queries,qty,explicit,measure,packCount,countUnit,warnings,enabled:!marked};
  }
  function parse(text) {
    if(typeof text!=='string'||text.length>MAX_TEXT) throw new Error('הרשימה ארוכה מדי (עד 60,000 תווים). פצל אותה.');
    const rows=[]; let category='';
    for (const raw of text.split(/\r?\n|\r/)) {
      let line=normalize(raw).replace(/^[-*•]\s+/,'').replace(/^\*\*(.*?)\*\*$/,'$1').trim();
      if(!line||/^(?:shopping list|רשימת קניות)$/iu.test(line)) continue;
      const head=line.match(/^@@@\s*(.*?)\s*@@@$/u);
      if(head){category=head[1];continue;}
      if(raw.length>MAX_LINE)throw new Error('שורה ארוכה מדי (עד 500 תווים). קצר אותה.');
      if(rows.length>=MAX_ROWS)throw new Error('עד 400 פריטים בייבוא אחד. פצל את הרשימה.');
      rows.push(parseLine(raw,category));
    }
    return rows;
  }
  const mass = m => m && ['g','kg'].includes(m.unit) ? m.value/(m.unit==='g'?1000:1) : null;
  function suggestion(row, hit, produce) {
    if(!hit)return {mode:'units',amount:row.qty,grams:''};
    if(!hit.is_weighted)return {mode:'packs',amount:row.qty,grams:''};
    const kg=mass(row.measure);
    if(kg!==null)return {mode:'kg',amount:Math.round(kg*row.qty*1000)/1000,grams:''};
    return {mode:'units',amount:row.qty,grams:produce.grams(hit)??''};
  }
  function item(hit, mode, amount, grams, produce) {
    if(!hit||typeof hit.key!=='string'||!hit.key||hit.key.length>40)throw new Error('בחר מוצר מהקטלוג');
    const q=Number(amount), g=Number(grams), out={key:hit.key,name:hit.name,qty:q};
    if(!Number.isFinite(q)||q<=0||q>999)throw new Error('כמות לא תקינה');
    if(hit.is_weighted && mode==='units') {
      if(!produce.set(out,q,g))throw new Error('הזן מספר יחידות שלם ומשקל ליחידה (10–20,000 גרם)');
    } else if(hit.is_weighted && mode==='kg') {
      if(q<.01||Math.abs(q*1000-Math.round(q*1000))>1e-6)throw new Error('משקל 0.01–999 ק״ג, עד 3 ספרות אחרי הנקודה');
      out.qty=produce.roundKg(q);
    } else if(!hit.is_weighted && mode==='packs' && Number.isInteger(q)) { /* packaged item */ }
    else throw new Error('יחידת המידה אינה מתאימה למוצר');
    return out;
  }
  // Only explicit mass metadata is used; do not infer a pack size from arbitrary digits in a name.
  function packGrams(hit) {
    if(hit.is_weighted)return 0;
    const unit=normalize(hit.unit||'').toLowerCase().replace(/["״'׳.]/g,'');
    const q=number(hit.quantity||'');
    const scale=/^(?:קג|קילו|קילוגרם|kg|kilogram|kilograms)$/u.test(unit)?1000:/^(?:ג|גר|גרם|גרמים|g|gr|gram|grams)$/u.test(unit)?1:0;
    const g=q*scale;
    return scale&&Number.isInteger(g)&&g>=1&&g<=999000?g:null;
  }
  function purchase(target, spec) {
    const kg=Number(target), g=spec.grams, need=Math.round(kg*1000);
    if(!Number.isFinite(kg)||kg<.01||kg>999||Math.abs(kg*1000-need)>1e-6)throw new Error('הזן משקל כולל תקין (0.01–999 ק״ג)');
    if(!Number.isInteger(g)||g<0||g>999000)throw new Error('הזן משקל אריזה בגרמים');
    if(g===0)return {qty:kg,grams:need,extra:0};
    const qty=spec.packs??Math.ceil(need/g), total=qty*g;
    if(!Number.isInteger(qty)||qty<1||qty>999||total<need||total>999000)throw new Error('מספר האריזות חייב לכסות את המשקל המבוקש');
    return {qty,grams:total,extra:total-need};
  }
  function merge(base, added, allow, produce) {
    const out=base.map(x=>({...x})), keys=new Map(out.map((x,i)=>[x.key,i]));
    for(const x of added) {
      const overlap=out.find(y=>(y.candidate_keys||[y.key]).some(k=>(x.candidate_keys||[x.key]).includes(k)));
      if(overlap&&(overlap.candidate_keys||x.candidate_keys))throw new Error('מוצר משותף לשתי דרישות: '+overlap.name+' / '+x.name+'. הסר כפילות או שנה את החלופות לפני השמירה.');
      if(!keys.has(x.key)){keys.set(x.key,out.length);out.push({...x});continue;}
      if(!allow)throw new Error('יש כפילויות (גם מול הסל הקיים). אשר חיבור כמויות או שנה את הבחירה.');
      const old=out[keys.get(x.key)];
      if(produce.inUnits(old)&&produce.inUnits(x)&&old.unit_grams===x.unit_grams){
        if(!produce.set(old,old.unit_count+x.unit_count,old.unit_grams))throw new Error('כמות מצטברת גדולה מדי');
      } else {produce.asKg(old);old.qty=produce.roundKg(old.qty+x.qty);if(old.qty>999)throw new Error('כמות מצטברת גדולה מדי');}
    }
    if(out.length>MAX_ROWS)throw new Error('בסל ניתן לשמור עד 400 מוצרים');
    return out;
  }
  return {parse,parseLine,suggestion,item,merge,normalize,packGrams,purchase,MAX_ROWS,MAX_TEXT};
})();
