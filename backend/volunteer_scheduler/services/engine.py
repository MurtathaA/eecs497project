"""Deterministic greedy placement. The injected validator remains authoritative."""
from collections import Counter


def generate(events, volunteers, groups, previous, retained, validate, requests=()):
    people={row['id']:row for row in volunteers}
    stable=lambda identity:identity
    seen=set();units=[]
    grouped={identity:members for members in groups for identity in members}
    for identity in sorted(people,key=stable):
        if identity in seen: continue
        members=sorted(grouped.get(identity,[identity]),key=stable)
        seen.update(members);units.append(members)
    working=[]
    for event in sorted(events,key=lambda row:({'high':0,'medium':1,'low':2}[row['priority']],row['date'],row['start_time'],row['id'])):
        workload=Counter(row['volunteer_id'] for row in retained+working)
        ordered=sorted(units,key=lambda unit:(-int(any(row['event_id']==event['id'] and row['volunteer_id'] in unit for row in previous)),sum(workload[v] for v in unit)/len(unit),-sum(row["event_id"]==event["id"] and row["volunteer_id"] in unit for row in requests),stable(unit[0])))
        for unit in ordered:
            staged=list(working)
            def choices(identity):
                return [role for role in event['roles'] if not any(issue['code']!='group_separation' for issue in validate(staged+[{'event_id':event['id'],'role_id':role['id'],'volunteer_id':identity}]))]
            members=sorted(unit,key=lambda identity:(len(choices(identity)),stable(identity)))
            for identity in members:
                old={row['role_id'] for row in previous if row['event_id']==event['id'] and row['volunteer_id']==identity}
                roles=sorted(choices(identity),key=lambda role:(-int(role['id'] in old),-int(any(r['event_id']==event['id'] and r['volunteer_id']==identity and r['role_id']==role['id'] for r in requests)),role['id']))
                if not roles: break
                staged.append({'event_id':event['id'],'role_id':roles[0]['id'],'volunteer_id':identity})
            else:
                if not validate(staged): working=staged
    return working
