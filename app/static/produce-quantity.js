'use strict';
// Rough, editable shopping weights in grams, NOT measured product weights.
// Only for products the price feed identifies as sold by weight. Unknown items stay in kg.
const ProduceQty = (() => {
  const rules = [
    [/^(?:עגבני(?:ת|ה|ות) שרי|שרי)(?:\s|$)/, 15],
    [/^(?:פלפל(?:ים)? (?:חריף|חריפים)|פלפל צ'ילי|צ'ילי)(?:\s|$)/, 20],
    [/^(?:פלפל|פלפלים|גמבה)(?:\s|$)/, 180],
    [/^עגבני(?:ת|ה|ות)(?:\s|$)/, 150],
    [/^(?:מלפפון|מלפפונים)(?:\s|$)/, 120],
    [/^(?:תפוחי אדמה|תפוח אדמה|תפו"א|תפו״א)(?:\s|$)/, 170],
    [/^(?:תפוח|תפוחים)(?:\s|$)/, 180],
    [/^(?:בצל|בצלים)(?:\s|$)/, 150],
    [/^(?:גזר|גזרים)(?:\s|$)/, 90],
    [/^(?:קישוא|קישואים)(?:\s|$)/, 200],
    [/^(?:חציל|חצילים)(?:\s|$)/, 350],
    [/^(?:אבוקדו)(?:\s|$)/, 200],
    [/^(?:בננה|בננות)(?:\s|$)/, 150],
    [/^(?:תפוז|תפוזים)(?:\s|$)/, 200],
    [/^(?:לימון|לימונים)(?:\s|$)/, 110],
    [/^(?:אגס|אגסים)(?:\s|$)/, 180],
    [/^(?:בטטה|בטטות)(?:\s|$)/, 250],
    [/^(?:שום)(?:\s|$)/, 50],
    [/^(?:קיווי)(?:\s|$)/, 85],
    [/^(?:מנגו)(?:\s|$)/, 350],
    [/^(?:קלמנטינה|קלמנטינות)(?:\s|$)/, 100],
    [/^(?:אפרסק|אפרסקים|נקטרינה|נקטרינות)(?:\s|$)/, 150],
    [/^(?:שזיף|שזיפים)(?:\s|$)/, 70],
    [/^(?:רימון|רימונים)(?:\s|$)/, 300],
    [/^(?:סלק)(?:\s|$)/, 180],
    [/^(?:חסה)(?:\s|$)/, 400],
    [/^(?:כרובית)(?:\s|$)/, 800],
    [/^(?:כרוב)(?:\s|$)/, 1000],
    [/^(?:ברוקולי)(?:\s|$)/, 350],
    [/^(?:אבטיח)(?:\s|$)/, 5000],
    [/^(?:מלון|מלונים)(?:\s|$)/, 1500],
  ];
  const roundKg = q => Math.round(q * 1000) / 1000;
  const grams = h => {
    if (!h?.is_weighted) return null;
    const name = String(h.name || '').trim().replace(/^[\s*]+/, '').replace(/\s+/g, ' ');
    if (/(?:שחור|לבן טחון|גרוס|תבלין|אבקה|מיובש|קפוא|שימורים|כבוש|מיץ|חתוך|מארז|ארוז|מגש|חצוי|מגורד)/.test(name)) return null;
    return rules.find(([r]) => r.test(name))?.[1] ?? null;
  };
  const inUnits = it => Number.isInteger(it?.unit_count) && it.unit_count > 0 && Number.isInteger(it.unit_grams) && it.unit_grams > 0;
  const set = (it, count, g) => {
    if (!Number.isInteger(g) || g < 10 || g > 20000 || !Number.isInteger(count) || count < 1 || count > 999 || count * g > 999000) return false;
    Object.assign(it, {unit_count: count, unit_grams: g, qty: roundKg(count * g / 1000)});
    return true;
  };
  const asKg = it => { delete it.unit_count; delete it.unit_grams; };
  return {grams, inUnits, set, asKg, roundKg};
})();
