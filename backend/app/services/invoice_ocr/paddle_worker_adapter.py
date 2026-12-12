"""
Isolated persistent-subprocess adapter for Python 3.12 PaddleOCR 2.9.1 worker.
Loads PaddleOCR models ONCE in a persistent child process for ~2s warm inference.
Strictly gated by PADDLE_TEST_ENABLED=True or OCR_ENGINE=='paddle'.
Never exposes secrets or DB credentials.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from app.core.config import settings

PADDLE_PYTHON = Path(r"D:\CRM-V3\ocr-lab\experiments\paddle_candidate_01\.venv\Scripts\python.exe")
PADDLE_WORKER = Path(r"D:\CRM-V3\ocr-lab\phase-6-system-integration\paddle_worker.py")

_AR_RUN_RE = re.compile(r"[\u0600-\u06FF]+(?:\s+[\u0600-\u06FF]+)*")
_WORKER_LOCK = threading.Lock()
_WORKER_PROC: Optional[subprocess.Popen] = None


def normalize_paddle_arabic_visual_order(text: str) -> str:
    """
    Reverses only pure Arabic-script character runs when PaddleOCR outputs visual order,
    while preserving English words, digits, dates, and mixed identifiers intact.
    """
    if not text:
        return ""
    return _AR_RUN_RE.sub(lambda m: m.group(0)[::-1], text)


def _get_or_start_worker() -> subprocess.Popen:
    global _WORKER_PROC
    if _WORKER_PROC is not None and _WORKER_PROC.poll() is None:
        return _WORKER_PROC
    safe_env = {
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"),
        "USERPROFILE": os.environ.get("USERPROFILE", ""),
    }
    _WORKER_PROC = subprocess.Popen(
        [str(PADDLE_PYTHON), str(PADDLE_WORKER), "--serve"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        env=safe_env,
    )
    ready_line = _WORKER_PROC.stdout.readline() if _WORKER_PROC.stdout else ""
    if not ready_line:
        _WORKER_PROC.kill()
        _WORKER_PROC = None
        raise RuntimeError("Paddle persistent worker failed to start.")
    return _WORKER_PROC


class PaddleWorkerAdapter:
    @staticmethod
    def run_ocr(file_bytes: bytes, suffix: str = ".png", lang: str = "ar", timeout_s: int = 45) -> Dict[str, Any]:
        if not settings.PADDLE_TEST_ENABLED and settings.OCR_ENGINE != "paddle":
            raise RuntimeError("PaddleOCR worker is disabled.")
        if not PADDLE_PYTHON.exists() or not PADDLE_WORKER.exists():
            raise RuntimeError("Isolated PaddleOCR Python 3.12 worker is not available.")

        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(file_bytes)
                tmp_path = tmp.name

            with _WORKER_LOCK:
                proc = _get_or_start_worker()
                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write(json.dumps({"image_path": tmp_path, "lang": lang}) + "\n")
                proc.stdin.flush()
                resp_line = proc.stdout.readline()
                if not resp_line:
                    proc.kill()
                    raise RuntimeError("Paddle worker returned empty output.")
                data = json.loads(resp_line)
                if "error" in data:
                    raise RuntimeError(data["error"])

            for tok in data.get("tokens", []):
                tok["raw_text"] = tok["text"]
                tok["normalized_text"] = (
                    normalize_paddle_arabic_visual_order(tok["text"])
                    if lang == "ar"
                    else tok["text"]
                )
            return data
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
