"""Controlled, idempotent seed script for initial company & administrator setup.

Usage:
    python -m app.scripts.seed

Required environment variables (loaded from backend/.env or process env):
    DATABASE_URL
    SEED_ADMIN_EMAIL
    SEED_ADMIN_PASSWORD

Optional environment variables:
    SEED_COMPANY_NAME (default: "Northstar Logistics")
    SEED_COMPANY_SLUG (default: "northstar-logistics")
    SEED_ADMIN_FULL_NAME (default: "System Administrator")
"""

import logging
import sys

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.services.auth_service import seed_initial_company_and_admin

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def main() -> int:
    settings = get_settings()

    if not settings.database_url:
        logger.error("DATABASE_URL is not configured.")
        return 1

    if not settings.seed_admin_email or not settings.seed_admin_password:
        logger.error(
            "SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD must be set before running the seed script."
        )
        return 1

    if settings.seed_admin_password == "REPLACE_WITH_STRONG_PASSWORD":
        logger.error("Refusing to seed with placeholder SEED_ADMIN_PASSWORD.")
        return 1

    if len(settings.seed_admin_password) < 8:
        logger.error("SEED_ADMIN_PASSWORD must be at least 8 characters long.")
        return 1

    session_factory = get_session_factory()
    db = session_factory()
    try:
        company_created, user_created = seed_initial_company_and_admin(
            db,
            company_name=settings.seed_company_name,
            company_slug=settings.seed_company_slug,
            admin_email=settings.seed_admin_email,
            admin_full_name=settings.seed_admin_full_name,
            admin_password=settings.seed_admin_password,
        )
        if user_created:
            logger.info(
                "Seed completed (company_created=%s, admin_created=True).",
                company_created,
            )
        else:
            logger.info(
                "Seed completed (company_created=%s, admin_created=False; existing admin preserved).",
                company_created,
            )
        return 0
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("Database error during seed: %s", exc.__class__.__name__)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
