"""Register all core model metadata for SQLAlchemy and Alembic."""

from .readiness import AvailabilityDay, AvailabilityInterval, Qualification, VolunteerQualification, RoleQualification
from .scheduling import EventExclusion, SchedulingGroup, SchedulingGroupMember, ScheduleDraft, ScheduleDraftEvent, ProposedAssignment, PublishedAssignment, GroupSeparationOverride
from .auth_session import AuthSession
from .event import Event, EventRole
from .organization import Organization, OrganizationMembership
from .user import User
from .volunteer import ProfileAccessDecision, VolunteerRequest, ContactAccount, ProfileAccess, VolunteerProfile
from .notification import Notification, NotificationDelivery, NotificationAttempt, NotificationAction, NotificationContext, NotificationSettings, NotificationTemplate

from .features import RecoveryCode, Invitation, ImportBatch, CreditOutcome, CreditTransaction

__all__ = [
    "RecoveryCode", "Invitation", "ImportBatch", "CreditOutcome", "CreditTransaction",
    "Notification", "NotificationDelivery", "NotificationAttempt", "NotificationAction", "NotificationContext", "NotificationSettings", "NotificationTemplate",
    "ProfileAccessDecision", "VolunteerRequest",
    "EventExclusion",
    "SchedulingGroup", "SchedulingGroupMember", "ScheduleDraft", "ScheduleDraftEvent", "ProposedAssignment", "PublishedAssignment", "GroupSeparationOverride", "AvailabilityDay", "AvailabilityInterval", "Qualification", "VolunteerQualification", "RoleQualification", "AuthSession", "User", "Organization", "OrganizationMembership", "ContactAccount",
    "VolunteerProfile", "ProfileAccess", "Event", "EventRole",
]
