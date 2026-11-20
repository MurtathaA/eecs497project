"""Configuration settings for the Volunteer Scheduler app."""

import pathlib

# Used to sign session cookies. "dev" is temporary and for local
# development. Will change this to random value when actually
# in production.
SECRET_KEY = "dev"

# Root of the backend folder, used to build file paths
PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent

# SQLite database stored at backend/var/volunteer_scheduler.sqlite3
SQLALCHEMY_DATABASE_URI = (
    f"sqlite:///{PROJECT_ROOT / 'var' / 'volunteer_scheduler.sqlite3'}"
)

# Frontend URLs allowed to call the API (for CORS)
FRONTEND_ORIGINS = [
    "http://localhost:5173",
    "https://497-volunteer.netlify.app",
]

# TODO: Add CSRF protection for cookie-based login before deploying.
