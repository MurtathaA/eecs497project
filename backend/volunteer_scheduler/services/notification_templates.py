"""Plain-text templates; replacements are data, never expressions or HTML."""
import re
from ..security import APIError

TYPES = {
    'assignment_confirmation': 'Assignment Confirmation', 'event_reminder': 'Event Reminder',
    'schedule_change': 'Schedule Change', 'event_cancellation': 'Event Cancellation',
    'replacement_request': 'Replacement Request', 'custom_announcement': 'Custom Announcement',
}
PLACEHOLDERS = ['volunteer_name', 'organization_name', 'event_name', 'event_date', 'event_time',
                'event_location', 'assigned_position', 'position_name', 'coordinator_name',
                'previous_assignment', 'updated_assignment']
DEFAULTS = {
    'assignment_confirmation': ('Your assignment for {event_name}',
        'Hello {volunteer_name},\n\nYou are assigned to {assigned_position} for {event_name}.\nDate: {event_date}\nTime: {event_time}\nLocation: {event_location}\n\nThank you for volunteering with {organization_name}!'),
    'event_reminder': ('Reminder: {event_name}',
        'Hello {volunteer_name},\n\nYour assignment: {assigned_position}\nEvent: {event_name}\nDate: {event_date}\nTime: {event_time}\nLocation: {event_location}\n\nThank you,\n{coordinator_name}'),
    'schedule_change': ('Schedule change: {event_name}',
        'Hello {volunteer_name},\n\nYour assignment for {event_name} has changed.\nPrevious assignment: {previous_assignment}\nUpdated assignment: {updated_assignment}\nDate: {event_date}\nTime: {event_time}\nLocation: {event_location}\n\nPlease contact {coordinator_name} if you have questions.'),
    'event_cancellation': ('Cancelled: {event_name}',
        'Hello {volunteer_name},\n\n{event_name} on {event_date} at {event_time}, {event_location}, has been cancelled. You are no longer expected to attend.\n\nThank you,\n{organization_name}'),
    'replacement_request': ('Volunteers needed: {event_name}',
        'Hello {volunteer_name},\n\nWould you be interested in helping with {position_name} at {event_name}?\nDate: {event_date}\nTime: {event_time}\nLocation: {event_location}\n\nThis request is not an assignment. Contact {coordinator_name} to express interest; a coordinator must confirm your assignment.'),
    'custom_announcement': ('An announcement from {organization_name}',
        'Hello {volunteer_name},\n\nWe have an update for our volunteers. Please contact {coordinator_name} for details.\n\nThank you,\n{organization_name}'),
}


def invalid(fields, message='Check the notification fields.'):
    raise APIError(422, 'validation_error', message, fields)


def object_payload(payload, allowed):
    if not isinstance(payload, dict):
        invalid({'body': 'Expected a JSON object.'})
    if payload.keys() - set(allowed):
        invalid({key: 'This field is not permitted.' for key in payload.keys() - set(allowed)})


def text(value, field, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or '\x00' in value:
        invalid({field: f'Use 1 to {limit} characters.'})
    return value.strip()


def validate_content(subject, message):
    subject, message = text(subject, 'subject', 200), text(message, 'message', 8000)
    if any(ord(c) < 32 or ord(c) == 127 for c in subject):
        invalid({'subject': 'Use a subject without line breaks or control characters.'})
    for field, content in [('subject', subject), ('message', message)]:
        tokens = re.findall(r'\{([^{}]*)\}', content)
        if any(token not in PLACEHOLDERS for token in tokens) or re.search(r'[{}]', re.sub(r'\{[^{}]*\}', '', content)):
            invalid({field: 'Use only the listed placeholders in single braces.'})
    return subject, message


def render(content, values):
    def replace(match):
        key = match.group(1)
        if not values.get(key):
            invalid({'message': f'Add the event, position, or workflow context required for {{{key}}}.'})
        # Values are never recursively interpreted as placeholders.
        return str(values[key])
    return re.sub(r'\{([^{}]+)\}', replace, content)


def builtin_templates():
    return [{'id': f'builtin:{kind}', 'name': TYPES[kind], 'type': kind,
             'subject': subject, 'message': message, 'revision': 0, 'builtin': True}
            for kind, (subject, message) in DEFAULTS.items()]
