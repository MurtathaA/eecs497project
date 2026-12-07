"""Backend fixtures never use the developer database."""

import pytest

from volunteer_scheduler import create_app
from volunteer_scheduler.extensions import db


@pytest.fixture
def app():
    app = create_app({"TESTING": True, "SECRET_KEY": "test-only", "NOTIFICATION_MODE": "simulation"})
    yield app
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


@pytest.fixture
def client(app):
    return app.test_client()
