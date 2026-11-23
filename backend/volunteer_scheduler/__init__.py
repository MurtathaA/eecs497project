"""Volunteer Scheduler application package."""

from flask import Flask
from flask_cors import CORS

from .extensions import db
from .api import organizations
from . import models
from .errors import register_error_handlers


def create_app():
    """Create and configure the Flask app."""
    app = Flask(__name__)

    # Load the deafult setting from volunteer_scheduler/config.py
    app.config.from_object("volunteer_scheduler.config")

    # Connect the db (in config) to this app
    db.init_app(app)

    # Allow the React frontend to call this api and send cookies
    CORS(
        app,
        origins=app.config["FRONTEND_ORIGINS"],
        supports_credentials=True,
    )

    # 
    register_error_handlers(app)

    # Adding the routes from api/... to the app
    app.register_blueprint(organizations.bp)


    # TODO: Load production overrides settings with app.config.from_envvar(...).


    with app.app_context():
        db.create_all()

    return app
