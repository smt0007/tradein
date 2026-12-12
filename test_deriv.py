import sys
sys.path.insert(0, r"C:\PTM")
import asyncio
import json
import websockets
from config.secrets import DERIV_TOKEN, DERIV_APP_ID

async def test():
    url = f"wss://ws.binaryws.com/websockets/v3?app_id={DERIV_APP_ID}"
    print(f"App ID : {DERIV_APP_ID}")
    print(f"Token  : {DERIV_TOKEN[:6]}...{DERIV_TOKEN[-4:]}")
    print("Connecting to Deriv...")
    try:
        async with websockets.connect(url) as ws:
            print("Connected OK")
            await ws.send(json.dumps({"authorize": DERIV_TOKEN}))
            resp = json.loads(await asyncio.wait_for(ws.recv(), 15))
            if "error" in resp:
                print(f"Auth error: {resp['error']['message']}")
            else:
                account = resp.get("authorize", {})
                print(f"Auth OK!")
                print(f"Account: {account.get('email','')}")
                print(f"Balance: {account.get('balance','')} {account.get('currency','')}")
                print(f"Type:    {account.get('account_type','')}")
    except Exception as e:
        print(f"Connection error: {e}")

asyncio.run(test())
