"""Canonical www->apex 301 router, /kultura/vystavki/ alias router, demo noindex guard, & ob_a11y cookie refresh."""
from __future__ import annotations

import re
from urllib.parse import unquote

from django.conf import settings
from django.http import HttpResponsePermanentRedirect

A11Y_COOKIE_NAME = "ob_a11y"
A11Y_COOKIE_MAX_AGE = 315_360_000  # 10 years (RFC 6265bis rolling cap)
A11Y_COOKIE_RE = re.compile(r"^s:(85|100|125|150)\.t:(default|bw|wb|blue)\.c:(0|1)\.o:(0|1)$")
_VYSTAVKI_RE = re.compile(r"^/kultura/vystavki(/(?:\d+\.html(?:\.md)?)?)?/?$")


class DemoIndexingAndCanonicalMiddleware:
    """Handle ``www.*`` -> apex 301 redirects, ``/kultura/vystavki/`` spelling alias, demo ``noindex``, and ``ob_a11y``."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        raw_host = (request.get_host() or "").split(":", 1)[0].strip().lower()
        canonical_host = str(getattr(settings, "CANONICAL_PRODUCTION_HOST", "ob.infolabs.ru") or "").strip().lower()
        staging_host = str(getattr(settings, "STAGING_MIRROR_HOST", "openbelgorod.infolabs.ru") or "").strip().lower()

        # 1. Redirect 3rd-level www.<host> -> 2nd-level <host> preserving scheme, path, and query
        for apex in (canonical_host, staging_host):
            if apex and raw_host == f"www.{apex}":
                scheme = "https" if request.is_secure() else "http"
                return HttpResponsePermanentRedirect(f"{scheme}://{apex}{request.get_full_path()}")

        # 2. Support corrected spelling /kultura/vystavki/[<id>.html] alongside historical /kultura/vysyavki/
        req_path = request.path or "/"
        m_vyst = _VYSTAVKI_RE.match(req_path)
        if m_vyst:
            tail = m_vyst.group(1) or "/"
            if not tail.startswith("/"):
                tail = "/" + tail
            target_path = f"/kultura/vysyavki{tail}"
            if not target_path.endswith((".html", ".md", "/")):
                target_path += "/"
            qs = request.META.get("QUERY_STRING", "")
            dest = f"{target_path}?{qs}" if qs else target_path
            return HttpResponsePermanentRedirect(dest)

        allow_index = bool(getattr(settings, "EDW_PUBLISHER_ALLOW_INDEX", False))

        response = self.get_response(request)
        if not allow_index:
            response.setdefault("X-Robots-Tag", "noindex, nofollow, noarchive")

        if (
            request.method in ("GET", "HEAD")
            and not req_path.startswith(("/api/", "/edw/api/", "/static/", "/media/"))
            and A11Y_COOKIE_NAME not in response.cookies
        ):
            raw_cookie = unquote(request.COOKIES.get(A11Y_COOKIE_NAME, ""))
            if raw_cookie and A11Y_COOKIE_RE.fullmatch(raw_cookie) and raw_cookie != "s:100.t:default.c:0.o:0":
                content_type = response.get("Content-Type", "")
                if "text/html" in content_type:
                    response.set_cookie(
                        A11Y_COOKIE_NAME,
                        raw_cookie,
                        max_age=A11Y_COOKIE_MAX_AGE,
                        path="/",
                        secure=request.is_secure(),
                        httponly=False,
                        samesite="Lax",
                    )
        return response
