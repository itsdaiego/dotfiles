import http.server
import json
import os
import socketserver
import threading
import time
import wave

import mlx.core as mx
import mlx_whisper
import numpy as np
from mlx_whisper.transcribe import ModelHolder

MODEL_REPOSITORY = "mlx-community/whisper-small-mlx"
PORT = 8765
# Keep multilingual auto-detection by default. Set WHISPER_LANGUAGE (for example,
# "en") in the LaunchAgent to skip detection when all dictation uses one language.
DEFAULT_LANGUAGE = os.environ.get("WHISPER_LANGUAGE") or None
# mlx_whisper shares global model state that isn't safe for concurrent inference;
# serialize transcribe calls while still letting /health answer immediately.
TRANSCRIBE_LOCK = threading.Lock()


def release_buffer_cache():
    # MLX keeps freed GPU buffers for reuse and never trims them. In a daemon that
    # runs for weeks, that cache grew past 6 GB; clearing it costs about 10 ms.
    mx.clear_cache()


def warm_model():
    started_at = time.monotonic()
    with TRANSCRIBE_LOCK:
        mlx_whisper.transcribe(
            np.zeros(16000, dtype=np.float32),
            path_or_hf_repo=MODEL_REPOSITORY,
            language=DEFAULT_LANGUAGE or "en",
            condition_on_previous_text=False,
            temperature=0.0,
            verbose=None,
        )
        release_buffer_cache()
    elapsed = time.monotonic() - started_at
    print(f"Model warm-up completed in {elapsed:.2f}s.", flush=True)


print(f"Loading MLX Whisper model '{MODEL_REPOSITORY}' on Apple Silicon GPU...", flush=True)
ModelHolder.get_model(MODEL_REPOSITORY, mx.float16)
warm_model()
print("Model loaded and warmed. Ready.", flush=True)


def load_recording(audio_path):
    """Load the recorder's fixed 16 kHz mono PCM WAV without spawning ffmpeg."""
    with wave.open(audio_path, "rb") as audio_file:
        if (
            audio_file.getnchannels() != 1
            or audio_file.getsampwidth() != 2
            or audio_file.getframerate() != 16000
            or audio_file.getcomptype() != "NONE"
        ):
            raise ValueError("audio must be an uncompressed 16 kHz mono 16-bit WAV")
        frames = audio_file.readframes(audio_file.getnframes())
    return np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0


class TranscribeHandler(http.server.BaseHTTPRequestHandler):
    def _send_json(self, status, payload):
        response = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)

    def do_GET(self):
        if self.path == "/health":
            self._send_json(
                200,
                {
                    "ready": True,
                    "backend": "mlx-whisper",
                    "model": MODEL_REPOSITORY,
                    "language": DEFAULT_LANGUAGE or "auto",
                },
            )
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        try:
            if self.path == "/warmup":
                warm_model()
                self._send_json(200, {"ready": True})
                return
            if self.path != "/":
                self._send_json(404, {"error": "not found"})
                return

            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length))
            audio_path = body["path"]
            if not isinstance(audio_path, str) or not os.path.isfile(audio_path):
                raise ValueError("path must name an existing audio file")

            language = body.get("language", DEFAULT_LANGUAGE)
            audio = load_recording(audio_path)
            started_at = time.monotonic()
            with TRANSCRIBE_LOCK:
                result = mlx_whisper.transcribe(
                    audio,
                    path_or_hf_repo=MODEL_REPOSITORY,
                    language=language,
                    condition_on_previous_text=False,
                    verbose=None,
                )
                release_buffer_cache()
            elapsed = time.monotonic() - started_at
            print(f"Transcription completed in {elapsed:.2f}s.", flush=True)
            self._send_json(200, {"text": result["text"].strip(), "language": result["language"]})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})

    def log_message(self, format, *args):
        pass


class ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


with ReusableTCPServer(("127.0.0.1", PORT), TranscribeHandler) as httpd:
    print(f"Listening on 127.0.0.1:{PORT}", flush=True)
    httpd.serve_forever()
