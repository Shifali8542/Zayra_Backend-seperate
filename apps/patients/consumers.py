"""
WebSocket consumers for the patients app.
Handles real-time ECG waveform streaming.
"""
import asyncio
import json
import numpy as np
import wfdb
from .utils.signal_reader import read_ecg_record
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from .models import Patient, ECGRecord
from .utils.ecg_analyzer import compute_live_bpm, convert_raw_to_mv

     
class ECGStreamConsumer(AsyncWebsocketConsumer):
    """
    Streams ECG waveform data in real-time over WebSocket.

    URL: ws://server/ws/ecg/<patient_id>/<record_id>/

    Protocol:
        Client → Server: { "action": "start" | "pause" | "resume" | "stop", "speed": 1 }
        Server → Client: { "type": "metadata" | "chunk" | "complete" | "error", ... }
    """

    # ─── Connection lifecycle ────────────────────────────

    async def connect(self):
        """Called when WebSocket handshake starts."""
        # Extract URL params
        self.patient_id = int(self.scope["url_route"]["kwargs"]["patient_id"])
        self.record_id = int(self.scope["url_route"]["kwargs"]["record_id"])

        # State
        self.is_streaming = False
        self.is_paused = False
        self.stream_task = None
        self.signals = None
        self.fields = None

        # Accept the connection
        await self.accept()

        # Load ECG data from disk
        try:
            await self.load_ecg_data()
            await self.send_metadata()
        except Exception as e:
            await self.send_error(f"Failed to load ECG: {str(e)}")
            await self.close()

    async def disconnect(self, close_code):
        """Called when WebSocket disconnects."""
        self.is_streaming = False
        if self.stream_task and not self.stream_task.done():
            self.stream_task.cancel()

    async def receive(self, text_data):
        """Called when client sends a message to the server."""
        try:
            data = json.loads(text_data)
            action = data.get("action")
            speed = data.get("speed", 1)  # 1 = realtime, 5 = 5x faster

            if action == "start":
                if not self.is_streaming:
                    self.is_streaming = True
                    self.is_paused = False
                    self.stream_task = asyncio.create_task(self.stream_ecg(speed))

            elif action == "pause":
                self.is_paused = True

            elif action == "resume":
                self.is_paused = False

            elif action == "stop":
                self.is_streaming = False
                if self.stream_task:
                    self.stream_task.cancel()

        except json.JSONDecodeError:
            await self.send_error("Invalid JSON")

    # ─── Database access (sync wrapped to async) ─────────

    @database_sync_to_async
    def get_record_path(self):
        """Get the file path for this ECG record."""
        try:
            patient = Patient.objects.get(id=self.patient_id)
            record = ECGRecord.objects.get(id=self.record_id, patient=patient)
            return {
                "file_path": record.file_path,
                "patient_code": patient.patient_code,
                "diagnosis": patient.diagnosis,
                "age": patient.age,
                "sex": patient.sex,
                "record_name": record.record_name,
            }
        except (Patient.DoesNotExist, ECGRecord.DoesNotExist):
            return None

    # ─── ECG file loading ────────────────────────────────

    async def load_ecg_data(self):
        """Load the ECG signal from the WFDB file."""
        record_info = await self.get_record_path()
        if not record_info:
            raise ValueError("Patient or record not found")

        self.record_info = record_info
        # read_ecg_record is sync — run in thread pool to not block the event loop
        # Handles Georgia (.mat) + PTB/PTB-XL/CPSC (wfdb) transparently
        loop = asyncio.get_event_loop()
        signals_and_fields = await loop.run_in_executor(
            None, read_ecg_record, record_info["file_path"]
        )
        raw_signals, _fields = signals_and_fields
        self.record = None   # no longer a wfdb record object — fields stored below

        # Apply bandpass + baseline removal for clean display
        # Using same functions from Step 4 pipeline — no duplicate code
        try:
            from .utils.signal_filter import bandpass_filter, remove_baseline_wander
            import numpy as np
            fs = int(record.fs)
            cleaned = bandpass_filter(raw_signals, fs=fs)
            cleaned = remove_baseline_wander(cleaned)
            self.signals = cleaned
        except Exception:
            # If filter fails for any reason, fall back to raw signal
            self.signals = raw_signals
        self.fields = {
            "fs":       _fields["fs"],
            "n_sig":    _fields["n_sig"],
            "sig_len":  _fields["sig_len"],
            "sig_name": _fields["sig_name"],
            "adc_gain": _fields.get("adc_gain", [1000.0] * _fields["n_sig"]),
            "baseline": _fields.get("baseline", [0.0]    * _fields["n_sig"]),
            "units":    _fields["units"],
        }

    # Outgoing messages

    async def send_metadata(self):
        """Send initial metadata about the ECG record + grid calibration info."""
        fs = self.fields.get("fs")
        sig_len = self.fields.get("sig_len")
        await self.send(text_data=json.dumps({
            "type": "metadata",
            # Patient info
            "patient_code": self.record_info["patient_code"],
            "record_name": self.record_info["record_name"],
            "diagnosis": self.record_info["diagnosis"],
            "age": self.record_info["age"],
            "sex": self.record_info["sex"],
            # Signal info
            "sampling_rate": fs,
            "num_channels": self.fields.get("n_sig"),
            "num_samples": sig_len,
            "channel_names": self.fields.get("sig_name"),
            "units": self.fields.get("units"),
            "duration_seconds": round(sig_len / fs, 2),
            # Grid calibration — medical standard values
            "grid": {
                "paper_speed_mm_per_sec": 25,       # standard ECG paper speed
                "amplitude_mm_per_mv": 10,          # standard gain: 10mm = 1mV
                "small_box_ms": 40,                 # 1 small box = 40ms
                "large_box_ms": 200,                # 1 large box = 200ms (5 small)
                "small_box_mv": 0.1,                # 1 small box = 0.1mV
                "large_box_mv": 0.5,                # 1 large box = 0.5mV
            },
            # Display recommendation
            "recommended_display_seconds": 6,       # show 6 sec rolling window
            "report_snapshot_seconds": 10,          # standard 10-sec report snapshot
        }))

    async def send_error(self, message):
        """Send an error message to the client."""
        await self.send(text_data=json.dumps({
            "type": "error",
            "message": message,
        }))

    # ─── The streaming loop ──────────────────────────────

    async def stream_ecg(self, speed=1):
        """
        Stream ECG samples in real-time chunks with live BPM calculation.

        speed: 0.5 = half speed, 1 = realtime, 5 = 5x faster, 10 = 10x faster
        """
        sampling_rate = int(self.fields.get("fs", 1000))
        total_samples = self.fields.get("sig_len", 0)
        channel_names = self.fields.get("sig_name", [])

        # Find lead II index for BPM calculation
        lead_ii_index = 1  # Default
        if "ii" in channel_names:
            lead_ii_index = channel_names.index("ii")

        # Send 50 samples per chunk (50ms of data at 1000Hz)
        chunk_size = 50
        # Wall-clock based timing — much more precise than sleep alone
        # chunk_interval = how many seconds of real ECG each chunk represents
        chunk_interval = chunk_size / sampling_rate / speed
        import time
        stream_start_wall   = time.monotonic()
        stream_start_sample = 0

        # BPM calculation: use 3-second sliding window
        bpm_window_size = sampling_rate * 3  # 3 seconds of samples
        bpm_update_interval = 20  # Recalculate BPM every 20 chunks (~1 sec)
        chunk_count = 0
        current_bpm = None
        beats_detected = 0

        position = 0

        try:
            while self.is_streaming and position < total_samples:
                # Wait if paused
                while self.is_paused and self.is_streaming:
                    await asyncio.sleep(0.1)

                if not self.is_streaming:
                    break

                # Get the next chunk of samples
                end_pos = min(position + chunk_size, total_samples)
                chunk_signals = self.signals[position:end_pos]

                # Build chunk data in mV — { channel_name: [samples...] }
                # p_signal from wfdb.rdrecord is already in physical units (mV)
                chunk_data = {}
                for i, name in enumerate(channel_names):
                    # Round to 4 decimal places — enough precision, saves bandwidth
                    chunk_data[name] = [
                        round(float(v), 4) for v in chunk_signals[:, i]
                    ]

                # Compute live BPM every N chunks (not every chunk — too expensive)
                chunk_count += 1
                if chunk_count % bpm_update_interval == 0 and end_pos >= bpm_window_size:
                    # Take last 3 seconds of Lead II data
                    window_start = max(0, end_pos - bpm_window_size)
                    window_signal = self.signals[window_start:end_pos, lead_ii_index]
                    # Run BPM calculation in thread pool (NeuroKit is sync)
                    loop = asyncio.get_event_loop()
                    bpm_result = await loop.run_in_executor(
                        None, compute_live_bpm, window_signal, sampling_rate
                    )
                    if bpm_result["live_bpm"] is not None:
                        current_bpm = bpm_result["live_bpm"]
                        beats_detected = bpm_result["beats_detected"]

                # Send the chunk with BPM info
                await self.send(text_data=json.dumps({
                    "type": "chunk",
                    "position": position,
                    "total": total_samples,
                    "progress": round((position / total_samples) * 100, 1),
                    "samples": chunk_data,
                    "live_bpm": current_bpm,
                    "beats_detected": beats_detected,
                }))

                position = end_pos

                 # Wall-clock timing — prevents drift accumulation
                # Calculate exactly when this chunk should have been sent
                samples_sent      = position - stream_start_sample
                expected_elapsed  = (samples_sent / sampling_rate) / speed
                actual_elapsed    = time.monotonic() - stream_start_wall
                sleep_time        = expected_elapsed - actual_elapsed
                if sleep_time > 0:
                    await asyncio.sleep(sleep_time)

            # Stream complete
            if self.is_streaming:
                await self.send(text_data=json.dumps({
                    "type": "complete",
                    "message": "ECG stream finished",
                }))
                self.is_streaming = False

        except asyncio.CancelledError:
            pass
        except Exception as e:
            await self.send_error(f"Streaming error: {str(e)}")