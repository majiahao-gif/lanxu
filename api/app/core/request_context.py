"""ASGI timing without buffering responses. Never emit query strings."""
import time
import uuid
from starlette.datastructures import MutableHeaders
from app.core.logging import get_logger

logger = get_logger("access")


class RequestContextMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        trace = uuid.uuid4().hex
        scope.setdefault("state", {})["trace_id"] = trace
        start = time.perf_counter()

        async def timed(message):
            if message["type"] == "http.response.start":
                cost = 1000 * (time.perf_counter() - start)
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = trace
                headers.append("Server-Timing", f"app;dur={cost:.2f}")
                status = message["status"]
                if status >= 400 or cost >= 500:
                    route = getattr(scope.get("route"), "path", "unmatched")
                    logger.warning("id=%s %s %s -> %d (%.1fms)", trace,
                                   scope["method"], route, status, cost)
            await send(message)

        try:
            await self.app(scope, receive, timed)
        except Exception:
            logger.warning("id=%s %s failed before completion", trace, scope["method"])
            raise
