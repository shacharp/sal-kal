"""Purchase quantities for an explicitly approved mass-based alternative group.
qty is the required kg; each candidate has grams per package (0 = sold by kg).
An optional integer packs override is allowed only if it covers the target.
"""
import math


def purchase(target, spec):
    if not isinstance(target, (int, float)) or not math.isfinite(target) or not .01 <= target <= 999 or abs(target*1000-round(target*1000)) > 1e-6:
        raise ValueError('משקל כולל לא תקין (0.01–999 ק״ג, עד 3 ספרות עשרוניות)')
    if not isinstance(spec, dict) or set(spec)-{'grams','packs'} or type(spec.get('grams')) is not int or not 0 <= spec['grams'] <= 999000:
        raise ValueError('משקל אריזה לא תקין')
    grams = spec['grams']
    target_g = round(target*1000)
    if not grams:
        if 'packs' in spec:
            raise ValueError('למוצר הנמכר לפי ק״ג אין מספר אריזות')
        return target, target_g
    packs = spec.get('packs', (target_g+grams-1)//grams)
    if type(packs) is not int or not 1 <= packs <= 999 or packs*grams < target_g or packs*grams > 999000:
        raise ValueError('מספר האריזות חייב לכסות את המשקל המבוקש (עד 999 אריזות ו-999 ק״ג)')
    return packs, packs*grams


def validate(item, weighted):
    plan = item['candidate_plan']
    keys = item.get('candidate_keys') or []
    if not isinstance(plan, dict) or not keys or set(plan) != set(keys) or item.get('unit_count') or item.get('unit_grams'):
        raise ValueError('נדרשת תוכנית כמויות לכל החלופות, לפי משקל כולל')
    for k, spec in plan.items():
        purchase(item['qty'], spec)
        if k in weighted and bool(weighted[k]) != (spec['grams']==0):
            raise ValueError('יחידת המכירה של החלופה אינה תואמת לקטלוג')
