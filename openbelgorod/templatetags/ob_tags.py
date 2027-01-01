"""Editorial template helpers and cached front-page data selector for «Открытый Белгород»."""
from __future__ import annotations

import re
from typing import Any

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
    "/about/": "О проекте · Демо-стенд сетевого СМИ (12+)",
    "/contacts/": "Демо-стенд сетевого СМИ · Контактная информация",
    "/personal-data/": "Правовая информация · Официальный документ",
    "/pravila-ispolzovaniya/": "Правовая информация · Условия цитирования",
}

_VALID_EMOTIONS: dict[str, str] = {
    "default": "",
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

_TERM_SLUG_TO_SECTION: dict[str, tuple[str, str]] = {
    sec_path.strip("/").rsplit("/", 1)[-1]: val
    for sec_path, val in _SECTION_LABELS.items()
    if sec_path.strip("/")
}
_TERM_SLUG_TO_SECTION.update(
    {
        "culture": ("Культура", "/kultura/"),
        "vystavki": ("Выставки", "/kultura/vysyavki/"),
        "etiket-dnya": ("Хорошие манеры", "/kultura/horoshie-manery/"),
    }
)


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


def _resolve_image_urls(img_or_file) -> tuple[str, str, str, bool]:
    """Return (full_url, stage_url, thumb_url, is_square) safely for a FilerImage or FieldFile."""
    from easy_thumbnails.files import get_thumbnailer

    file_field = getattr(img_or_file, "file", img_or_file)
    full_url = getattr(img_or_file, "url", "") or getattr(file_field, "url", "")
    w = float(getattr(img_or_file, "_width", 0) or getattr(file_field, "width", 0) or 0)
    h = float(getattr(img_or_file, "_height", 0) or getattr(file_field, "height", 0) or 0)
    is_square = bool(w > 0 and h > 0 and (0.85 <= (w / h) <= 1.18))

    stage_url = full_url
    thumb_url = full_url
    try:
        stage_opts = (
            {"size": (640, 640), "crop": "center", "upscale": True}
            if is_square
            else {"size": (760, 520), "crop": "smart", "upscale": True}
        )
        th_stage = get_thumbnailer(file_field).get_thumbnail(stage_opts)
        if th_stage and th_stage.url:
            stage_url = th_stage.url
        th_small = get_thumbnailer(file_field).get_thumbnail(
            {"size": (260, 260) if is_square else (320, 220), "crop": "center", "upscale": True}
        )
        if th_small and th_small.url:
            thumb_url = th_small.url
    except Exception:
        pass
    return full_url, stage_url, thumb_url, is_square


@register.simple_tag(takes_context=True)
def ob_split_header_media(context, pub, blocks) -> dict:
    """Resolve right-hand Split Header thumbnail (dedicated hero_thumb or single leading figure) and body blocks."""
    block_list = list(blocks or ())
    files_map = context.get("files") or {}

    # 1. Dedicated cropped/thumbnail EntityImage (key='hero_thumb') -> render in right hero, keep body_blocks intact!
    if pub is not None and getattr(pub, "pk", None):
        hero_ei = (
            pub.entityimage_set.filter(key="hero_thumb")
            .select_related("image")
            .order_by("order", "id")
            .first()
        )
        if hero_ei and getattr(hero_ei, "image", None):
            im = hero_ei.image
            full_u, stage_u, thumb_u, is_sq = _resolve_image_urls(im)
            if full_u:
                cap = (getattr(im, "default_caption", "") or "").strip()
                author = (getattr(im, "author", "") or "").strip()
                alt = (getattr(im, "default_alt_text", "") or cap or getattr(pub, "title", "") or "").strip()
                return {
                    "has_cover": True,
                    "is_square": is_sq,
                    "full_url": full_u,
                    "stage_url": stage_u,
                    "thumb_url": thumb_u,
                    "caption": cap,
                    "author": author,
                    "alt": alt,
                    "body_blocks": block_list,
                }

    if block_list and getattr(block_list[0], "block_type", "") == "gallery":
        return {
            "has_cover": False,
            "is_square": False,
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
            full_u, stage_u, thumb_u, is_sq = _resolve_image_urls(f_obj)
            if full_u:
                return {
                    "has_cover": True,
                    "is_square": is_sq,
                    "full_url": full_u,
                    "stage_url": stage_u,
                    "thumb_url": thumb_u,
                    "caption": (data.get("caption") or "").strip(),
                    "author": (data.get("author") or "").strip(),
                    "alt": (data.get("alt") or getattr(pub, "title", "") or "").strip(),
                    "body_blocks": block_list[1:],
                }

    used_fids = {
        int((getattr(b, "data", None) or {}).get("file_id") or 0)
        for b in block_list
        if getattr(b, "block_type", "") in ("figure", "gallery")
        and str((getattr(b, "data", None) or {}).get("file_id", "")).isdigit()
    }
    if pub is not None and getattr(pub, "pk", None):
        first_ei = pub.entityimage_set.select_related("image").order_by("order", "id").first()
        if first_ei and first_ei.image_id not in used_fids and getattr(first_ei, "image", None):
            full_u, stage_u, thumb_u, is_sq = _resolve_image_urls(first_ei.image)
            if full_u:
                return {
                    "has_cover": True,
                    "is_square": is_sq,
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
        "is_square": False,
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
    if pub is not None and getattr(pub, "pk", None):
        prefetched = getattr(pub, "_prefetched_objects_cache", {})
        terms_iter = prefetched["terms"] if "terms" in prefetched else pub.terms.all()
        has_news_genre = False
        for t in terms_iter:
            t_slug = getattr(t, "slug", "") or ""
            t_path = getattr(t, "path", "") or ""
            if t_slug in _TERM_SLUG_TO_SECTION:
                label, href = _TERM_SLUG_TO_SECTION[t_slug]
                return {"label": label, "url": href}
            if t_slug in ("novost", "news") or t_path.endswith(("/novost", "/news")):
                has_news_genre = True
        if has_news_genre:
            return {"label": "Новости", "url": "/novosti/"}
    return {"label": "Материал", "url": "/vse-publikacii/"}


@register.simple_tag
def ob_author_rubrics(person, limit: int = 8) -> list[dict[str, Any]]:
    """Aggregate real editorial rubrics (with article counts and links) for an author profile."""
    if person is None or not getattr(person, "pk", None):
        return []

    from collections import defaultdict
    from django.db.models import prefetch_related_objects
    from edw_publisher import related as pub_related

    pubs = list(pub_related.person_related_publications(person, blocks=[], limit=500))
    buckets: dict[tuple[str, str], set[int]] = defaultdict(set)
    if pubs:
        prefetch_related_objects(pubs, "terms")
        for pub in pubs:
            matched_any = False
            prefetched = getattr(pub, "_prefetched_objects_cache", {})
            terms_iter = prefetched["terms"] if "terms" in prefetched else pub.terms.all()
            for t in terms_iter:
                if not getattr(t, "active", True) or int(getattr(t, "level", 0) or 0) < 1:
                    continue
                t_path = getattr(t, "path", "") or ""
                if not (t_path.startswith("publication-subject/") or t_path.startswith("microrubric/")):
                    continue
                t_slug = getattr(t, "slug", "") or ""
                if t_slug in _TERM_SLUG_TO_SECTION:
                    buckets[_TERM_SLUG_TO_SECTION[t_slug]].add(pub.pk)
                    matched_any = True
            if not matched_any:
                sec = getattr(pub, "section_path", "") or ""
                if sec in _SECTION_LABELS:
                    buckets[_SECTION_LABELS[sec]].add(pub.pk)

    ranked = sorted(buckets.items(), key=lambda kv: (-len(kv[1]), kv[0][0]))
    out: list[dict[str, Any]] = [
        {"label": label, "url": url, "count": len(pids)}
        for (label, url), pids in ranked[:limit]
    ]
    seen_labels = {item["label"] for item in out}

    # Preserve any genuine editorial specialization terms under person-competency/*
    if len(out) < limit and hasattr(person, "terms"):
        for t in person.terms.filter(active=True, level__gte=1, path__startswith="person-competency/").order_by("name"):
            if t.name not in seen_labels:
                out.append({"label": t.name, "url": "", "count": 0})
                seen_labels.add(t.name)
                if len(out) >= limit:
                    break
    return out


def _select_landscape_cover_image(pub):
    """Select the best FilerImage for 16:10 catalog/card thumbnails, preferring clean horizontal photos over square SMM cards."""
    if pub is None or not hasattr(pub, "entityimage_set"):
        return None
    prefetched = getattr(pub, "_prefetched_objects_cache", {})
    if "entityimage_set" in prefetched:
        eis = sorted(prefetched["entityimage_set"], key=lambda x: (getattr(x, "order", 0) or 0, getattr(x, "id", 0) or 0))
    else:
        eis = list(pub.entityimage_set.select_related("image").order_by("order", "id"))
    valid = [ei for ei in eis if getattr(ei, "image", None) and getattr(ei.image, "file", None)]
    if not valid:
        return None

    first_im = valid[0].image
    w0 = float(getattr(first_im, "_width", 0) or getattr(first_im.file, "width", 0) or 0)
    h0 = float(getattr(first_im, "_height", 0) or getattr(first_im.file, "height", 0) or 0)
    if w0 > 0 and h0 > 0 and w0 <= h0 * 1.18:
        # First image is square or portrait: prefer an attached clean horizontal cover (key="" first) if available
        for prefer_unkeyed in (True, False):
            for ei in valid[1:]:
                if prefer_unkeyed and (getattr(ei, "key", "") or "") != "":
                    continue
                im = ei.image
                w = float(getattr(im, "_width", 0) or getattr(im.file, "width", 0) or 0)
                h = float(getattr(im, "_height", 0) or getattr(im.file, "height", 0) or 0)
                if w > 0 and h > 0 and w > h * 1.18:
                    return im
    return first_im


@register.simple_tag
def ob_cover_file(pub):
    """Return the best attached FilerImage file field for 16:10 Publication cards, if present."""
    im = _select_landscape_cover_image(pub)
    if im is not None and getattr(im, "file", None):
        return im.file
    return None


_CATALOG_COVER_URL_CACHE: dict[tuple[int, str, str], str] = {}


@register.simple_tag
def ob_catalog_cover_url(pub) -> str:
    """Return a 640x400 DataMart thumbnail URL using clean horizontal cover (or top-third crop for portrait-only entries)."""
    im = _select_landscape_cover_image(pub)
    if im is None or not getattr(im, "file", None):
        return ""
    from easy_thumbnails.files import get_thumbnailer

    w = float(getattr(im, "_width", 0) or getattr(im.file, "width", 0) or 0)
    h = float(getattr(im, "_height", 0) or getattr(im.file, "height", 0) or 0)
    crop_mode = ",15" if (w > 0 and h > 0 and w <= h * 1.18) else "center"
    fname = str(getattr(im.file, "name", "") or "")
    ckey = (int(getattr(im, "pk", 0) or 0), fname, crop_mode)
    if fname:
        cached_url = _CATALOG_COVER_URL_CACHE.get(ckey)
        if cached_url:
            return cached_url
    try:
        th = get_thumbnailer(im.file).get_thumbnail({"size": (640, 400), "crop": crop_mode, "upscale": True})
        if th and th.url:
            if fname:
                if len(_CATALOG_COVER_URL_CACHE) >= 4096:
                    _CATALOG_COVER_URL_CACHE.clear()
                _CATALOG_COVER_URL_CACHE[ckey] = th.url
            return th.url
    except Exception:
        pass
    return getattr(im, "url", "") or getattr(im.file, "url", "") or ""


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


def _plural_materials(n: int) -> str:
    n_abs = abs(int(n)) % 100
    n1 = n_abs % 10
    if 11 <= n_abs <= 19:
        word = "материалов"
    elif n1 == 1:
        word = "материал"
    elif 2 <= n1 <= 4:
        word = "материала"
    else:
        word = "материалов"
    return f"{n} {word}"


def _batch_opinion_authors(pub_ids: list[int]) -> dict[int, Person]:
    """Batch-resolve primary journalist Person for a list of opinion Publication IDs."""
    if not pub_ids:
        return {}
    from edw.models.related import EntityRelationModel

    rels = list(
        EntityRelationModel.objects.filter(
            from_entity_id__in=pub_ids,
            term__slug="journalist",
        ).values_list("from_entity_id", "to_entity_id")
    )
    if not rels:
        return {}
    person_ids = {pid for _, pid in rels}
    people = {
        p.pk: p
        for p in Person.objects.filter(
            pk__in=person_ids,
            active=True,
            is_anonymous=False,
            is_service_agent=False,
        ).select_related("photo")
    }
    out: dict[int, Person] = {}
    for pub_id, pid in rels:
        if pub_id not in out and pid in people:
            out[pub_id] = people[pid]
    return out


def _select_frontpage_authors(limit: int = 8) -> list[dict]:
    """Select public authors enriched with article count and latest live Publication (1 batch query)."""
    from edw.models.related import EntityRelationModel

    candidates = list(
        Person.objects.filter(
            active=True,
            is_published=True,
            is_anonymous=False,
            is_service_agent=False,
        )
        .select_related("photo")
        .order_by("sort_order", "name")
    )
    if not candidates:
        return []

    cand_ids = [p.pk for p in candidates]
    rel_pairs = list(
        EntityRelationModel.objects.filter(
            to_entity_id__in=cand_ids,
            term__slug="journalist",
        ).values_list("to_entity_id", "from_entity_id")
    )
    all_from_ids = {fid for _, fid in rel_pairs}
    live_pubs = {
        pub.pk: pub
        for pub in Publication.objects.filter(pk__in=all_from_ids, active=True)
        .filter(live_q())
        .only("id", "title", "section_path", "published_at", "publish_at", "created_at", "status")
    }

    pubs_by_author: dict[int, list[Publication]] = {pid: [] for pid in cand_ids}
    for pid, fid in rel_pairs:
        pub = live_pubs.get(fid)
        if pub is not None:
            pubs_by_author[pid].append(pub)

    enriched: list[dict] = []
    for person in candidates:
        apubs = pubs_by_author.get(person.pk, [])
        apubs.sort(
            key=lambda x: (x.published_at.timestamp() if x.published_at else 0.0, x.pk),
            reverse=True,
        )
        latest = apubs[0] if apubs else None
        cnt = len(apubs)
        enriched.append(
            {
                "person": person,
                "pub_count": cnt,
                "pub_count_label": _plural_materials(cnt) if cnt else "",
                "latest_pub": latest,
            }
        )

    enriched.sort(
        key=lambda item: (
            1 if item["pub_count"] > 0 else 0,
            item["latest_pub"].published_at.timestamp()
            if item["latest_pub"] and item["latest_pub"].published_at
            else 0.0,
            item["pub_count"],
            -int(getattr(item["person"], "sort_order", 0) or 0),
        ),
        reverse=True,
    )
    selected = enriched[:limit]
    latest_objs = [item["latest_pub"] for item in selected if item["latest_pub"] is not None]
    if latest_objs:
        from django.db.models import prefetch_related_objects

        prefetch_related_objects(latest_objs, "terms")
    return selected


@register.simple_tag
def ob_frontpage_data() -> dict:
    """Assemble and cache (60s) the newspaper front-page zones from semantic DataMarts."""
    cache_key = "ob:frontpage:v6"
    cached_ids = cache.get(cache_key)
    if cached_ids is not None:
        all_pub_ids: set[int] = set()
        for k, val in cached_ids.items():
            if k in ("authors", "archive_dm_id", "opinion_authors"):
                continue
            if k == "specials" and isinstance(val, list):
                all_pub_ids.update(sp["pub_id"] for sp in val if isinstance(sp, dict) and sp.get("pub_id"))
            elif k == "author_latest" and isinstance(val, dict):
                all_pub_ids.update(pid for pid in val.values() if pid)
            elif isinstance(val, list):
                all_pub_ids.update(val)
            elif isinstance(val, int):
                all_pub_ids.add(val)
        pub_map = {
            p.pk: p
            for p in Publication.objects.filter(pk__in=all_pub_ids).prefetch_related("entityimage_set__image", "terms")
        }
        op_author_ids = cached_ids.get("opinion_authors") or {}
        all_person_ids = set(cached_ids.get("authors", [])) | {
            int(aid) for aid in op_author_ids.values() if aid
        }
        author_map = {
            a.pk: a
            for a in Person.objects.filter(pk__in=all_person_ids).select_related("photo")
        }
        author_counts = cached_ids.get("author_counts") or {}
        author_latest = cached_ids.get("author_latest") or {}
        authors_hydrated = []
        for aid in cached_ids.get("authors", []):
            person = author_map.get(aid)
            if person is None:
                continue
            cnt = int(author_counts.get(str(aid), author_counts.get(aid, 0)) or 0)
            l_id = author_latest.get(str(aid), author_latest.get(aid))
            authors_hydrated.append(
                {
                    "person": person,
                    "pub_count": cnt,
                    "pub_count_label": _plural_materials(cnt) if cnt else "",
                    "latest_pub": pub_map.get(l_id) if l_id else None,
                }
            )

        opinions_hydrated = []
        fallback_tones = ("gradient-1", "gradient-2", "gradient-3", "gradient-4")
        for idx, op_id in enumerate(cached_ids.get("opinions", [])):
            op_pub = pub_map.get(op_id)
            if op_pub is None:
                continue
            op_au_id = op_author_ids.get(str(op_id), op_author_ids.get(op_id))
            opinions_hydrated.append(
                {
                    "pub": op_pub,
                    "author": author_map.get(op_au_id) if op_au_id else None,
                    "fallback_gradient": fallback_tones[idx % len(fallback_tones)],
                }
            )

        return {
            "lead": pub_map.get(cached_ids.get("lead")),
            "subleads": [pub_map[i] for i in cached_ids.get("subleads", []) if i in pub_map],
            "news": [pub_map[i] for i in cached_ids.get("news", []) if i in pub_map],
            "specials": [
                {
                    "badge": sp["badge"],
                    "rubric_url": sp["rubric_url"],
                    "tone": sp.get("tone", "cyan"),
                    "desc": sp.get("desc", ""),
                    "pub": pub_map.get(sp["pub_id"]),
                }
                for sp in cached_ids.get("specials", [])
                if sp.get("pub_id") in pub_map
            ],
            "features": [pub_map[i] for i in cached_ids.get("features", []) if i in pub_map],
            "opinions": opinions_hydrated,
            "most_read": [pub_map[i] for i in cached_ids.get("most_read", []) if i in pub_map],
            "authors": authors_hydrated,
            "archive_dm_id": cached_ids.get("archive_dm_id"),
        }

    seen: set[int] = set()
    heroes = _dm_pubs("glavnoe", 6) or _dm_pubs("luchshee", 6)
    if len(heroes) < 3:
        extra_h = list(
            Publication.objects.filter(active=True)
            .filter(live_q())
            .exclude(pk__in=[p.pk for p in heroes])
            .prefetch_related("entityimage_set__image")
            .order_by("-pinned", "-published_at")[: 4 - len(heroes)]
        )
        heroes.extend(extra_h)

    # Keep explicit editor-pinned stories first, otherwise prefer illustrated stories for the visual hero lead/subleads.
    illustrated_heroes = [p for p in heroes if p.pinned or ob_cover_file(p) is not None]
    plain_heroes = [p for p in heroes if not p.pinned and ob_cover_file(p) is None]
    ordered_heroes = illustrated_heroes + plain_heroes

    lead = ordered_heroes[0] if ordered_heroes else None
    if lead:
        seen.add(lead.pk)
    subleads = ordered_heroes[1:3]
    seen.update(p.pk for p in subleads)

    news = _dm_pubs("novosti", 7, exclude_ids=seen)
    seen.update(p.pk for p in news)

    special_specs = [
        ("Цифра дня", "cifra-dnya", "/obyasnyaem/cifra-dnya/", "cyan", "Регион в одном числе"),
        ("Земляк дня", "zemlyak-dnya", "/istoriya/zemlyak-dnya/", "amber", "Люди в истории края"),
        ("Офис дня", "ofis-dnya", "/biznes/ofis-dnya/", "emerald", "Где работают компании"),
        ("Рецепт дня", "recept-dnya", "/eda/recept-dnya/", "terracotta", "Гастрономия и вкусы"),
    ]
    specials_out = []
    specials_cache = []
    for badge, slug, r_url, tone, desc in special_specs:
        cand = _dm_pubs(slug, 1, exclude_ids=seen)
        if cand:
            seen.add(cand[0].pk)
            specials_out.append(
                {"badge": badge, "rubric_url": r_url, "tone": tone, "desc": desc, "pub": cand[0]}
            )
            specials_cache.append(
                {"badge": badge, "rubric_url": r_url, "tone": tone, "desc": desc, "pub_id": cand[0].pk}
            )

    features = _dm_pubs("luchshee", 8, exclude_ids=seen)
    if len(features) < 8:
        for fallback_slug in ("gorod", "territoriya", "istoriya", "kultura"):
            more = _dm_pubs(fallback_slug, 8 - len(features), exclude_ids=seen | {p.pk for p in features})
            features.extend(more)
            if len(features) >= 8:
                break
    seen.update(p.pk for p in features)

    raw_opinions = _dm_pubs("tochka-zreniya", 4, exclude_ids=seen)
    op_author_map = _batch_opinion_authors([p.pk for p in raw_opinions])
    fallback_tones = ("gradient-1", "gradient-2", "gradient-3", "gradient-4")
    opinions_out = [
        {
            "pub": op,
            "author": op_author_map.get(op.pk),
            "fallback_gradient": fallback_tones[idx % len(fallback_tones)],
        }
        for idx, op in enumerate(raw_opinions)
    ]

    most_read = _dm_pubs("chitaemoe", 5, ordering="-statistic,-published_at")
    if not most_read:
        most_read = list(
            Publication.objects.filter(active=True)
            .filter(live_q())
            .order_by("-statistic", "-published_at")[:5]
        )

    authors_out = _select_frontpage_authors(limit=8)

    archive_dm = (
        DataMart.objects.filter(slug="vse-pkblikacii", active=True).first()
        or DataMart.objects.filter(slug="lenta", active=True).first()
    )

    payload_ids = {
        "lead": lead.pk if lead else None,
        "subleads": [p.pk for p in subleads],
        "news": [p.pk for p in news],
        "specials": specials_cache,
        "features": [p.pk for p in features],
        "opinions": [op.pk for op in raw_opinions],
        "opinion_authors": {str(pid): au.pk for pid, au in op_author_map.items()},
        "most_read": [p.pk for p in most_read],
        "authors": [item["person"].pk for item in authors_out],
        "author_counts": {str(item["person"].pk): item["pub_count"] for item in authors_out},
        "author_latest": {
            str(item["person"].pk): item["latest_pub"].pk
            for item in authors_out
            if item["latest_pub"] is not None
        },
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
        "opinions": opinions_out,
        "most_read": most_read,
        "authors": authors_out,
        "archive_dm_id": archive_dm.pk if archive_dm else None,
    }
