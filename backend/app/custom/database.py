from sqlalchemy.orm import DeclarativeBase

VERSION_TABLE = "custom_alembic_version"


class CustomBase(DeclarativeBase):
    """Base for tables of our own. Name them custom_<module>_<thing>.

    Separate from the core's Base, with its own migrations and version table, so that the
    core's migration history never forks and an upstream update never waits on ours. Reference
    core rows by id; put a foreign key to clothing_items or users only in the migration, with
    ondelete="CASCADE", because the core's tables are not part of this metadata.
    """
