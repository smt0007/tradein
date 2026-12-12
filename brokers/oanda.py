# =============================================================================
# brokers/oanda.py
# OANDA v20 REST adapter (practice + live).
#
# Docs: https://developer.oanda.com/rest-live-v20/introduction/
#
# Environment:
#   OANDA_ACCOUNT_ID   e.g. 101-004-1234567-001
#   OANDA_API_TOKEN    personal access token
#   OANDA_ENV          practice (default) or live
# =============================================================================

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import pandas as pd
import requests

from config.secrets import OANDA_ACCOUNT_ID, OANDA_API_TOKEN, OANDA_ENV


PRACTICE_URL = "https://api-fxpractice.oanda.com"
LIVE_URL = "https://api-fxtrade.oanda.com"
API_VERSION = "v3"


class OandaError(RuntimeError):
    """Raised when the OANDA API returns an error."""

    def __init__(self, message: str, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


@dataclass(frozen=True)
class AccountSummary:
    account_id: str
    currency: str
    balance: float
    nav: float
    unrealized_pl: float
    margin_available: float
    margin_used: float
    open_trade_count: int
    open_position_count: int
    created_time: str | None = None


@dataclass(frozen=True)
class InstrumentInfo:
    name: str
    display_name: str
    pip_location: int
    display_precision: int
    trade_units_precision: int
    minimum_trade_size: float
    type: str

    @property
    def pip_size(self) -> float:
        return 10.0 ** self.pip_location


class OandaClient:
    """Thin, typed wrapper around the OANDA v20 REST API."""

    def __init__(
        self,
        account_id: str | None = None,
        token: str | None = None,
        env: str | None = None,
        timeout: int = 25,
        max_retries: int = 3,
    ) -> None:
        self.account_id = (account_id or OANDA_ACCOUNT_ID).strip()
        self.token = (token or OANDA_API_TOKEN).strip()
        self.env = (env or OANDA_ENV or "practice").strip().lower()
        self.timeout = timeout
        self.max_retries = max_retries

        if not self.account_id:
            raise OandaError(
                "OANDA_ACCOUNT_ID is not set. Add it to the project .env file."
            )
        if not self.token:
            raise OandaError(
                "OANDA_API_TOKEN is not set. Add it to the project .env file."
            )

        self.base_url = LIVE_URL if self.env == "live" else PRACTICE_URL
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "Accept-Datetime-Format": "RFC3339",
                "User-Agent": "PTM-Forex/2.0",
            }
        )

    # ------------------------------------------------------------------
    # Low-level request
    # ------------------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/{API_VERSION}{path}"
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                response = self.session.request(
                    method,
                    url,
                    params=params,
                    json=json_body,
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                last_error = exc
                if attempt < self.max_retries:
                    time.sleep(0.75 * 2 ** (attempt - 1))
                    continue
                raise OandaError(f"Network error calling OANDA: {exc}") from exc

            if response.status_code == 429 or response.status_code >= 500:
                last_error = OandaError(
                    f"OANDA transient error {response.status_code}",
                    status=response.status_code,
                )
                if attempt < self.max_retries:
                    time.sleep(1.0 * 2 ** (attempt - 1))
                    continue

            if response.status_code >= 400:
                code = None
                message = response.text
                try:
                    payload = response.json()
                    message = payload.get("errorMessage", message)
                    code = payload.get("errorCode")
                except ValueError:
                    pass
                raise OandaError(message, status=response.status_code, code=code)

            try:
                return response.json()
            except ValueError as exc:
                raise OandaError(f"Invalid JSON from OANDA: {response.text[:200]}") from exc

        raise OandaError(f"OANDA request failed: {last_error}")

    # ------------------------------------------------------------------
    # Account / instrument metadata
    # ------------------------------------------------------------------

    def get_account_summary(self) -> AccountSummary:
        payload = self._request("GET", f"/accounts/{self.account_id}/summary")
        account = payload.get("account", {})
        return AccountSummary(
            account_id=account.get("id", self.account_id),
            currency=account.get("currency", "USD"),
            balance=float(account.get("balance", 0.0)),
            nav=float(account.get("NAV", 0.0)),
            unrealized_pl=float(account.get("unrealizedPL", 0.0)),
            margin_available=float(account.get("marginAvailable", 0.0)),
            margin_used=float(account.get("marginUsed", 0.0)),
            open_trade_count=int(account.get("openTradeCount", 0)),
            open_position_count=int(account.get("openPositionCount", 0)),
            created_time=account.get("createdTime"),
        )

    def get_instruments(self) -> list[InstrumentInfo]:
        payload = self._request(
            "GET", f"/accounts/{self.account_id}/instruments"
        )
        out: list[InstrumentInfo] = []
        for item in payload.get("instruments", []):
            out.append(
                InstrumentInfo(
                    name=item.get("name", ""),
                    display_name=item.get("displayName", ""),
                    pip_location=int(item.get("pipLocation", -4)),
                    display_precision=int(item.get("displayPrecision", 5)),
                    trade_units_precision=int(item.get("tradeUnitsPrecision", 0)),
                    minimum_trade_size=float(item.get("minimumTradeSize", 1)),
                    type=item.get("type", ""),
                )
            )
        return out

    def get_instrument(self, instrument: str) -> InstrumentInfo:
        for info in self.get_instruments():
            if info.name == instrument:
                return info
        raise OandaError(f"Instrument {instrument!r} is not available on this account")

    # ------------------------------------------------------------------
    # Market data
    # ------------------------------------------------------------------

    def get_candles(
        self,
        instrument: str,
        granularity: str = "H1",
        count: int = 500,
        price: str = "M",
        include_incomplete: bool = False,
        from_time: str | None = None,
        to_time: str | None = None,
    ) -> pd.DataFrame:
        params: dict[str, Any] = {
            "granularity": granularity,
            "price": price,
            "count": min(int(count), 5000),
        }
        if from_time:
            params.pop("count", None)
            params["from"] = from_time
        if to_time:
            params["to"] = to_time

        payload = self._request(
            "GET", f"/instruments/{instrument}/candles", params=params
        )

        rows = []
        for candle in payload.get("candles", []):
            if not include_incomplete and not candle.get("complete", False):
                continue
            prices = candle.get(price, {}) or candle.get("mid", {})
            rows.append(
                {
                    "timestamp": candle["time"],
                    "open": float(prices.get("o")),
                    "high": float(prices.get("h")),
                    "low": float(prices.get("l")),
                    "close": float(prices.get("c")),
                    "volume": int(candle.get("volume", 0)),
                }
            )

        if not rows:
            return pd.DataFrame()

        frame = pd.DataFrame(rows)
        frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True)
        frame = frame.set_index("timestamp").sort_index()
        return frame

    def get_pricing(self, instrument: str) -> dict[str, Any]:
        payload = self._request(
            "GET",
            f"/accounts/{self.account_id}/pricing",
            params={"instruments": instrument},
        )
        prices = payload.get("prices", [])
        if not prices:
            raise OandaError(f"No pricing returned for {instrument}")
        price = prices[0]
        bid = float(price["bids"][0]["price"])
        ask = float(price["asks"][0]["price"])
        return {
            "instrument": instrument,
            "time": price.get("time"),
            "bid": bid,
            "ask": ask,
            "mid": (bid + ask) / 2.0,
            "spread": ask - bid,
            "tradeable": bool(price.get("tradeable", True)),
        }

    def get_conversion_rate(self, from_currency: str, to_currency: str) -> float:
        """Return how many *to_currency* units one *from_currency* unit buys."""
        a, b = from_currency.upper(), to_currency.upper()
        if a == b:
            return 1.0

        def mid(instrument: str) -> float:
            return float(self.get_pricing(instrument)["mid"])

        try:
            return mid(f"{a}_{b}")
        except OandaError:
            pass
        try:
            return 1.0 / mid(f"{b}_{a}")
        except OandaError:
            pass
        # Triangulate through USD.
        try:
            if b == "USD":
                return mid(f"{a}_USD")
            if a == "USD":
                return mid(f"USD_{b}")
            return mid(f"{a}_USD") * mid(f"USD_{b}")
        except OandaError as exc:
            raise OandaError(f"Cannot convert {a}->{b}: {exc}") from exc

    # ------------------------------------------------------------------
    # Trading
    # ------------------------------------------------------------------

    def create_market_order(
        self,
        instrument: str,
        units: int,
        stop_loss_price: float | None = None,
        take_profit_price: float | None = None,
        client_tag: str | None = None,
        comment: str | None = None,
    ) -> dict[str, Any]:
        """
        Place a market order with optional attached SL/TP.

        Positive units = long, negative = short.
        Returns the parsed order-fill transaction.
        """
        if units == 0:
            raise OandaError("units must be non-zero")

        order: dict[str, Any] = {
            "type": "MARKET",
            "instrument": instrument,
            "units": str(int(units)),
            "timeInForce": "FOK",
            "positionFill": "DEFAULT",
        }
        if stop_loss_price is not None:
            order["stopLossOnFill"] = {
                "price": f"{stop_loss_price:.5f}",
                "timeInForce": "GTC",
            }
        if take_profit_price is not None:
            order["takeProfitOnFill"] = {
                "price": f"{take_profit_price:.5f}",
                "timeInForce": "GTC",
            }
        if client_tag or comment:
            order["clientExtensions"] = {
                "tag": (client_tag or "")[:128],
                "comment": (comment or "")[:128],
            }

        payload = self._request(
            "POST",
            f"/accounts/{self.account_id}/orders",
            json_body={"order": order},
        )

        if "orderCancelTransaction" in payload:
            reason = payload["orderCancelTransaction"].get("reason", "unknown")
            raise OandaError(f"Order cancelled: {reason}")

        fill = payload.get("orderFillTransaction")
        if not fill:
            raise OandaError(f"Order was not filled: {payload}")

        trade = (fill.get("tradeOpened") or {})
        return {
            "order_id": fill.get("id"),
            "price": float(fill.get("price", 0.0)),
            "units": float(fill.get("units", units)),
            "trade_id": trade.get("tradeID"),
            "pl": float(fill.get("pl", 0.0)),
            "account_balance": float(fill.get("accountBalance", 0.0)),
            "time": fill.get("time"),
            "raw": payload,
        }

    def get_open_trades(self) -> list[dict[str, Any]]:
        payload = self._request("GET", f"/accounts/{self.account_id}/openTrades")
        trades = []
        for trade in payload.get("trades", []):
            trades.append(
                {
                    "trade_id": trade.get("id"),
                    "instrument": trade.get("instrument"),
                    "units": float(trade.get("currentUnits", 0.0)),
                    "price": float(trade.get("price", 0.0)),
                    "unrealized_pl": float(trade.get("unrealizedPL", 0.0)),
                    "realized_pl": float(trade.get("realizedPL", 0.0)),
                    "open_time": trade.get("openTime"),
                    "stop_loss": _order_price(trade.get("stopLossOrder")),
                    "take_profit": _order_price(trade.get("takeProfitOrder")),
                    "client_tag": (trade.get("clientExtensions") or {}).get("tag"),
                }
            )
        return trades

    def get_trade(self, trade_id: str) -> dict[str, Any]:
        payload = self._request(
            "GET", f"/accounts/{self.account_id}/trades/{trade_id}"
        )
        return payload.get("trade", {})

    def close_trade(self, trade_id: str, units: str = "ALL") -> dict[str, Any]:
        payload = self._request(
            "PUT",
            f"/accounts/{self.account_id}/trades/{trade_id}/close",
            json_body={"units": units},
        )
        if "orderCancelTransaction" in payload:
            reason = payload["orderCancelTransaction"].get("reason", "unknown")
            raise OandaError(f"Close cancelled: {reason}")
        fill = payload.get("orderFillTransaction", {})
        return {
            "order_id": fill.get("id"),
            "price": float(fill.get("price", 0.0)),
            "pl": float(fill.get("pl", 0.0)),
            "time": fill.get("time"),
            "raw": payload,
        }

    def set_trade_orders(
        self,
        trade_id: str,
        stop_loss_price: float | None = None,
        take_profit_price: float | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if stop_loss_price is not None:
            body["stopLoss"] = {
                "price": f"{stop_loss_price:.5f}",
                "timeInForce": "GTC",
            }
        if take_profit_price is not None:
            body["takeProfit"] = {
                "price": f"{take_profit_price:.5f}",
                "timeInForce": "GTC",
            }
        if not body:
            return {}
        return self._request(
            "PUT",
            f"/accounts/{self.account_id}/trades/{trade_id}/orders",
            json_body=body,
        )

    def get_transactions(
        self,
        from_time: str,
        to_time: str | None = None,
        transaction_type: str | None = None,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"from": from_time}
        if to_time:
            params["to"] = to_time
        if transaction_type:
            params["type"] = transaction_type
        payload = self._request(
            "GET", f"/accounts/{self.account_id}/transactions", params=params
        )
        return payload.get("transactions", [])

    # ------------------------------------------------------------------
    # Health
    # ------------------------------------------------------------------

    def check(self) -> dict[str, Any]:
        """Validate credentials and return a concise status dictionary."""
        summary = self.get_account_summary()
        return {
            "ok": True,
            "env": self.env,
            "account_id": summary.account_id,
            "currency": summary.currency,
            "balance": summary.balance,
            "nav": summary.nav,
            "margin_available": summary.margin_available,
            "open_trades": summary.open_trade_count,
            "server_time": datetime.now(timezone.utc).isoformat(),
        }


def _order_price(order: dict[str, Any] | None) -> float | None:
    if not order:
        return None
    try:
        return float(order.get("price"))
    except (TypeError, ValueError):
        return None


__all__ = [
    "OandaClient",
    "OandaError",
    "AccountSummary",
    "InstrumentInfo",
    "PRACTICE_URL",
    "LIVE_URL",
]
