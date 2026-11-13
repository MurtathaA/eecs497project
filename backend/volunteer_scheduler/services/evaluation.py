"""Pure availability/qualification rules, independent of Flask and database queries."""


def availability_for(volunteer, event, days):
    if volunteer.organization_id != event.organization_id or any(day.organization_id != volunteer.organization_id or day.volunteer_id != volunteer.id for day in days):
        return {"available": False, "code": "scope_mismatch", "reason": "Records must belong to the same organization."}
    if volunteer.status != "active":
        return {"available": False, "code": "inactive", "reason": "Inactive volunteer."}
    exception = next((day for day in days if day.date == event.date), None)
    weekly = [day for day in days if day.weekday is not None]
    definition = exception or next((day for day in weekly if day.weekday == (event.date.weekday() + 1) % 7), None)
    if exception is None and not weekly:
        return {"available": False, "code": "unknown", "reason": "No confirmed weekly availability or exception for this date."}
    intervals = definition.intervals if definition else []
    available = any(interval.start_time <= event.start_time and interval.end_time >= event.end_time for interval in intervals)
    return {"available": available, "code": "available" if available else "unavailable",
            "reason": ("A date-specific interval covers the full event." if exception else "Weekly availability covers the full event.") if available else "Not available during the full event in a single interval."}


def qualifications_for(volunteer, role, held_ids, required):
    if volunteer.organization_id != role.organization_id or any(item.organization_id != role.organization_id for item in required):
        return {"qualified": False, "code": "scope_mismatch", "reason": "Records must belong to the same organization.", "missing": []}
    if volunteer.status != "active":
        return {"qualified": False, "code": "inactive", "reason": "Inactive volunteer.", "missing": []}
    missing = [{"id": item.id, "name": item.name} for item in required if item.id not in held_ids]
    if role.eligibility_description and (not role.eligibility_reviewed or not required):
        return {"qualified": False, "code": "needs_review", "reason": "Eligibility requirement needs coordinator review and structured qualifications.", "missing": missing}
    return {"qualified": not missing, "code": "missing_qualifications" if missing else "qualified",
            "reason": "Missing required qualifications: " + ", ".join(item["name"] for item in missing) if missing else "All required qualifications satisfied." if required else "No qualification requirements.", "missing": missing}
