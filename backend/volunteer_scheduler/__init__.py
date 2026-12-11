"""Volunteer Desk application factory."""

from flask import Flask, jsonify, send_from_directory
from pathlib import Path

from .config import DEFAULT_DATABASE_URI, PROJECT_ROOT, load_config, validate_config, database_uri
from .extensions import csrf, db, limiter, login_manager, migrate
from .security import init_security


def create_app(test_config=None):
    """Build an app without connecting to or changing the database schema."""
    app = Flask(__name__)
    app.config.from_mapping(load_config())
    if test_config is not None:
        if test_config.get("TESTING"):
            app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
        app.config.update(test_config)

    app.config["SQLALCHEMY_DATABASE_URI"] = database_uri(app.config["SQLALCHEMY_DATABASE_URI"])
    validate_config(app)
    from .production import init_production
    init_production(app)
    init_security(app)
    csrf.init_app(app)
    limiter.init_app(app)

    if app.config["SQLALCHEMY_DATABASE_URI"] == DEFAULT_DATABASE_URI:
        (PROJECT_ROOT / "var").mkdir(parents=True, exist_ok=True)

    if str(app.config["SQLALCHEMY_DATABASE_URI"]).startswith("postgresql+psycopg://"):
        options = app.config["SQLALCHEMY_ENGINE_OPTIONS"]
        for key, value in {"pool_size": 2, "max_overflow": 2, "pool_timeout": 10, "pool_recycle": 300,
                           "connect_args": {"connect_timeout": 10}}.items():
            options.setdefault(key, value)
    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db, directory=str(PROJECT_ROOT / "migrations"))

    from . import models  # Register metadata; this does not create tables.
    from .api import bp

    app.register_blueprint(bp)

    # Optional same-origin static serving for the self-hosted $0 deployment.
    # Render's existing separate static-site rewrite remains supported.
    frontend = app.config.get('FRONTEND_DIST')
    if frontend:
        frontend = Path(frontend).resolve()
        @app.get('/')
        def frontend_index():
            return send_from_directory(frontend,'index.html')

        @app.get('/assets/<path:filename>')
        def frontend_asset(filename):
            return send_from_directory(frontend / 'assets',filename)


    from .cli import auth_cli

    app.cli.add_command(auth_cli)
    from .notification_cli import notifications_cli
    app.cli.add_command(notifications_cli)

    @app.errorhandler(404)
    def not_found(error):
        return jsonify(error="not_found", message="Resource not found."), 404

    @app.errorhandler(405)
    def method_not_allowed(error):
        response = jsonify(error="method_not_allowed", message="Method not allowed.")
        response.status_code = 405
        response.headers["Allow"] = ", ".join(error.valid_methods or [])
        return response

    @app.errorhandler(500)
    def internal_server_error(error):
        return jsonify(error="internal_server_error", message="An unexpected error occurred."), 500

    return app
