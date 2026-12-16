#!/usr/bin/env python3
import asyncio
import websockets
import json
import sys

async def test_youtube_autoplay():
    uri = "ws://localhost:8000/ws"
    
    print("🔗 Connecting to WebSocket...")
    
    try:
        async with websockets.connect(uri) as websocket:
            print("✅ Connected!\n")
            
            message = "play machayenge on youtube"
            print(f"📤 Sending: '{message}'")
            await websocket.send(message)
            
            response = await websocket.recv()
            data = json.loads(response)
            
            print(f"\n📥 Response: {data.get('response', 'N/A')[:50]}")
            
            steps = data.get('metadata', {}).get('steps', [])
            
            print(f"\n🎬 Automation Steps: {len(steps)}")
            print("=" * 60)
            
            for i, step in enumerate(steps, 1):
                action = step.get('action')
                msg = step.get('message', '')
                selector = step.get('selector', '')
                optional = step.get('optional', False)
                
                print(f"\n{i}. {action}")
                if msg:
                    print(f"   📢 {msg}")
                if selector:
                    sel_short = selector[:45] + "..." if len(selector) > 45 else selector
                    print(f"   🎯 {sel_short}")
                if optional:
                    print(f"   ✨ Optional")
            
            print("\n" + "=" * 60)
            
            if len(steps) == 5:
                play_btn = steps[4]
                if 'ytp' in play_btn.get('selector', ''):
                    print("\n✅ SUCCESS! Auto-play feature deployed!")
                    print("✅ Play button step confirmed!")
                    if play_btn.get('optional'):
                        print("✅ Graceful autoplay handling enabled!")
                    return True
            
            print(f"\n❌ Expected 5 steps, got {len(steps)}")
            return False
                
    except Exception as e:
        print(f"\n❌ Error: {e}")
        return False

if __name__ == "__main__":
    result = asyncio.run(test_youtube_autoplay())
    sys.exit(0 if result else 1)
