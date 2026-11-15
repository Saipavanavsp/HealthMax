from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from app.core.rate_limit import client_ip


@dataclass(frozen=True, slots=True)
class RequestContext:
    """Non-sensitive request metadata passed into services for auditing."""

    ip_address: str | None = None
    user_agent: str | None = None
    request_id: str | None = None

    @classmethod
    def from_request(cls, request: Request) -> RequestContext:
        ua = request.headers.get("user-agent")
        return cls(
            ip_address=client_ip(request),
            user_agent=ua[:256] if ua else None,
            request_id=getattr(request.state, "request_id", None),
        )
