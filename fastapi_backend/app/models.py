"""Import every model so Base.metadata knows all tables (Alembic reads this)."""

from app.core.db import Base
from app.modules.tenants.models import Tenant
from app.modules.users.models import User

__all__ = ["Base", "Tenant", "User"]
