#!/usr/bin/env python3
"""
Optional development seed data script.

Inserts one admin user so a freshly migrated, empty database has an
account to log into the Dashboard API with, without needing a real
Telegram `/start` interaction first.

Usage:
    python scripts/seed_data.py

Idempotent: re-running it does not create a duplicate (checks for an
existing row by `telegram_id` first).
"""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import select

from src.config.logger import get_logger, setup_logging
from src.infrastructure.database.models.user_model import UserModel
from src.infrastructure.database.session import dispose_engine, get_session_factory
from src.infrastructure.security.password_hasher import PasswordHasher

logger = get_logger(__name__)

_SEED_ADMIN_TELEGRAM_ID = 1
_SEED_ADMIN_USERNAME = "seed_admin"


async def _seed_admin_user() -> None:
    session_factory = get_session_factory()
    async with session_factory() as session:
        existing = await session.execute(
            select(UserModel).where(UserModel.telegram_id == _SEED_ADMIN_TELEGRAM_ID)
        )
        if existing.scalar_one_or_none() is not None:
            logger.info("Seed admin user already exists; skipping.")
            return

        hasher = PasswordHasher()
        admin = UserModel(
            id=str(uuid.uuid4()),
            telegram_id=_SEED_ADMIN_TELEGRAM_ID,
            username=_SEED_ADMIN_USERNAME,
            role="admin",
            hashed_password=hasher.hash("change-me-immediately"),
        )
        session.add(admin)
        await session.commit()
        logger.info("Seeded admin user '%s' (telegram_id=%s).", _SEED_ADMIN_USERNAME, _SEED_ADMIN_TELEGRAM_ID)


async def _main() -> None:
    setup_logging()
    logger.info("Seeding development data ...")
    try:
        await _seed_admin_user()
    finally:
        await dispose_engine()
    logger.info("Seeding complete.")


if __name__ == "__main__":
    asyncio.run(_main())
