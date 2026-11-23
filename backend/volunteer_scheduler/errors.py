"""API error types and JSON error handlers."""

from flask import jsonify

class APIError(Exception):
    """An error that needs to be returned to the client as JSON."""

    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code
        self.message = message

class ValidationError(APIError):
    """The client sent invalid input (400)."""

    def __init__(self, message):
        super().__init__(400, message)

class NotFoundError(APIError):
    """The requested resource doesn't exist (404)."""

    def __init__(self, message="Not found"):
        super().__init__(404, message)

# TODO: Add AuthenticationError (401) for requests without a login.
# TODO: Add ForbiddenError (403) for users without permission.
# TODO: Add ConflictError (409) for duplicate or conflicting edits.

def register_error_handlers(app):
    """Return all API errors as JSON."""

    # Errors raised by our code: APIError and its subclasses
    # (ValidationError, NotFoundError, ...)
    @app.errorhandler(APIError)
    def handle_api_error(error):
        return jsonify({"error": error.message}), error.status_code

    # Errors raised by Flask itself, e.g. 404 for unknown URLs
    # or 405 for an unsupported method
    @app.errorhandler(404)
    def handle_not_found(error):
        return jsonify({"error": "Not found"}), 404

    @app.errorhandler(405)
    def handle_method_not_allowed(error):
        return jsonify({"error": "Method not allowed"}), 405