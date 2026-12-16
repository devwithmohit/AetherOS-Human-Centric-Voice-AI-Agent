#!/usr/bin/env python3
"""
Test WebSocket message flow to verify YouTube automation
"""

import asyncio
import websockets
import json
import sys


async def test_youtube_command():
    uri = "ws://localhost:8000/ws"

    print("🔌 Connecting to WebSocket...")
    try:
        async with websockets.connect(uri) as websocket:
            # Wait for connection message
            connection_msg = await websocket.recv()
            print(f"✅ Connected: {json.loads(connection_msg).get('session_id')}")

            # Send YouTube command
            command = {"type": "message", "text": "open youtube and play machayenge"}

            print(f"\n📤 Sending: {command['text']}")
            await websocket.send(json.dumps(command))

            # Wait for responses
            print(f"\n📥 Waiting for responses...\n")

            response_count = 0
            max_responses = 3  # status, response, status

            while response_count < max_responses:
                try:
                    response = await asyncio.wait_for(websocket.recv(), timeout=10.0)
                    data = json.loads(response)
                    response_count += 1

                    msg_type = data.get("type")
                    print(f"[{response_count}] Type: {msg_type}")

                    if msg_type == "response":
                        print(f"    ✓ Text: {data.get('text', 'N/A')[:60]}")
                        print(f"    ✓ Intent: {data.get('intent')}")
                        print(f"    ✓ Executed: {data.get('executed')}")

                        # Check for execute instructions
                        if "execute" in data:
                            execute = data["execute"]
                            print(f"\n    🎯 Execute Instructions:")
                            print(f"       • URL: {execute.get('url', 'N/A')[:50]}...")

                        # Check for action
                        if "action" in data:
                            print(f"       • Action: {data['action']}")

                        # Check for metadata (THIS IS THE KEY FIELD!)
                        if "metadata" in data:
                            metadata = data["metadata"]
                            print(f"\n    📦 Metadata (FOR YOUTUBE AUTOMATION):")
                            print(f"       • Type: {metadata.get('type')}")
                            print(f"       • Topic: {metadata.get('topic')}")

                            steps = metadata.get("steps", [])
                            if steps:
                                print(f"       • Steps: {len(steps)} automation steps")
                                for i, step in enumerate(steps, 1):
                                    action = step.get("action")
                                    selector = step.get(
                                        "selector", step.get("url", "N/A")
                                    )[:30]
                                    print(f"         {i}. {action} - {selector}")

                                print(f"\n    ✅ YOUTUBE AUTOMATION READY!")
                            else:
                                print(f"       ❌ No steps found!")
                        else:
                            print(
                                f"\n    ❌ METADATA MISSING! YouTube automation won't work!"
                            )

                    elif msg_type == "status":
                        print(f"    Status: {data.get('status')}")

                    print()

                except asyncio.TimeoutError:
                    print("⏱️ Timeout waiting for response")
                    break

            print("\n" + "=" * 60)
            print("📊 Test Summary:")
            print("=" * 60)

    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    print("🧪 WebSocket YouTube Automation Test")
    print("=" * 60 + "\n")
    asyncio.run(test_youtube_command())
