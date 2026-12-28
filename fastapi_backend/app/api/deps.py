from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings

SettingsDep = Annotated[Settings, Depends(get_settings)]


async def get_engine(request: Request) -> AsyncEngine:
    engine: AsyncEngine = request.app.state.engine
    return engine


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """One session per request: commit if the endpoint succeeded, roll back if it raised."""
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with sessionmaker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


EngineDep = Annotated[AsyncEngine, Depends(get_engine)]
# scope="function": commit runs when the endpoint returns, *before* the response is sent.
SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
