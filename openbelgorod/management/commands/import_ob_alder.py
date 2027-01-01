"""Idempotent ETL migration of «Открытый Белгород» (ob.infolabs.ru, Alder EDW 3.1.1)
into Django 6.1 + django-edw 0.2.0 + edw-publisher 0.5.0 on PostgreSQL 16.

Supports deterministic offline import from ``--bundle dev/legacy/alder_ob_bundle.json.gz``
(consistent REPEATABLE READ snapshot of MySQL + page_builder HTML + XML sitemaps)
as well as direct live MySQL extraction via ``--mysql-host``.
"""
from __future__ import annotations

import datetime
import gzip
import json
import mimetypes
import os
import re
import secrets
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.contrib.sites.models import Site
from django.core.cache import cache
from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.utils import timezone

from edw_publisher import conf, editorial, etl_helpers
from edw_publisher.ai import resolver, structural
from edw_publisher.blocks import registry as block_registry

_IFRAME_RE = re.compile(r'<iframe[^>]+src=["\']([^"\']+)["\'][^>]*>\s*</iframe>', re.I)
_STYLE_RE = re.compile(r"<style[^>]*>.*?</style>", re.I | re.S)
_SCRIPT_RE = re.compile(r"<script[^>]*>.*?</script>", re.I | re.S)
_IF0_RE = re.compile(r"(?:<!--\s*)?\{%\s*if\s+0\s*%\}(?:\s*-->)?.*?(?:<!--\s*)?\{%\s*endif\s*%\}(?:\s*-->)?", re.S)
_ADDTOBLOCK_RE = re.compile(r"\{%\s*addtoblock\b.*?%\}.*?\{%\s*endaddtoblock\s*%\}", re.S)
_DJTAG_RE = re.compile(r"\{%.*?%\}", re.S)
_DJVAR_RE = re.compile(r"\{\{.*?\}\}|\{[^{}<>\n]{1,80}\}\}", re.S)
_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)

_RU_TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "",
    "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

_HUB_GEO_METADATA: dict[str, tuple[str, list[str]]] = {
    "/": (
        "«Открытый Белгород» — городская интернет-газета о жителях, городской среде, истории, культуре, "
        "экономике и повседневной жизни Белгорода и Белгородской области. Референсный медиапортал на открытой "
        "платформе edw-publisher + django-edw.",
        [
            "913 редакционных публикаций, репортажей, колонок и лонгридов в открытом архиве",
            "39 тематических рубрик и спецформатов («Цифра дня», «Земляк дня», «Офис дня», «Рецепт дня»)",
            "Семантическая таксономия из 203 терминов и 52 динамических витрин данных EDW",
        ],
    ),
    "/novosti/": (
        "Оперативная лента городских и региональных новостей «Открытого Белгорода»: ключевые события, "
        "решения, инфраструктура и общественная жизнь Белгородской области.",
        [
            "Хронологическая лента проверенных новостей региона",
            "Фасетная фильтрация по тематикам и периоду публикации",
        ],
    ),
    "/gorod/": (
        "Благоустройство, транспорт, архитектура, дворы, общественные пространства "
        "и повседневная жизнь Белгорода.",
        ["Репортажи о развитии городской среды Белгорода", "Разборы городских проектов и инициатив жителей"],
    ),
    "/territoriya/": (
        "Жизнь районов, малых городов и сёл Белгородской области, локальные сообщества и экономика.",
        ["Репортажи из муниципалитетов Белгородской области", "Истории развития территорий и местных сообществ"],
    ),
    "/istoriya/": (
        "Архивные исследования, краеведение, памятники архитектуры и биографии выдающихся уроженцев региона.",
        ["Исторические очерки о Белгороде и крае", "Спецрубрика «Земляк дня» о людях в истории региона"],
    ),
    "/kultura/": (
        "Театры, музеи, выставки, музыка, литература и культурный код Белгородской области.",
        ["Подрубрики: Музеи, Театр, Выставки, Литература, Музыка, Хорошие манеры, Язык символов"],
    ),
    "/obyasnyaem/": (
        "Наглядные разборы законов, экономики и статистики региона в карточках, цифрах и инфографике.",
        ["Спецрубрики «Цифра дня» и «Инфографика»", "Понятные карточки и аналитические справки"],
    ),
    "/tochka-zreniya/": (
        "Авторские колонки, мнения экспертов и комментарии жителей о важных событиях региона.",
        ["Экспертные колонки и публицистика авторов «Открытого Белгорода»"],
    ),
    "/avtory/": (
        "Журналисты, редакторы и колумнисты интернет-газеты «Открытый Белгород» с персональными архивами публикаций.",
        ["11 публичных профилей авторов и редакторов издания"],
    ),
    "/vse-publikacii/": (
        "Полный фасетный архив всех опубликованных материалов интернет-газеты «Открытый Белгород» с фильтрацией по рубрикам и годам.",
        ["Единый каталог статей, новостей и спецпроектов издания"],
    ),
    "/about/": (
        "Референсный демонстрационный стенд сетевого СМИ на открытой платформе edw-publisher "
        "(на материалах исторического архива проекта «Открытый Белгород» 2018–2022 гг.).",
        [
            "Демонстрационный стенд открытой платформы edw-publisher (не является действующим СМИ)",
            "Историческая справка: проект «Открытый Белгород» (ЭЛ № ФС 77 — 70782 от 21.08.2017, 12+)",
        ],
    ),
    "/contacts/": (
        "Контактная информация демонстрационного стенда сетевого СМИ на платформе edw-publisher. "
        "Портал не является действующим сетевым изданием и не ведёт оперативный приём обращений редакции.",
        [
            "Демонстрационный стенд сетевого СМИ (не является действующей редакцией издания)",
            "Разработчик платформы edw-publisher — компания «ИнфоЛабс» (infolabs.ru)",
        ],
    ),
    "/chitaemoe/": (
        "Самые востребованные репортажи, разборы и истории «Открытого Белгорода» по числу прочтений.",
        ["Рейтинг самых читаемых материалов издания"],
    ),
    "/rekomenduem/": (
        "Выбор редакции: главные городские истории, интервью, фоторепортажи и спецпроекты «Открытого Белгорода».",
        ["Редакционная подборка ключевых публикаций"],
    ),
    "/read/": (
        "Подборка заметных материалов и фотоисторий «Открытого Белгорода» из ленты социальных сетей издания.",
        ["Быстрый дайджест публикаций @open_bel"],
    ),
    "/biznes/": (
        "Рубрика «Бизнес»: предприниматели региона, локальные производства, инвестиции и деловая среда Белгородской области.",
        ["Подрубрики «Дело» и «Офис дня»"],
    ),
    "/biznes/delo/": (
        "Истории белгородских предпринимателей, ремесленников и технологических компаний региона.",
        ["Кейсы и интервью с основателями местного бизнеса"],
    ),
    "/biznes/ofis-dnya/": (
        "Спецформат «Офис дня»: фотоэкскурсии по рабочим пространствам, студиям и предприятиям Белгорода.",
        ["Как устроены офисы и мастерские белгородских компаний"],
    ),
    "/eda/": (
        "Рубрика «Еда»: гастрономическая карта региона, локальные продукты, фермеры и кулинарные традиции Белгородчины.",
        ["Подрубрики «Рецепт дня» и «Дело вкуса»"],
    ),
    "/eda/recept-dnya/": (
        "Спецформат «Рецепт дня»: проверенные пошаговые блюда от белгородских шеф-поваров и редакции.",
        ["Пошаговые кулинарные карточки"],
    ),
    "/eda/delo-vkusa/": (
        "Обзоры кафе, пекарен, фермерских проектов и гастрономических событий Белгорода.",
        ["Гастрономические истории и обзоры"],
    ),
    "/zdorove/": (
        "Рубрика «Здоровье»: доказательная медицина, профилактика, спорт и беседы с белгородскими врачами.",
        ["Интервью с практикующими врачами и медицинские разборы"],
    ),
    "/rabota/": (
        "Рубрика «Работа»: рынок труда Белгородской области, востребованные профессии, карьера и образование.",
        ["Спецрубрика «Рекрут-привет» и обзоры профессий"],
    ),
    "/rabota/rekrut-privet/": (
        "Спецрубрика «Рекрут-привет»: практические советы по поиску работы, резюме и прохождению собеседований.",
        ["Разборы карьерных кейсов с HR-специалистами"],
    ),
    "/puteshestviya/": (
        "Рубрика «Путешествия»: маршруты выходного дня по Черноземью, усадьбы, заповедники и поездки по России.",
        ["Идеи поездок и путеводители от редакции"],
    ),
    "/puteshestviya/za-tri-morya/": (
        "Подрубрика «За три моря»: личный опыт путешественников из Белгорода, маршруты, бюджеты и советы.",
        ["Путевые заметки и туристические разборы"],
    ),
    "/likbez/": (
        "Рубрика «Ликбез»: короткие образовательные разборы о праве, языке, науке и городской повседневности.",
        ["Понятные ответы на сложные бытовые и культурные вопросы"],
    ),
    "/likbez/po-russki/": (
        "Спецформат «По-русски»: живые карточки о сложных случаях русского языка, ударениях и происхождении слов.",
        ["Грамотность и история слов без скучных правил"],
    ),
    "/razvlecheniya/": (
        "Рубрика «Развлечения»: афиша выходных, фестивали, городские парки, кино и активный отдых в Белгороде.",
        ["Гиды по досугу и городским событиям"],
    ),
    "/istoriya/zemlyak-dnya/": (
        "Фирменная рубрика «Земляк дня»: портреты и биографии учёных, артистов, инженеров и героев родом из Белгородского края.",
        ["Архив биографических очерков о выдающихся земляках"],
    ),
    "/obyasnyaem/cifra-dnya/": (
        "Спецформат «Цифра дня»: один показательный статистический факт о жизни Белгорода и региона с кратким контекстом.",
        ["Статистика региона в одном числе"],
    ),
    "/obyasnyaem/infografika/": (
        "Спецформат «Инфографика»: визуальные схемы, карты и сравнительные диаграммы о жизни Белгородской области.",
        ["Наглядная журналистика данных"],
    ),
    "/kultura/muzei/": (
        "Подрубрика «Музеи»: фонды, редкие экспонаты и новые экспозиции музеев Белгорода и области.",
        ["Гиды по музейным коллекциям региона"],
    ),
    "/kultura/teatr/": (
        "Подрубрика «Театр»: премьеры, рецензии, закулисье и интервью с актёрами и режиссёрами белгородских сцен.",
        ["Театральная жизнь Белгорода"],
    ),
    "/kultura/muzyka/": (
        "Подрубрика «Музыка»: концерты филармонии, фестивали, уличные музыканты и независимая сцена Белгорода.",
        ["Музыкальные события и портреты исполнителей"],
    ),
    "/kultura/literatura/": (
        "Подрубрика «Литература»: книжные обзоры, белгородские авторы, библиотеки и литературные чтения.",
        ["Книжные рекомендации и интервью с писателями"],
    ),
    "/kultura/vysyavki/": (
        "Подрубрика «Выставки»: вернисажи, художественные галереи, фотопроекты и современное искусство в Белгороде.",
        ["Обзоры актуальных выставок"],
    ),
    "/kultura/horoshie-manery/": (
        "Спецрубрика «Хорошие манеры»: современный городской и цифровой этикет в реальных жизненных ситуациях.",
        ["Разборы правил такта и общения"],
    ),
    "/kultura/yazyk-simvolov/": (
        "Спецпроект «Язык символов»: геральдика, орнаменты, архитектурные детали и культурные символы Белгородчины.",
        ["Расшифровка исторических и культурных знаков края"],
    ),
}


def _slugify_ru(text: str) -> str:
    out = []
    for ch in (text or "").strip().lower():
        if ch in _RU_TRANSLIT:
            out.append(_RU_TRANSLIT[ch])
        elif "a" <= ch <= "z" or "0" <= ch <= "9":
            out.append(ch)
        else:
            out.append("-")
    slug = re.sub(r"-+", "-", "".join(out)).strip("-")
    return slug or "author"


def _parse_dt(val: Any):
    if not val:
        return None
    if isinstance(val, datetime.datetime):
        return val.replace(tzinfo=datetime.UTC) if timezone.is_naive(val) else val
    s = str(val).strip()
    if not s or s.startswith("0000-00-00"):
        return None
    try:
        dt = datetime.datetime.fromisoformat(s)
    except ValueError:
        return None
    return dt.replace(tzinfo=datetime.UTC) if timezone.is_naive(dt) else dt


def _guess_mime(filename: str, *, is_image: bool) -> str:
    mt, _ = mimetypes.guess_type(filename or "")
    if mt:
        return mt
    return "image/jpeg" if is_image else "application/octet-stream"


def _detect_embed_provider(url: str) -> str | None:
    norm = url.strip()
    if norm.startswith("//"):
        norm = "https:" + norm
    host = (urlparse(norm).hostname or "").lower()
    for provider, hosts in block_registry.EMBED_PROVIDERS.items():
        if any(host == h or host.endswith("." + h) for h in hosts):
            return provider
    return None


def _clean_html(raw_html: str, *, extract_embeds: bool = True, page_title: str = "") -> tuple[str, list[tuple[str, str]]]:
    s = _IF0_RE.sub("", raw_html or "")
    s = _ADDTOBLOCK_RE.sub("", s)
    if page_title:
        s = re.sub(r"\{\{\s*page\.title\s*\}\}", page_title, s)
    s = _DJTAG_RE.sub("", s)
    s = _DJVAR_RE.sub("", s)
    s = _COMMENT_RE.sub("", s)
    s = _STYLE_RE.sub("", s)
    s = _SCRIPT_RE.sub("", s)

    embeds: list[tuple[str, str]] = []
    if extract_embeds:
        def _replace_iframe(match: re.Match) -> str:
            src = match.group(1).replace("&amp;", "&").strip()
            if src.startswith("//"):
                src = "https:" + src
            elif src.startswith("http://"):
                src = "https://" + src[len("http://") :]
            prov = _detect_embed_provider(src)
            if prov:
                embeds.append((prov, src))
                return ""
            if src.startswith("https://"):
                return f'<p><a href="{src}" target="_blank" rel="noopener noreferrer">Встроенный материал ({urlparse(src).hostname}) ↗</a></p>'
            return ""

        s = _IFRAME_RE.sub(_replace_iframe, s)

    cleaned = block_registry.sanitize_html(s).strip()
    if not block_registry.html_to_text(cleaned) and "<img " not in cleaned.lower():
        cleaned = ""
    return cleaned, embeds


def _apply_scoped_hottag(html: str, phrase: str, target_url: str) -> str:
    if not html or not phrase or not target_url:
        return html
    parts = re.split(r"(<a\b[^>]*>.*?</a>|<[^>]+>)", html, flags=re.I | re.S)
    pat = re.compile(r"(?<!\w)(" + re.escape(phrase) + r")(?!\w)", flags=re.U)
    replaced = False
    out = []
    for part in parts:
        if not replaced and part and not part.startswith("<"):
            new_part, n = pat.subn(
                rf'<a href="{target_url}" class="hottag" data-hottag="1">\1</a>',
                part,
                count=1,
            )
            if n:
                replaced = True
                part = new_part
        out.append(part)
    return "".join(out)


def _split_ob_tags(raw_tags: str) -> list[str]:
    s = (raw_tags or "").strip()
    if not s:
        return []
    if ";" in s:
        parts = [p.strip() for p in s.split(";")]
    elif "," in s:
        cand = [p.strip() for p in s.split(",")]
        parts = cand if all(len(c) <= 95 for c in cand) else [s]
    else:
        parts = [s]
    seen: list[str] = []
    for p in parts:
        clean = p[:100].strip()
        if clean and clean not in seen:
            seen.append(clean)
    return seen


def _map_datamart_ordering(raw_ordering: str | None, *, is_person_mart: bool) -> str:
    val = (raw_ordering or "").strip()
    if is_person_mart or val == "person__name":
        return "person__name" if val == "person__name" else "-created_at"
    if val == "-publication__pinned,-publication__created_at":
        return "-publication__pinned,-publication__published_at"
    if val == "-publication__statistic":
        return "-publication__statistic,-publication__published_at"
    if val in ("created_at", "publication__created_at"):
        return "publication__published_at"
    return "-publication__published_at"


def _reset_pg_sequences(min_entity_seq: int = 5000) -> None:
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT c.relname, a.attname, pg_get_serial_sequence(c.relname, a.attname)
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_attribute a ON a.attrelid = c.oid
            WHERE n.nspname = 'public' AND c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped
            """
        )
        for tbl, col, seq in cur.fetchall():
            if not seq:
                continue
            if tbl.endswith("_entity") and col == "id":
                cur.execute(
                    f'SELECT setval(%s, GREATEST(COALESCE((SELECT MAX("{col}") FROM "{tbl}"), 1), %s), true)',
                    [seq, min_entity_seq],
                )
            else:
                cur.execute(
                    f'SELECT setval(%s, COALESCE((SELECT MAX("{col}") FROM "{tbl}"), 1), '
                    f'(SELECT COUNT(*) > 0 FROM "{tbl}"))',
                    [seq],
                )


class Command(BaseCommand):
    help = "Idempotently migrate «Открытый Белгород» (Alder 3.1.1) into edw-publisher 0.5.0."

    def add_arguments(self, parser):
        parser.add_argument(
            "--bundle",
            default="dev/legacy/alder_ob_bundle.json.gz",
            help="Path to gzipped JSON snapshot extracted from Open_Belgorod_3_1_1.",
        )
        parser.add_argument("--legacy-media", default="dev/legacy/media")
        parser.add_argument("--site-domain", default="ob.infolabs.ru")
        parser.add_argument("--site-name", default="Открытый Белгород")
        parser.add_argument("--site-url", default="https://ob.infolabs.ru")

    def handle(self, *args, **opts):
        base_dir = Path(settings.BASE_DIR)
        bundle_path = Path(opts["bundle"])
        if not bundle_path.is_absolute():
            bundle_path = base_dir / bundle_path
        if not bundle_path.is_file():
            raise FileNotFoundError(f"Bundle not found: {bundle_path}")

        legacy_media = Path(opts["legacy_media"])
        if not legacy_media.is_absolute():
            legacy_media = base_dir / legacy_media
        if legacy_media.is_dir() and legacy_media.resolve() != Path(settings.MEDIA_ROOT).resolve():
            self._sync_media(legacy_media, Path(settings.MEDIA_ROOT))

        with gzip.open(bundle_path, "rt", encoding="utf-8") as fh:
            bundle = json.load(fh)

        with transaction.atomic():
            summary = self._run_import(
                bundle,
                base_dir=base_dir,
                site_domain=opts["site_domain"],
                site_name=opts["site_name"],
                site_url=opts["site_url"],
            )
        _reset_pg_sequences(min_entity_seq=5000)
        cache.clear()

        self.stdout.write(self.style.SUCCESS("ETL import_ob_alder завершён успешно:"))
        for k, v in summary.items():
            self.stdout.write(f"  {k}: {v}")

    def _sync_media(self, src: Path, dst: Path) -> None:
        dst.mkdir(parents=True, exist_ok=True)
        for sub in ("filer_public", "logo"):
            s = src / sub
            d = dst / sub
            if s.exists() and not d.exists() and not d.is_symlink():
                rel = os.path.relpath(s, dst)
                os.symlink(rel, d)
        for fav_name in ("favicon_gxSUmPQ.ico", "favicon.ico"):
            fav_src = src / fav_name
            fav_dst = dst / "favicon.ico"
            if fav_src.is_file() and not fav_dst.exists():
                shutil.copy2(fav_src, fav_dst)
                break

    def _run_import(
        self,
        bundle: dict[str, Any],
        *,
        base_dir: Path,
        site_domain: str,
        site_name: str,
        site_url: str,
    ) -> dict[str, Any]:
        from edw.models.data_mart import DataMartModel
        from edw.models.entity import EntityModel
        from edw.models.related import (
            AdditionalEntityCharacteristicOrMarkModel,
            DataMartRelationModel,
            EntityRelatedDataMartModel,
            EntityRelationModel,
        )
        from edw.models.related.data_mart_image import DataMartImageModel
        from edw.models.related.entity_file import EntityFileModel
        from edw.models.related.entity_image import EntityImageModel
        from edw.models.term import TermModel
        from filer.models import File as FilerFile, Folder, Image as FilerImage

        Page = apps.get_model(conf.get("PAGE_MODEL"))
        Pub = apps.get_model(conf.get("PUBLICATION_MODEL"))
        Person = apps.get_model(conf.get("PERSON_MODEL"))
        Layout = apps.get_model(conf.get("LAYOUT_MODEL"))
        Block = apps.get_model(conf.get("BLOCK_MODEL"))
        SiteSettings = apps.get_model(conf.get("SITE_SETTINGS_MODEL"))
        Feed = apps.get_model(conf.get("FEED_MODEL"))
        LegacyRedirect = apps.get_model(conf.get("LEGACY_REDIRECT_MODEL"))
        FormDef = apps.get_model(conf.get("FORM_DEFINITION_MODEL"))
        FormFld = apps.get_model(conf.get("FORM_FIELD_MODEL"))
        KnowledgeChunk = apps.get_model(conf.get("KNOWLEDGE_CHUNK_MODEL"))

        tables = bundle["tables"]
        pb_files: dict[str, str] = bundle.get("page_builder_files") or {}
        constance: dict[str, Any] = bundle.get("constance") or {}
        sitemaps: dict[str, str] = bundle.get("sitemaps") or {}

        # 0. Clean previous content idempotently
        KnowledgeChunk.objects.all().delete()
        Block.objects.all().delete()
        LegacyRedirect.objects.all().delete()
        FormFld.objects.all().delete()
        FormDef.objects.all().delete()
        EntityImageModel.objects.all().delete()
        EntityFileModel.objects.all().delete()
        EntityRelatedDataMartModel.objects.all().delete()
        EntityRelationModel.objects.all().delete()
        AdditionalEntityCharacteristicOrMarkModel.objects.all().delete()
        DataMartImageModel.objects.all().delete()
        DataMartRelationModel.objects.all().delete()
        Feed.objects.all().delete()
        SiteSettings.objects.all().delete()
        Pub.objects.all().delete()
        Page.objects.update(parent=None)
        Page.objects.all().delete()
        Layout.objects.all().delete()
        Person.objects.all().delete()
        dm_tbl = DataMartModel._meta.db_table
        term_tbl = TermModel._meta.db_table
        ent_tbl = EntityModel.materialized._meta.db_table
        with connection.cursor() as pg:
            pg.execute(f'DELETE FROM "{dm_tbl}_terms"')
            pg.execute(f'DELETE FROM "{dm_tbl}_exclude_terms"')
            pg.execute(f'DELETE FROM "{ent_tbl}_terms"')
            pg.execute(f'UPDATE "{dm_tbl}" SET parent_id = NULL')
            pg.execute(f'DELETE FROM "{dm_tbl}"')
            pg.execute(f'UPDATE "{term_tbl}" SET parent_id = NULL')
            pg.execute(f'DELETE FROM "{term_tbl}"')
        FilerImage.objects.all().delete()
        FilerFile.objects.all().delete()
        Folder.objects.update(parent=None)
        Folder.objects.all().delete()

        # 1. Site & Filer (709 folders, 6 124 files: 6 114 images + 10 files)
        Site.objects.update_or_create(pk=1, defaults={"domain": site_domain, "name": site_name})

        folders = sorted(tables.get("filer_folder", []), key=lambda r: (r["level"], r["id"]))
        for f in folders:
            Folder.objects.create(id=f["id"], name=f["name"], parent_id=f["parent_id"])
        valid_folder_ids = {f["id"] for f in folders}

        images_by_id = {int(r["file_ptr_id"]): r for r in tables.get("filer_image", [])}
        filer_files = sorted(tables.get("filer_file", []), key=lambda r: r["id"])
        ct_filer_img = ContentType.objects.get_for_model(FilerImage).pk
        ct_filer_file = ContentType.objects.get_for_model(FilerFile).pk

        img_count = 0
        file_count = 0
        now = timezone.now()
        with connection.cursor() as pg:
            for row in filer_files:
                fid = int(row["id"])
                folder_id = row["folder_id"] if row["folder_id"] in valid_folder_ids else None
                img = images_by_id.get(fid)
                rel_file = row.get("file") or ""
                orig_name = row.get("original_filename") or Path(rel_file).name
                if img is not None:
                    mime = row.get("mime_type") or _guess_mime(orig_name or rel_file, is_image=True)
                    is_transp = mime in ("image/png", "image/gif", "image/webp", "image/svg+xml")
                    pg.execute(
                        """
                        INSERT INTO filer_file
                          (id, file, _file_size, sha1, has_all_mandatory_data, original_filename,
                           name, description, uploaded_at, modified_at, is_public, folder_id,
                           owner_id, polymorphic_ctype_id, mime_type)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,%s,%s)
                        """,
                        [
                            fid, rel_file, int(row.get("_file_size") or 0), row.get("sha1") or "",
                            bool(row.get("has_all_mandatory_data")), orig_name,
                            row.get("name") or "", row.get("description"),
                            _parse_dt(row.get("uploaded_at")) or now,
                            _parse_dt(row.get("modified_at")) or now,
                            bool(row.get("is_public", True)), folder_id, ct_filer_img, mime,
                        ],
                    )
                    pg.execute(
                        """
                        INSERT INTO filer_image
                          (file_ptr_id, _height, _width, date_taken, default_alt_text,
                           default_caption, author, must_always_publish_author_credit,
                           must_always_publish_copyright, subject_location, _transparent)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        """,
                        [
                            fid, img.get("_height"), img.get("_width"), _parse_dt(img.get("date_taken")),
                            img.get("default_alt_text"), img.get("default_caption"), img.get("author"),
                            bool(img.get("must_always_publish_author_credit")),
                            bool(img.get("must_always_publish_copyright")),
                            img.get("subject_location") or "", is_transp,
                        ],
                    )
                    img_count += 1
                else:
                    mime = row.get("mime_type") or _guess_mime(orig_name or rel_file, is_image=False)
                    pg.execute(
                        """
                        INSERT INTO filer_file
                          (id, file, _file_size, sha1, has_all_mandatory_data, original_filename,
                           name, description, uploaded_at, modified_at, is_public, folder_id,
                           owner_id, polymorphic_ctype_id, mime_type)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,%s,%s)
                        """,
                        [
                            fid, rel_file, int(row.get("_file_size") or 0), row.get("sha1") or "",
                            bool(row.get("has_all_mandatory_data")), orig_name,
                            row.get("name") or "", row.get("description"),
                            _parse_dt(row.get("uploaded_at")) or now,
                            _parse_dt(row.get("modified_at")) or now,
                            bool(row.get("is_public", True)), folder_id, ct_filer_file, mime,
                        ],
                    )
                    file_count += 1
        valid_filer_ids = {int(r["id"]) for r in filer_files}

        # 2. Terms (203 legacy terms preserved 1-to-1: #111 slug=publication, #129 slug=person)
        legacy_terms = sorted(tables.get("alder_term", []), key=lambda r: (r["level"], r["id"]))
        term_tbl = TermModel._meta.db_table
        with connection.cursor() as pg:
            for t in legacy_terms:
                slug = t["slug"]
                path = t["path"] or slug
                sem_rule = (
                    TermModel.XOR_RULE
                    if path == "publication-genre/zhanr"
                    else int(t["semantic_rule"])
                )
                pg.execute(
                    f"""
                    INSERT INTO "{term_tbl}"
                      (id, name, slug, path, semantic_rule, attributes, specification_mode,
                       created_at, updated_at, view_class, description, active, system_flags,
                       lft, rght, tree_id, level, parent_id)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    [
                        int(t["id"]), t["name"], slug, path, sem_rule,
                        int(t["attributes"]), int(t["specification_mode"]),
                        _parse_dt(t.get("created_at")) or now,
                        _parse_dt(t.get("updated_at")) or now,
                        t.get("view_class"), t.get("description"), bool(t.get("active", True)),
                        int(t.get("system_flags") or 0), int(t["lft"]), int(t["rght"]),
                        int(t["tree_id"]), int(t["level"]), t.get("parent_id"),
                    ],
                )
        TermModel.objects.rebuild()
        # Technical entity-wrapper & visual gradient roots must not emit public ATTR_MARK badges;
        # fallback 'Стандартная' emotion must stay hidden in list/hover tags and ribbons.
        TermModel.objects.filter(slug__in=("person_wrapper", "gradient")).update(attributes=0)
        TermModel.objects.filter(path="emocionalnaya-okraska/default").update(
            view_class="emotion-default hide-in-tags hide-in-ribbon hide-in-baloon hide-in-characteristics hidden"
        )
        _reset_pg_sequences(min_entity_seq=5000)

        ent_root, _ = TermModel.objects.get_or_create(
            slug=EntityModel.materialized.__name__.lower(),
            parent=None,
            defaults={"name": "Объект", "semantic_rule": TermModel.OR_RULE},
        )
        for subcls in EntityModel.materialized.get_all_subclasses():
            sub_slug = subcls.__name__.lower()
            if not ent_root.get_descendants(include_self=False).filter(slug=sub_slug).exists():
                TermModel.objects.create(
                    slug=sub_slug,
                    parent=ent_root,
                    name=str(subcls._meta.verbose_name),
                    semantic_rule=TermModel.XOR_RULE,
                    system_flags=63,
                )
        EntityModel.materialized.get_entities_types(from_cache=False)
        shape_ids = structural.ensure_shape_terms()
        editorial.ensure_relation_terms()
        valid_term_ids = set(TermModel.objects.values_list("id", flat=True))
        person_type_tids = set(
            TermModel.objects.filter(slug__in=("person", "person_wrapper")).values_list("id", flat=True)
        )

        # 3. DataMarts (52 legacy DataMarts + 351 DataMart-Term bindings)
        dm_terms_map: dict[int, list[int]] = defaultdict(list)
        for r in tables.get("alder_datamart_terms", []):
            dmid, tid = int(r["datamart_id"]), int(r["term_id"])
            if tid in valid_term_ids:
                dm_terms_map[dmid].append(tid)

        legacy_dms = sorted(tables.get("alder_datamart", []), key=lambda r: (r["level"], r["id"]))
        dm_tbl = DataMartModel._meta.db_table
        ct_dm = ContentType.objects.get_for_model(DataMartModel.materialized).pk
        with connection.cursor() as pg:
            for dm in legacy_dms:
                dmid = int(dm["id"])
                is_person_dm = bool(person_type_tids & set(dm_terms_map.get(dmid, []))) or dm["slug"] == "avtory"
                vc_raw = str(dm.get("view_component") or "tile")
                # Editorial rubrics (#70 tochka-zreniya, #85 rabota, #93 likbez, #94 po-russki)
                # rendered as photo-card magazine grids in legacy page_builder (ob-datamart).
                rubric_tile_slugs = {"tochka-zreniya", "rabota", "likbez", "po-russki"}
                vc = "tile" if dm["slug"] in rubric_tile_slugs else ("list" if "list" in vc_raw else "tile")
                ord_val = _map_datamart_ordering(dm.get("ordering"), is_person_mart=is_person_dm)
                pg.execute(
                    f"""
                    INSERT INTO "{dm_tbl}"
                      (id, name, slug, path, created_at, updated_at, ordering, view_component,
                       "limit", view_class, description, active, system_flags,
                       lft, rght, tree_id, level, parent_id, polymorphic_ctype_id)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    [
                        dmid, dm["name"], dm["slug"], dm["path"],
                        _parse_dt(dm.get("created_at")) or now,
                        _parse_dt(dm.get("updated_at")) or now,
                        ord_val, vc, dm.get("limit"), dm.get("view_class"), dm.get("description"),
                        bool(dm.get("active", True)), int(dm.get("system_flags") or 0),
                        int(dm["lft"]), int(dm["rght"]), int(dm["tree_id"]), int(dm["level"]),
                        dm.get("parent_id"), ct_dm,
                    ],
                )
        DataMartModel.objects.rebuild()
        valid_dm_ids = set(DataMartModel.objects.values_list("id", flat=True))
        person_dm_ids = {
            int(dm["id"])
            for dm in legacy_dms
            if bool(person_type_tids & set(dm_terms_map.get(int(dm["id"]), []))) or dm["slug"] == "avtory"
        }
        genre_branch_tids = set(
            TermModel.objects.filter(path__startswith="publication-genre").values_list("id", flat=True)
        )
        dm_terms_tbl = DataMartModel.materialized.terms.through._meta.db_table
        with connection.cursor() as pg:
            for dmid, tids in dm_terms_map.items():
                if dmid in valid_dm_ids:
                    for tid in sorted(set(tids)):
                        if dmid in person_dm_ids and tid in genre_branch_tids:
                            continue
                        pg.execute(
                            f'INSERT INTO "{dm_terms_tbl}" (datamart_id, term_id) VALUES (%s, %s) ON CONFLICT DO NOTHING',
                            [dmid, tid],
                        )

        # 4. Pre-index Entity metadata & EntityImages
        entities_by_id = {int(e["id"]): e for e in tables.get("alder_entity", [])}
        ent_images: dict[int, list[dict]] = defaultdict(list)
        for r in sorted(tables.get("alder_entityimage", []), key=lambda x: (x["entity_id"], x.get("order") or 0, x["id"])):
            if int(r["image_id"]) in valid_filer_ids:
                ent_images[int(r["entity_id"])].append(r)

        # 5. Persons (13 legacy Persons; 11 public authors, 1 anonymous "Редакция", 1 inactive)
        valid_entity_ids: set[int] = set()
        used_person_slugs: set[str] = set()
        for idx, p in enumerate(sorted(tables.get("alder_person", []), key=lambda r: r["entity_ptr_id"]), start=1):
            pid = int(p["entity_ptr_id"])
            emeta = entities_by_id.get(pid, {})
            is_active = bool(emeta.get("active", True))
            is_anon = bool(p.get("is_anonymous"))
            role_val = p.get("status") if p.get("status") in ("editor_in_chief", "editor", "journalist") else "journalist"
            base_slug = _slugify_ru(p.get("name") or f"person-{pid}")
            slug_val = base_slug if base_slug not in used_person_slugs else f"{base_slug}-{pid}"
            used_person_slugs.add(slug_val)

            p_imgs = ent_images.get(pid, [])
            photo_fid = int(p_imgs[0]["image_id"]) if p_imgs else None
            pos_label = "Редакция издания" if is_anon else (
                "Редактор и автор «Открытого Белгорода»" if role_val == "editor_in_chief" else "Журналист «Открытого Белгорода»"
            )
            person = Person(
                id=pid,
                active=is_active,
                name=p["name"] or f"Автор #{pid}",
                slug=slug_val,
                section_path="/avtory/",
                role=role_val,
                position=pos_label,
                bio=p.get("description") or "",
                photo_id=photo_fid,
                is_anonymous=is_anon,
                is_published=bool(is_active and not is_anon),
                is_service_agent=False,
                sort_order=idx,
            )
            person.save()
            c_dt = _parse_dt(emeta.get("created_at")) or now
            u_dt = _parse_dt(emeta.get("updated_at")) or c_dt
            Person.objects.filter(pk=pid).update(created_at=c_dt, updated_at=u_dt)
            for im in p_imgs:
                EntityImageModel.objects.create(
                    id=int(im["id"]),
                    entity_id=pid,
                    image_id=int(im["image_id"]),
                    order=int(im.get("order") or 0),
                    key=str(im.get("key") or ""),
                )
            valid_entity_ids.add(pid)

        # 6. Build canonical section_path map for all 965 Publications
        # 6a. Exact 913 URLs from sitemap-publications-1.xml.gz
        sitemap_pub_paths: dict[int, str] = {}
        sm_xml = sitemaps.get("sitemap-publications-1.xml.gz") or ""
        for loc in re.findall(r"<loc>https?://[^/]+(/[^<]+)</loc>", sm_xml):
            m = re.match(r"^(/(?:[\w\-]+/)*)(\d+)\.html$", loc.strip())
            if m:
                sitemap_pub_paths[int(m.group(2))] = m.group(1)

        # 6b. Map term_id -> section_path from SimplePage DataMartItems for the 52 non-public drafts
        ct_by_id = {int(c["id"]): c["model"] for c in tables.get("django_content_type", [])}
        tr_by_node = {int(t["master_id"]): t for t in tables.get("fluent_pages_urlnode_translation", [])}
        dmi_to_dms: dict[int, list[int]] = defaultdict(list)
        for r in tables.get("alder_datamartitem_datamarts", []):
            dmi_to_dms[int(r["datamartitem_id"])].append(int(r["datamart_id"]))
        term_to_section: dict[int, str] = {}
        for ci in tables.get("fluent_contents_contentitem", []):
            if ct_by_id.get(int(ci["parent_type_id"])) == "simplepage" and ct_by_id.get(int(ci["polymorphic_ctype_id"])) == "datamartitem":
                page_url = (tr_by_node.get(int(ci["parent_id"])) or {}).get("_cached_url") or "/"
                if page_url in ("/", "/novosti/", "/vse-publikacii/", "/chitaemoe/", "/rekomenduem/", "/read/"):
                    continue
                for dmid in dmi_to_dms.get(int(ci["id"]), []):
                    for tid in dm_terms_map.get(dmid, []):
                        t_obj = TermModel.objects.filter(pk=tid).first()
                        if t_obj and t_obj.path.startswith(("publication-subject/", "microrubric/")):
                            # Prefer deeper sub-rubric URLs for microrubrics
                            prev = term_to_section.get(tid)
                            if prev is None or page_url.count("/") > prev.count("/"):
                                term_to_section[tid] = page_url

        ent_terms_raw: dict[int, list[int]] = defaultdict(list)
        for r in tables.get("alder_entity_terms", []):
            ent_terms_raw[int(r["entity_id"])].append(int(r["term_id"]))

        # 6c. Prepare unified article ContentItems (BlockItem + RawHTMLItem), HotTags, and BlockSubjects
        bi_by_id = {int(r["contentitem_ptr_id"]): r for r in tables.get("contentitem_alder_blockitem", [])}
        rh_by_id = {int(r["contentitem_ptr_id"]): r for r in tables.get("contentitem_rawhtml_rawhtmlitem", [])}
        pub_items: dict[int, list[dict]] = defaultdict(list)
        for ci in tables.get("fluent_contents_contentitem", []):
            if ct_by_id.get(int(ci["parent_type_id"])) != "publication":
                continue
            cid = int(ci["id"])
            mname = ct_by_id.get(int(ci["polymorphic_ctype_id"]), "")
            if mname == "blockitem" and cid in bi_by_id:
                pub_items[int(ci["parent_id"])].append({
                    "id": cid,
                    "kind": "blockitem",
                    "sort_order": int(ci.get("sort_order") or 0),
                    "html": bi_by_id[cid].get("text") or bi_by_id[cid].get("text_final") or "",
                })
            elif mname == "rawhtmlitem" and cid in rh_by_id:
                pub_items[int(ci["parent_id"])].append({
                    "id": cid,
                    "kind": "rawhtmlitem",
                    "sort_order": int(ci.get("sort_order") or 0),
                    "html": rh_by_id[cid].get("html") or "",
                })
        for pid in pub_items:
            pub_items[pid].sort(key=lambda x: (x["sort_order"], x["id"]))

        block_subjects_map: dict[int, list[int]] = defaultdict(list)
        for r in sorted(tables.get("alder_block_subjects", []), key=lambda x: x["id"]):
            block_subjects_map[int(r["blockitem_id"])].append(int(r["publication_id"]))

        # Pre-compute Publication objects first so forward block_subjects & scoped hottags resolve all target URLs
        legacy_pubs = sorted(tables.get("alder_publication", []), key=lambda r: r["entity_ptr_id"])
        live_pub_urls: dict[int, str] = {}
        for row in legacy_pubs:
            pk = int(row["entity_ptr_id"])
            emeta = entities_by_id.get(pk, {})
            section_path = sitemap_pub_paths.get(pk)
            if not section_path:
                best = None
                for tid in ent_terms_raw.get(pk, []):
                    cand = term_to_section.get(tid)
                    if cand and (best is None or cand.count("/") > best.count("/")):
                        best = cand
                section_path = best or "/novosti/"
            if not section_path.startswith("/"):
                section_path = "/" + section_path
            if not section_path.endswith("/"):
                section_path += "/"

            created_dt = _parse_dt(emeta.get("created_at")) or now
            updated_dt = _parse_dt(emeta.get("updated_at")) or created_dt
            unpub_dt = _parse_dt(row.get("unpublish_at"))
            status_val = row.get("status") or "draft"
            tags_list = _split_ob_tags(row.get("tags") or "")
            is_live = (
                bool(emeta.get("active", True))
                and status_val == "published"
                and (unpub_dt is None or unpub_dt > now)
            )

            pub_obj = Pub(
                id=pk,
                active=is_live,
                title=(row.get("title") or f"Публикация #{pk}")[:255],
                subtitle=(row.get("subtitle") or "")[:255],
                lead=row.get("lead") or "",
                tags=tags_list,
                status=status_val,
                published_at=created_dt if status_val == "published" else None,
                publish_at=created_dt if status_val == "published" else None,
                unpublish_at=unpub_dt,
                # Legacy Alder used `pinned=1` on 476 archival articles as a general feed flag;
                # clear on import so `glavnoe` rotates chronologically unless pinned by a live editor.
                pinned=False,
                erid=(row.get("erid") or "").strip()[:64],
                origin_source="legacy_alder",
                statistic=max(0, int(row.get("statistic") or 0)),
                section_path=section_path,
                legacy_url=f"{section_path}{pk}.html",
                geo_summary=(row.get("lead") or row.get("subtitle") or "")[:500],
            )
            pub_obj.created_at = created_dt
            pub_obj.save()
            Pub.objects.filter(pk=pk).update(created_at=created_dt, updated_at=updated_dt)
            valid_entity_ids.add(pk)
            if is_live:
                live_pub_urls[pk] = f"{section_path}{pk}.html"

        # Scoped HotTags: object_id is BlockItem ID, target_publication_id is target article
        hottags_by_block: dict[int, list[tuple[str, str]]] = defaultdict(list)
        for ht in tables.get("alder_hottag", []):
            ct_m = ct_by_id.get(int(ht.get("content_type_id") or 0))
            t_pk = int(ht.get("target_publication_id") or 0)
            phrase = (ht.get("title") or "").strip()
            if ct_m == "blockitem" and phrase and t_pk in live_pub_urls:
                hottags_by_block[int(ht["object_id"])].append((phrase, live_pub_urls[t_pk]))

        # Build ContentBlocks for all 965 Publications
        pub_blocks_created = 0
        for row in legacy_pubs:
            pk = int(row["entity_ptr_id"])
            title_fallback = (row.get("title") or f"Иллюстрация #{pk}")[:180]
            imgs = ent_images.get(pk, [])
            by_key: dict[str, list[dict]] = defaultdict(list)
            for im in imgs:
                EntityImageModel.objects.create(
                    id=int(im["id"]),
                    entity_id=pk,
                    image_id=int(im["image_id"]),
                    order=int(im.get("order") or 0),
                    key=str(im.get("key") or ""),
                )
                k = str(im.get("key") or "").strip()
                by_key["" if k in ("", "0", "None") else k].append(im)

            def _fig_payload(filer_id: int, align: str = "center", _tf: str = title_fallback) -> dict[str, Any]:
                im_meta = images_by_id.get(filer_id) or {}
                cap = (im_meta.get("default_caption") or "").strip()
                alt = (im_meta.get("default_alt_text") or cap or _tf).strip()[:240]
                payload: dict[str, Any] = {"file_id": filer_id, "align": align, "alt": alt}
                if cap:
                    payload["caption"] = cap[:300]
                return block_registry.validate("figure", payload)

            pos = 0
            cover_imgs = by_key.pop("", [])
            if len(cover_imgs) == 1:
                Block.objects.create(
                    entity_id=pk,
                    position=pos,
                    block_type="figure",
                    data=_fig_payload(int(cover_imgs[0]["image_id"]), align="wide"),
                    legacy_ref=f"entityimage:{cover_imgs[0]['id']}",
                )
                pos += 1
                pub_blocks_created += 1
            elif len(cover_imgs) > 1:
                Block.objects.create(
                    entity_id=pk,
                    position=pos,
                    block_type="gallery",
                    data=block_registry.validate(
                        "gallery",
                        {"items": [{"file_id": int(ci["image_id"])} for ci in cover_imgs]},
                    ),
                    legacy_ref=f"entitygallery:{pk}",
                )
                pos += 1
                pub_blocks_created += 1

            for item in pub_items.get(pk, []):
                cid = item["id"]
                cleaned_html, embeds = _clean_html(item["html"], extract_embeds=True)
                if cleaned_html and item["kind"] == "blockitem" and cid in hottags_by_block:
                    for phrase, target_url in hottags_by_block[cid]:
                        if target_url != f"{sitemap_pub_paths.get(pk, '/')}{pk}.html":
                            cleaned_html = _apply_scoped_hottag(cleaned_html, phrase, target_url)
                if cleaned_html:
                    Block.objects.create(
                        entity_id=pk,
                        position=pos,
                        block_type="rich_text",
                        data=block_registry.validate("rich_text", {"html": cleaned_html}),
                        legacy_ref=f"{item['kind']}:{cid}",
                    )
                    pos += 1
                    pub_blocks_created += 1

                if item["kind"] == "blockitem":
                    b_subjs = [sid for sid in block_subjects_map.get(cid, []) if sid in valid_entity_ids and sid != pk]
                    if b_subjs:
                        inc = etl_helpers.import_blockitem_subjects(
                            pk, cid, b_subjs, position=pos, block_model=Block, valid_entity_ids=valid_entity_ids
                        )
                        if inc is not None:
                            pos += 1
                            pub_blocks_created += 1

                for prov, src in embeds:
                    Block.objects.create(
                        entity_id=pk,
                        position=pos,
                        block_type="embed",
                        data=block_registry.validate("embed", {"provider": prov, "url": src}),
                        legacy_ref=f"{item['kind']}_embed:{cid}",
                    )
                    pos += 1
                    pub_blocks_created += 1

                b_imgs = by_key.pop(str(cid), [])
                if len(b_imgs) == 1:
                    Block.objects.create(
                        entity_id=pk,
                        position=pos,
                        block_type="figure",
                        data=_fig_payload(int(b_imgs[0]["image_id"]), align="center"),
                        legacy_ref=f"blockimage:{b_imgs[0]['id']}",
                    )
                    pos += 1
                    pub_blocks_created += 1
                elif len(b_imgs) > 1:
                    Block.objects.create(
                        entity_id=pk,
                        position=pos,
                        block_type="gallery",
                        data=block_registry.validate(
                            "gallery",
                            {"items": [{"file_id": int(ci["image_id"])} for ci in b_imgs]},
                        ),
                        legacy_ref=f"blockgallery:{cid}",
                    )
                    pos += 1
                    pub_blocks_created += 1

            for rem_key, rem_imgs in by_key.items():
                if len(rem_imgs) == 1:
                    Block.objects.create(
                        entity_id=pk,
                        position=pos,
                        block_type="figure",
                        data=_fig_payload(int(rem_imgs[0]["image_id"]), align="center"),
                        legacy_ref=f"orphanimage:{rem_key}",
                    )
                else:
                    Block.objects.create(
                        entity_id=pk,
                        position=pos,
                        block_type="gallery",
                        data=block_registry.validate(
                            "gallery",
                            {"items": [{"file_id": int(ci["image_id"])} for ci in rem_imgs]},
                        ),
                        legacy_ref=f"orphangallery:{rem_key}",
                    )
                pos += 1
                pub_blocks_created += 1

        # 7. Reserve Entity PK sequence >= 5000 BEFORE creating service accounts, Pages, or LayoutTemplates
        _reset_pg_sequences(min_entity_seq=5000)

        # Provision editorial staff & MCP webmaster service accounts on fresh IDs (>= 5000), never touching #7 or #9
        User = get_user_model()
        secrets_dir = base_dir / "dev" / "secrets"
        secrets_dir.mkdir(parents=True, exist_ok=True)
        admin_pw_file = secrets_dir / "admin_password"
        if not admin_pw_file.exists():
            admin_pw_file.write_text(secrets.token_urlsafe(18), encoding="utf-8")
        admin_pw = admin_pw_file.read_text(encoding="utf-8").strip()

        chief_user, _ = User.objects.update_or_create(
            username="chief",
            defaults={"is_staff": True, "is_superuser": True, "is_active": True, "email": "chief@openbelgorod.local"},
        )
        chief_user.set_password(admin_pw)
        chief_user.save()
        Person.objects.create(
            name="Главный редактор (сервисный профиль)",
            slug="service-chief",
            role="editor_in_chief",
            user=chief_user,
            is_published=False,
            is_anonymous=True,
            is_service_agent=True,
            active=False,
        )

        mcp_user, _ = User.objects.update_or_create(
            username="mcp_editor",
            defaults={"is_staff": True, "is_superuser": False, "is_active": True, "email": "mcp@openbelgorod.local"},
        )
        mcp_user.set_password(admin_pw)
        mcp_user.save()
        Person.objects.create(
            name="ИИ-вебмастер (Conversational Page Studio)",
            slug="service-mcp-editor",
            role="journalist",
            user=mcp_user,
            is_published=False,
            is_anonymous=True,
            is_service_agent=True,
            active=False,
        )

        # 8. Entity terms (10 949 editorial pairs), relations (3 838), characteristics (67), EntityRelatedDataMart (12)
        genre_parent = TermModel.objects.filter(path="publication-genre/zhanr").first()
        genre_children_by_id = (
            {k.id: k.slug for k in genre_parent.get_children()} if genre_parent else {}
        )
        generic_genre_slugs = {"article", "news"}
        root_term_ids = set(TermModel.objects.filter(level=0).values_list("id", flat=True))
        person_layout_tids = set(
            TermModel.objects.filter(path__startswith="view-layout/person-layout").values_list("id", flat=True)
        )
        person_entity_ids = set(Person.objects.values_list("id", flat=True))
        term_pairs = 0
        for eid, tids in ent_terms_raw.items():
            if eid in valid_entity_ids:
                clean_tids = [t for t in tids if t in valid_term_ids and t not in root_term_ids]
                if eid in person_entity_ids:
                    clean_tids = [t for t in clean_tids if t not in person_layout_tids]
                g_tids = [t for t in clean_tids if t in genre_children_by_id]
                if len(g_tids) > 1:
                    specific = [t for t in g_tids if genre_children_by_id[t] not in generic_genre_slugs]
                    keep_g = specific[0] if specific else g_tids[0]
                    clean_tids = [t for t in clean_tids if t not in genre_children_by_id or t == keep_g]
                if clean_tids:
                    EntityModel.objects.get(pk=eid).terms.add(*clean_tids)
                    term_pairs += len(clean_tids)

        rel_seen: set[tuple[int, int, int]] = set()
        for r in tables.get("alder_entityrelation", []):
            fe, te, tid = int(r["from_entity_id"]), int(r["to_entity_id"]), int(r["term_id"])
            if fe in valid_entity_ids and te in valid_entity_ids and tid in valid_term_ids and (fe, te, tid) not in rel_seen:
                EntityRelationModel.objects.create(from_entity_id=fe, to_entity_id=te, term_id=tid)
                rel_seen.add((fe, te, tid))

        # Attach each author's real published thematic rubrics (publication-subject/*, level >= 1)
        # so the «Тематика» sidebar filter on /avtory/ filters authors by rubric.
        from edw_publisher import related as pub_related

        for person_obj in Person.objects.filter(is_published=True, is_anonymous=False, active=True):
            authored_ids = [p.pk for p in pub_related.person_related_publications(person_obj, blocks=[], limit=500)]
            if authored_ids:
                subj_tids = list(
                    TermModel.objects.filter(
                        entities__id__in=authored_ids,
                        path__startswith="publication-subject/",
                        level__gte=1,
                        active=True,
                    )
                    .values_list("id", flat=True)
                    .distinct()
                )
                if subj_tids:
                    person_obj.terms.add(*subj_tids)

        char_count = 0
        for r in tables.get("alder_additionalentitycharacteristicormark", []):
            eid, tid = int(r["entity_id"]), int(r["term_id"])
            if eid in valid_entity_ids and tid in valid_term_ids:
                AdditionalEntityCharacteristicOrMarkModel.objects.create(
                    id=int(r["id"]),
                    entity_id=eid,
                    term_id=tid,
                    value=r.get("value") or "",
                    view_class=r.get("view_class"),
                )
                char_count += 1

        erdm_count = 0
        for r in tables.get("alder_entityrelateddatamart", []):
            eid, dmid = int(r["entity_id"]), int(r["data_mart_id"])
            if eid in valid_entity_ids and dmid in valid_dm_ids:
                EntityRelatedDataMartModel.objects.create(
                    id=int(r["id"]),
                    entity_id=eid,
                    data_mart_id=dmid,
                    key=str(r.get("key") or ""),
                )
                erdm_count += 1

        for r in tables.get("alder_datamartrelation", []):
            dmid, tid = int(r["data_mart_id"]), int(r["term_id"])
            if dmid in valid_dm_ids and tid in valid_term_ids:
                DataMartRelationModel.objects.create(
                    id=int(r["id"]), data_mart_id=dmid, term_id=tid, direction=r["direction"]
                )

        # 9. Pages (41 SimplePages -> 39 published + 2 drafts) + Privacy Policy + Editorial Feedback Form
        urlnodes = tables.get("fluent_pages_urlnode", [])
        simple_nodes = [n for n in urlnodes if ct_by_id.get(int(n["polymorphic_ctype_id"])) == "simplepage"]
        redirect_nodes = [n for n in urlnodes if ct_by_id.get(int(n["polymorphic_ctype_id"])) == "redirectnode"]

        home_node = next((n for n in simple_nodes if (tr_by_node.get(int(n["id"])) or {}).get("_cached_url") == "/"), None)
        legacy_page_map: dict[int, Any] = {}
        home_page = None
        if home_node:
            hid = int(home_node["id"])
            htr = tr_by_node.get(hid) or {}
            g_sum, k_facts = _HUB_GEO_METADATA["/"]
            home_page = Page.objects.create(
                title="Открытый Белгород",
                menu_title="Главная",
                slug="",
                parent=None,
                position=0,
                in_navigation=False,
                in_sitemaps=True,
                is_published=(home_node.get("status") == "p"),
                lead="Городская интернет-газета о людях, городской среде, истории, культуре и бизнесе Белгородской области.",
                geo_summary=g_sum,
                key_facts=k_facts,
                layout_key="home",
                seo_title="Открытый Белгород — городская интернет-газета",
                meta_description=g_sum[:300],
                legacy_url="/",
            )
            legacy_page_map[hid] = home_page

        other_simple = [n for n in simple_nodes if home_node is None or int(n["id"]) != int(home_node["id"])]
        other_simple.sort(key=lambda n: (int(n.get("level") or 0), int(n.get("sort_order") or 0), int(n["id"])))
        for idx, n in enumerate(other_simple, start=1):
            nid = int(n["id"])
            tr = tr_by_node.get(nid) or {}
            url_val = tr.get("_cached_url") or f"/page-{nid}/"
            slug_val = (tr.get("slug") or url_val.strip("/").split("/")[-1]).strip()
            parent_obj = legacy_page_map.get(int(n["parent_id"])) if n.get("parent_id") else home_page
            is_pub = n.get("status") == "p"
            g_sum, k_facts = _HUB_GEO_METADATA.get(url_val, ("", []))
            title_val = tr.get("title") or slug_val
            lead_val = g_sum or f"Материалы рубрики «{title_val}» городского издания «Открытый Белгород»."
            page_obj = Page.objects.create(
                title=title_val,
                menu_title=title_val[:100],
                slug=slug_val,
                parent=parent_obj,
                position=idx,
                in_navigation=bool(n.get("in_navigation")),
                in_sitemaps=is_pub,
                is_published=is_pub,
                no_index=(not is_pub),
                lead=lead_val if is_pub else "",
                geo_summary=(g_sum or lead_val)[:500] if is_pub else "",
                key_facts=k_facts,
                layout_key="",
                seo_title=f"{title_val} — Открытый Белгород",
                meta_description=(g_sum or lead_val)[:300],
                legacy_url=url_val,
            )
            legacy_page_map[nid] = page_obj

        # Add clean Privacy Policy page (/personal-data/) without unfilled placeholders
        privacy_page = Page.objects.create(
            title="Политика обработки персональных данных",
            menu_title="Персональные данные",
            slug="personal-data",
            parent=home_page,
            position=99,
            in_navigation=False,
            in_sitemaps=True,
            is_published=True,
            lead="Порядок обработки обращений читателей через форму обратной связи демонстрационного портала «Открытый Белгород».",
            geo_summary="Условия обработки контактных данных при отправке сообщений в редакцию демо-стенда «Открытый Белгород» (152-ФЗ).",
            key_facts=[
                "Обрабатываются только имя, контакт для ответа и текст сообщения читателя",
                "Данные используются исключительно для рассмотрения обращения редакцией",
            ],
            seo_title="Политика обработки персональных данных — Открытый Белгород",
            meta_description="Политика обработки персональных данных читателей портала «Открытый Белгород».",
        )
        Block.objects.create(
            entity_id=privacy_page.pk,
            position=0,
            block_type="rich_text",
            data=block_registry.validate(
                "rich_text",
                {
                    "html": (
                        "<h2>1. Общие положения</h2>"
                        "<p>Настоящая Политика определяет порядок обработки персональных данных пользователей "
                        "демонстрационного медиапортала «Открытый Белгород» (далее — Портал), разработанного в соответствии "
                        "с требованиями Федерального закона от 27.07.2006 № 152-ФЗ «О персональных данных».</p>"
                        "<h2>2. Состав и цели обработки данных</h2>"
                        "<p>При отправке обращения через форму «Написать в редакцию» на странице <a href=\"/contacts/\">Контакты</a> "
                        "пользователь добровольно указывает имя, контакт для обратной связи (электронную почту или телефон) "
                        "и текст сообщения. Указанные сведения используются исключительно для рассмотрения предложения или "
                        "обращения читателя и направления ответа.</p>"
                        "<h2>3. Защита, хранение и отзыв согласия</h2>"
                        "<p>Формы Портала защищены локальной системой фильтрации спама без передачи данных сторонним рекламным "
                        "сервисам. Пользователь вправе запросить уточнение или удаление своего обращения, направив письмо "
                        "на электронный адрес редакции <a href=\"mailto:news@openbelgorod.ru\">news@openbelgorod.ru</a>.</p>"
                    )
                },
            ),
            legacy_ref="ob:privacy-policy",
        )

        # Create S1-protected Editorial Feedback Form for /contacts/ (explicitly labeled as demo stand)
        editorial_form = FormDef.objects.create(
            slug="editorial-feedback",
            title="Демонстрационная форма связи с редакцией",
            description=(
                "Демо-режим: форма показывает работу приёма читательских тем с локальной антиспам-защитой S1 "
                "на платформе edw-publisher. Портал является демо-стендом и не передаёт обращения в действующую редакцию СМИ."
            ),
            submit_label="Отправить тестовое сообщение",
            success_message="Демо-режим: тестовое сообщение успешно принято формой демонстрационного стенда.",
            require_consent=True,
            consent_label=(
                "Даю согласие на обработку указанных контактных данных в демонстрационном режиме "
                "в соответствии с [Политикой обработки персональных данных](/personal-data/)"
            ),
            require_pow=True,
            ai_triage_enabled=True,
            is_active=True,
        )
        form_fields_spec = [
            ("name", "Ваше имя", "text", True, "Например: Алексей", 0),
            ("contact", "Электронная почта или телефон для ответа", "contact", True, "reader@example.ru", 1),
            ("topic", "Рубрика или повод", "text", False, "Город, История, Земляк дня, предложение темы…", 2),
            ("message", "Сообщение редакции", "textarea", True, "Расскажите суть истории или вопроса…", 3),
        ]
        for fname, flabel, ftype, freq, fph, fpos in form_fields_spec:
            FormFld.objects.create(
                form_definition=editorial_form,
                name=fname,
                label=flabel,
                field_type=ftype,
                required=freq,
                placeholder=fph,
                position=fpos,
            )

        # Build Page ContentBlocks (DataMart embeds + curated /about/ and /contacts/)
        ti_by_id = {int(r["contentitem_ptr_id"]): r for r in tables.get("contentitem_alder_templateitem", [])}
        dmi_by_id = {int(r["contentitem_ptr_id"]): r for r in tables.get("contentitem_alder_datamartitem", [])}
        tx_by_id = {int(r["contentitem_ptr_id"]): r for r in tables.get("contentitem_text_textitem", [])}
        page_citems: dict[int, list[dict]] = defaultdict(list)
        for ci in tables.get("fluent_contents_contentitem", []):
            if ct_by_id.get(int(ci["parent_type_id"])) == "simplepage":
                page_citems[int(ci["parent_id"])].append(ci)
        for pid in page_citems:
            page_citems[pid].sort(key=lambda x: (int(x.get("sort_order") or 0), int(x["id"])))

        page_blocks_created = 1
        for leg_id, page_obj in legacy_page_map.items():
            if page_obj.is_home:
                continue
            if page_obj.path == "/about/":
                Block.objects.create(
                    entity_id=page_obj.pk,
                    position=0,
                    block_type="callout",
                    data=block_registry.validate(
                        "callout",
                        {
                            "style": "warning",
                            "title": "Статус проекта: демонстрационный стенд сетевого СМИ",
                            "text": (
                                "Данный сайт является открытым референсным демо-стендом медиаплатформы edw-publisher, "
                                "развёрнутым компанией «ИнфоЛабс» (https://infolabs.ru) на материалах архива "
                                "городского портала «Открытый Белгород» за 2018–2022 годы, и не функционирует как "
                                "действующее средство массовой информации."
                            ),
                        },
                    ),
                    legacy_ref="about:demo-disclaimer",
                )
                Block.objects.create(
                    entity_id=page_obj.pk,
                    position=1,
                    block_type="rich_text",
                    data=block_registry.validate(
                        "rich_text",
                        {
                            "html": (
                                "<p>Исторический проект <strong>«Открытый Белгород»</strong> объединил журналистов, фотографов, "
                                "историков и экспертов разных профессий, влюблённых в свой город и его жителей. "
                                "В архивных материалах редакция рассказывала о том, как живёт и развивается Белгород "
                                "и Белгородская область, и о людях, которые каждый день делают регион лучше.</p>"
                                "<p>Историческая справка: в 2017–2022 годах сетевое издание «Открытый Белгород» работало "
                                "по свидетельству о регистрации СМИ ЭЛ № ФС 77 — 70782 от 21.08.2017 (возрастная маркировка 12+). "
                                "Сегодня архив сохранён в качестве эталонного демонстрационного портала открытого движка "
                                "<strong>edw-publisher</strong>.</p>"
                            )
                        },
                    ),
                    legacy_ref="about:editorial",
                )
                Block.objects.create(
                    entity_id=page_obj.pk,
                    position=2,
                    block_type="feature_cards",
                    data=block_registry.validate(
                        "feature_cards",
                        {
                            "title": "Ключевые форматы издания",
                            "columns": "3",
                            "items": [
                                {
                                    "badge": "Город и регион",
                                    "title": "Репортажи и городская среда",
                                    "text": "Благоустройство, транспорт, архитектура, жизнь районов и локальных сообществ.",
                                    "url": "/gorod/",
                                    "link_label": "Рубрика «Город»",
                                },
                                {
                                    "badge": "Спецформаты",
                                    "title": "Цифра, Земляк, Офис и Рецепт дня",
                                    "text": "Короткие ежедневные карточки о статистике, выдающихся земляках и местном деле.",
                                    "url": "/obyasnyaem/",
                                    "link_label": "Рубрика «Объясняем»",
                                },
                                {
                                    "badge": "Команда",
                                    "title": "Авторы и экспертные мнения",
                                    "text": "Журналисты редакции и открытая площадка «Точка зрения» для городских дискуссий.",
                                    "url": "/avtory/",
                                    "link_label": "Авторы издания",
                                },
                            ],
                        },
                    ),
                    legacy_ref="about:formats",
                )
                page_blocks_created += 3
                continue

            if page_obj.path == "/contacts/":
                Block.objects.create(
                    entity_id=page_obj.pk,
                    position=0,
                    block_type="callout",
                    data=block_registry.validate(
                        "callout",
                        {
                            "style": "warning",
                            "title": "Важно: это демонстрационный стенд сетевого СМИ, а не действующее издание",
                            "text": (
                                "Данный портал развёрнут компанией «ИнфоЛабс» в качестве технологического демо-стенда "
                                "открытой медиаплатформы edw-publisher на основе архива публикаций проекта «Открытый Белгород» "
                                "(2018–2022 гг.). Сайт не является действующим средством массовой информации и не ведёт "
                                "приём журналистских запросов, пресс-релизов или официальных обращений граждан."
                            ),
                        },
                    ),
                    legacy_ref="contacts:demo-disclaimer",
                )
                Block.objects.create(
                    entity_id=page_obj.pk,
                    position=1,
                    block_type="feature_cards",
                    data=block_registry.validate(
                        "feature_cards",
                        {
                            "title": "Сведения о демо-стенде и архивные контакты",
                            "columns": "2",
                            "items": [
                                {
                                    "badge": "Демо-реквизит редакции",
                                    "title": "news@openbelgorod.ru (не действует)",
                                    "text": (
                                        "Исторический адрес электронной почты приведён исключительно как образец "
                                        "вёрстки редакционных контактов и не принимает письма. По вопросам работы "
                                        "платформы edw-publisher обращайтесь к разработчику стенда — компании «ИнфоЛабс»."
                                    ),
                                    "url": "https://infolabs.ru/contacts/",
                                    "link_label": "Контакты разработчика (infolabs.ru)",
                                },
                                {
                                    "badge": "Архив сообществ",
                                    "title": "«Открытый Белгород» в соцсетях (архив)",
                                    "text": (
                                        "Исторические сообщества проекта ВКонтакте и Telegram (материалы 2018–2022 гг.), "
                                        "сохранённые для демонстрации интеграции медиапортала с социальными платформами."
                                    ),
                                    "url": "https://vk.com/open_bel",
                                    "link_label": "Архив сообщества ВК",
                                },
                            ],
                        },
                    ),
                    legacy_ref="contacts:cards",
                )
                Block.objects.create(
                    entity_id=page_obj.pk,
                    position=2,
                    block_type="form_embed",
                    data=block_registry.validate(
                        "form_embed",
                        {
                            "form_slug": editorial_form.slug,
                            "title": "Демонстрация формы обратной связи с антиспам-фильтром",
                        },
                    ),
                    legacy_ref="contacts:form",
                )
                page_blocks_created += 3
                continue

            pos = 0
            page_dm_ids = [
                dmid
                for ci in page_citems.get(leg_id, [])
                if ct_by_id.get(int(ci["polymorphic_ctype_id"]), "") == "datamartitem"
                for dmid in dmi_to_dms.get(int(ci["id"]), [])
                if dmid in valid_dm_ids
            ]
            has_own_rubric_dm = any(d != 66 for d in page_dm_ids)
            for ci in page_citems.get(leg_id, []):
                cid = int(ci["id"])
                mname = ct_by_id.get(int(ci["polymorphic_ctype_id"]), "")
                if mname == "datamartitem":
                    for dmid in dmi_to_dms.get(cid, []):
                        if dmid not in valid_dm_ids:
                            continue
                        # Skip decorative ob-daily-slider (DataMart #66 "Микрорубрики") on rubric pages
                        # that already have their own dedicated rubric DataMart.
                        if dmid == 66 and has_own_rubric_dm:
                            continue
                        dm_obj = DataMartModel.objects.get(pk=dmid)
                        Block.objects.create(
                            entity_id=page_obj.pk,
                            position=pos,
                            block_type="datamart_embed",
                            data=block_registry.validate(
                                "datamart_embed",
                                {
                                    "data_mart_id": dmid,
                                    "title": dm_obj.name,
                                    "limit": int(dm_obj.limit or 12),
                                    "view": "list" if dm_obj.view_component == "list" else "tile",
                                    "template_name": "data_mart",
                                },
                            ),
                            legacy_ref=f"datamartitem:{cid}",
                        )
                        pos += 1
                        page_blocks_created += 1
                elif mname == "templateitem":
                    # Legacy SimplePage TemplateItems were page_builder rubric-header chrome
                    # ({{ breadcrumb.title }} / "Мне повезёт!") replaced by layouts/page.html.
                    continue
                elif mname in ("textitem", "rawhtmlitem"):
                    raw_chunk = (
                        (tx_by_id.get(cid) or {}).get("text") or ""
                        if mname == "textitem"
                        else (rh_by_id.get(cid) or {}).get("html") or ""
                    )
                    cleaned, _ = _clean_html(raw_chunk, extract_embeds=False, page_title=page_obj.title)
                    if cleaned:
                        Block.objects.create(
                            entity_id=page_obj.pk,
                            position=pos,
                            block_type="rich_text",
                            data=block_registry.validate("rich_text", {"html": cleaned}),
                            legacy_ref=f"{mname}:{cid}",
                        )
                        pos += 1
                        page_blocks_created += 1

        # 10. Redirects (44 RedirectNode entries -> normalized 301/302 LegacyRedirects)
        redir_tr = {int(r["master_id"]): r for r in tables.get("redirectnode_redirectnode_translation", [])}
        raw_redirects: dict[str, tuple[str, int]] = {}
        own_hosts = {"ob.infolabs.ru", "www.ob.infolabs.ru", "openbelgorod.ru", "www.openbelgorod.ru", site_domain}
        for n in redirect_nodes:
            if n.get("status") != "p":
                continue
            nid = int(n["id"])
            tr = tr_by_node.get(nid) or {}
            rd = redir_tr.get(nid) or {}
            old_path = (tr.get("_cached_url") or "").strip()
            new_url = (rd.get("new_url") or "").strip()
            if not old_path or not new_url:
                continue
            parsed = urlparse(new_url)
            if parsed.hostname and parsed.hostname.lower() in own_hosts:
                norm_target = parsed.path or "/"
                if not norm_target.endswith((".html", "/")) and "." not in Path(norm_target).name:
                    norm_target += "/"
                code = 301
            elif not parsed.scheme and not parsed.hostname:
                norm_target = new_url if new_url.startswith("/") else "/" + new_url
                if not norm_target.endswith((".html", "/")) and "." not in Path(norm_target).name:
                    norm_target += "/"
                code = 301
            else:
                # External demo redirect roots (/top/, /extra/, /footer/, /sidebar/ pointing to old openbelgorod.ru root) -> /
                if old_path in ("/top/", "/extra/", "/footer/", "/sidebar/"):
                    norm_target = "/"
                    code = 301
                else:
                    norm_target = new_url
                    code = int(rd.get("redirect_type") or 301)
            raw_redirects[old_path] = (norm_target, code)

        # Resolve 2-hop internal redirect chains (e.g. /sidebar/likbez/ -> /extra/likbez/ -> /likbez/)
        pages_by_path = {p.path: p for p in Page.objects.all()}
        redirects_created = 0
        for old_path, (target, code) in sorted(raw_redirects.items()):
            hops = 0
            while target in raw_redirects and hops < 4:
                target, _ = raw_redirects[target]
                hops += 1
            if target == old_path:
                continue
            target_page = pages_by_path.get(target)
            LegacyRedirect.objects.create(
                old_path=old_path,
                target_entity=target_page,
                target_url="" if target_page is not None else target,
                http_status=301 if code in (301, 302) else code,
                is_active=True,
                note="fluent_pages.RedirectNode",
            )
            redirects_created += 1

        # 11. LayoutTemplates + structural shape routing over all 965 Publications
        layout_specs = [
            ("article", "Статья / репортаж издания", "publication", True,
             ["article", "razbor", "interview", "shape-article", "has-figure"]),
            ("longread", "Лонгрид / спецформат с галереей", "publication", False,
             ["longrid", "fotoreportazh", "kartochki", "zemlyak-dnya", "infografika", "yazyk-simvolov", "has-gallery", "shape-longread"]),
            ("news", "Новость / короткая заметка", "publication", False,
             ["news", "cifra-dnya", "shape-short", "has-figure"]),
            ("home", "Главная полоса интернет-газеты", "page", False, []),
            ("page", "Типовая рубрика издания", "page", True, []),
        ]
        for lkey, ltitle, ltarget, is_def, tslugs in layout_specs:
            lt = Layout.objects.create(key=lkey, title=ltitle, target=ltarget, is_default=is_def)
            lt_tids = list(TermModel.objects.filter(slug__in=tslugs).values_list("id", flat=True))
            if lt_tids:
                lt.terms.add(*lt_tids)

        from edw_publisher.blocks.loader import load_blocks

        # Validate system role & anonymity terms on legacy Persons so DataMart #53 (/avtory/) matches all 11 authors
        for person_obj in Person.objects.filter(is_service_agent=False):
            orig_p_updated = person_obj.updated_at
            person_obj.save(force_validate_terms=True)
            Person.objects.filter(pk=person_obj.pk).update(updated_at=orig_p_updated)

        all_pubs = list(Pub.objects.all())
        bmap = load_blocks([p.pk for p in all_pubs], live_only=False)
        routed_counts: dict[str, int] = defaultdict(int)
        for pub in all_pubs:
            orig_updated = pub.updated_at
            pub.save(force_validate_terms=True)
            pblocks = bmap.get(pub.pk, [])
            sslugs = structural.shape_slugs(pblocks, pub.lead)
            sids = [shape_ids[s] for s in sslugs if s in shape_ids]
            if sids:
                pub.terms.add(*sids)
            term_ids = list(pub.terms.values_list("id", flat=True))
            ranked = resolver.rank_layouts(term_ids, target="publication", limit=1)
            chosen = ranked[0]["key"] if ranked else "article"
            Pub.objects.filter(pk=pub.pk).update(layout_key=chosen, updated_at=orig_updated)
            routed_counts[chosen] += 1

        # 12. SiteSettings & SyndicationFeeds
        wm_filer_img = None
        wm_static_p = base_dir / "openbelgorod" / "static" / "openbelgorod" / "brand" / "og-watermark-white.png"
        if wm_static_p.is_file():
            from django.core.files.base import ContentFile
            from filer.models import Folder as FilerFolder, Image as FilerImage

            brand_folder, _ = FilerFolder.objects.get_or_create(name="Брендинг и Open Graph")
            wm_filer_img = FilerImage.objects.create(
                folder=brand_folder,
                original_filename="og-watermark-white.png",
                name="Водяной знак логотипа «Открытый Белгород» (OG)",
                file=ContentFile(wm_static_p.read_bytes(), name="og-watermark-white.png"),
            )

        SiteSettings.objects.create(
            site_name=site_name,
            site_url=site_url,
            canonical_hosts=[site_domain],
            og_style="photo_overlay",
            og_page_cards_enabled=True,
            og_watermark=wm_filer_img,
            organization_json={
                "@type": "NewsMediaOrganization",
                "name": "Сетевое издание «Открытый Белгород»",
                "url": site_url,
                "logo": f"{site_url}/static/openbelgorod/brand/logo-openbelgorod.svg",
                "address": {
                    "@type": "PostalAddress",
                    "addressLocality": "Белгород",
                    "addressCountry": "RU",
                },
                "sameAs": ["https://vk.com/open_bel", "https://github.com/infolabs/ob-infolabs-site"],
            },
            yandex_metrika_id=str(constance.get("YANDEX_METRIKA_ID") or ""),
            rambler_top100_id=str(constance.get("RAMBLER_TOP_100_ID") or ""),
            allow_search_bots=False,
            allow_training_bots=False,
            llms_intro=(
                "«Открытый Белгород» — демонстрационный медиапортал городской интернет-газеты "
                "о жизни, истории, культуре и экономике Белгорода и Белгородской области. "
                "Работает на открытой платформе edw-publisher + django-edw (Инфолабс)."
            ),
        )

        dm_yandex = DataMartModel.objects.filter(slug="yandex-rss-publications").first()
        dm_google = DataMartModel.objects.filter(slug="google-rss-publications").first()
        dm_all = DataMartModel.objects.filter(slug="lenta").first() or DataMartModel.objects.filter(slug="novosti").first()

        feeds_spec = [
            ("rss", "Открытый Белгород — лента публикаций (RSS 2.0)", "/feed/rss.xml", "rss2_media", dm_all),
            ("yandex-rss", "Открытый Белгород — Яндекс Лента", "/feed/yandex.rss", "rss2_media", dm_yandex or dm_all),
            ("yandex-news", "Открытый Белгород — Яндекс Новости", "/feed/yandex_news.rss", "yandex_news", dm_yandex or dm_all),
            ("yandex-dzen", "Открытый Белгород — Дзен", "/feed/yandex_dzen.rss", "dzen_channel", dm_yandex or dm_all),
            ("google-rss", "Открытый Белгород — Google News RSS", "/feed/google.rss", "rss2_media", dm_google or dm_all),
            ("news-sitemap", "Открытый Белгород — Google News Sitemap", "/sitemap-news.xml", "google_news_sitemap", dm_all),
        ]
        for fslug, ftitle, fpath, fadapter, fdm in feeds_spec:
            Feed.objects.create(slug=fslug, title=ftitle, path=fpath, adapter_key=fadapter, data_mart=fdm, limit=50)

        from django.core.management import call_command

        call_command("restructure_publication_media")
        call_command("generate_og_covers")

        return {
            "filer_folders": len(folders),
            "filer_images": img_count,
            "filer_files": file_count,
            "terms_legacy": len(legacy_terms),
            "terms_total": TermModel.objects.count(),
            "datamarts": DataMartModel.objects.count(),
            "persons_legacy": 13,
            "persons_public": Person.objects.filter(is_published=True, active=True, is_anonymous=False).count(),
            "publications_total": Pub.objects.count(),
            "publications_live": Pub.objects.published().count(),
            "publication_blocks": pub_blocks_created,
            "pages_total": Page.objects.count(),
            "pages_published": Page.objects.filter(is_published=True).count(),
            "page_blocks": page_blocks_created,
            "legacy_redirects": redirects_created,
            "entity_term_pairs": term_pairs,
            "entity_relations": len(rel_seen),
            "characteristics": char_count,
            "person_related_datamarts": erdm_count,
            "layouts_routed": dict(routed_counts),
            "feeds": Feed.objects.count(),
        }
