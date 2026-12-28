import uuid
from enum import StrEnum

from sqlalchemy import Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Role(StrEnum):
    ADMIN = "admin"
    MEMBER = "member"


class Tier(StrEnum):
    FREE = "free"
    PRO = "pro"


def _enum_column(enum_cls: type[StrEnum], name: str) -> Enum:
    """A VARCHAR + CHECK constraint storing the enum's *value* ("admin"), not names."""
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda e: [member.value for member in e],
    )


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(320), unique=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_enum_column(Role, "role"), default=Role.MEMBER)
    tier: Mapped[Tier] = mapped_column(_enum_column(Tier, "tier"), default=Tier.FREE)
    username: Mapped[str] = mapped_column(String(255))
