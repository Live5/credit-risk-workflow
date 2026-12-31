"""Aggregate application diagnostics for paired, precomputed policy results."""
from collections import Counter, defaultdict
from datetime import date
from math import isfinite
from random import Random

DEMO_ORDER = ('VERIFY', 'HISTORY', 'NO_FILE', 'BUSINESS', 'OWNER')
DEMO_CUTOFF = date(2026, 6, 30)
EXCLUDED = {'withdrawn', 'pending', 'referred'}
CELLS = ('pass_pass', 'pass_decline', 'decline_pass', 'decline_decline')


def check(condition, message):
    if not condition:
        raise ValueError(message)


def ratio(n, total):
    return n / total if total else None


def parse_order(value):
    codes = tuple(x.strip() for x in value.split(','))
    check(all(codes) and len(set(codes)) == len(codes)
          and all('|' not in code and code.upper() != 'PASS' for code in codes),
          'Use unique comma-separated codes without PASS or pipes')
    return codes


def parse_hits(value, allowed):
    codes = [x.strip() for x in value.split('|')] if value else []
    check(all(x in allowed for x in codes), 'Unmapped or empty reason code')
    return frozenset(codes)


def score(value):
    if value == '':
        return None
    try:
        x = float(value)
    except (ValueError, TypeError):
        raise ValueError('Invalid score') from None
    check(isfinite(x) and 0 <= x <= 100, 'Expected a score from 0 to 100 or blank')
    return x


def score_profile(values):
    counts = Counter()
    total = 0
    for x in values:
        if x is None:
            counts['missing'] += 1
        else:
            total += x
            counts['under_40' if x < 40 else '40_to_under_70' if x < 70 else '70_plus'] += 1
    n = sum(counts.values())
    scored = n - counts['missing']
    return dict(scored=scored, missing=counts['missing'], coverage=ratio(scored, n),
                mean=ratio(total, scored), bands={k: counts[k] for k in
                ('under_40', '40_to_under_70', '70_plus')})


def summarize(records, order, alternative, paired):
    n = len(records)
    hits, primary, reranked, sole, moves, cells = (Counter() for _ in range(6))
    multi = 0
    for codes, candidate, business, owner in records:
        if paired:
            before = 'decline' if codes else 'pass'
            after = 'decline' if candidate else 'pass'
            cells[before + '_' + after] += 1
        if not codes:
            continue
        hits.update(codes)
        first = next(x for x in order if x in codes)
        other = next(x for x in alternative if x in codes)
        primary[first] += 1
        reranked[other] += 1
        if first != other:
            moves[first, other] += 1
        if len(codes) == 1:
            sole[first] += 1
        else:
            multi += 1

    declined = sum(primary.values())
    check(declined == sum(reranked.values()) == sum(sole.values()) + multi,
          'Primary reasons do not reconcile')
    reasons = {k: dict(hits=hits[k], exclusive=sole[k], primary=primary[k],
                       reordered_primary=reranked[k], share_of_declines=ratio(primary[k], declined),
                       incidence=ratio(primary[k], n)) for k in order}
    out = dict(n=n, declined=declined, decline_rate=ratio(declined, n),
               approval_rate=ratio(n - declined, n), multi_hit=multi,
               reasons=reasons, reassigned=sum(moves.values()),
               moves=[dict(before=a, after=b, n=moves[a, b]) for a, b in sorted(moves)],
               business=score_profile(x[2] for x in records),
               owner=score_profile(x[3] for x in records), replay=None)
    if paired:
        check(sum(cells.values()) == n and cells['decline_pass'] + cells['decline_decline'] == declined,
              'Policy matrix does not reconcile')
        delta = cells['pass_decline'] - cells['decline_pass']
        out['replay'] = dict(cells={k: cells[k] for k in CELLS},
                             changed=cells['pass_decline'] + cells['decline_pass'],
                             candidate_declined=declined + delta,
                             candidate_rate=ratio(declined + delta, n),
                             candidate_approval_rate=ratio(n - declined - delta, n),
                             approval_change_pp=-100 * delta / n if n else None,
                             decline_change_pp=100 * delta / n if n else None)
    return out


def analyze(rows, cutoff, order, compare_order=None, market=None, product=None):
    """Each application contributes at most one primary reason under each order."""
    check(market != '' and product != '', 'Empty filter')
    order = parse_order(order)
    alt = parse_order(compare_order) if compare_order is not None else order
    allowed = set(order)
    check(set(alt) == allowed, 'Both orders must contain the same codes')
    seen, excluded, selected = set(), Counter(), []
    groups = defaultdict(list)
    paired = None
    for i, row in enumerate(rows, 2):
        try:
            uid = row['application_id']
            check(uid and uid not in seen, 'Missing or duplicate application_id')
            seen.add(uid)
            try:
                d = date(*map(int, row['as_of'].split('-')))
            except (ValueError, TypeError, OverflowError):
                raise ValueError('Use YYYY-MM-DD') from None
            check(d.isoformat() == row['as_of'], 'Use YYYY-MM-DD')
            m, p = row['market'], row['product']
            check(m and p, 'Missing market or product')
            if d > cutoff:
                excluded['after_cutoff'] += 1
                continue
            if (market and market != m) or (product and product != p):
                excluded['outside_filter'] += 1
                continue
            status = row['decision'].lower()
            if status in EXCLUDED:
                excluded[status] += 1
                continue
            check(status in ('approved', 'declined'), 'Unknown decision')
            codes = parse_hits(row['reasons'], allowed)
            check(bool(codes) == (status == 'declined'), 'Decision disagrees with reason flags')
            candidate = None
            if 'candidate_decision' in row:
                candidate = row['candidate_decision'].lower()
                check(candidate in ('approved', 'declined'), 'Incomplete candidate replay')
            if paired is None:
                paired = candidate is not None
            check(paired == (candidate is not None), 'Inconsistent candidate column')
            record = (codes, candidate == 'declined', score(row['business_score']), score(row['owner_score']))
            selected.append(record)
            groups[m, p].append(record)
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            raise ValueError('Application row {}: {}'.format(i, exc)) from exc
    check(seen, 'Empty application extract')
    check(len(selected) + sum(excluded.values()) == len(seen), 'Application counts do not reconcile')

    def report(items):
        return summarize(items, order, alt, paired)

    result = dict(cutoff=str(cutoff), filters=dict(market=market, product=product),
                  input_rows=len(seen), excluded=dict(excluded), order=list(order), compare_order=list(alt),
                  overall=report(selected),
                  segments=[dict(market=m, product=p, **report(groups[m, p])) for m, p in sorted(groups)])
    if not selected:
        result['warning'] = 'No resolved applications in scope'
    return result


def demo_rows():
    """A small deterministic fixture, independent of other demos and real portfolios."""
    rng = Random(204)
    for market, gap in [('US', .06), ('MX', .17), ('EU', .09)]:
        for product, shift in [('trade', 0), ('equipment', 3), ('line', -3)]:
            for i in range(100):
                business = None if rng.random() < gap else rng.randrange(27, 96) + shift
                owner = rng.randrange(24, 100)
                flags = [rng.random() < .04, rng.random() < .06, business is None,
                         business is not None and business < 45, owner < 36]
                codes = [k for k, hit in zip(DEMO_ORDER, flags) if hit]
                candidate = any(flags[:3]) or (business is not None and business < 40) or owner < 42
                yield dict(application_id='{}-{}-{}'.format(market, product, i),
                           as_of='2026-06-15', market=market, product=product,
                           decision='declined' if codes else 'approved', reasons='|'.join(codes),
                           business_score='' if business is None else str(business),
                           owner_score=str(owner), candidate_decision='declined' if candidate else 'approved')


def demo(compare_order=None, market=None, product=None):
    if compare_order is None:
        compare_order = 'OWNER,VERIFY,HISTORY,NO_FILE,BUSINESS'
    return dict(synthetic=True, **analyze(demo_rows(), DEMO_CUTOFF, ','.join(DEMO_ORDER),
                                         compare_order, market, product))
