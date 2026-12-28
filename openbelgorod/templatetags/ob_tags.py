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
_REDUNDANT_LEAD_PREFIX_RE = re.compile(
    r"^(?:Фирменная\s+рубрика|Спецрубрика|Спецформат|Спецпроект|Подрубрика|Рубрика)\s+«[^»]+»:\s*",
    re.IGNORECASE,
)
_EDITORIAL_SERVICE_PATHS = {
    "/about/",
    "/contacts/",
    "/avtory/",
    "/personal-data/",
    "/pravila-ispolzovaniya/",
    "/search/",
}

_PAGE_KICKERS: dict[str, str] = {
    # Primary top navigation rubrics
    "/novosti/": "Картина дня · Хроника региона",
    "/gorod/": "Городская среда · Репортажи и проекты",
    "/territoriya/": "Районы и малые города · Белгородская область",
    "/istoriya/": "Краеведение, архивы и наследие",
    "/kultura/": "Искусство, сцена и культурный код",
    "/obyasnyaem/": "Журналистика данных · Разборы и карточки",
    "/tochka-zreniya/": "Авторские колонки и экспертные мнения",
    # Secondary rubrics in drawer
    "/biznes/": "Экономика, предприниматели и инвестиции",
    "/eda/": "Гастрономия и локальные вкусы",
    "/zdorove/": "Медицина, профилактика и здоровый ритм",
    "/razvlecheniya/": "Афиша, события и городской досуг",
    "/rabota/": "Карьера, профессии и рынок труда",
    "/likbez/": "Образовательные разборы · Просто о сложном",
    "/puteshestviya/": "Маршруты выходного дня и путеводители",
    "/more/": "Форматы и жанры городской журналистики",
    # Signature micro-rubrics & sub-sections
    "/istoriya/zemlyak-dnya/": "Фирменная рубрика · Люди в истории края",
    "/obyasnyaem/cifra-dnya/": "Спецформат · Регион в одном показателе",
    "/obyasnyaem/infografika/": "Наглядная статистика · Схемы и карты",
    "/biznes/delo/": "Бизнес · Кейсы местных предпринимателей",
    "/biznes/ofis-dnya/": "Спецформат · Рабочие пространства города",
    "/eda/recept-dnya/": "Спецформат · Пошаговая кулинария",
    "/eda/delo-vkusa/": "Гастрономические обзоры и места",
    "/rabota/rekrut-privet/": "Спецрубрика · Карьерные советы и HR-кейсы",
    "/likbez/po-russki/": "Спецформат · Живой русский язык",
    "/puteshestviya/za-tri-morya/": "Путевые заметки · Опыт белгородцев",
    "/kultura/horoshie-manery/": "Спецрубрика · Современный городской этикет",
    "/kultura/yazyk-simvolov/": "Спецпроект · Геральдика и знаки Белгородчины",
    "/kultura/muzei/": "Культура · Музейные фонды и экспозиции",
    "/kultura/teatr/": "Культура · Премьеры, рецензии и закулисье",
    "/kultura/muzyka/": "Культура · Концерты, фестивали и сцена",
    "/kultura/literatura/": "Культура · Книги, авторы и чтения",
    "/kultura/vysyavki/": "Культура · Вернисажи и галереи",
    # Editorial collections, authors & legal pages
    "/rekomenduem/": "Выбор редакции · Главные истории",
    "/chitaemoe/": "Выбор читателей · Популярные материалы",
    "/vse-publikacii/": "Полный каталог публикаций издания",
    "/read/": "Дайджест социальных сетей @open_bel",
    "/avtory/": "Команда редакции и колумнисты",
    "/about/": "Редакция · Сетевое издание 12+",
    "/contacts/": "Связь с редакцией · Предложить тему",
    "/personal-data/": "Правовая информация · Официальный документ",
    "/pravila-ispolzovaniya/": "Правовая информация · Условия цитирования",
}

_VALID_EMOTIONS: dict[str, str] = {
    "default": "Стандартная улыбка",
    "smirk": "Ухмылка",
    "cry": "Грусть до слёз",
    "fun": "Весёлый",
    "angry": "Конфуз",
    "nerd": "Экспертный разбор",
    "wink": "Подмигивает",
    "sad": "Грустный",
    "happy": "Счастливый",
    "joy": "Радостный",
    "amaze": "Удивлён",
}

_SECTION_MICRO_ICONS: dict[str, str] = {
    "/istoriya/zemlyak-dnya/": "zemlyak-dnya",
    "/obyasnyaem/cifra-dnya/": "cifra-dnya",
    "/obyasnyaem/infografika/": "infografika",
    "/biznes/ofis-dnya/": "ofis-dnya",
    "/eda/recept-dnya/": "recept-dnya",
    "/eda/delo-vkusa/": "delo-vkusa",
    "/kultura/horoshie-manery/": "etiket-dnya",
    "/rabota/rekrut-privet/": "rekrut-privet",
    "/likbez/po-russki/": "po-russki",
    "/puteshestviya/za-tri-morya/": "za-tri-morya",
    "/kultura/yazyk-simvolov/": "yazyk-simvolov",
}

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


@register.filter(name="ob_page_micro_icon")
def ob_page_micro_icon(path: str) -> str:
    return _SECTION_MICRO_ICONS.get((path or "").strip(), "")


@register.filter(name="ob_page_kicker")
def ob_page_kicker(page_or_path) -> str:
    """Return a distinct editorial kicker for every rubric, special format, or service page."""
    if isinstance(page_or_path, str):
        path = page_or_path.strip()
        page_obj = None
    else:
        page_obj = page_or_path
        path = (getattr(page_obj, "path", "") or "").strip()

    if path in _PAGE_KICKERS:
        return _PAGE_KICKERS[path]

    if path in _EDITORIAL_SERVICE_PATHS:
        return "Редакция · Сетевое издание 12+"

    parent = getattr(page_obj, "parent", None) if page_obj is not None else None
    if parent is not None and not getattr(parent, "is_home", False):
        parent_label = getattr(parent, "menu_title", "") or getattr(parent, "title", "")
        if parent_label:
            return f"{parent_label} · Тематическая подрубрика"

    return "Тематический раздел издания"


@register.filter(name="ob_clean_section_lead")
def ob_clean_section_lead(value: str) -> str:
    """Strip redundant 'Рубрика «Title»: ' prefix below <h1>Title</h1> and capitalize sentence start."""
    if not value:
        return ""
    cleaned = _REDUNDANT_LEAD_PREFIX_RE.sub("", str(value).strip()).strip()
    if len(cleaned) > 1 and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned


@register.simple_tag
def ob_pub_mood(pub) -> dict[str, str]:
    """Extract legacy «Открытый Белгород» emotion, gradient, and microrubric facets for a Publication."""
    emo_slug = "default"
    emo_label = _VALID_EMOTIONS["default"]
    grad_slug = ""
    micro_slug = _SECTION_MICRO_ICONS.get(getattr(pub, "section_path", "") or "", "")
    micro_label = ""

    if pub is not None and getattr(pub, "pk", None):
        prefetched = getattr(pub, "_prefetched_objects_cache", {})
        terms_iter = prefetched["terms"] if "terms" in prefetched else pub.terms.all()
        for t in terms_iter:
            t_path = getattr(t, "path", "") or ""
            if t_path.startswith("emocionalnaya-okraska/"):
                cand = t_path.rsplit("/", 1)[-1]
                if cand in _VALID_EMOTIONS:
                    emo_slug = cand
                    emo_label = _VALID_EMOTIONS[cand]
            elif t_path.startswith("gradient/"):
                cand = t_path.rsplit("/", 1)[-1]
                if cand in ("gradient-1", "gradient-2", "gradient-3", "gradient-4"):
                    grad_slug = cand
            elif t_path.startswith("microrubric/"):
                micro_slug = t_path.rsplit("/", 1)[-1]
                micro_label = getattr(t, "name", "") or ""

    if micro_slug and not micro_label:
        sec_info = _SECTION_LABELS.get(getattr(pub, "section_path", "") or "")
        micro_label = sec_info[0] if sec_info else ""

    return {
        "emotion": emo_slug,
        "emotion_label": emo_label,
        "gradient": grad_slug,
        "microrubric": micro_slug,
        "microrubric_label": micro_label,
    }


def _resolve_image_urls(img_or_file) -> tuple[str, str, str]:
    """Return (full_url, stage_url, thumb_url) safely for a FilerImage or FieldFile."""
    from easy_thumbnails.files import get_thumbnailer

    file_field = getattr(img_or_file, "file", img_or_file)
    full_url = getattr(img_or_file, "url", "") or getattr(file_field, "url", "")
    stage_url = full_url
    thumb_url = full_url
    try:
        th_stage = get_thumbnailer(file_field).get_thumbnail({"size": (760, 520), "crop": "smart", "upscale": True})
        if th_stage and th_stage.url:
            stage_url = th_stage.url
        th_small = get_thumbnailer(file_field).get_thumbnail({"size": (320, 220), "crop": "center", "upscale": True})
        if th_small and th_small.url:
            thumb_url = th_small.url
    except Exception:
        pass
    return full_url, stage_url, thumb_url


@register.simple_tag(takes_context=True)
def ob_split_header_media(context, pub, blocks) -> dict:
    """Promote the leading cover image into Variant 1 Split Header without duplicating it in body blocks."""
    block_list = list(blocks or ())
    files_map = context.get("files") or {}

    if block_list and getattr(block_list[0], "block_type", "") == "gallery":
        return {
            "has_cover": False,
            "full_url": "",
            "stage_url": "",
            "thumb_url": "",
            "caption": "",
            "author": "",
            "alt": "",
            "body_blocks": block_list,
        }

    if block_list and getattr(block_list[0], "block_type", "") == "figure":
        b0 = block_list[0]
        data = getattr(b0, "data", None) or {}
        fid = data.get("file_id")
        f_obj = files_map.get(fid) or files_map.get(int(fid) if str(fid).isdigit() else -1)
        if f_obj is None:
            f_obj = ob_cover_file(pub)
        if f_obj is not None:
            full_u, stage_u, thumb_u = _resolve_image_urls(f_obj)
            if full_u:
                return {
                    "has_cover": True,
                    "full_url": full_u,
                    "stage_url": stage_u,
                    "thumb_url": thumb_u,
                    "caption": (data.get("caption") or "").strip(),
                    "author": (data.get("author") or "").strip(),
                    "alt": (data.get("alt") or getattr(pub, "title", "") or "").strip(),
                    "body_blocks": block_list[1:],
                }

    used_fids = {
        int((getattr(b, "data", None) or {}).get("file_id"))
        for b in block_list
        if getattr(b, "block_type", "") in ("figure", "gallery")
        and str((getattr(b, "data", None) or {}).get("file_id", "")).isdigit()
    }
    if pub is not None and getattr(pub, "pk", None):
        first_ei = pub.entityimage_set.select_related("image").order_by("order", "id").first()
        if first_ei and first_ei.image_id not in used_fids and getattr(first_ei, "image", None):
            full_u, stage_u, thumb_u = _resolve_image_urls(first_ei.image)
            if full_u:
                return {
                    "has_cover": True,
                    "full_url": full_u,
                    "stage_url": stage_u,
                    "thumb_url": thumb_u,
                    "caption": "",
                    "author": "",
                    "alt": (getattr(pub, "title", "") or "").strip(),
                    "body_blocks": block_list,
                }

    return {
        "has_cover": False,
        "full_url": "",
        "stage_url": "",
        "thumb_url": "",
        "caption": "",
        "author": "",
        "alt": "",
        "body_blocks": block_list,
    }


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
        .prefetch_related("entityimage_set__image", "terms")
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
            for p in Publication.objects.filter(pk__in=all_pub_ids).prefetch_related("entityimage_set__image", "terms")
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
