"""A small sentence-embedding model run on the CPU with onnxruntime. No key, no service.

The files are pinned to one revision and checked against a SHA-256 before use. They are
downloaded once into MODEL_DIR (the Docker image already contains them).

    python -m app.recommender.embedder    # download and verify
"""
from __future__ import annotations

import hashlib
import logging
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, List, Optional, Sequence

import httpx
import numpy as np

from app.config import settings

logger = logging.getLogger(__name__)

MODEL = "bge-small-en-v1.5"
REVISION = "ea104dacec62c0de699686887e3f920caeb4f3e3"
BASE_URL = f"https://huggingface.co/Xenova/{MODEL}/resolve/{REVISION}"
FILES = {
    "model_quantized.onnx": (
        "onnx/model_quantized.onnx",
        "6c9c6101a956d62dfb5e7190c538226c0c5bb9cb27b651234b6df063ee7dbfe4",
    ),
    "tokenizer.json": ("tokenizer.json", "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66"),
}
DIMENSIONS = 384
MAX_TOKENS = 256
BATCH = 16
RETRY_AFTER_SEC = 600


def _digest(path: Path) -> str:
    sha = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()


def ensure_files(directory: Path, download: bool = True) -> Path:
    """Return a directory holding verified model files, downloading what is missing."""
    target = directory / f"{MODEL}-{REVISION[:12]}"
    target.mkdir(parents=True, exist_ok=True)
    for name, (remote, expected) in FILES.items():
        path = target / name
        if path.exists() and _digest(path) == expected:
            continue
        if not download:
            raise FileNotFoundError(f"{path} is missing or does not match its checksum")
        logger.info("Downloading %s/%s", MODEL, name)
        # Write to a private temp file and rename, so a second worker never sees half a model.
        handle, temporary = tempfile.mkstemp(dir=target)
        try:
            with os.fdopen(handle, "wb") as out, httpx.stream(
                "GET", f"{BASE_URL}/{remote}", follow_redirects=True, timeout=30.0
            ) as response:
                response.raise_for_status()
                for chunk in response.iter_bytes():
                    out.write(chunk)
            if _digest(Path(temporary)) != expected:
                raise ValueError(f"checksum mismatch for {name}")
            os.chmod(temporary, 0o644)  # mkstemp makes it private to this user
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
    return target


class Embedder:
    """Lazy and thread-safe. Methods block, so call them from a worker thread."""

    version = f"{MODEL}@{REVISION[:12]}"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._session: Any = None
        self._tokenizer: Any = None
        self._failed_at: Optional[float] = None

    @property
    def ready(self) -> bool:
        return self._session is not None

    def load(self) -> bool:
        """Try to make the model usable. A failure is remembered so requests do not retry it."""
        with self._lock:
            if self.ready:
                return True
            if self._failed_at and time.monotonic() - self._failed_at < RETRY_AFTER_SEC:
                return False
            try:
                import onnxruntime
                from tokenizers import Tokenizer

                files = ensure_files(Path(settings.MODEL_DIR), settings.MODEL_DOWNLOAD)
                tokenizer = Tokenizer.from_file(str(files / "tokenizer.json"))
                tokenizer.enable_truncation(MAX_TOKENS)
                tokenizer.enable_padding()
                options = onnxruntime.SessionOptions()
                options.intra_op_num_threads = settings.MODEL_THREADS
                session = onnxruntime.InferenceSession(
                    str(files / "model_quantized.onnx"), options, providers=["CPUExecutionProvider"]
                )
                self._tokenizer, self._session = tokenizer, session
                return True
            except Exception as exc:
                self._failed_at = time.monotonic()
                logger.warning("Embedding model unavailable, using the lexical ranker: %s", exc)
                return False

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        """Unit-length vectors, one row per text."""
        vectors: List[np.ndarray] = []
        for start in range(0, len(texts), BATCH):
            encoded = self._tokenizer.encode_batch(list(texts[start : start + BATCH]))
            ids = np.array([item.ids for item in encoded], dtype=np.int64)
            mask = np.array([item.attention_mask for item in encoded], dtype=np.int64)
            output = self._session.run(
                None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
            )[0]
            vectors.append(output[:, 0])  # BGE models are trained to use the first token
        if not vectors:
            return np.zeros((0, DIMENSIONS), dtype=np.float32)
        matrix = np.concatenate(vectors).astype(np.float32)
        return matrix / np.linalg.norm(matrix, axis=1, keepdims=True)


embedder = Embedder()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(ensure_files(Path(settings.MODEL_DIR)))
