"""
Quick WebSocket test client for ECG streaming.
Run: python test_ws.py
"""
import asyncio
import json
import websockets


async def test_ecg_stream():
    # Connect to patient 1, record 1 (change these IDs to match your DB)
    uri = "ws://127.0.0.1:8000/ws/ecg/1/1/"

    print(f"Connecting to {uri}...")
    async with websockets.connect(uri) as ws:
        print("✅ Connected!\n")

        # Listen for metadata
        metadata_raw = await ws.recv()
        metadata = json.loads(metadata_raw)
        print("📋 Metadata received:")
        print(f"  Patient: {metadata.get('patient_code')}")
        print(f"  Diagnosis: {metadata.get('diagnosis')}")
        print(f"  Sampling rate: {metadata.get('sampling_rate')} Hz")
        print(f"  Total samples: {metadata.get('num_samples')}")
        print(f"  Duration: {metadata.get('duration_seconds')}s")
        print(f"  Channels: {len(metadata.get('channel_names', []))}\n")

        # Start streaming at 10x speed for quick test
        await ws.send(json.dumps({"action": "start", "speed": 10}))
        print("▶️  Streaming started (10x speed)\n")

        chunk_count = 0
        while True:
            try:
                msg_raw = await asyncio.wait_for(ws.recv(), timeout=10)
                msg = json.loads(msg_raw)

                if msg["type"] == "chunk":
                    chunk_count += 1
                    if chunk_count % 10 == 0:  # Print every 10th chunk
                        print(f"  Chunk #{chunk_count} | Progress: {msg['progress']}% | Position: {msg['position']}/{msg['total']}")

                elif msg["type"] == "complete":
                    print(f"\n✅ Stream complete! Received {chunk_count} chunks total.")
                    break

                elif msg["type"] == "error":
                    print(f"\n❌ Error: {msg['message']}")
                    break

            except asyncio.TimeoutError:
                print("⏱️  Timeout waiting for data")
                break


if __name__ == "__main__":
    asyncio.run(test_ecg_stream())