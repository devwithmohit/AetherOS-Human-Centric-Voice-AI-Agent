import asyncio
import websockets
import json

async def test():
    async with websockets.connect("ws://localhost:8000/ws") as ws:
        # First message is connection info
        conn_msg = await ws.recv()
        print(f"Connection: {json.loads(conn_msg).get('status')}\n")
        
        # Send command
        print("Sending: 'play machayenge on youtube'")
        await ws.send("play machayenge on youtube")
        
        # Get actual response
        response = await ws.recv()
        data = json.loads(response)
        
        print(f"\nResponse: {data.get('response')}")
        print(f"Action: {data.get('action')}")
        
        steps = data.get('metadata', {}).get('steps', [])
        print(f"\nSteps: {len(steps)}")
        
        for i, step in enumerate(steps, 1):
            print(f"{i}. {step.get('action')} - {step.get('message', '')}")
            if step.get('optional'):
                print(f"   (optional)")
        
        if len(steps) == 5:
            print("\n✅ AUTO-PLAY DEPLOYED!")
        else:
            print(f"\n❌ Expected 5, got {len(steps)}")

asyncio.run(test())
