"""Register all core model metadata for SQLAlchemy and Alembic."""

from .event import Event, EventRole
from .organization import Organization, OrganizationMembership
from .user import User
from .volunteer import ContactAccount, ProfileAccess, VolunteerProfile

__all__ = [
    "User", "Organization", "OrganizationMembership", "ContactAccount",
    "VolunteerProfile", "ProfileAccess", "Event", "EventRole",
]
