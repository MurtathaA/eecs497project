"""Trusted operator-only provisioning, never exposed as HTTP bootstrap routes."""

import click
from flask.cli import with_appcontext
from sqlalchemy.exc import IntegrityError

from .extensions import db
from .models import AuthSession, Organization, OrganizationMembership, User
from .models.common import normalized_email, required_text, utc_now
from .provisioning import guarded_provisioning


@click.group("auth")
def auth_cli():
    """Provision users and organization coordinators as a trusted operator."""


@auth_cli.command("create-user")
@click.option("--email", prompt=True)
@click.option("--display-name", prompt=True)
@with_appcontext
@guarded_provisioning
def create_user(email, display_name):
    try:
        email = normalized_email(email)
        display_name = required_text(display_name)
        if len(display_name) > 200:
            raise ValueError("Display name must be at most 200 characters")
    except ValueError as error:
        raise click.ClickException(str(error)) from None
    if db.session.scalar(db.select(User.id).where(User.email == email)):
        raise click.ClickException("A user with that email already exists.")
    password = click.prompt("Password", hide_input=True, confirmation_prompt=True)
    user = User(email=email, display_name=display_name)
    try:
        user.set_password(password)
    except ValueError as error:
        raise click.ClickException(str(error)) from None
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise click.ClickException("Unable to create user; check account data and duplicates.") from None
    click.echo("User created.")


@auth_cli.command("set-password")
@click.option("--email", required=True)
@with_appcontext
@guarded_provisioning
def set_password(email):
    """Provision a legacy identity or rotate credentials as a trusted operator."""
    try:
        email = normalized_email(email)
    except ValueError as error:
        raise click.ClickException(str(error)) from None
    user = db.session.scalar(db.select(User).where(User.email == email))
    if user is None:
        raise click.ClickException("An existing user is required.")
    password = click.prompt("Password", hide_input=True, confirmation_prompt=True)
    try:
        user.set_password(password)
    except ValueError as error:
        raise click.ClickException(str(error)) from None
    db.session.commit()
    click.echo("Password updated; existing login sessions revoked.")


@auth_cli.command("grant-coordinator")
@click.option("--email", required=True)
@click.option("--organization-id", required=True)
@with_appcontext
@guarded_provisioning
def grant_coordinator(email, organization_id):
    grant_membership(email, organization_id, "coordinator")
    click.echo("Coordinator membership granted.")


@auth_cli.command("grant-volunteer")
@click.option("--email", required=True)
@click.option("--organization-id", required=True)
@with_appcontext
@guarded_provisioning
def grant_volunteer(email, organization_id):
    """Add an existing active account; profile access still requires coordinator review."""
    grant_membership(email, organization_id, "volunteer")
    click.echo("Volunteer membership granted; a coordinator must grant profile access separately.")


def grant_membership(email, organization_id, role):
    try:
        email = normalized_email(email)
    except ValueError as error:
        raise click.ClickException(str(error)) from None
    user = db.session.scalar(db.select(User).where(User.email == email))
    organization = db.session.get(Organization, organization_id)
    if user is None or not user.is_active or organization is None:
        raise click.ClickException("An active user and existing organization are required.")
    membership = db.session.scalar(db.select(OrganizationMembership).where(
        OrganizationMembership.organization_id == organization_id,
        OrganizationMembership.user_id == user.id,
    ))
    if membership is not None:
        raise click.ClickException("Membership already exists; changes require explicit administrative review.")
    db.session.add(OrganizationMembership(organization_id=organization_id, user_id=user.id, role=role))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise click.ClickException("Unable to grant membership; check existing memberships.") from None


@auth_cli.command("prune-sessions")
@with_appcontext
def prune_sessions():
    """Remove expired login-session metadata only."""
    result = db.session.execute(db.delete(AuthSession).where(AuthSession.expires_at <= utc_now()))
    db.session.commit()
    click.echo(f"Removed {result.rowcount} expired login sessions.")
