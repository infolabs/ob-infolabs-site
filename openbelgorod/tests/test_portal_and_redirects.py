"""Integration tests for «Открытый Белгород» (ob.infolabs.ru) portal, redirects, DataMart orderings, and ETL helpers."""
from __future__ import annotations

from pathlib import Path

import pytest
from django.utils import timezone

from edw_publisher.blocks import registry as block_registry
from openbelgorod.management.commands.import_ob_alder import (
    _apply_scoped_hottag,
    _clean_html,
    _map_datamart_ordering,
    _split_ob_tags,
)
from openbelgorod.models import (
    ContentBlock,
    DataMart,
    Entity,
    LegacyRedirect,
    Page,
    Person,
    Publication,
    SiteSettings,
    Term,
)


def _seed_entity_type_terms() -> None:
    root, _ = Term.objects.get_or_create(
        slug="entity",
        parent=None,
        defaults={"name": "Объект", "semantic_rule": Term.OR_RULE},
    )
    for subcls in Entity.get_all_subclasses():
        Term.objects.get_or_create(
            slug=subcls.__name__.lower(),
            parent=root,
            defaults={"name": str(subcls._meta.verbose_name), "semantic_rule": Term.XOR_RULE},
        )
    Entity.get_entities_types(from_cache=False)


def test_split_ob_tags_semicolon_and_long_comma_phrases():
    assert _split_ob_tags("Белгород; городская среда; история") == ["Белгород", "городская среда", "история"]
    long_phrase = "А" * 60 + ", " + "Б" * 60
    res = _split_ob_tags(long_phrase)
    assert all(len(item) <= 100 for item in res)


def test_scoped_hottag_replaces_once_outside_anchors():
    html = "<p>В Белгородской области и ещё раз Белгородской области работает проект.</p>"
    linked = _apply_scoped_hottag(html, "Белгородской", "/territoriya/885.html")
    assert linked.count('href="/territoriya/885.html"') == 1
    assert 'data-hottag="1"' in linked


def test_clean_html_upgrades_known_iframe_to_https_embed():
    raw = '<p>Видео репортажа:</p><iframe src="http://www.youtube.com/embed/dQw4w9WgXcQ"></iframe>'
    cleaned, embeds = _clean_html(raw, extract_embeds=True)
    assert "<iframe" not in cleaned
    assert embeds == [("youtube", "https://www.youtube.com/embed/dQw4w9WgXcQ")]


def test_clean_html_strips_legacy_dtl_tags_and_broken_variable_braces():
    raw = '{% load fluent_pages_tags %}<p>{ breadcrumb.title }} {{ other.var }} Чистый текст</p>'
    cleaned, _ = _clean_html(raw, extract_embeds=False)
    assert "breadcrumb" not in cleaned
    assert "{{" not in cleaned
    assert "}}" not in cleaned
    assert "Чистый текст" in cleaned


def test_datamart_ordering_mapping():
    assert _map_datamart_ordering("-publication__pinned,-publication__created_at", is_person_mart=False) == (
        "-publication__pinned,-publication__published_at"
    )
    assert _map_datamart_ordering("-publication__statistic", is_person_mart=False) == (
        "-publication__statistic,-publication__published_at"
    )
    assert _map_datamart_ordering("person__name", is_person_mart=True) == "person__name"


@pytest.mark.django_db
def test_vystavki_alias_and_single_canonical_domain(client, settings):
    assert "ob.infolabs.ru" in settings.ALLOWED_HOSTS
    assert "www.ob.infolabs.ru" not in settings.ALLOWED_HOSTS
    assert "openbelgorod.infolabs.ru" not in settings.ALLOWED_HOSTS

    resp_typo = client.get("/kultura/vystavki/1240.html", HTTP_HOST="ob.infolabs.ru")
    assert resp_typo.status_code == 301
    assert resp_typo["Location"] == "/kultura/vysyavki/1240.html"


@pytest.mark.django_db
def test_portal_pages_publications_authors_a11y_and_noindex(client):
    _seed_entity_type_terms()
    SiteSettings.objects.create(
        site_name="Открытый Белгород",
        site_url="https://ob.infolabs.ru",
        canonical_hosts=["ob.infolabs.ru"],
        allow_search_bots=False,
    )
    home = Page.objects.create(
        title="Открытый Белгород",
        menu_title="Главная",
        slug="",
        parent=None,
        is_published=True,
        layout_key="home",
        geo_summary="Городская интернет-газета Белгорода.",
    )
    sec = Page.objects.create(
        title="Город",
        menu_title="Город",
        slug="gorod",
        parent=home,
        is_published=True,
        in_navigation=True,
        geo_summary="Рубрика о жизни города.",
    )
    vys = Page.objects.create(
        title="Культура",
        menu_title="Культура",
        slug="kultura",
        parent=home,
        is_published=True,
    )
    Page.objects.create(
        title="Выставки",
        menu_title="Выставки",
        slug="vysyavki",
        parent=vys,
        is_published=True,
    )
    author = Person.objects.create(
        name="Валерия Игнатова",
        slug="valeriya-ignatova",
        section_path="/avtory/",
        role="editor_in_chief",
        position="Редактор издания",
        is_published=True,
        is_anonymous=False,
    )
    now = timezone.now()
    pub1 = Publication.objects.create(
        id=1521,
        title="Как белгородские учителя понимают сленг «современных школьников»",
        subtitle="Репортаж из городских школ",
        lead="Журналисты «Открытого Белгорода» поговорили с педагогами.",
        status="published",
        published_at=now,
        publish_at=now,
        pinned=True,
        statistic=420,
        section_path="/gorod/",
        tags=["Белгород", "образование"],
    )
    ContentBlock.objects.create(
        entity=pub1,
        position=0,
        block_type="rich_text",
        data=block_registry.validate("rich_text", {"html": "<p>Текст большого городского репортажа.</p>"}),
    )
    from edw.models.related import EntityRelationModel
    from edw_publisher import editorial

    rel_ids = editorial.ensure_relation_terms()
    EntityRelationModel.objects.create(
        from_entity_id=pub1.pk,
        to_entity_id=author.pk,
        term_id=rel_ids[editorial.REL_JOURNALIST],
    )
    pub_lr = Publication.objects.create(
        id=1522,
        title="Большой исторический лонгрид о Белгороде",
        lead="Архивные фотографии и маршруты по старому центру.",
        status="published",
        layout_key="longread",
        published_at=now,
        publish_at=now,
        section_path="/gorod/",
    )
    ContentBlock.objects.create(
        entity=pub_lr,
        position=0,
        block_type="rich_text",
        data=block_registry.validate("rich_text", {"html": "<p>Первый абзац лонгрида с буквицей.</p>"}),
    )
    LegacyRedirect.objects.create(
        old_path="/extra/gorod/",
        target_entity=sec,
        http_status=301,
        is_active=True,
    )

    # Verify polymorphic ordering normalization on Publication & Person querysets
    ordered_pubs = list(Publication.objects.order_by("-publication__pinned", "-publication__published_at"))
    assert ordered_pubs[0].pk == pub1.pk
    ordered_people = list(Person.objects.order_by("person__name"))
    assert ordered_people[0].pk == author.pk

    # Front page (cold + cached second hit) + demo noindex header + INFOLABS credit + Bootstrap 5.3 stylesheet
    client.cookies["ob_a11y"] = "s:125.t:bw.c:1.o:0"
    r_home = client.get("/", HTTP_HOST="ob.infolabs.ru")
    assert r_home.status_code == 200
    r_home_cached = client.get("/", HTTP_HOST="ob.infolabs.ru")
    assert r_home_cached.status_code == 200
    assert "noindex" in r_home["X-Robots-Tag"]
    assert "ob_a11y" in r_home.cookies
    body_home = r_home.content.decode("utf-8")
    body_home_cached = r_home_cached.content.decode("utf-8")
    assert "bootstrap.min.css" in body_home
    assert "ob-editorial.css" in body_home
    assert "edw-publisher" in body_home
    for h_html in (body_home, body_home_cached):
        assert "ob-columnist-card" in h_html
        assert 'data-ob-tilt="1.6"' in h_html
        assert 'data-ob-tilt="3.2"' in h_html
        assert "1 материал" in h_html
        assert "/gorod/1521.html" in h_html
        assert "Свежая публикация" not in h_html
        assert '<span class="ob-columnist-card__latest-rubric">Город</span>' in h_html
        assert "ob-archive-rubrics" in h_html
        assert "ob-footer-banner" in h_html
        assert h_html.split("<body", 1)[1].count("https://vk.com/open_bel") == 1
        assert h_html.split("<body", 1)[1].count("https://t.me/open_bel") == 1

    # Robots.txt disallows indexing on demo stand
    r_rob = client.get("/robots.txt", HTTP_HOST="ob.infolabs.ru")
    assert r_rob.status_code == 200
    assert "Disallow: /" in r_rob.content.decode("utf-8")

    # Section page, article HTML, longread layout, article Markdown mirror, author profile, and legacy redirect
    r_sec_resp = client.get(sec.path, HTTP_HOST="ob.infolabs.ru")
    assert r_sec_resp.status_code == 200
    assert 'data-ob-section="/gorod/"' in r_sec_resp.content.decode("utf-8")
    r_lr = client.get("/gorod/1522.html", HTTP_HOST="ob.infolabs.ru")
    assert r_lr.status_code == 200
    assert "ob-longread-pill" in r_lr.content.decode("utf-8")
    r_art = client.get("/gorod/1521.html", HTTP_HOST="ob.infolabs.ru")
    assert r_art.status_code == 200
    body_art = r_art.content.decode("utf-8")
    assert "Текст большого городского репортажа" in body_art
    assert "ob-footer-banner" not in body_art
    assert "geo-capsule" not in body_art
    assert "мин чтения" in body_art

    # Verify distinct longread & news layouts also render cleanly without duplicate geo_capsule
    pub1.layout_key = "longread"
    pub1.save()
    r_lr = client.get("/gorod/1521.html", HTTP_HOST="ob.infolabs.ru")
    assert r_lr.status_code == 200
    assert "ob-longread-header" in r_lr.content.decode("utf-8")
    assert "ob-split-hero" in r_lr.content.decode("utf-8")

    pub1.layout_key = "news"
    pub1.save()
    r_nw = client.get("/gorod/1521.html", HTTP_HOST="ob.infolabs.ru")
    assert r_nw.status_code == 200
    assert "ob-news-body" in r_nw.content.decode("utf-8")

    r_md = client.get("/gorod/1521.md", HTTP_HOST="ob.infolabs.ru")
    assert r_md.status_code == 200
    assert "text/markdown" in r_md["Content-Type"]

    # Simulate legacy Alder structural root & view-layout terms attached to author: must never leak as competencies
    cat_root = Term.objects.create(slug="publication-genre", name="Категория", semantic_rule=Term.OR_RULE)
    subj_root = Term.objects.create(slug="publication-subject", name="Тематика", semantic_rule=Term.OR_RULE)
    vl_root = Term.objects.create(slug="view-layout", name="Представление", semantic_rule=Term.XOR_RULE)
    vl_per = Term.objects.create(slug="person-layout", parent=vl_root, name="Персона", semantic_rule=Term.OR_RULE)
    author.terms.add(cat_root, subj_root, vl_per)

    r_au = client.get("/avtory/valeriya-ignatova/", HTTP_HOST="ob.infolabs.ru")
    assert r_au.status_code == 200
    au_html = r_au.content.decode("utf-8")
    assert "Валерия Игнатова" in au_html
    assert "mk-cv-tag--link" in au_html
    assert 'href="/gorod/"' in au_html
    for bad_tag in (">Категория<", ">Тематика<", ">Персона<"):
        assert bad_tag not in au_html

    assert author.get_summary_extra()["competencies"] == ["Город"]
    css_text = (Path(__file__).resolve().parents[1] / "static" / "openbelgorod" / "ob-editorial.css").read_text("utf-8")
    assert ".ex-data-mart-container .ex-person-tags {" in css_text
    a11y_hero_block = css_text.split('html[data-ob-theme="blue"] .ob-city-hero {', 1)[1].split("}", 1)[0]
    assert "border-bottom: 0;" in a11y_hero_block
    assert 'html[data-ob-calm="1"] .ex-data-mart-container .entities.list-items .wrap-list-item__image,' in css_text
    assert 'html[data-ob-calm="1"] .ex-data-mart-container .entities.ex-tiles .ex-media-stage,' in css_text
    mono_block = css_text.split("\n.ob-person-monogram {", 1)[1].split("}", 1)[0]
    assert "min-height: 0;" in mono_block
    assert "line-height: 1;" in mono_block
    assert "rotateX(var(--rx, 0deg)) rotateY(var(--ry, 0deg))" in css_text
    assert "rotateX(var(--card-rx, 0deg)) rotateY(var(--card-ry, 0deg))" in css_text
    js_text = (Path(__file__).resolve().parents[1] / "static" / "openbelgorod" / "site.js").read_text("utf-8")
    assert "MAX_VIGNETTE_TILT" in js_text
    assert "is-card-tilting" in js_text
    assert "tickLeadPan" not in js_text

    r_red = client.get("/extra/gorod/", HTTP_HOST="ob.infolabs.ru")
    assert r_red.status_code == 301
    assert r_red["Location"] == "/gorod/"


@pytest.mark.django_db
def test_draft_publications_excluded_from_active_datamarts_and_author_terms_synced():
    _seed_entity_type_terms()
    pw = Term.objects.create(slug="person_wrapper", parent=Term.objects.get(slug="entity"), name="Персона", semantic_rule=Term.OR_RULE, system_flags=63)
    st_root = Term.objects.create(slug="state", parent=pw, name="Роль", semantic_rule=Term.XOR_RULE, system_flags=63)
    st_chief = Term.objects.create(slug="editor_in_chief", parent=st_root, name="Главред", semantic_rule=Term.OR_RULE, system_flags=63)
    an_root = Term.objects.create(slug="is-anonymous", parent=pw, name="Аноним", semantic_rule=Term.XOR_RULE, system_flags=63)
    an_false = Term.objects.create(slug="is-anonymous-false", parent=an_root, name="Нет", semantic_rule=Term.OR_RULE, system_flags=63)

    author = Person.objects.create(
        name="Татьяна Киреева",
        slug="tatyana-kireeva",
        section_path="/avtory/",
        role="editor_in_chief",
        is_published=True,
        is_anonymous=False,
    )
    author.save(force_validate_terms=True)
    author_tids = set(author.terms.values_list("id", flat=True))
    assert st_chief.pk in author_tids
    assert an_false.pk in author_tids

    draft = Publication.objects.create(
        title="Черновик репортажа",
        status="draft",
        section_path="/novosti/",
    )
    assert draft.active is False
    assert not Entity.objects.active().filter(pk=draft.pk).exists()

    now = timezone.now()
    draft.status = "published"
    draft.published_at = now
    draft.publish_at = now
    draft.save()
    assert draft.active is True
    assert Entity.objects.active().filter(pk=draft.pk).exists()


@pytest.mark.django_db
def test_emotion_medallions_belgorod_skyline_and_random_lucky_jump(client):
    _seed_entity_type_terms()
    SiteSettings.objects.create(
        site_name="Открытый Белгород",
        site_url="https://ob.infolabs.ru",
        canonical_hosts=["ob.infolabs.ru"],
        allow_search_bots=False,
    )
    emo_root = Term.objects.create(
        slug="emocionalnaya-okraska",
        name="Эмоция",
        semantic_rule=Term.XOR_RULE,
        attributes=Term.attributes.is_mark,
        view_class="hide-in-ribbon",
    )
    emo_def = Term.objects.create(
        slug="default",
        parent=emo_root,
        name="Стандартная",
        semantic_rule=Term.OR_RULE,
        view_class="emotion-default hide-in-tags hide-in-ribbon hide-in-baloon hide-in-characteristics hidden",
    )
    emo_fun = Term.objects.create(slug="fun", parent=emo_root, name="Веселый", semantic_rule=Term.OR_RULE)
    grad_root = Term.objects.create(slug="gradient", name="Градиент", semantic_rule=Term.XOR_RULE)
    grad_orange = Term.objects.create(slug="gradient-2", parent=grad_root, name="2 Оранжевый", semantic_rule=Term.OR_RULE)

    home = Page.objects.create(title="Открытый Белгород", menu_title="Главная", slug="", parent=None, is_published=True, layout_key="home")
    sec = Page.objects.create(
        title="Город",
        menu_title="Город",
        slug="gorod",
        parent=home,
        is_published=True,
        lead="Рубрика «Город»: благоустройство, транспорт, архитектура и дворы Белгорода.",
    )
    sec_opinion = Page.objects.create(
        title="Точка зрения",
        menu_title="Точка зрения",
        slug="tochka-zreniya",
        parent=home,
        is_published=True,
        lead="Рубрика «Точка зрения»: авторские колонки и мнения экспертов.",
    )

    now = timezone.now()
    pub = Publication.objects.create(
        id=1901,
        title="Небосвод Белогорья над меловыми склонами",
        lead="Воздушные шары поднялись над центром города.",
        status="published",
        published_at=now,
        publish_at=now,
        section_path="/gorod/",
    )
    genre_root = Term.objects.create(slug="publication-genre", name="Категория", semantic_rule=Term.OR_RULE, attributes=Term.attributes.is_mark)
    genre_zhanr = Term.objects.create(slug="zhanr", parent=genre_root, name="Жанр", semantic_rule=Term.XOR_RULE)
    genre_article = Term.objects.create(slug="article", parent=genre_zhanr, name="Статья", semantic_rule=Term.OR_RULE)
    subj_root = Term.objects.create(slug="publication-subject", name="Тематика", semantic_rule=Term.OR_RULE)
    subj_gorod = Term.objects.create(slug="gorod", parent=subj_root, name="Город", semantic_rule=Term.OR_RULE)
    pub.terms.add(subj_gorod, emo_fun, grad_orange, genre_article)
    assert "Город" in pub.get_summary_extra()["rubrics"]
    assert "Веселый" not in pub.get_summary_extra()["rubrics"]
    assert "2 Оранжевый" not in pub.get_summary_extra()["rubrics"]
    assert "Статья" not in pub.get_summary_extra()["rubrics"]
    pub.terms.remove(emo_fun)
    pub.terms.add(emo_def)
    assert "Стандартная" not in pub.get_summary_extra()["rubrics"]
    pub.terms.remove(emo_def)
    pub.terms.add(emo_fun)
    ContentBlock.objects.create(
        entity=pub,
        position=0,
        block_type="rich_text",
        data=block_registry.validate("rich_text", {"html": "<p>Репортаж о фестивале воздухоплавания.</p>"}),
    )

    # Verify Belgorod 5-scene looped skyline & emotional SVG medallion on article page
    r_art = client.get("/gorod/1901.html", HTTP_HOST="ob.infolabs.ru")
    assert r_art.status_code == 200
    html_art = r_art.content.decode("utf-8")
    assert 'data-ob-sky-mode="random-static"' in html_art
    for scene_cls in (
        "ob-scene-vladimir",
        "ob-scene-shchepkin",
        "ob-scene-zvonnitsa",
        "ob-scene-wheel",
        "ob-scene-artmuseum",
        "ob-scene-rotonda",
        "ob-scene-belgu",
        "ob-scene-diorama",
    ):
        assert scene_cls in html_art
    assert "ob-emo-svg--fun" in html_art
    assert "ob-emo-standalone__label" not in html_art
    assert "Стандартная улыбка" not in html_art
    assert "Мне повезёт!" in html_art
    assert "{#" not in html_art and "#}" not in html_art

    # Verify homepage omits top hero panorama & «Мне повезёт!» while rendering pre_footer skyline & footer_top pitch
    from django.core.cache import cache

    cache.clear()
    r_home_sky = client.get("/", HTTP_HOST="ob.infolabs.ru").content.decode("utf-8")
    assert "ob-city-hero__stage" not in r_home_sky
    assert "ob-footer-skyline" in r_home_sky
    assert "ob-footer-banner" in r_home_sky
    assert "ОТКРЫТЫИ</text>" not in r_home_sky
    assert "logo-openbelgorod-white.svg?v=2" in r_home_sky
    assert "Мне повезёт!" not in r_home_sky
    assert "{#" not in r_home_sky and "#}" not in r_home_sky

    r_sec = client.get(sec.path, HTTP_HOST="ob.infolabs.ru")
    assert r_sec.status_code == 200
    html_sec = r_sec.content.decode("utf-8")
    assert 'data-ob-sky-mode="random-static"' in html_sec
    assert "ob-breadcrumbs__home" in html_sec and "ob-breadcrumbs__home" in html_art
    assert "Городская среда · Репортажи и проекты" in html_sec
    assert '<p class="ob-page-lead">Благоустройство, транспорт, архитектура и дворы Белгорода.</p>' in html_sec
    assert "/random/?section=" in html_sec
    assert "{#" not in html_sec and "#}" not in html_sec

    html_op = client.get(sec_opinion.path, HTTP_HOST="ob.infolabs.ru").content.decode("utf-8")
    assert "Авторские колонки и экспертные мнения" in html_op
    assert "Рубрика издания · Открытый Белгород" not in html_op

    # Verify /random/ redirects with Cache-Control: no-store to a live article
    r_rnd = client.get("/random/", HTTP_HOST="ob.infolabs.ru")
    assert r_rnd.status_code == 302
    assert r_rnd["Location"] == "/gorod/1901.html"
    assert "no-store" in r_rnd["Cache-Control"]

    # Verify /contacts/ renders consent privacy-policy link as clickable HTML (no escaped <a ...>)
    from edw_publisher.forms_builder import get_form_definition_model

    FormDef = get_form_definition_model()
    editorial_form = FormDef.objects.create(
        slug="editorial-feedback",
        title="Написать в редакцию «Открытого Белгорода»",
        submit_label="Отправить сообщение в редакцию",
        require_consent=True,
        consent_label=(
            "Даю согласие на обработку указанных контактных данных для обратной связи с редакцией "
            "в соответствии с [Политикой обработки персональных данных](/personal-data/)"
        ),
        is_active=True,
    )
    contacts_page = Page.objects.create(
        slug="contacts",
        title="Контакты",
        parent=home,
        is_published=True,
    )
    ContentBlock.objects.create(
        entity=contacts_page,
        position=0,
        block_type="callout",
        data=block_registry.validate(
            "callout",
            {
                "style": "warning",
                "title": "Важно: это демонстрационный стенд сетевого СМИ, а не действующее издание",
                "text": "Сайт не является действующим средством массовой информации.",
            },
        ),
    )
    ContentBlock.objects.create(
        entity=contacts_page,
        position=1,
        block_type="form_embed",
        data=block_registry.validate(
            "form_embed",
            {"form_slug": editorial_form.slug, "title": "Демонстрация формы обратной связи с антиспам-фильтром"},
        ),
    )
    html_contacts = client.get("/contacts/", HTTP_HOST="ob.infolabs.ru").content.decode("utf-8")
    assert "Демо-стенд сетевого СМИ · Контактная информация" in html_contacts
    assert "демонстрационный стенд сетевого СМИ" in html_contacts
    assert 'href="/personal-data/"' in html_contacts
    assert "Политикой обработки персональных данных</a>" in html_contacts
    assert "&lt;a " not in html_contacts and "&lt;/a&gt;" not in html_contacts

    # Verify restructure_publication_media splits cropped/square thumbnail into right-hand hero & large photo into body
    from io import BytesIO
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.core.management import call_command
    from filer.models import Image as FilerImage
    from PIL import Image as PILImage

    def _make_filer_img(name: str, w: int, h: int, color: tuple[int, int, int]) -> FilerImage:
        buf = BytesIO()
        PILImage.new("RGB", (w, h), color).save(buf, format="JPEG")
        uf = SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")
        return FilerImage.objects.create(original_filename=name, file=uf)

    im_main = _make_filer_img("volontery_kovid_gl.jpg", 600, 400, (40, 90, 140))
    im_crop = _make_filer_img("insta_volontery_kovid.jpg", 400, 400, (45, 95, 145))

    pub_dup = Publication.objects.create(
        id=1902,
        title="Герои нашего времени: волонтёры",
        lead="Команды волонтёров помогают жителям региона.",
        status="published",
        published_at=now,
        publish_at=now,
        section_path="/gorod/",
    )
    EntityImageModel = Publication.entityimage_set.rel.related_model
    EntityImageModel.objects.create(entity=pub_dup, image=im_main, order=1, key="")
    EntityImageModel.objects.create(entity=pub_dup, image=im_crop, order=8, key="")
    ContentBlock.objects.create(
        entity=pub_dup,
        position=0,
        block_type="gallery",
        legacy_ref="entitygallery:1902",
        data=block_registry.validate("gallery", {"items": [{"file_id": im_main.pk}, {"file_id": im_crop.pk}]}),
    )
    ContentBlock.objects.create(
        entity=pub_dup,
        position=1,
        block_type="rich_text",
        data=block_registry.validate("rich_text", {"html": "<p>Текст репортажа о волонтёрах.</p>"}),
    )
    im_c2 = _make_filer_img("card_2.jpg", 400, 500, (90, 90, 110))
    im_c3 = _make_filer_img("card_3.jpg", 400, 500, (100, 100, 120))
    ContentBlock.objects.create(
        entity=pub_dup,
        position=2,
        block_type="gallery",
        data=block_registry.validate("gallery", {"items": [{"file_id": im_c2.pk}, {"file_id": im_c3.pk}]}),
    )

    call_command("restructure_publication_media")
    # Second run must be strictly idempotent
    call_command("restructure_publication_media")

    b0_after = ContentBlock.objects.get(entity=pub_dup, position=0)
    assert b0_after.block_type == "figure"
    assert int(b0_after.data["file_id"]) == im_main.pk
    ht_ei = EntityImageModel.objects.get(entity=pub_dup, key="hero_thumb")
    assert ht_ei.image_id == im_crop.pk
    assert ht_ei.order == 1
    first_ei_after = EntityImageModel.objects.filter(entity=pub_dup).order_by("order", "id").first()
    assert first_ei_after.image_id == im_main.pk

    from openbelgorod.templatetags.ob_tags import ob_catalog_cover_url

    cat_cover = ob_catalog_cover_url(pub_dup)
    assert "volontery_kovid_gl" in cat_cover and "insta_volontery_kovid" not in cat_cover

    html_dup = client.get("/gorod/1902.html", HTTP_HOST="ob.infolabs.ru").content.decode("utf-8")
    assert "ob-hero-vignette--square" in html_dup
    hero_part, body_part = html_dup.split('<article class="ob-article-body">', 1)
    assert "insta_volontery_kovid" in hero_part
    assert "volontery_kovid_gl" in body_part
    assert "insta_volontery_kovid" not in body_part
    assert 'data-orientation="portrait"' in body_part
    assert 'loading="eager" decoding="async"' in body_part

    # Verify branded 1200x630 OG covers for Publications (photo_overlay) and Anchor Pages (Variant A),
    # clean raw photo preservation in Schema.org JSON-LD, ope_media_gate access, and Site->SiteSettings bridge
    pub_dup.refresh_from_db()
    assert pub_dup.og_image_path.startswith("/media/og_covers/pub_1902_") and pub_dup.og_image_path.endswith(".jpg")
    assert f'<meta property="og:image" content="https://ob.infolabs.ru{pub_dup.og_image_path}">' in html_dup
    assert '<meta property="og:image:width" content="1200">' in html_dup
    assert '<meta property="og:image:height" content="630">' in html_dup
    assert '<meta name="twitter:card" content="summary_large_image">' in html_dup
    # Schema.org NewsArticle image must remain the clean unwatermarked horizontal photo
    jsonld_chunk = html_dup.split('type="application/ld+json">', 1)[1].split("</script>", 1)[0]
    assert "volontery_kovid_gl" in jsonld_chunk

    home.refresh_from_db()
    sec.refresh_from_db()
    assert home.og_image_path.startswith("/media/og_covers/page_") and home.og_image_path.endswith(".jpg")
    assert sec.og_image_path.startswith("/media/og_covers/page_") and sec.og_image_path.endswith(".jpg")
    assert f'<meta property="og:image" content="https://ob.infolabs.ru{home.og_image_path}">' in r_home_sky
    assert f'<meta property="og:image" content="https://ob.infolabs.ru{sec.og_image_path}">' in html_sec
    assert '<meta property="og:image:width" content="1200">' in html_sec

    # Anonymous crawlers (Telegram / VK / MAX) must pass ope_media_gate for both page and publication OG covers
    r_gate_pub = client.get(pub_dup.og_image_path, HTTP_HOST="ob.infolabs.ru", HTTP_X_OPE_MEDIA_GATE="1")
    assert r_gate_pub.status_code == 200
    assert r_gate_pub["X-Accel-Redirect"].startswith("/_internal_media/og_covers/pub_1902_")
    r_gate_page = client.get(sec.og_image_path, HTTP_HOST="ob.infolabs.ru", HTTP_X_OPE_MEDIA_GATE="1")
    assert r_gate_page.status_code == 200
    assert r_gate_page["X-Accel-Redirect"].startswith("/_internal_media/og_covers/page_")

    # Changing SiteSettings.og_style / site_url invalidates cached og_image_path automatically
    ss_obj = SiteSettings.objects.first()
    assert ss_obj is not None
    ss_obj.og_style = "photo_overlay"
    ss_obj.save()
    pub_dup.refresh_from_db()
    assert pub_dup.og_image_path == ""

    # Admin Site -> SiteSettings 1-click branding bridge
    from django.contrib.auth import get_user_model

    su = get_user_model().objects.create_superuser("admin_og_test", "a@b.local", "pw12345!")
    client.force_login(su)
    r_site_adm = client.get("/admin/sites/site/1/change/", HTTP_HOST="ob.infolabs.ru")
    assert r_site_adm.status_code == 200
    assert "Перейти в «Настройки сайта»" in r_site_adm.content.decode("utf-8")
