"""Editorial template helpers and cached front-page data selector for «Открытый Белгород»."""
from __future__ import annotations

import re

from django import template
from django.core.cache import cache
from django.utils.html import conditional_escape
from django.utils.safestring import mark_safe

from edw_publisher.models import live_q
from openbelgorod.models import DataMart, Person, Publication

register = template.Library()

_QUOTE_RE = re.compile(r"(«[^»]{1,90}»)")
_TAG_STRIP_RE = re.compile(r"<[^>]+>")
_EDITORIAL_SERVICE_PATHS = {"/about/", "/contacts/", "/avtory/", "/personal-data/", "/search/"}

_SECTION_LABELS: dict[str, tuple[str, str]] = {
    "/novosti/": ("Новости", "/novosti/"),
    "/gorod/": ("Город", "/gorod/"),
    "/territoriya/": ("Территория", "/territoriya/"),
    "/istoriya/": ("История", "/istoriya/"),
    "/istoriya/zemlyak-dnya/": ("Земляк дня", "/istoriya/zemlyak-dnya/"),
    "/kultura/": ("Культура", "/kultura/"),
    "/kultura/horoshie-manery/": ("Хорошие манеры", "/kultura/horoshie-manery/"),
    "/kultura/literatura/": ("Литература", "/kultura/literatura/"),
    "/kultura/muzei/": ("Музеи", "/kultura/muzei/"),
    "/kultura/muzyka/": ("Музыка", "/kultura/muzyka/"),
    "/kultura/teatr/": ("Театр", "/kultura/teatr/"),
    "/kultura/vysyavki/": ("Выставки", "/kultura/vysyavki/"),
    "/kultura/yazyk-simvolov/": ("Язык символов", "/kultura/yazyk-simvolov/"),
    "/obyasnyaem/": ("Объясняем", "/obyasnyaem/"),
    "/obyasnyaem/cifra-dnya/": ("Цифра дня", "/obyasnyaem/cifra-dnya/"),
    "/obyasnyaem/infografika/": ("Инфографика", "/obyasnyaem/infografika/"),
    "/tochka-zreniya/": ("Точка зрения", "/tochka-zreniya/"),
    "/biznes/": ("Бизнес", "/biznes/"),
    "/biznes/delo/": ("Дело", "/biznes/delo/"),
    "/biznes/ofis-dnya/": ("Офис дня", "/biznes/ofis-dnya/"),
    "/eda/": ("Еда", "/eda/"),
    "/eda/delo-vkusa/": ("Дело вкуса", "/eda/delo-vkusa/"),
    "/eda/recept-dnya/": ("Рецепт дня", "/eda/recept-dnya/"),
    "/zdorove/": ("Здоровье", "/zdorove/"),
    "/razvlecheniya/": ("Развлечения", "/razvlecheniya/"),
    "/rabota/": ("Работа", "/rabota/"),
    "/rabota/rekrut-privet/": ("Рекрут-привет", "/rabota/rekrut-privet/"),
    "/likbez/": ("Ликбез", "/likbez/"),
    "/likbez/po-russki/": ("По-русски", "/likbez/po-russki/"),
    "/puteshestviya/": ("Путешествия", "/puteshestviya/"),
    "/puteshestviya/za-tri-morya/": ("За три моря", "/puteshestviya/za-tri-morya/"),
}


@register.filter(name="ob_accent_quotes")
def ob_accent_quotes(value: str) -> str:
    if not value:
        return ""
    escaped = str(conditional_escape(value))
    out = _QUOTE_RE.sub(r'<em class="ob-serif-quote">\1</em>', escaped)
    return mark_safe(out)


@register.filter(name="ob_is_editorial_page")
def ob_is_editorial_page(path: str) -> bool:
    return (path or "").strip() in _EDITORIAL_SERVICE_PATHS


@register.simple_tag
def ob_reading_minutes(blocks, lead: str = "") -> int:
    """Estimate reading time in minutes (~185 Russian words/min) across blocks and lead."""
    chunks: list[str] = [str(lead or "")]
    for b in blocks or ():
        data = getattr(b, "data", None) or (b.get("data") if isinstance(b, dict) else None) or {}
        if isinstance(data, dict):
            for key in ("html", "text", "markdown"):
                val = data.get(key)
                if val:
                    chunks.append(_TAG_STRIP_RE.sub(" ", str(val)))
    words = len(" ".join(chunks).split())
    return max(1, round(words / 185))


@register.simple_tag
def ob_latest_wire(exclude_id: int | None = None, limit: int = 6) -> list[Publication]:
    """Return latest published news wire items for the fast-news layout sidebar."""
    excl = {int(exclude_id)} if exclude_id else None
    items = _dm_pubs("novosti", limit, exclude_ids=excl)
    if len(items) < limit:
        extra = (
            Publication.objects.filter(active=True)
            .filter(live_q())
            .exclude(pk__in=({int(exclude_id)} if exclude_id else set()) | {p.pk for p in items})
            .order_by("-published_at")[: limit - len(items)]
        )
        items.extend(extra)
    return items


@register.simple_tag
def ob_rubric_info(pub) -> dict[str, str]:
    sec = getattr(pub, "section_path", "") or "/"
    if sec in _SECTION_LABELS:
        label, href = _SECTION_LABELS[sec]
        return {"label": label, "url": href}
    return {"label": "Материал", "url": "/vse-publikacii/"}


@register.simple_tag
def ob_cover_file(pub):
    """Return the first attached FilerImage file field for a Publication, if present."""
    if pub is None:
        return None
    prefetched = getattr(pub, "_prefetched_objects_cache", {})
    if "entityimage_set" in prefetched:
        imgs = prefetched["entityimage_set"]
        first = imgs[0] if imgs else None
    else:
        first = pub.entityimage_set.select_related("image").order_by("order", "id").first()
    if first and getattr(first, "image", None) and getattr(first.image, "file", None):
        return first.image.file
    return None


def _dm_pubs(slug: str, limit: int, *, exclude_ids: set[int] | None = None, ordering: str = "") -> list[Publication]:
    dm = DataMart.objects.filter(slug=slug, active=True).first()
    if dm is None:
        return []
    tids = dm.active_terms_ids
    qs = (
        Publication.objects.filter(active=True)
        .filter(live_q())
        .semantic_filter(tids, exclude_value=dm.active_exclude_terms_ids or None)
        .prefetch_related("entityimage_set__image")
    )
    if exclude_ids:
        qs = qs.exclude(pk__in=exclude_ids)
    eff_ord = ordering or dm.ordering or "-published_at"
    qs = qs.order_by(*[o.strip() for o in eff_ord.split(",") if o.strip()])
    return list(qs[:limit])


@register.simple_tag
def ob_frontpage_data() -> dict:
    """Assemble and cache (60s) the newspaper front-page zones from semantic DataMarts."""
    cache_key = "ob:frontpage:v2"
    cached_ids = cache.get(cache_key)
    if cached_ids is not None:
        all_pub_ids: set[int] = set()
        for k, val in cached_ids.items():
            if k in ("authors", "archive_dm_id"):
                continue
            if k == "specials" and isinstance(val, list):
                all_pub_ids.update(sp["pub_id"] for sp in val if isinstance(sp, dict) and sp.get("pub_id"))
            elif isinstance(val, list):
                all_pub_ids.update(val)
            elif isinstance(val, int):
                all_pub_ids.add(val)
        pub_map = {
            p.pk: p
            for p in Publication.objects.filter(pk__in=all_pub_ids).prefetch_related("entityimage_set__image")
        }
        author_map = {
            a.pk: a
            for a in Person.objects.filter(pk__in=cached_ids.get("authors", [])).select_related("photo")
        }
        return {
            "lead": pub_map.get(cached_ids.get("lead")),
            "subleads": [pub_map[i] for i in cached_ids.get("subleads", []) if i in pub_map],
            "news": [pub_map[i] for i in cached_ids.get("news", []) if i in pub_map],
            "specials": [
                {
                    "badge": sp["badge"],
                    "rubric_url": sp["rubric_url"],
                    "pub": pub_map.get(sp["pub_id"]),
                }
                for sp in cached_ids.get("specials", [])
                if sp.get("pub_id") in pub_map
            ],
            "features": [pub_map[i] for i in cached_ids.get("features", []) if i in pub_map],
            "opinions": [pub_map[i] for i in cached_ids.get("opinions", []) if i in pub_map],
            "most_read": [pub_map[i] for i in cached_ids.get("most_read", []) if i in pub_map],
            "authors": [author_map[i] for i in cached_ids.get("authors", []) if i in author_map],
            "archive_dm_id": cached_ids.get("archive_dm_id"),
        }

    seen: set[int] = set()
    heroes = _dm_pubs("glavnoe", 4) or _dm_pubs("luchshee", 4)
    if len(heroes) < 3:
        extra_h = list(
            Publication.objects.filter(active=True)
            .filter(live_q())
            .exclude(pk__in=[p.pk for p in heroes])
            .prefetch_related("entityimage_set__image")
            .order_by("-pinned", "-published_at")[: 4 - len(heroes)]
        )
        heroes.extend(extra_h)

    lead = heroes[0] if heroes else None
    if lead:
        seen.add(lead.pk)
    subleads = heroes[1:3]
    seen.update(p.pk for p in subleads)

    news = _dm_pubs("novosti", 8, exclude_ids=seen)
    seen.update(p.pk for p in news)

    special_specs = [
        ("Цифра дня", "cifra-dnya", "/obyasnyaem/cifra-dnya/"),
        ("Земляк дня", "zemlyak-dnya", "/istoriya/zemlyak-dnya/"),
        ("Офис дня", "ofis-dnya", "/biznes/ofis-dnya/"),
        ("Рецепт дня", "recept-dnya", "/eda/recept-dnya/"),
    ]
    specials_out = []
    specials_cache = []
    for badge, slug, r_url in special_specs:
        cand = _dm_pubs(slug, 1, exclude_ids=seen)
        if cand:
            seen.add(cand[0].pk)
            specials_out.append({"badge": badge, "rubric_url": r_url, "pub": cand[0]})
            specials_cache.append({"badge": badge, "rubric_url": r_url, "pub_id": cand[0].pk})

    features = _dm_pubs("luchshee", 6, exclude_ids=seen)
    if len(features) < 6:
        for fallback_slug in ("gorod", "territoriya", "istoriya", "kultura"):
            more = _dm_pubs(fallback_slug, 6 - len(features), exclude_ids=seen | {p.pk for p in features})
            features.extend(more)
            if len(features) >= 6:
                break
    seen.update(p.pk for p in features)

    opinions = _dm_pubs("tochka-zreniya", 3, exclude_ids=seen)
    most_read = _dm_pubs("chitaemoe", 5, ordering="-statistic,-published_at")
    if not most_read:
        most_read = list(
            Publication.objects.filter(active=True)
            .filter(live_q())
            .order_by("-statistic", "-published_at")[:5]
        )

    authors = list(
        Person.objects.filter(
            active=True,
            is_published=True,
            is_anonymous=False,
            is_service_agent=False,
        )
        .select_related("photo")
        .order_by("sort_order", "name")[:8]
    )

    archive_dm = (
        DataMart.objects.filter(slug="lenta", active=True).first()
        or DataMart.objects.filter(slug="vse-pkblikacii", active=True).first()
    )

    payload_ids = {
        "lead": lead.pk if lead else None,
        "subleads": [p.pk for p in subleads],
        "news": [p.pk for p in news],
        "specials": specials_cache,
        "features": [p.pk for p in features],
        "opinions": [p.pk for p in opinions],
        "most_read": [p.pk for p in most_read],
        "authors": [a.pk for a in authors],
        "archive_dm_id": archive_dm.pk if archive_dm else None,
    }
    if lead is not None:
        cache.set(cache_key, payload_ids, 60)

    return {
        "lead": lead,
        "subleads": subleads,
        "news": news,
        "specials": specials_out,
        "features": features,
        "opinions": opinions,
        "most_read": most_read,
        "authors": authors,
        "archive_dm_id": archive_dm.pk if archive_dm else None,
    }
