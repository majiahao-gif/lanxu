"""Optional authenticated loopback accelerator. CPU remains the offline fallback."""

import asyncio, os
import math
import time
from pathlib import Path
import httpx
from app.core.rag import lan_models

_secret_path = Path(os.getenv("LAN_RANK_TOKEN_FILE", "/run/lantrace/rank.token"))
_secret = _secret_path.read_text().strip() if _secret_path.is_file() else ""
_http = None
_backoff = 0.0
_background = set()


async def close():
    global _http
    if _http is not None:
        await _http.aclose()
        _http = None


async def score(query, texts, infer):
    global _http, _backoff
    if _secret and time.monotonic() >= _backoff:
        try:
            if _http is None:
                _http = httpx.AsyncClient(
                    base_url="http://127.0.0.1:18431"
                    if os.getenv("LAN_RANK_LOCAL") == "1"
                    else "http://host.docker.internal:18431",
                    trust_env=False,
                    timeout=httpx.Timeout(9.0, connect=0.6),
                    headers={"Authorization": "Bearer " + _secret},
                )
            response = await _http.post(
                "/rank", json={"query": query, "texts": [t[:12000] for t in texts]}
            )
            response.raise_for_status()
            data = response.json()
            logits = data.pop("scores")
            if len(logits) != len(texts) or not all(math.isfinite(x) for x in logits):
                raise ValueError("invalid scores")
            return logits, dict(
                device="gpu", **{k: data[k] for k in ("batch", "queue_ms", "gpu_batch_ms")}
            )
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            _backoff = time.monotonic() + 15
    begin = time.perf_counter()
    scores = await infer(lan_models.score, query, texts)
    return scores, dict(device="cpu", cpu_ms=round((time.perf_counter() - begin) * 1000, 2))
