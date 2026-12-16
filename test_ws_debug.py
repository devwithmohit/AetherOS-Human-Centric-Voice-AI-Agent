import asyncio
import websockets
import json

async def debug():
    async with websockets.connect("ws://localhost:8000/ws") as ws:
        await ws.send("play machayenge on youtube")
        response = await ws.recv()
        data = json.loads(response)
        print(json.dumps(data, indent=2))

asyncio.run(debug())
