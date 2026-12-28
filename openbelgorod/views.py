"""Custom public views for «Открытый Белгород» («Мне повезёт!» random archival story jump)."""
from __future__ import annotations

from django.http import HttpResponseRedirect
from django.views.decorators.cache import never_cache

from edw_publisher.models import live_q
from openbelgorod.models import Publication


@never_cache
def random_publication_redirect(request):
    """Redirect reader to a random published article (optionally scoped to a rubric)."""
    qs = Publication.objects.filter(active=True).filter(live_q())

    exclude_raw = (request.GET.get("exclude") or "").strip()
    if exclude_raw.isdigit():
        qs = qs.exclude(pk=int(exclude_raw))

    section = (request.GET.get("section") or "").strip()
    if section.startswith("/") and section not in ("/", "/novosti/", "/vse-publikacii/", "/chitaemoe/", "/rekomenduem/"):
        scoped = qs.filter(section_path__startswith=section)
        if scoped.exists():
            qs = scoped

    chosen = qs.order_by("?").first()
    if chosen is None:
        chosen = Publication.objects.filter(active=True).filter(live_q()).order_by("?").first()

    target = chosen.get_detail_url() if chosen is not None else "/vse-publikacii/"
    resp = HttpResponseRedirect(target)
    resp["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return resp
