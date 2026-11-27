"""Personal eligibility and conservative, explicitly authorised basket benefits.

No card numbers, issuer credentials or inferred credit-card ClubIds are stored.
"""
import math
import re
from decimal import Decimal, ROUND_HALF_UP

CHAIN = re.compile(r"\d{13}")
CLUB_ID = re.compile(r"\d{1,12}")
# Only remove a narrowly recognised eligibility phrase, never the general condition filter.
CREDIT_PHRASE = re.compile(r"(?:למחזיקי|לבעלי|למשלמים ב|בתשלום ב)\s*כרטיס\s*אשראי(?:\s+(?:של הרשת|הרשת))?(?![א-ת])")


def money(n):
    return float(Decimal(str(n)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def clean(raw):
    if raw is None:
        return None  # legacy global toggle
    if not isinstance(raw, dict) or len(raw) > 100:
        raise ValueError('bad personal preferences')
    result = {}
    for cid, r in raw.items():
        if not CHAIN.fullmatch(cid) or not isinstance(r, dict):
            raise ValueError('bad chain')
        ids = r.get('credit_ids', [])
        if not isinstance(ids, list) or len(ids) > 20 or any(not isinstance(i, str) or not CLUB_ID.fullmatch(i) or i in ('0','1') for i in ids):
            raise ValueError('bad credit ids')
        rule = {'club': r.get('club') is True, 'credit': r.get('credit') is True,
                'credit_ids': sorted(set(ids)), 'rules': [], 'stack_pairs': []}
        pairs = r.get('stack_pairs', [])
        if not isinstance(pairs, list) or len(pairs) > 30:
            raise ValueError('bad stack pairs')
        for pair in pairs:
            if not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(i, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,80}', i) for i in pair) or pair[0] == pair[1]:
                raise ValueError('bad stack pair')
            rule['stack_pairs'].append(pair)
        rules = r.get('rules', [])
        if not isinstance(rules, list) or len(rules) > 20:
            raise ValueError('bad benefit rules')
        for b in rules:
            if not isinstance(b, dict) or b.get('kind') not in ('pct','fixed') or b.get('stack') not in ('yes','no','unknown') or b.get('channel') not in ('store','delivery','both'):
                raise ValueError('bad benefit')
            vals = {}
            for key in ('value','minimum','cap'):
                v = float(b.get(key) or 0)
                if not math.isfinite(v) or not 0 <= v <= (100 if key == 'value' and b['kind'] == 'pct' else 100000):
                    raise ValueError('bad benefit amount')
                vals[key] = v
            if not vals['value']:
                continue
            until = b.get('until') or ''
            if until and (not isinstance(until, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', until)):
                raise ValueError('bad expiry')
            if until:
                from datetime import date
                date.fromisoformat(until)
            rule['rules'].append({**vals, 'kind': b['kind'], 'stack': b['stack'], 'channel': b['channel'],
                                  'until': until, 'label': str(b.get('label') or '')[:100]})
        if rule['club'] or rule['credit'] or rule['rules'] or rule['stack_pairs']:
            result[cid] = rule
    return result


def profile(prefs, chain):
    p = prefs.get('personal')
    if p is None:
        return {'club': bool(prefs.get('club')), 'credit': False, 'credit_ids': [], 'rules': []}
    return p.get(chain, {'club': False, 'credit': False, 'credit_ids': [], 'rules': []})


# Explicit named card wording in the price feed is evidence for that promotion only.
# Do not infer a reusable mapping for unrelated promotions with the same ClubId.
CARD_NAMES = {'7290027600007': r'שופרסל', '7290058140886': r'רמי\s+לוי', '7290055700007': r'קרפור'}


def named_card_phrase(chain):
    name = CARD_NAMES.get(chain)
    if not name:
        return None
    return re.compile(r'(?:למחזיקי|לבעלי|למשלמים\s+ב|בתשלום\s+ב)\s*כרטיס\s+אשראי\s+' + name + r'(?![א-ת])')


def eligible_promo(pr, r, chain=None):
    """Return a safe copy for existing terms parser, or None if eligibility is unverified.
    Nonstandard ClubIds require explicit matching card text or a chain-specific user confirmation.
    Credit text without either is never automatically eligible.
    """
    from .deal_terms import CLUB_RE
    ids = set(x.strip() for x in str(pr.get('club_ids') or '').split(',') if x.strip()) - {'0'}
    text = ' '.join(str(pr.get(k) or '') for k in ('description','remarks'))
    if 'עובד' in text or 'staff' in ids or '?' in ids:
        return None
    named = named_card_phrase(chain)
    if named and named.search(text):
        # Reject mixed/ambiguous eligibility and non-numeric IDs; keep other conditions for the original parser.
        if not r.get('credit') or len(ids - {'1'}) > 1 or any(not CLUB_ID.fullmatch(i) for i in ids):
            return None
        if ('1' in ids or CLUB_RE.search(text)) and not r.get('club'):
            return None
        out = dict(pr)
        for k in ('description', 'remarks'):
            out[k] = named.sub('', str(pr.get(k) or ''))
        out['original_description'] = pr.get('description')
        out['credit_eligible'] = True
        return out
    # Named wording for a different known chain cannot be overridden by a generic mapping.
    if chain and any(named_card_phrase(c).search(text) for c in CARD_NAMES if c != chain):
        return None
    if ids - {'1'}:
        if CLUB_RE.search(text) and not r.get('club'):
            return None  # ambiguous additional membership requirement
        if not r.get('credit') or not ids <= set(r.get('credit_ids', [])) | ({'1'} if r.get('club') else set()):
            return None
        # explicit user mapping identifies the payment requirement; other conditions stay in the text
        out = dict(pr)
        for k in ('description','remarks'):
            out[k] = CREDIT_PHRASE.sub('', str(pr.get(k) or ''))
        out['original_description'] = pr.get('description')
        out['credit_eligible'] = True
        return out
    if pr.get('club_only') and not ids:
        return None
    if ('1' in ids or CLUB_RE.search(text) or pr.get('club_only')) and not r.get('club'):
        return None
    return pr


def basket_benefit(total, lines, r, channel, now_int, complete):
    """One best user-confirmed general credit benefit, no stacking of multiple manual benefits.
    Minimum is evaluated on the eligible subtotal after product deals. Unknown combinations are separate.
    Only complete comparable baskets qualify; other goods may have exclusions.
    """
    out = {'subtotal_before_benefits': money(total), 'personal_discount': 0.0,
           'possible_extra_saving': 0.0, 'personal_benefit': None}
    if not complete or not r.get('credit'):
        return out
    has_deals = any(l.get('promo') for l in lines)
    if any(l.get('stack_forbidden') for l in lines):
        return out
    verified, possible = [], []
    for b in r.get('rules', []):
        if b['channel'] not in ('both', channel) or (b.get('until') and int(b['until'].replace('-','')) < now_int // 10000):
            continue
        if total < b['minimum']:
            continue
        saving = total * b['value']/100 if b['kind'] == 'pct' else b['value']
        saving = money(min(total, saving, b['cap'] or total))
        if has_deals and b['stack'] == 'no':
            continue
        if has_deals and b['stack'] == 'unknown':
            possible.append(saving)
        else:
            verified.append((saving, b.get('label') or 'Credit benefit'))
    if verified:
        out['personal_discount'], out['personal_benefit'] = max(verified)
    out['possible_extra_saving'] = money(max(0, max(possible, default=0) - out['personal_discount']))
    return out

NO_STACK = re.compile(r'ללא\s*כפל|אין\s*כפל|לא\s*(?:ניתן|אפשר)\s*לשלב|לא\s*כולל\s*כפל|no\s*stack', re.I)


def product_stack(price, qty, promos, r, base_cost, terms_for, cap_for, deals_ok):
    """One ordered pair: base unit/percentage deal plus uncapped percentage overlay.
    The user must verify the actual terms and pair of IDs for this chain. Unverified
    pairs are hypothetical, never used for ranking. Bundles and limited deals are
    deliberately excluded. Original data sanity ceiling is preserved.
    """
    if not deals_ok:
        return None, 0.0, []
    entries = []
    for pr in promos:
        pid = str(pr.get('promo_id') or '')
        text = ' '.join(str(pr.get(k) or '') for k in ('description','original_description','remarks'))
        if not pid or pr.get('blocked') or NO_STACK.search(text) or cap_for(pr) is not None:
            continue
        terms = terms_for(pr)
        if terms and terms[0] in ('unit','pct'):
            unit = terms[1] if terms[0] == 'unit' else price * (1-terms[1]/100)
            if 0 < unit < price and unit >= .3*price:
                entries.append((pid, pr, terms, unit))
    confirmed = {tuple(p) for p in r.get('stack_pairs', [])}
    best, best_cost, possible, candidates = None, base_cost, base_cost, []
    for a, pr, _, unit in entries[:30]:
        for b, overlay, terms, _ in entries[:30]:
            if a == b or terms[0] != 'pct':
                continue
            cost = money(unit * qty * (1-terms[1]/100))
            if cost < .3*price*qty - .005 or cost >= base_cost - .005:
                continue
            if (a,b) in confirmed:
                if cost < best_cost:
                    best_cost = cost
                    best = (cost, pr, overlay)
            else:
                possible = min(possible, cost)
                candidates.append({'base_id': a, 'overlay_id': b, 'base': pr.get('original_description',pr.get('description')),
                                   'overlay': overlay.get('original_description',overlay.get('description')), 'cost': cost})
    return best, money(max(0,best_cost-possible)), sorted(candidates,key=lambda c:c['cost'])[:3]
