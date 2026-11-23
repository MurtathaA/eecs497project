"""Organization model."""

from datetime import datetime, timezone

from ..extensions import db

class Organization(db.Model):
    """A nonprofit or group that runs events and schedules volunteers."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    created_at = db.Column(
        db.DateTime, 
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    time_zone = db.Column(
        db.String(64), 
        nullable=False, 
    )


    # TODO: Add archived flag (Boolean, default False) for soft delete.
    # TODO: Add contact email, phone, and location fields.
    # TODO: Add updated_at timestamp.
    # TODO: Add revision number to detect conflicting edits.
    # TODO: Add relationships to memberships and events once those models exist.

    def to_dict(self):
        """Return this organization as a JSON-friendly dictonary."""
        created_at = self.created_at.replace(tzinfo=timezone.utc)
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "created_at": created_at.isoformat(),
            "time_zone": self.time_zone,
        }