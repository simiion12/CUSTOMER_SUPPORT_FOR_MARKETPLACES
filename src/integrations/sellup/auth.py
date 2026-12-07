import time

import httpx

from src.core.config import settings
from src.core.signing import build_signature


class AgentServiceAuth(httpx.Auth):
    requires_request_body = True

    def auth_flow(self, request: httpx.Request):
        timestamp = str(int(time.time()))
        request.headers["X-Timestamp"] = timestamp
        request.headers["X-Signature"] = build_signature(
            settings.agent_service_secret, request.method, request.url.path, timestamp, request.content
        )
        yield request
