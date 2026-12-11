"""Coordinator-only contact/volunteer endpoints. No volunteer self-service or deletion."""

from flask import Blueprint, jsonify, request

from ..services.authorization import require_coordinator
from ..services.roster import create_record, edit_record, page_records, scoped_record

bp = Blueprint("roster", __name__, url_prefix="/organizations/<organization_id>")


def serialize(kind, row):
    result = {key: getattr(row, key) for key in ("id", "organization_id", "name", "email", "phone", "revision")}
    if kind == "volunteers":
        result.update(notes=row.notes, preferred_roles=row.preferred_roles,status=row.status, contact_account_id=row.contact_account_id,
                      email_notifications=row.email_notifications, sms_notifications=row.sms_notifications)
    return result


def register_routes(kind):
    singular = "contact" if kind == "contacts" else "volunteer"

    @require_coordinator
    def collection(organization_id):
        if request.method == "GET":
            rows, page = page_records(kind, organization_id, request.args)
            return jsonify({kind: [serialize(kind, row) for row in rows], "page": page})
        row, created = create_record(kind, organization_id, request.get_json(silent=True), request.headers.get("Idempotency-Key"))
        response = jsonify({singular: serialize(kind, row)})
        response.status_code = 201 if created else 200
        response.headers["Location"] = f"/api/organizations/{organization_id}/{kind}/{row.id}"
        return response

    @require_coordinator
    def detail(organization_id, record_id):
        row = (scoped_record(kind, organization_id, record_id) if request.method == "GET" else
               edit_record(kind, organization_id, record_id, request.get_json(silent=True)))
        return jsonify({singular: serialize(kind, row)})

    bp.add_url_rule(f"/{kind}", endpoint=f"{kind}_collection", view_func=collection, methods=["GET", "POST"])
    bp.add_url_rule(f"/{kind}/<record_id>", endpoint=f"{kind}_detail", view_func=detail, methods=["GET", "PATCH"])


register_routes("contacts")
register_routes("volunteers")
