"""Configuration settings for the Volunteer Scheduler app."""

# Used to sign session cookies. "dev" is temporary and for local
# development. Will change this to random value when actually 
# in production.

SECRET_KEY = "dev"

# TODO: Add PROJECT_ROOT (pathlib) for building file paths.
# TODO: Add SQLALCHEMY_DATABASE_URI pointing to var/ once we add a database.
# TODO: Enable CSRF protection if we add Flask-WTF forms.