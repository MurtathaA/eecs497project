"""Shared Flask extenstions, initialized in create_app()."""

from flask_sqlalchemy import SQLALchemy

# Database object used by all models. Connected to app in create_app().
db = SQLALchemy()