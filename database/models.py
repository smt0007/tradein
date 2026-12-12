# =============================================================================
# database/models.py
# SQLAlchemy ORM model definitions for the Forex Intelligence Platform.
#
# We use SQLAlchemy 2.x style (DeclarativeBase) so the code is compatible
# with Python 3.12 and modern async extensions should we need them later.
# =============================================================================

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    Float,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


# ---------------------------------------------------------------------------
# Base class
# ---------------------------------------------------------------------------

class Base(DeclarativeBase):
    """
    All ORM models inherit from this base.
    SQLAlchemy uses it to track the metadata (table definitions) and to
    generate CREATE TABLE statements via Base.metadata.create_all(engine).
    """
    pass


# ---------------------------------------------------------------------------
# Candle model
# ---------------------------------------------------------------------------

class Candle(Base):
    """
    Represents a single OHLCV candle for a given symbol / timeframe / bar time.

    Columns
    -------
    id          : Auto-incrementing primary key (internal use only).
    symbol      : Clean pair name, e.g. "EURUSD".  Max 20 chars.
    timeframe   : Our internal label: "M15", "H1", or "D1".
    timestamp   : Opening time of the candle, stored with timezone info
                  (UTC) so cross-timezone comparisons are safe.
    open        : Opening price of the bar.
    high        : Highest traded price within the bar.
    low         : Lowest traded price within the bar.
    close       : Closing price of the bar.
    volume      : Traded volume reported by Yahoo Finance.

    Constraints
    -----------
    uq_candle   : A composite unique constraint on (symbol, timeframe, timestamp)
                  prevents the same bar from being inserted twice, even if the
                  ingestion pipeline is run multiple times.
    """

    __tablename__ = "candles"

    # Primary key — let SQLite auto-assign it.
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Which pair this bar belongs to (stored as clean name, e.g. "EURUSD").
    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    # Timeframe label: M15 | H1 | D1.
    timeframe: Mapped[str] = mapped_column(String(10), nullable=False, index=True)

    # Bar open time.  timezone=True stores the UTC offset so we never lose
    # daylight-saving context when loading data back from the database.
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )

    # OHLCV price data — stored as double-precision floats.
    open:   Mapped[float] = mapped_column(Float, nullable=False)
    high:   Mapped[float] = mapped_column(Float, nullable=False)
    low:    Mapped[float] = mapped_column(Float, nullable=False)
    close:  Mapped[float] = mapped_column(Float, nullable=False)
    volume: Mapped[float] = mapped_column(Float, nullable=True)  # Yahoo sometimes omits volume for FX

    # ---------------------------------------------------------------------------
    # Table-level constraints
    # ---------------------------------------------------------------------------
    __table_args__ = (
        UniqueConstraint(
            "symbol",
            "timeframe",
            "timestamp",
            name="uq_candle",          # named constraint makes schema migrations easier
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<Candle {self.symbol} {self.timeframe} "
            f"{self.timestamp} O={self.open} H={self.high} "
            f"L={self.low} C={self.close}>"
        )
