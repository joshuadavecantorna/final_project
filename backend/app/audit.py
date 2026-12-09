"""Audit logging and per-user API rate limiting middleware.

Logs sensitive administrative actions (log reviews, submission grading,
user deletions) to an AuditLog table with IP address, timestamp, user,
and action. Also enforces a simple per-IP request rate cap on JSON API
endpoints to mitigate brute-force / scraping abuse.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from threading import Lock

from django.conf import settings
from django.http import JsonResponse
from django.utils.deprecation import MiddlewareMixin

# In-memory rate limiter (dev/staging scale). Production should use Redis.
_RATE_LIMIT_REQUESTS = getattr(settings, "AUDIT_RATE_LIMIT_REQUESTS", 60)
_RATE_LIMIT_WINDOW = getattr(settings, "AUDIT_RATE_LIMIT_WINDOW", 60)  # seconds

_clients: dict[str, deque] = defaultdict(deque)
_lock = Lock()

# Paths whose write actions are worth auditing.
AUDIT_PATH_PREFIXES = ("/advisor/api/logs/", "/advisor/api/submissions/")
AUDIT_METHODS = ("POST", "PUT", "DELETE", "PATCH")


def _client_ip(request) -> str:
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "0.0.0.0")


def _is_rate_limited(ip: str) -> bool:
    now = time.time()
    with _lock:
        dq = _clients[ip]
        while dq and dq[0] < now - _RATE_LIMIT_WINDOW:
            dq.popleft()
        if len(dq) >= _RATE_LIMIT_REQUESTS:
            return True
        dq.append(now)
        return False


class AuditMiddleware(MiddlewareMixin):
    """Logs write actions on admin endpoints and rate-limits JSON APIs."""

    def process_request(self, request):
        # Rate limiting on JSON / AJAX API paths.
        accept = request.headers.get("Accept", "")
        is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        is_json_api = (
            "application/json" in accept
            or is_ajax
            or request.content_type == "application/json"
            or request.path.startswith("/advisor/api/")
            or request.path.startswith("/student/api/")
        )
        if is_json_api:
            ip = _client_ip(request)
            if _is_rate_limited(ip):
                return JsonResponse(
                    {"ok": False, "error": "rate_limit_exceeded"},
                    status=429,
                )

    def process_response(self, request, response):
        user = getattr(request, "user", None)
        if (
            user
            and user.is_authenticated
            and request.method in AUDIT_METHODS
            and any(request.path.startswith(p) for p in AUDIT_PATH_PREFIXES)
        ):
            try:
                from .models import AuditLog

                AuditLog.objects.create(
                    user=user,
                    action=request.method,
                    path=request.path,
                    ip_address=_client_ip(request),
                    user_agent=request.META.get("HTTP_USER_AGENT", "")[:255],
                )
            except Exception:
                # Never let audit logging break a legitimate response.
                pass
        return response
