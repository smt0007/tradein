import sys
sys.path.insert(0, r"C:\PTM")

import json
import asyncio
import websockets

from config.secrets import DERIV_TOKEN, DERIV_APP_ID


DERIV_WS_URL = f"wss://ws.binaryws.com/websockets/v3?app_id={DERIV_APP_ID}"


async def _authorize(ws):
    """Send the authorize message and return the parsed response."""
    await ws.send(json.dumps({"authorize": DERIV_TOKEN}))
    auth = json.loads(await asyncio.wait_for(ws.recv(), 15))
    if "error" in auth:
        print(f"Auth error: {auth['error']['message']}")
        return None
    return auth


async def get_balance():
    try:
        async with websockets.connect(DERIV_WS_URL) as ws:
            if (await _authorize(ws)) is None:
                return None
            await ws.send(json.dumps({"balance": 1, "account": "current"}))
            response = json.loads(await asyncio.wait_for(ws.recv(), 15))
            if "error" in response:
                print(f"Balance error: {response['error']['message']}")
                return None
            return float(response["balance"]["balance"])
    except Exception as e:
        print(f"get_balance failed: {e}")
        return None


async def get_current_price(symbol="frxGBPUSD"):
    try:
        async with websockets.connect(DERIV_WS_URL) as ws:
            if (await _authorize(ws)) is None:
                return None
            await ws.send(json.dumps({"ticks": symbol}))
            response = json.loads(await asyncio.wait_for(ws.recv(), 15))
            if "error" in response:
                print(f"Ticks error: {response['error']['message']}")
                return None
            return float(response["tick"]["quote"])
    except Exception as e:
        print(f"get_current_price failed: {e}")
        return None


async def buy_contract(contract_type, stake, stop_loss_usd,
                        take_profit_usd, symbol="frxGBPUSD",
                        multiplier=100):
    try:
        async with websockets.connect(DERIV_WS_URL) as ws:
            if (await _authorize(ws)) is None:
                return None

            proposal_msg = {
                "proposal": 1,
                "amount": stake,
                "basis": "stake",
                "contract_type": contract_type,
                "currency": "USD",
                "symbol": symbol,
                "multiplier": multiplier,
                "limit_order": {
                    "stop_loss": stop_loss_usd,
                    "take_profit": take_profit_usd,
                },
            }
            await ws.send(json.dumps(proposal_msg))
            proposal_resp = json.loads(await asyncio.wait_for(ws.recv(), 15))

            if "error" in proposal_resp:
                print(f"Proposal error: {proposal_resp['error']['message']}")
                return None

            proposal_id = proposal_resp["proposal"]["id"]
            display_value = proposal_resp["proposal"]["display_value"]

            await ws.send(json.dumps({"buy": proposal_id, "price": stake}))
            buy_resp = json.loads(await asyncio.wait_for(ws.recv(), 15))

            if "error" in buy_resp:
                print(f"Buy error: {buy_resp['error']['message']}")
                return None

            contract_id = buy_resp["buy"]["contract_id"]
            buy_price = buy_resp["buy"]["buy_price"]

            return {
                "contract_id": contract_id,
                "contract_type": contract_type,
                "buy_price": buy_price,
                "symbol": symbol,
                "multiplier": multiplier,
                "stop_loss_usd": stop_loss_usd,
                "take_profit_usd": take_profit_usd,
                "display_value": display_value,
            }
    except Exception as e:
        print(f"buy_contract failed: {e}")
        return None


async def check_contract(contract_id):
    try:
        async with websockets.connect(DERIV_WS_URL) as ws:
            if (await _authorize(ws)) is None:
                return None
            await ws.send(json.dumps({
                "proposal_open_contract": 1,
                "contract_id": contract_id,
            }))
            response = json.loads(await asyncio.wait_for(ws.recv(), 15))

            if "error" in response:
                print(f"Check contract error: {response['error']['message']}")
                return None

            poc = response["proposal_open_contract"]
            status = poc.get("status", "open")
            profit = float(poc.get("profit", 0.0))
            is_sold = poc.get("is_sold", 0)

            return {
                "contract_id": contract_id,
                "status": status,
                "profit": profit,
                "is_open": not bool(is_sold),
            }
    except Exception as e:
        print(f"check_contract failed: {e}")
        return None


async def close_contract(contract_id):
    try:
        async with websockets.connect(DERIV_WS_URL) as ws:
            if (await _authorize(ws)) is None:
                return None
            await ws.send(json.dumps({"sell": contract_id, "price": 0}))
            response = json.loads(await asyncio.wait_for(ws.recv(), 15))

            if "error" in response:
                print(f"Close contract error: {response['error']['message']}")
                return None

            return float(response["sell"]["sold_for"])
    except Exception as e:
        print(f"close_contract failed: {e}")
        return None