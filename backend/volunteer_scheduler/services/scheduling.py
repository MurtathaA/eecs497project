"""Shared scheduling snapshots, assignment validation, and proposal persistence."""
import hashlib
import json
from collections import Counter, defaultdict

from ..extensions import db
from ..models import (Organization, User, OrganizationMembership, VolunteerProfile, Event, EventRole, AvailabilityDay,
    AvailabilityInterval, Qualification, VolunteerQualification, RoleQualification, SchedulingGroup, SchedulingGroupMember,
    VolunteerRequest, EventExclusion, ScheduleDraft, ScheduleDraftEvent, ProposedAssignment, PublishedAssignment, GroupSeparationOverride)
from ..security import APIError
from .readiness import availability_days
from .evaluation import availability_for, qualifications_for
from .scheduling_inputs import lock_inputs


def coordinator_actor(org, actor):
    member = db.session.scalar(db.select(OrganizationMembership).join(User).where(OrganizationMembership.organization_id == org,
        OrganizationMembership.user_id == actor, OrganizationMembership.status == "active", OrganizationMembership.role == "coordinator", User.status == "active"))
    if member is None:
        raise APIError(403, "forbidden", "An active coordinator is required.")


def input_snapshot(org):
    # Include actual child inputs as well as revisions, so raw child edits are detectable.
    fields = {
        VolunteerRequest: ("id", "event_id", "role_id", "volunteer_id", "status", "revision"),
        EventExclusion: ("id", "event_id", "other_event_id"),
        VolunteerProfile: ("id", "revision", "status", "preferred_roles"), Event: ("id", "revision", "date", "start_time", "end_time", "status", "priority"),
        EventRole: ("id", "event_id", "name", "required_count", "eligibility_description", "eligibility_reviewed"),
        AvailabilityDay: ("id", "volunteer_id", "weekday", "date"), AvailabilityInterval: ("id", "day_id", "start_time", "end_time"),
        Qualification: ("id", "revision"), VolunteerQualification: ("id", "volunteer_id", "qualification_id"), RoleQualification: ("id", "role_id", "qualification_id"),
        SchedulingGroup: ("id", "revision", "archived_at"), SchedulingGroupMember: ("id", "group_id", "volunteer_id"),
        PublishedAssignment: ("id", "event_id", "role_id", "volunteer_id", "source_draft_id"),
    }
    result = {"timezone": db.session.scalar(db.select(Organization.timezone).where(Organization.id == org)), "fairness_enabled": db.session.get(Organization, org).fairness_enabled}
    for model, keys in fields.items():
        rows = db.session.scalars(db.select(model).where(model.organization_id == org).order_by(model.id).execution_options(populate_existing=True)).all()
        result[model.__tablename__] = [[getattr(row, key) for key in keys] for row in rows]
    rows = db.session.scalars(db.select(GroupSeparationOverride).where(GroupSeparationOverride.organization_id == org,
        GroupSeparationOverride.stage == "published").order_by(GroupSeparationOverride.id).execution_options(populate_existing=True)).all()
    result["published_overrides"] = [[row.id, row.group_id, row.event_id, row.member_ids, row.present_volunteer_ids, row.revoked_at] for row in rows]
    from .fairness import balances
    result['priority_credit_balances'] = balances(org) if result['fairness_enabled'] else {}
    return json.loads(json.dumps(result, sort_keys=True, default=str))


def fingerprint(snapshot):
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def draft_is_stale(row, current=None):
    return row.status == "draft" and row.input_fingerprint != fingerprint(current if current is not None else input_snapshot(row.organization_id))


def get_draft(org, identity):
    row = db.session.scalar(db.select(ScheduleDraft).where(ScheduleDraft.organization_id == org, ScheduleDraft.id == identity).execution_options(populate_existing=True))
    if row is None: raise APIError(404, "not_found", "Resource not found.")
    return row


def create_draft(org, event_ids, actor_id):
    """Internal entry point for the next engine; persists an empty proposal only."""
    if not isinstance(event_ids, list) or not 1 <= len(event_ids) <= 500 or any(not isinstance(key, str) for key in event_ids) or len(set(event_ids)) != len(event_ids):
        raise APIError(422, "validation_error", "Select 1–500 distinct event IDs.")
    try:
        lock_inputs(org); coordinator_actor(org, actor_id)
        events = db.session.scalars(db.select(Event).where(Event.organization_id == org, Event.id.in_(event_ids)).execution_options(populate_existing=True)).all()
        if len(events) != len(event_ids) or any(event.status != "open" for event in events):
            raise APIError(422, "validation_error", "Select Open events belonging to this organization.")
        snapshot = input_snapshot(org)
        row = ScheduleDraft(organization_id=org, created_by_user_id=actor_id, input_snapshot=snapshot, input_fingerprint=fingerprint(snapshot))
        db.session.add(row); db.session.flush()
        for event_id in event_ids: db.session.add(ScheduleDraftEvent(organization_id=org, draft_id=row.id, event_id=event_id))
        db.session.commit()
        return row
    except Exception:
        db.session.rollback(); raise


def override_applies(decision, group, member_ids, present_ids):
    return (decision.revoked_at is None and group.archived_at is None and decision.organization_id == group.organization_id and decision.group_id == group.id
        and sorted(decision.member_ids) == sorted(member_ids) and sorted(decision.present_volunteer_ids) == sorted(present_ids))


def publication_context(org, event_ids):
    """Read-only context for future subset publication; never removes outside decisions."""
    retained = db.session.scalars(db.select(PublishedAssignment).where(PublishedAssignment.organization_id == org,
        PublishedAssignment.event_id.not_in(event_ids))).all()
    decisions = db.session.scalars(db.select(GroupSeparationOverride).where(GroupSeparationOverride.organization_id == org,
        GroupSeparationOverride.stage == "published", GroupSeparationOverride.event_id.not_in(event_ids), GroupSeparationOverride.revoked_at.is_(None))).all()
    return retained, decisions


def validate_assignments(org, assignments, event_ids, *, include_published=True, overrides=(), context=None):
    """Evaluate explicit proposals against eligibility, capacity, conflicts, and groups."""
    issues = []
    def issue(code, message, **details): issues.append({"code": code, "message": message, **details})
    if not isinstance(assignments, list) or len(assignments) > 10000:
        return [{"code": "invalid_assignments", "message": "Provide at most 10000 assignment objects."}]
    if context is None:
        context = validation_context(org, event_ids, include_published=include_published)
    events, roles, volunteers, held, required, retained = (context[k] for k in ('events','roles','volunteers','held','required','retained'))
    normalized = []
    days = context['days'] if context is not None else {}
    for index, item in enumerate(assignments):
        if not isinstance(item, dict) or set(item) != {"event_id", "role_id", "volunteer_id"} or any(not isinstance(value, str) for value in item.values()):
            issue("invalid_assignment", "Use event_id, role_id, and volunteer_id only.", index=index); continue
        event, role, volunteer = events.get(item["event_id"]), roles.get(item["role_id"]), volunteers.get(item["volunteer_id"])
        if event is None or role is None or volunteer is None or role.event_id != item["event_id"] or item["event_id"] not in event_ids:
            issue("invalid_reference", "Assignment references must belong to this event selection and organization.", index=index); continue
        normalized.append(item)
        if event.status != "open": issue("event_not_open", "Assignments require an Open event.", **item)
        if volunteer.status != "active": issue("inactive_volunteer", "Assignments require an active volunteer.", **item)
        if volunteer.id not in days:
            days[volunteer.id] = availability_days(org, volunteer.id)
        report = availability_for(volunteer, event, days[volunteer.id])
        if not report["available"]: issue("availability", report["reason"], **item)
        eligibility = qualifications_for(volunteer, role, held[volunteer.id], required[role.id])
        if not eligibility["qualified"]: issue("qualification", eligibility["reason"], **item)
    all_rows = normalized + [{key: getattr(item, key) for key in ("event_id", "role_id", "volunteer_id")} for item in retained]
    counts = Counter((item["event_id"], item["role_id"]) for item in all_rows)
    people = Counter((item["event_id"], item["volunteer_id"]) for item in all_rows)
    for (event_id, role_id), count in counts.items():
        if event_id in event_ids and role_id in roles and count > roles[role_id].required_count: issue("capacity", "Required role capacity exceeded.", event_id=event_id, role_id=role_id)
    for (event_id, volunteer_id), count in people.items():
        if event_id in event_ids and count > 1: issue("duplicate_position", "One volunteer may fill only one position in an event.", event_id=event_id, volunteer_id=volunteer_id)
    exclusions = context['exclusions']
    commitments = defaultdict(list)
    for item in all_rows:
        commitments[item["volunteer_id"]].append(item)
    for rows in commitments.values():
        for index, left in enumerate(rows):
            for right in rows[index + 1:]:
                if left["event_id"] == right["event_id"] or (left["event_id"] not in event_ids and right["event_id"] not in event_ids): continue
                if frozenset((left["event_id"],right["event_id"])) in exclusions:
                    issue("event_exclusion", "Volunteer cannot serve both explicitly excluded events.", volunteer_id=left["volunteer_id"], event_id=left["event_id"])
                first, second = events.get(left["event_id"]), events.get(right["event_id"])
                if first and second and first.date == second.date and first.start_time < second.end_time and second.start_time < first.end_time:
                    issue("overlap", "Volunteer has overlapping event commitments.", volunteer_id=left["volunteer_id"], event_id=left["event_id"], other_event_id=right["event_id"])
    group_members = context['group_members']
    for group in context['groups']:
        for event_id in set(event_ids):
            present = {item["volunteer_id"] for item in normalized if item["event_id"] == event_id} & group_members[group.id]
            if present and present != group_members[group.id]:
                acknowledged = any(decision.event_id == event_id and override_applies(decision, group, group_members[group.id], present) for decision in overrides)
                if not acknowledged: issue("group_separation", "Required-together group members are separated; explicit acknowledgement is required.", group_id=group.id, event_id=event_id, overridable=True)
    return issues


def save_proposal(org, identity, expected_revision, assignments, actor_id, *, commit=True):
    """Internal persistence for explicit validated proposals, not generation or publication."""
    if type(expected_revision) is not int or not 1 <= expected_revision <= 2147483646:
        raise APIError(422, "validation_error", "Provide the current draft revision.")
    try:
        lock_inputs(org); coordinator_actor(org, actor_id)
        row = get_draft(org, identity)
        if row.status != "draft" or draft_is_stale(row):
            raise APIError(409, "stale_inputs", "Scheduling inputs changed. A new draft is required.")
        result = db.session.execute(db.update(ScheduleDraft).where(ScheduleDraft.organization_id == org, ScheduleDraft.id == identity,
            ScheduleDraft.revision == expected_revision, ScheduleDraft.status == "draft").values(revision=expected_revision + 1, optimizer_metadata={"status":"manual","proven_optimal":False,"algorithm":"coordinator_adjustment"}).execution_options(synchronize_session=False))
        if result.rowcount != 1: raise APIError(409, "stale_revision", "This draft changed. Reload before saving.")
        event_ids = db.session.scalars(db.select(ScheduleDraftEvent.event_id).where(ScheduleDraftEvent.organization_id == org, ScheduleDraftEvent.draft_id == identity)).all()
        decisions = db.session.scalars(db.select(GroupSeparationOverride).where(GroupSeparationOverride.organization_id == org,
            GroupSeparationOverride.draft_id == identity, GroupSeparationOverride.stage == "draft", GroupSeparationOverride.revoked_at.is_(None))).all()
        issues = validate_assignments(org, assignments, event_ids, overrides=decisions)
        if issues: raise APIError(422, "assignment_validation", "Proposed assignments are invalid.", {"assignments": issues})
        old = {(item.event_id, item.role_id, item.volunteer_id): item for item in db.session.scalars(db.select(ProposedAssignment).where(ProposedAssignment.organization_id == org, ProposedAssignment.draft_id == identity))}
        keys = {(item["event_id"], item["role_id"], item["volunteer_id"]) for item in assignments}
        for key, item in old.items():
            if key not in keys: db.session.delete(item)
        db.session.flush()
        for event_id, role_id, volunteer_id in keys:
            if (event_id, role_id, volunteer_id) not in old: db.session.add(ProposedAssignment(organization_id=org, draft_id=identity, event_id=event_id, role_id=role_id, volunteer_id=volunteer_id))
        if commit: db.session.commit()
        return db.session.get(ScheduleDraft, identity)
    except Exception:
        db.session.rollback(); raise


def foundation_status(org):
    snapshot = input_snapshot(org)
    drafts = db.session.scalars(db.select(ScheduleDraft).where(ScheduleDraft.organization_id == org, ScheduleDraft.status == "draft").order_by(ScheduleDraft.created_at.desc()).limit(50)).all()
    published = db.session.scalars(db.select(PublishedAssignment).where(PublishedAssignment.organization_id == org)).all()
    events = sorted({row.event_id for row in published})
    decisions = db.session.scalars(db.select(GroupSeparationOverride).where(GroupSeparationOverride.organization_id == org, GroupSeparationOverride.stage == "published", GroupSeparationOverride.revoked_at.is_(None))).all()
    published_issues = validate_assignments(org, [{key: getattr(row, key) for key in ("event_id", "role_id", "volunteer_id")} for row in published], events, include_published=False, overrides=decisions) if published else []
    return {"generation_available": True, "publication_available": True, "timezone": snapshot["timezone"],
        "active_volunteer_count": sum(row[2] == "active" for row in snapshot["volunteer_profiles"]),
        "open_event_count": sum(row[5] == "open" for row in snapshot["events"]),
        "qualification_count": len(snapshot["qualifications"]),
        "active_group_count": db.session.scalar(db.select(db.func.count()).select_from(SchedulingGroup).where(SchedulingGroup.organization_id == org, SchedulingGroup.archived_at.is_(None))),
        "draft_count": db.session.scalar(db.select(db.func.count()).select_from(ScheduleDraft).where(ScheduleDraft.organization_id == org, ScheduleDraft.status == "draft")),
        "published_assignment_count": len(published), "published_needs_review": bool(published_issues), "published_issues": published_issues,
        "drafts": [{"id": row.id, "revision": row.revision, "stale": draft_is_stale(row, snapshot)} for row in drafts]}


def validation_context(org, event_ids, *, include_published=True):
    events = {row.id: row for row in db.session.scalars(db.select(Event).where(Event.organization_id == org).execution_options(populate_existing=True))}
    roles = {row.id: row for row in db.session.scalars(db.select(EventRole).where(EventRole.organization_id == org).execution_options(populate_existing=True))}
    volunteers = {row.id: row for row in db.session.scalars(db.select(VolunteerProfile).where(VolunteerProfile.organization_id == org).execution_options(populate_existing=True))}
    qualification_map = {row.id: row for row in db.session.scalars(db.select(Qualification).where(Qualification.organization_id == org).execution_options(populate_existing=True))}
    held, required = defaultdict(set), defaultdict(list)
    for item in db.session.scalars(db.select(VolunteerQualification).where(VolunteerQualification.organization_id == org)): held[item.volunteer_id].add(item.qualification_id)
    for item in db.session.scalars(db.select(RoleQualification).where(RoleQualification.organization_id == org)): required[item.role_id].append(qualification_map[item.qualification_id])
    retained, _ = publication_context(org, event_ids) if include_published else ([], [])
    group_members = defaultdict(set)
    for item in db.session.scalars(db.select(SchedulingGroupMember).where(SchedulingGroupMember.organization_id == org)):
        group_members[item.group_id].add(item.volunteer_id)
    groups = list(db.session.scalars(db.select(SchedulingGroup).where(SchedulingGroup.organization_id == org, SchedulingGroup.archived_at.is_(None))))
    from sqlalchemy.orm import selectinload
    days = defaultdict(list)
    for day in db.session.scalars(db.select(AvailabilityDay).where(AvailabilityDay.organization_id==org)
                    .options(selectinload(AvailabilityDay.intervals)).execution_options(populate_existing=True)):
        days[day.volunteer_id].append(day)
    exclusions = {frozenset((r.event_id,r.other_event_id)) for r in db.session.scalars(db.select(EventExclusion).where(EventExclusion.organization_id == org))}
    return dict(events=events, roles=roles, volunteers=volunteers, held=held, required=required, retained=retained,
                days=days, groups=groups, group_members=group_members, exclusions=exclusions)
