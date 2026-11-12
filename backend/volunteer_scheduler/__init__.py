"""Volunteer Scheduler application package."""

from flask import Flask

from .views import auth, coordinator, volunteer, main

def create_app():
    """Create and configure the Flask app."""
    app = Flask(__name__)

    # Load the deafult setting from volunteer_scheduler/config.py
    app.config.from_object("volunteer_scheduler.config")

    # TODO: Load production overrides settings with app.config.from_envvar(...).

    # Add the routes from views/... to the app
    app.register_blueprint(auth.bp)
    app.register_blueprint(coordinator.bp)
    app.register_blueprint(volunteer.bp)
    app.register_blueprint(main.bp)

    return app