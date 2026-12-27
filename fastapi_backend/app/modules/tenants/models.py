from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Tenant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A workspace. Every tenant-owned row in Folio points at one of these."""

    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(100))
