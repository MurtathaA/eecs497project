"""Register all core model metadata for SQLAlchemy and Alembic."""

from .auth_session import AuthSession
from .event import Event, EventRole
from .organization import Organization, OrganizationMembership
from .user import User
from .volunteer import ContactAccount, ProfileAccess, VolunteerProfile

__all__ = [
    "AuthSession", "User", "Organization", "OrganizationMembership", "ContactAccount",
    "VolunteerProfile", "ProfileAccess", "Event", "EventRole",
]
