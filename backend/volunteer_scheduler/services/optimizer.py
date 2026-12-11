"""Bounded deterministic branch-and-bound over atomic group/event placements.

Lexicographic objective: high/medium/low staffing, requested events, requested
roles, enabled credits, workload balance, then retained exact placements. A
feasible incumbent is always available. Only exhaustive search proves optimality.
"""
from collections import Counter
from time import monotonic


def optimize(events, volunteers, groups, previous, retained, validate, *, requests=(), credits=None,
             conflict_pairs=(), seconds=2, node_limit=20000, option_limit=10000):
    started = monotonic()
    credits = credits or {}
    people = {v['id'] for v in volunteers}
    preferred = {v['id']: {name.casefold() for name in v.get('preferred_roles', [])} for v in volunteers}
    role_names = {r['id']: r.get('name','').casefold() for e in events for r in e['roles']}
    group_for = {v: tuple(sorted(g)) for g in groups for v in g}
    units = sorted({group_for.get(v, (v,)) for v in people})
    events = sorted(events, key=lambda e: ({'high': 0, 'medium': 1, 'low': 2}[e['priority']], e['date'], e['start_time'], e['id']))
    requested = {(r['event_id'], r['volunteer_id']) for r in requests}
    requested_roles = {(r['event_id'], r['role_id'], r['volunteer_id']) for r in requests}
    previous_keys = {(r['event_id'], r['role_id'], r['volunteer_id']) for r in previous}
    outside_workload = Counter(r['volunteer_id'] for r in retained)
    conflicts = {frozenset(pair) for pair in conflict_pairs}
    capacities = {r['id']: r['required_count'] for e in events for r in e['roles']}
    priorities = {e['id']: {'high': 0, 'medium': 1, 'low': 2}[e['priority']] for e in events}
    domains, limited, checks = [], False, 0
    total_options = 0

    def expired():
        return monotonic() - started >= seconds or checks >= node_limit

    def score(values):
        filled = [0, 0, 0]
        for a in values: filled[priorities[a['event_id']]] += 1
        work = outside_workload + Counter(a['volunteer_id'] for a in values)
        return (*filled, sum((a['event_id'], a['volunteer_id']) in requested for a in values),
                sum((a['event_id'], a['role_id'], a['volunteer_id']) in requested_roles for a in values),
                sum(role_names[a['role_id']] in preferred[a['volunteer_id']] for a in values),
                sum((credits.get(a['event_id'],{}).get(a['volunteer_id'],0) if isinstance(credits.get(a['event_id']),dict) else credits.get(a['volunteer_id'],0)) for a in values if (a['event_id'], a['volunteer_id']) in requested),
                -sum(work[v] ** 2 for v in people),
                sum((a['event_id'], a['role_id'], a['volunteer_id']) in previous_keys for a in values))

    # Full role permutations avoid the greedy group's role-order trap.
    for event in events:
        for unit in units:
            if len(unit) > 100 or total_options >= option_limit:
                limited = True; continue
            if expired(): limited = True; break
            choices = {}
            for v in unit:
                choices[v] = []
                for role in sorted(event['roles'], key=lambda r: r['id']):
                    if expired(): limited = True; break
                    a = {'event_id': event['id'], 'role_id': role['id'], 'volunteer_id': v}
                    checks += 1
                    if not any(i['code'] != 'group_separation' for i in validate([a])):
                        choices[v].append(a)
            options = []
            members = sorted(unit, key=lambda v: (len(choices[v]), v))
            def expand(index, values, counts):
                nonlocal limited, checks
                if expired() or len(options) + total_options >= option_limit:
                    limited = True; return
                checks += 1
                if index == len(members):
                    options.append(values); return
                for a in choices[members[index]]:
                    role = a['role_id']
                    if counts[role] < capacities[role]:
                        counts[role] += 1
                        expand(index + 1, values + [a], counts)
                        counts[role] -= 1
            if all(choices.values()): expand(0, [], Counter())
            if options:
                total_options += len(options)
                options.sort(key=lambda opt: (tuple(-x for x in score(opt)), tuple((a['volunteer_id'], a['role_id']) for a in opt)))
                domains.append((event['id'], options))
        if expired(): limited = True; break

    def fits(option, values, counts):
        for a in option:
            if counts[a['role_id']] + sum(b['role_id'] == a['role_id'] for b in option) > capacities[a['role_id']]: return False
            for b in values:
                if a['volunteer_id'] == b['volunteer_id'] and (a['event_id'] == b['event_id'] or frozenset((a['event_id'], b['event_id'])) in conflicts): return False
        return True

    # A cheap feasible incumbent before exploring alternatives.
    best, counts = [], Counter()
    for _, options in domains:
        viable = [o for o in options if fits(o, best, counts)]
        if viable:
            option = max(viable, key=lambda o: score(best + o))
            best += option; counts.update(a['role_id'] for a in option)
    best_score = score(best)
    nodes = 0
    # Iterative traversal bounds stack/memory even on large selections.
    stack = [(0, [], Counter())]
    if len(domains) > 200:
        stack = []; limited = True
    suffix = [[0, 0, 0] for _ in range(len(domains) + 1)]
    for i in range(len(domains) - 1, -1, -1):
        suffix[i] = suffix[i + 1].copy()
        suffix[i][priorities[domains[i][0]]] += len(domains[i][1][0])
    while stack:
        if expired() or nodes >= node_limit:
            limited = True; break
        index, values, counts = stack.pop(); nodes += 1
        current = score(values)
        if current > best_score:
            best, best_score = values, current
        if index == len(domains): continue
        upper = tuple(current[j] + suffix[index][j] for j in range(3))
        if upper < best_score[:3]: continue
        _, options = domains[index]
        stack.append((index + 1, values, counts))
        for option in reversed(options):
            if fits(option, values, counts):
                updated = counts.copy(); updated.update(a['role_id'] for a in option)
                stack.append((index + 1, values + option, updated))
                if len(stack) >= option_limit:
                    limited = True; break
        if len(stack) >= option_limit: break
    # Caller also validates through the authoritative publication validator.
    issues = validate(best)
    if issues:
        best = []
        limited = True
    return best, {'algorithm': 'bounded_branch_and_bound', 'status': 'feasible_limit' if limited else 'optimal',
                  'proven_optimal': not limited, 'nodes': nodes, 'eligibility_checks': checks,
                  'elapsed_ms': round((monotonic() - started) * 1000), 'objective': list(score(best)),
                  'fairness_considered': bool(credits), 'fallback': bool(issues)}
