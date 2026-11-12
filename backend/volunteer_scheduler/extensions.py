"""Unbound extensions shared by the factory and future models/services."""

from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
login_manager = LoginManager()
migrate = Migrate()


@login_manager.user_loader
def load_user(user_id):
    """No authenticated users exist until the authentication model is implemented."""
    return None
