"""Verify the API contract, extension setup, and non-destructive startup."""

import sqlite3

import pytest
from flask import Flask
from flask_login import current_user
from sqlalchemy import inspect, text

from volunteer_scheduler import create_app
from volunteer_scheduler.config import DEFAULT_DATABASE_URI, PROJECT_ROOT, load_config
from volunteer_scheduler.extensions import db, login_manager
from volunteer_scheduler.models import __all__ as model_names


def test_application_creation(app):
    assert isinstance(app, Flask)
    assert "api" in app.blueprints
    assert app.extensions["sqlalchemy"] is db
    assert "migrate" in app.extensions


def test_testing_ignores_deployment_database(monkeypatch):
    monkeypatch.setenv("SQLALCHEMY_DATABASE_URI", "sqlite:////must-not-be-used.sqlite3")
    first = create_app({"TESTING": True})
    second = create_app({"TESTING": True})
    with first.app_context():
        db.session.execute(text("CREATE TABLE isolated (id INTEGER)"))
        db.session.commit()
    with second.app_context():
        assert inspect(db.engine).get_table_names() == []
    assert first.config["SQLALCHEMY_DATABASE_URI"] == "sqlite:///:memory:"
    assert second.config["TESTING"] is True


def test_environment_is_loaded_per_app(monkeypatch, tmp_path):
    uri = f"sqlite:///{tmp_path / 'configured.sqlite3'}"
    monkeypatch.setenv("SQLALCHEMY_DATABASE_URI", uri)
    monkeypatch.setenv("SECRET_KEY", "environment-secret")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    app = create_app()
    assert app.config["SQLALCHEMY_DATABASE_URI"] == uri
    assert app.secret_key == "environment-secret"
    assert app.config["SESSION_COOKIE_SECURE"] is True
    monkeypatch.setenv("SECRET_KEY", "changed-secret")
    assert create_app().secret_key == "changed-secret"
    assert not (tmp_path / "configured.sqlite3").exists()


def test_default_database_path(monkeypatch):
    monkeypatch.delenv("SQLALCHEMY_DATABASE_URI", raising=False)
    assert load_config()["SQLALCHEMY_DATABASE_URI"] == DEFAULT_DATABASE_URI
    assert DEFAULT_DATABASE_URI == f"sqlite:///{PROJECT_ROOT / 'var' / 'volunteer_desk.sqlite3'}"


def test_database_connectivity_without_automatic_schema(app):
    with app.app_context():
        assert db.session.execute(text("SELECT 1")).scalar_one() == 1
        assert inspect(db.engine).get_table_names() == []


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.is_json
    assert response.json == {"status": "ok", "service": "volunteer-desk-api"}


@pytest.mark.parametrize("url", ["/api/unknown", "/api/auth", "/api/events"])
def test_unknown_api_route(client, url):
    response = client.get(url)
    assert response.status_code == 404
    assert response.json == {"error": "not_found", "message": "Resource not found."}


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
def test_unsupported_method(client, method):
    response = getattr(client, method)("/api/health")
    assert response.status_code == 405
    assert response.json["error"] == "method_not_allowed"
    assert "GET" in response.headers["Allow"]


def test_login_manager_allows_anonymous_requests(app, client):
    assert app.login_manager is login_manager
    with app.test_request_context():
        assert current_user.is_anonymous
    with client.session_transaction() as session:
        session["_user_id"] = "obsolete-user"
    assert client.get("/api/health").status_code == 200
    with app.test_request_context():
        assert current_user.is_anonymous
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


def test_unexpected_error_is_generic(app, caplog):
    app.config.update(TESTING=False, DEBUG=False)

    @app.get("/api/test-failure")
    def fail():
        raise RuntimeError("private-database-credentials")

    response = app.test_client().get("/api/test-failure")
    assert response.status_code == 500
    assert response.json == {
        "error": "internal_server_error", "message": "An unexpected error occurred."
    }
    assert b"private-database-credentials" not in response.data
    assert "private-database-credentials" in caplog.text


def test_startup_preserves_existing_database(tmp_path):
    database = tmp_path / "existing.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE existing_records (value TEXT)")
        connection.execute("INSERT INTO existing_records VALUES ('keep me')")
    original = database.read_bytes()
    for _ in range(2):
        app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database}"})
        assert app.test_client().get("/api/health").status_code == 200
        with app.app_context():
            assert db.session.execute(text("SELECT value FROM existing_records")).scalar_one() == "keep me"
            assert inspect(db.engine).get_table_names() == ["existing_records"]
            db.session.remove()
            db.engine.dispose()
        assert database.read_bytes() == original


def test_startup_does_not_create_database_file(tmp_path):
    database = tmp_path / "uncreated.sqlite3"
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database}"})
    assert app.test_client().get("/api/health").status_code == 200
    assert not database.exists()


def test_migration_initialization_is_explicit(tmp_path):
    database = tmp_path / "migrated.sqlite3"
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database}"})
    assert not database.exists()
    result = app.test_cli_runner().invoke(args=["db", "upgrade"])
    assert result.exit_code == 0, result.output
    with app.app_context():
        assert set(inspect(db.engine).get_table_names()) == {"alembic_version", *db.metadata.tables}
        assert len(db.metadata.tables) == len(model_names) == 36
        assert db.session.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "0011_final_features"
        db.session.remove()
        db.engine.dispose()
