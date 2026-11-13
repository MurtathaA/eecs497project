"""Production-only guard for trusted local identity/membership provisioning."""
import sys
import os
from functools import wraps

import click
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from flask import current_app
from sqlalchemy.exc import SQLAlchemyError

from .config import PROJECT_ROOT
from .extensions import db


def production_target(url):
    """Return only a non-credential target label, requiring explicit PostgreSQL TLS."""
    if (url.drivername != 'postgresql+psycopg' or not url.host or not url.database
            or url.query.get('sslmode') not in {'require', 'verify-ca', 'verify-full'}):
        raise click.ClickException('Production provisioning requires a PostgreSQL URL with sslmode=require (or verify-ca/verify-full).')
    if ({'host', 'hostaddr', 'port', 'dbname', 'database', 'service', 'servicefile', 'options'} & url.query.keys()
            or any(os.environ.get(key) for key in ('PGHOSTADDR', 'PGSERVICE', 'PGSERVICEFILE', 'PGOPTIONS'))):
        raise click.ClickException('Remove PostgreSQL routing/schema overrides before confirming the production target.')
    if any(not value.isprintable() or any(char.isspace() for char in value)
           for value in (url.host, url.database)):
        raise click.ClickException('Invalid production target hostname/database.')
    # Do not echo URL, username, password, query parameters, or environment values.
    return f'{url.host}:{url.port or 5432}/{url.database}'


def verify_schema():
    """Read-only head comparison: no migration, stamping, or schema creation."""
    expected = set(ScriptDirectory(str(PROJECT_ROOT / 'migrations')).get_heads())
    try:
        with db.engine.connect() as connection:
            actual = set(MigrationContext.configure(connection).get_current_heads())
    except SQLAlchemyError:
        raise click.ClickException('Cannot verify database migrations. Check external access, TLS, and the intended database; no provisioning performed.') from None
    if not actual or actual != expected:
        raise click.ClickException('Database migrations do not match this checkout. Stop and verify the deployed release and migration status; no provisioning performed.')
    click.echo('Database migrations match this checkout.')


def guarded_provisioning(function):
    """Require interactive target confirmation before connecting in production."""
    @wraps(function)
    def guarded(*args, **kwargs):
        production = current_app.config['APP_ENV'] == 'production'
        if production:
            target = production_target(db.engine.url)
            if not sys.stdin.isatty():
                raise click.ClickException('Production provisioning requires an interactive terminal; do not pipe credentials or use redirected input.')
            click.echo(f'Production database target: {target}')
            click.echo('Compare this hostname, port, and database with Render before continuing.')
            expected = f'PROVISION {target}'
            confirmation = click.prompt(f'Type {expected} to connect and provision', type=str)
            if confirmation != expected:
                raise click.ClickException('Target confirmation did not match. No database connection or provisioning performed.')
            verify_schema()
        try:
            return function(*args, **kwargs)
        except SQLAlchemyError:
            if not production:
                raise
            db.session.rollback()
            raise click.ClickException('Provisioning failed. Check the intended database and account state before retrying; database error details are suppressed.') from None
    return guarded
