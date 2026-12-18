"""
Isolated persistent-subprocess adapter for the Python 3.12 PaddleOCR 2.9.1 worker.

SINGLE WORKER (Phase 0.3)
  venv     : D:\\CRM-V3\\ocr-lab\\experiments\\paddle_candidate_01\\.venv   (PADDLE_PYTHON)
  script   : D:\\CRM-V3\\ocr-lab\\phase-6-system-integration\\paddle_worker.py  (PADDLE_WORKER)
  command  : <PADDLE_PYTHON> <PADDLE_WORKER> --serve      (started lazily / at startup warmup)
  protocol : JSON lines on stdin/stdout. {"cmd":"ping"} / {"cmd":"info"} / {"image_path","lang"}
  NOTE     : on Windows a venv python.exe is a *launcher* that spawns the base interpreter as a
             child, so one logical worker shows up as two OS processes (parent+child). That is
             not a duplicate; worker_count() collapses such pairs.

Loads PaddleOCR models ONCE in the child process. Strictly gated by PADDLE_TEST_ENABLED or
OCR_ENGINE=='paddle'. Never exposes secrets or DB credentials to the worker (sanitized env).
"""

from __future__ import annotations

import atexit
import json
import logging
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.config import settings

logger = logging.getLogger("navigen.paddle_worker")

_REPO_ROOT = Path(__file__).resolve().parents[4]
PADDLE_PYTHON = Path(
    settings.PADDLE_PYTHON
    or (_REPO_ROOT / "ocr-lab" / "experiments" / "paddle_candidate_01" / ".venv" / "Scripts" / "python.exe")
)
PADDLE_WORKER = Path(
    settings.PADDLE_WORKER
    or (_REPO_ROOT / "ocr-lab" / "phase-6-system-integration" / "paddle_worker.py")
)

_AR_RUN_RE = re.compile(r"[\u0600-\u06FF]+(?:\s+[\u0600-\u06FF]+)*")
_WORKER_LOCK = threading.Lock()
_WORKER_PROC: Optional[subprocess.Popen] = None
_WORKER_INFO: Optional[Dict[str, Any]] = None
_STDOUT_Q: "queue.Queue[Optional[str]]" = queue.Queue()
_START_TIMEOUT_S = 180


def normalize_paddle_arabic_visual_order(text: str) -> str:
    """
    Reverses only pure Arabic-script character runs when PaddleOCR outputs visual order,
    while preserving English words, digits, dates, and mixed identifiers intact.
    """
    if not text:
        return ""
    return _AR_RUN_RE.sub(lambda m: m.group(0)[::-1], text)


def _reader(proc: subprocess.Popen, q: "queue.Queue[Optional[str]]") -> None:
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            q.put(line)
    finally:
        q.put(None)  # EOF marker


def _kill_worker() -> None:
    global _WORKER_PROC, _WORKER_INFO
    proc = _WORKER_PROC
    _WORKER_PROC = None
    _WORKER_INFO = None
    if proc is not None and proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass


atexit.register(_kill_worker)


def _recv(timeout_s: float) -> str:
    try:
        line = _STDOUT_Q.get(timeout=timeout_s)
    except queue.Empty:
        _kill_worker()
        raise RuntimeError(f"Paddle worker timed out after {timeout_s:.0f}s (worker killed).")
    if line is None:
        _kill_worker()
        raise RuntimeError("Paddle worker exited unexpectedly (empty output).")
    return line


def _send(proc: subprocess.Popen, payload: Dict[str, Any], timeout_s: float) -> Dict[str, Any]:
    assert proc.stdin is not None
    try:
        proc.stdin.write(json.dumps(payload) + "\n")
        proc.stdin.flush()
    except OSError as exc:
        _kill_worker()
        raise RuntimeError(f"Paddle worker pipe broken: {exc}")
    return json.loads(_recv(timeout_s))


def _get_or_start_worker() -> subprocess.Popen:
    """Caller must hold _WORKER_LOCK."""
    global _WORKER_PROC, _WORKER_INFO, _STDOUT_Q
    if _WORKER_PROC is not None and _WORKER_PROC.poll() is None:
        return _WORKER_PROC
    safe_env = {
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"),
        "USERPROFILE": os.environ.get("USERPROFILE", ""),
        "OCR_PADDLE_UNCLIP_RATIO": str(getattr(settings, "OCR_PADDLE_UNCLIP_RATIO", 1.9)),
        "OCR_PADDLE_BOX_THRESH": str(getattr(settings, "OCR_PADDLE_BOX_THRESH", 0.5)),
    }
    _STDOUT_Q = queue.Queue()
    proc = subprocess.Popen(
        [str(PADDLE_PYTHON), str(PADDLE_WORKER), "--serve"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        env=safe_env,
    )
    _WORKER_PROC = proc
    threading.Thread(target=_reader, args=(proc, _STDOUT_Q), daemon=True, name="paddle-stdout").start()
    ready = _recv(_START_TIMEOUT_S)  # {"status":"ready"} after models are loaded
    if not ready.strip():
        _kill_worker()
        raise RuntimeError("Paddle persistent worker failed to start.")
    info = _send(proc, {"cmd": "info"}, 30)
    info["adapter_pid"] = os.getpid()
    info["started_at"] = time.time()
    _WORKER_INFO = info
    logger.info("Paddle worker started pid=%s paddleocr=%s", info.get("pid"), info.get("paddleocr"))
    return proc


def worker_count() -> int:
    """Number of logical Paddle workers visible on the machine (launcher+child pairs collapsed)."""
    try:
        import psutil
    except ImportError:
        return -1
    name = PADDLE_WORKER.name
    procs = {}
    for p in psutil.process_iter(["pid", "ppid", "cmdline"]):
        cl = p.info.get("cmdline") or []
        if any(name in str(c) for c in cl) and "--serve" in cl:
            procs[p.info["pid"]] = p.info["ppid"]
    return sum(1 for pid, ppid in procs.items() if ppid not in procs)


def worker_info() -> Dict[str, Any]:
    """Cached identity of the serving worker (PID, versions). Empty dict if not started."""
    return dict(_WORKER_INFO or {})


def health_check(timeout_s: float = 10.0) -> Dict[str, Any]:
    """Round-trips a ping to the worker. Never raises; used by the self-test / health endpoint."""
    t0 = time.perf_counter()
    res: Dict[str, Any] = {"ok": False}
    try:
        if not PADDLE_PYTHON.exists() or not PADDLE_WORKER.exists():
            raise RuntimeError("worker interpreter or script missing")
        with _WORKER_LOCK:
            proc = _get_or_start_worker()
            pong = _send(proc, {"cmd": "ping"}, timeout_s)
        res.update(ok=pong.get("status") == "pong", info=worker_info())
    except Exception as exc:
        res["error"] = str(exc)
    res["latency_ms"] = int((time.perf_counter() - t0) * 1000)
    res["worker_count"] = worker_count()
    if res["worker_count"] > 1:
        logger.warning("Multiple Paddle workers detected: %s", res["worker_count"])
    return res


class PaddleWorkerAdapter:
    @staticmethod
    def run_ocr(file_bytes: bytes, suffix: str = ".png", lang: str = "ar", timeout_s: int = 45) -> Dict[str, Any]:
        if not settings.PADDLE_TEST_ENABLED and settings.OCR_ENGINE not in ("paddle", "hybrid"):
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
                data = _send(proc, {"image_path": tmp_path, "lang": lang}, float(timeout_s))
                if "error" in data and "primitive" in str(data["error"]).lower():
                    _kill_worker()
                    proc = _get_or_start_worker()
                    data = _send(proc, {"image_path": tmp_path, "lang": lang}, float(timeout_s))
                if "error" in data:
                    raise RuntimeError(data["error"])
                data["worker_info"] = worker_info()

            for tok in data.get("tokens", []):
                tok["raw_text"] = tok["text"]
                tok["normalized_text"] = (
                    normalize_paddle_arabic_visual_order(tok["text"]) if lang == "ar" else tok["text"]
                )
            return data
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    @staticmethod
    def recognize_crops(
        file_bytes: bytes,
        boxes: List[List[float]],
        suffix: str = ".png",
        lang: str = "en",
        timeout_s: int = 45,
    ) -> List[Dict[str, Any]]:
        if not boxes:
            return []
        if not settings.PADDLE_TEST_ENABLED and settings.OCR_ENGINE not in ("paddle", "hybrid"):
            return []
        if not PADDLE_PYTHON.exists() or not PADDLE_WORKER.exists():
            return []

        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(file_bytes)
                tmp_path = tmp.name

            with _WORKER_LOCK:
                proc = _get_or_start_worker()
                data = _send(
                    proc,
                    {"cmd": "rec_crops", "image_path": tmp_path, "boxes": boxes, "lang": lang},
                    float(timeout_s),
                )
                if "error" in data and "primitive" in str(data["error"]).lower():
                    _kill_worker()
                    proc = _get_or_start_worker()
                    data = _send(
                        proc,
                        {"cmd": "rec_crops", "image_path": tmp_path, "boxes": boxes, "lang": lang},
                        float(timeout_s),
                    )
                if "error" in data:
                    raise RuntimeError(data["error"])
            return list(data.get("results") or [])
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
