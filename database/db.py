# =============================================================================
# database/db.py
# Database initialisation and session factory for the Forex Intelligence
# Platform.
#
# Two public functions are exported:
#   init_db()           → creates the DB folder + all tables, returns engine
#   get_session(engine) → returns a new SQLAlchemy Session bound to `engine`
# =============================================================================

import os

from sqlalchemy import create_engine, Engine
from sqlalchemy.orm import Session

# Import our ORM base (which carries all table metadata) and settings.
from database.models import Base
from config.settings import DATABASE_PATH, DATABASE_URL


# ---------------------------------------------------------------------------
# init_db
# ---------------------------------------------------------------------------

def init_db() -> Engine:
    """
    Initialise the SQLite database for the Forex Intelligence Platform.

    Steps
    -----
    1. Create the ``database/`` directory on disk if it doesn't exist yet.
       (SQLite will error if the directory is missing, even though it creates
        the .db file automatically.)
    2. Build a SQLAlchemy engine pointing at the configured DATABASE_URL.
    3. Call ``Base.metadata.create_all(engine)`` to emit CREATE TABLE IF NOT
       EXISTS statements for every model that inherits from Base.
    4. Return the engine so callers can open sessions against it.

    Returns
    -------
    Engine
        A connected SQLAlchemy engine ready for use.
    """

    # Step 1 — Make sure the database folder exists.
    db_dir = os.path.dirname(DATABASE_PATH)
    os.makedirs(db_dir, exist_ok=True)   # no-op if folder already exists
    print(f"📁  Database directory ready: {db_dir}")

    # Step 2 — Create the engine.
    # check_same_thread=False is only needed for multi-threaded use, but it's
    # harmless for single-threaded scripts and avoids surprising errors later.
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False},
        echo=False,   # set to True to see raw SQL in the console during dev
    )
    print(f"🔌  Engine created → {DATABASE_URL}")

    # Step 3 — Create tables (idempotent; safe to call every run).
    Base.metadata.create_all(engine)
    print("✅  All tables created (or already existed).")

    return engine


# ---------------------------------------------------------------------------
# get_session
# ---------------------------------------------------------------------------

def get_session(engine: Engine) -> Session:
    """
    Open and return a new SQLAlchemy ORM Session.

    The caller is responsible for committing, rolling back, and closing the
    session.  Typical usage::

        session = get_session(engine)
        try:
            # ... do work ...
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    Parameters
    ----------
    engine : Engine
        A SQLAlchemy engine returned by ``init_db()``.

    Returns
    -------
    Session
        A fresh ORM session bound to the given engine.
    """

    return Session(bind=engine)
