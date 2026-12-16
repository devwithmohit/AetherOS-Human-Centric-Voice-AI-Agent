import asyncio
import websockets
import json

async def test():
    print("\n🎬 Starting YouTube automation test...")
    async with websockets.connect("ws://localhost:8000/ws") as ws:
        await ws.recv()
        
        msg = {"type": "message", "text": "play despacito on youtube"}
        await ws.send(json.dumps(msg))
        await ws.recv()  # processing
        await ws.recv()  # response
        
        print("✅ Automation triggered")
        print("⏰ Waiting 15 seconds for automation...")
        
        for i in range(15, 0, -1):
            print(f"   {i:2d}s remaining...", end='\r')
            await asyncio.sleep(1)
        
        print("\n\n📊 Check automation log:")
        print("   tail -50 /tmp/electron-automation.log\n")

asyncio.run(test())
