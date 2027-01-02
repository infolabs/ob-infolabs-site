"""End-to-end integration tests for `edw-intelligence` inside `ob-infolabs-site` («Открытый Белгород»)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model

from edw_intelligence.bus import MatrixClient
from edw_intelligence.models import EditorialAssignment, EditorialFeedbackLog, EditorialPolicy, RawSignal
from edw_intelligence.pipeline import (
    apply_arbiter_verdict,
    compute_rnd_metrics,
    ingest_replay_batch,
    simulate_policy,
    update_policy_version,
)
from edw_intelligence.publisher_bridge import AttributionGateError, publish_adapted_assignment
from edw_intelligence.taxonomy import ensure_openbelgorod_seed
from openbelgorod.models import AIDecisionTrace, ContentBlock, Entity, LayoutTemplate, Page, Publication, Term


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


def _write_synthetic_replay_feed(path: Path) -> Path:
    records = [
        {
            "external_uid": "900001",
            "external_url": "https://www.belnovosti.ru/kultura/900001.html",
            "published_at": "2026-11-15T10:00:00Z",
            "title": "В Белгородском художественном музее открылась выставка акварели мастеров края",
            "subtitle": "Экспозиция объединила более 60 работ художников и архивные эскизы",
            "lead": "В залах художественного музея представили живописную ретроспективу белгородских авторов 2026 года.",
            "clean_text": (
                "В Белгородском государственном художественном музее открылась большая осенняя выставка акварели. "
                "В экспозицию вошли 64 произведения живописи и графики, созданные мастерами региона за последние годы. "
                "Куратор выставки Елена Смирнова отметила высокий интерес молодых зрителей к истории искусства края. "
                "Для гостей подготовили авторские экскурсии и творческие мастер-классы выходного дня."
            ),
            "media_items": [],
            "has_ad_marker": False,
            "hidden_ground_truth_tags": [{"slug": "kultura", "name": "Культура", "path": "publication-subject/kultura"}],
        },
        {
            "external_uid": "900002",
            "external_url": "https://www.belnovosti.ru/proisshestviya/900002.html",
            "published_at": "2026-11-15T11:00:00Z",
            "title": "На трассе под Белгородом произошло смертельное ДТП: возбуждено уголовное дело",
            "subtitle": "На месте аварии работают сотрудники УМВД, МЧС и прокуратуры",
            "lead": "В результате столкновения двух автомобилей госпитализирован водитель, полиция проводит проверку.",
            "clean_text": (
                "По данным регионального УМВД и МЧС, на загородной трассе произошло тяжёлое ДТП. "
                "Один человек пострадал и был госпитализирован бригадой скорой помощи. "
                "Следственный комитет и прокуратура организовали процессуальную проверку, решается вопрос о возбуждении уголовного дела."
            ),
            "media_items": [],
            "has_ad_marker": False,
            "hidden_ground_truth_tags": [
                {"slug": "proisshestviya", "name": "Происшествия", "path": "publication-subject/proisshestviya"}
            ],
        },
        {
            "external_uid": "900003",
            "external_url": "https://www.belnovosti.ru/ekonomika/900003.html",
            "published_at": "2026-11-15T12:00:00Z",
            "title": "Выгодный кэшбэк и ипотека со скидкой до конца месяца для новых клиентов банка",
            "subtitle": "Специальная партнёрская акция",
            "lead": "Оформите карту с промокодом и получите повышенный кешбэк. Реклама. erid: 2VtzqvTestToken99",
            "clean_text": (
                "Партнёрский материал. ООО «ФинСервис» предлагает специальные условия по вкладам и кэшбэк до 15 процентов. "
                "Подробности акции уточняйте в офисах. На правах рекламы. erid: 2VtzqvTestToken99."
            ),
            "media_items": [],
            "has_ad_marker": True,
            "hidden_ground_truth_tags": [{"slug": "reklama", "name": "Реклама", "path": "reklama"}],
        },
        {
            "external_uid": "900004",
            "external_url": "https://www.belnovosti.ru/obshestvo/900004.html",
            "published_at": "2026-11-15T13:00:00Z",
            "title": "В Белгороде обсудили обновление летней сцены в городском сквере",
            "subtitle": "Проект представили молодые архитекторы",
            "lead": "Архитектурная студия предложила эскиз камерной площадки для вечерних чтений у воды.",
            "clean_text": (
                "В областном центре состоялась встреча горожан с авторами концепции камерной летней площадки в сквере. "
                "Участники обсудили деревянный амфитеатр, тёплое освещение и сохранение взрослых лип вдоль аллеи. "
                "Итоговый вариант концепции доработают с учётом пожеланий жителей соседних домов."
            ),
            "media_items": [],
            "has_ad_marker": False,
            "hidden_ground_truth_tags": [{"slug": "obshestvo", "name": "Общество", "path": "publication-subject/obshestvo"}],
        },
    ]
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    return path


@pytest.mark.django_db
def test_openbelgorod_policy_filters_incidents_and_ads_and_publishes_with_attribution(client, tmp_path):
    _seed_entity_type_terms()
    Page.objects.get_or_create(
        path="/",
        defaults={"title": "Открытый Белгород", "slug": "", "is_published": True, "active": True},
    )
    Page.objects.get_or_create(
        path="/kultura/",
        defaults={"title": "Культура", "slug": "kultura", "is_published": True, "active": True},
    )
    from edw_publisher.ai import structural

    shape_map = structural.ensure_shape_terms()
    subj_root, _ = Term.objects.get_or_create(
        slug="publication-subject",
        parent=None,
        defaults={"name": "Тематика", "semantic_rule": Term.OR_RULE},
    )
    culture_term, _ = Term.objects.get_or_create(
        slug="culture",
        parent=subj_root,
        defaults={"name": "Культура", "semantic_rule": Term.OR_RULE},
    )
    genre_root, _ = Term.objects.get_or_create(
        slug="publication-genre",
        parent=None,
        defaults={"name": "Категория", "semantic_rule": Term.OR_RULE},
    )
    zhanr_folder, _ = Term.objects.get_or_create(
        slug="zhanr",
        parent=genre_root,
        defaults={"name": "Жанр", "semantic_rule": Term.XOR_RULE},
    )
    novost_term, _ = Term.objects.get_or_create(
        slug="news",
        parent=zhanr_folder,
        defaults={"name": "Новость", "semantic_rule": Term.OR_RULE},
    )
    statya_term, _ = Term.objects.get_or_create(
        slug="article",
        parent=zhanr_folder,
        defaults={"name": "Статья", "semantic_rule": Term.OR_RULE},
    )
    longrid_term, _ = Term.objects.get_or_create(
        slug="longrid",
        parent=zhanr_folder,
        defaults={"name": "Лонгрид", "semantic_rule": Term.OR_RULE},
    )
    lt_art = LayoutTemplate.objects.create(key="article", title="Статья", target="publication", is_default=True)
    lt_art.terms.add(statya_term.pk, shape_map["shape-article"], shape_map["has-figure"])
    lt_lr = LayoutTemplate.objects.create(key="longread", title="Лонгрид", target="publication", is_default=False)
    lt_lr.terms.add(longrid_term.pk, shape_map["shape-longread"], shape_map["has-gallery"])
    lt_news = LayoutTemplate.objects.create(key="news", title="Новость", target="publication", is_default=False)
    lt_news.terms.add(novost_term.pk, shape_map["shape-short"], shape_map["has-figure"])

    newsroom, source, policy = ensure_openbelgorod_seed()
    assert policy.version == 1

    feed_file = _write_synthetic_replay_feed(tmp_path / "synthetic_belnovosti.jsonl.gz")
    ing = ingest_replay_batch(batch_size=10, feed_path=str(feed_file), newsroom_slug="openbelgorod")
    assert ing["ingested_count"] == 4

    asgn_culture = EditorialAssignment.objects.get(signal__external_uid="900001")
    asgn_crime = EditorialAssignment.objects.get(signal__external_uid="900002")
    asgn_ad = EditorialAssignment.objects.get(signal__external_uid="900003")

    assert asgn_culture.status == "accepted"
    assert asgn_culture.recommended_section_path == "/kultura/"
    assert asgn_crime.status == "rejected"
    assert asgn_crime.decision_tier == "s1_auto_drop"
    assert asgn_ad.status == "rejected"
    assert asgn_ad.decision_tier == "s1_auto_drop"

    # Blind ground-truth benchmark verifies 100% incident & ad block rate
    metrics = compute_rnd_metrics("openbelgorod")
    bm = metrics["blind_ground_truth_benchmark"]
    assert bm["incidents_filter_rate"] == 1.0
    assert bm["ads_filter_rate"] == 1.0
    assert bm["culture_capture_rate"] == 1.0

    # Dry-run policy simulation performs zero DB mutations
    sim = simulate_policy(newsroom_slug="openbelgorod", overrides={"accept_threshold": 0.92}, limit=20)
    assert sim["evaluated_signals"] == 4
    assert EditorialPolicy.objects.filter(newsroom=newsroom).count() == 1

    # Policy versioning v1 -> v2 + rollback -> v3
    upd = update_policy_version(
        newsroom_slug="openbelgorod",
        overrides={"accept_threshold": 0.68},
        change_note="Смягчение порога для культурной афиши",
        actor_label="test_chief",
    )
    assert upd["policy"]["version"] == 2
    rb = update_policy_version(
        newsroom_slug="openbelgorod",
        rollback_to_version=1,
        actor_label="test_chief",
    )
    assert rb["policy"]["version"] == 3
    assert rb["policy"]["accept_threshold"] == 0.70

    # Grey-zone / arbiter verdict writes AIDecisionTrace for S1 distillation
    asgn_urban = EditorialAssignment.objects.get(signal__external_uid="900004")
    arb_res = apply_arbiter_verdict(
        asgn_urban,
        {
            "verdict": "accept",
            "confidence": 0.88,
            "matched_category": "urban_environment",
            "recommended_section_path": "/gorod/",
            "recommended_term_slugs": ["gorod"],
            "reason_code": "policy_match",
            "reasoning": "Благоустройство камерной сцены в сквере полностью отвечает концепции городского журнала.",
        },
        actor_label="qwen3.8-27b-awq",
    )
    assert arb_res["status"] == "accepted"
    assert arb_res["recorded_to_s1_trace"] is True
    assert AIDecisionTrace.objects.filter(trace_kind="intel_arbiter").count() == 1
    assert EditorialFeedbackLog.objects.filter(assignment=asgn_urban).count() == 1

    # Factual year gate rejects hallucinated historical year absent from source signal
    User = get_user_model()
    chief = User.objects.create_superuser("chief_ob", "chief@infolabs.ru", "TestPass123!")

    with pytest.raises(AttributionGateError):
        publish_adapted_assignment(
            assignment=asgn_culture,
            adapted_payload={
                "title": "Акварельная осень Белгорода: выставка основана ещё в 1894 году",
                "subtitle": "Обзор новой экспозиции",
                "lead": "В художественном музее представили 64 работы белгородских мастеров акварели.",
                "sections": [{"subheading": "", "paragraphs": ["Выставка была заложена в 1894 году в усадьбе."]}],
            },
            attach_source_media=False,
            user=chief,
        )

    # Valid rewrite passes gate, embeds mandatory belnovosti.ru link, and goes live (HTTP 200)
    rel = publish_adapted_assignment(
        assignment=asgn_culture,
        adapted_payload={
            "title": "Акварельная палитра Белгородчины: 64 работы мастеров в художественном музее",
            "subtitle": "Осенняя ретроспектива живописи и графики открылась для горожан",
            "lead": "Белгородский государственный художественный музей объединил в новой экспозиции 64 произведения региональных авторов 2026 года.",
            "geo_summary": "В Белгородском художественном музее в 2026 году открылась выставка из 64 работ мастеров акварели региона с экскурсиями и мастер-классами.",
            "key_facts": [
                "64 произведения живописи и графики вошли в экспозицию",
                "Запланированы авторские экскурсии и мастер-классы выходного дня",
            ],
            "sections": [
                {
                    "subheading": "Живая традиция белгородской акварели",
                    "paragraphs": [
                        "Новая выставка в залах художественного музея знакомит зрителей с работами мастеров региона, созданными за последние годы.",
                        "По словам куратора Елены Смирновой, экспозиция вызывает большой отклик у молодой аудитории, интересующейся историей искусства родного края.",
                    ],
                }
            ],
            "tags": ["культура", "выставка", "акварель", "белгород"],
        },
        attach_source_media=False,
        user=chief,
    )
    assert rel["status"] == "published"
    assert rel["is_live"] is True
    assert rel["editorial_format"] == "news"
    assert rel["layout_key"] == "news"

    pub = Publication.objects.get(pk=rel["publication_id"])
    assert pub.layout_key == "news"
    pub_term_slugs = set(pub.terms.values_list("slug", flat=True))
    assert "culture" in pub_term_slugs
    assert "news" in pub_term_slugs
    blocks = list(ContentBlock.objects.filter(entity_id=pub.pk).order_by("position"))
    combined_html = "\n".join(str(b.data.get("html") or "") for b in blocks)
    assert "<h2>" not in combined_html
    assert 'href="https://www.belnovosti.ru/kultura/900001.html"' in combined_html
    assert "БелНовости" in combined_html

    resp = client.get(pub.get_detail_url())
    assert resp.status_code == 200
    body_html = resp.content.decode("utf-8")
    assert "https://www.belnovosti.ru/kultura/900001.html" in body_html
    assert "layout-news" in body_html
    assert "ob-longread-pill" not in body_html

    # Cron-mode HTTP header blocks policy mutation via HTTP API (403)
    client.force_login(chief)
    cron_resp = client.post(
        "/api/intelligence/mcp/policy/update/",
        data=json.dumps({"accept_threshold": 0.50}),
        content_type="application/json",
        HTTP_X_INTEL_CRON_MODE="1",
    )
    assert cron_resp.status_code == 403


class _FakeMatrixClient(MatrixClient):
    """Deterministic in-memory Matrix Client-Server v3 stub for E2E bus & governor tests."""

    def __init__(
        self,
        *,
        user_id: str,
        room_state: list[dict],
        timeline_batches: list[list[dict]],
        media_blobs: dict[str, tuple[bytes, str]] | None = None,
    ) -> None:
        super().__init__(
            homeserver_url="https://mrx.infolabs.ru:18443",
            access_token="fake_token",
            user_id=user_id,
        )
        self._room_state = room_state
        self._batches = list(timeline_batches)
        self._batch_idx = 0
        self._media = dict(media_blobs or {})
        self.sent_events: list[dict] = []

    def get_room_state(self, room_id: str) -> list[dict]:
        return list(self._room_state)

    def sync(self, *, since: str = "", timeout_ms: int = 0) -> dict:
        events = self._batches[self._batch_idx] if self._batch_idx < len(self._batches) else []
        self._batch_idx += 1
        return {
            "next_batch": f"s_batch_{self._batch_idx}",
            "rooms": {
                "join": {
                    "!edwtest:92.51.16.104": {
                        "state": {"events": []},
                        "timeline": {"events": events},
                    }
                }
            },
        }

    def send_event(self, room_id: str, event_type: str, content: dict, *, txn_id: str = "") -> str:
        eid = f"$sent_{len(self.sent_events) + 1}"
        self.sent_events.append({"event_id": eid, "room_id": room_id, "type": event_type, "content": content})
        return eid

    def download_media(self, mxc_url: str) -> tuple[bytes, str]:
        return self._media[mxc_url]


@pytest.mark.django_db
def test_matrix_bus_signal_press_clipping_and_governor_red_lines():
    import base64
    import hashlib

    from edw_intelligence.bus import (
        EVT_ACK,
        EVT_DIRECTIVE,
        EVT_HEARTBEAT,
        EVT_REGISTRY,
        EVT_RETRACT,
        EVT_SIGNAL,
        check_outbound_eligibility,
        poll_and_process_bus,
        publish_publication_to_bus,
    )
    from edw_intelligence.conf import IntelligenceSettings
    from edw_intelligence.taxonomy import ensure_infolabs_seed

    _seed_entity_type_terms()
    Page.objects.get_or_create(
        path="/",
        defaults={"title": "Портал", "slug": "", "is_published": True, "active": True},
    )
    Page.objects.get_or_create(
        path="/kultura/",
        defaults={"title": "Культура", "slug": "kultura", "is_published": True, "active": True},
    )
    Page.objects.get_or_create(
        path="/references/",
        defaults={"title": "Заметки о нас", "slug": "references", "is_published": True, "active": True},
    )
    subj_root, _ = Term.objects.get_or_create(
        slug="publication-subject",
        parent=None,
        defaults={"name": "Тематика", "semantic_rule": Term.OR_RULE},
    )
    Term.objects.get_or_create(
        slug="culture",
        parent=subj_root,
        defaults={"name": "Культура", "semantic_rule": Term.OR_RULE},
    )
    Term.objects.get_or_create(
        slug="smi",
        parent=subj_root,
        defaults={"name": "СМИ о нас", "semantic_rule": Term.OR_RULE},
    )
    genre_root, _ = Term.objects.get_or_create(
        slug="publication-genre",
        parent=None,
        defaults={"name": "Категория", "semantic_rule": Term.OR_RULE},
    )
    zhanr_folder, _ = Term.objects.get_or_create(
        slug="zhanr",
        parent=genre_root,
        defaults={"name": "Жанр", "semantic_rule": Term.XOR_RULE},
    )
    Term.objects.get_or_create(
        slug="news",
        parent=zhanr_folder,
        defaults={"name": "Новость", "semantic_rule": Term.OR_RULE},
    )

    User = get_user_model()
    User.objects.create_superuser("bus_editor", "bus@infolabs.ru", "TestPass123!")

    ob_newsroom, _, _ = ensure_openbelgorod_seed()
    infolabs_newsroom, _, _ = ensure_infolabs_seed()

    # 1. Zero-Draft-Leak: unpublished draft cannot be pushed to Matrix even with force=True
    local_draft = Publication.objects.create(
        title="Неопубликованный рабочий черновик редакции",
        lead="Этот черновик ещё не проверен главным редактором и не должен попасть в шину Matrix.",
        section_path="/kultura/",
        status="draft",
        active=True,
    )
    ob_cfg = IntelligenceSettings(
        bus_enabled=True,
        node_slug="openbelgorod",
        matrix_homeserver_url="https://mrx.infolabs.ru:18443",
        matrix_user_id="@edw-openbelgorod:92.51.16.104",
        matrix_access_token="tok_ob",
        matrix_room_id="!edwtest:92.51.16.104",
        matrix_governor_mxids=("@edw-governor:92.51.16.104",),
        llm_base_url="http://127.0.0.1:9/v1",  # forces deterministic fallback draft builder without network
    )
    skip_res = publish_publication_to_bus(local_draft, cfg=ob_cfg)
    assert skip_res["published_to_bus"] is False
    assert "zero_draft_leak" in skip_res["skipped_reason"]
    with pytest.raises(ValueError, match="Zero-Draft-Leak"):
        publish_publication_to_bus(local_draft, cfg=ob_cfg, force=True)

    # Prepare verified PL=100 room state + valid 1x1 PNG in mxc://
    png_1x1 = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC"
    )
    png_sha256 = hashlib.sha256(png_1x1).hexdigest()
    room_state = [
        {
            "type": "m.room.power_levels",
            "state_key": "",
            "sender": "@edw-governor:92.51.16.104",
            "content": {
                "users_default": 10,
                "users": {
                    "@edw-governor:92.51.16.104": 100,
                    "@edw-autism31:92.51.16.104": 10,
                    "@edw-openbelgorod:92.51.16.104": 10,
                    "@edw-infolabs:92.51.16.104": 10,
                },
            },
        },
        {
            "type": EVT_REGISTRY,
            "state_key": "@edw-autism31:92.51.16.104",
            "sender": "@edw-governor:92.51.16.104",
            "content": {
                "node_slug": "autism31",
                "display_name": "БРОО «Синяя птица»",
                "role": "ngo_press",
                "trust_tier": 1,
                "base_url": "https://autism31.infolabs.ru",
                "attribution_name": "БРОО «Синяя птица» (autism31.infolabs.ru)",
                "photo_credit": "Фото: БРОО «Синяя птица» (autism31.infolabs.ru)",
                "status": "active",
            },
        },
        {
            "type": EVT_REGISTRY,
            "state_key": "@edw-openbelgorod:92.51.16.104",
            "sender": "@edw-governor:92.51.16.104",
            "content": {
                "node_slug": "openbelgorod",
                "display_name": "Открытый Белгород",
                "role": "newsroom",
                "trust_tier": 2,
                "base_url": "https://ob.infolabs.ru",
                "attribution_name": "сетевое издание «Открытый Белгород» (ob.infolabs.ru)",
                "photo_credit": "Фото: сетевое издание «Открытый Белгород» (ob.infolabs.ru)",
                "status": "active",
            },
        },
    ]

    # 2. Chain A (`autism31 -> Matrix -> ob.infolabs.ru` draft news) + fail-closed rogue bot rejection
    batch_1 = [
        {
            "type": EVT_SIGNAL,
            "event_id": "$sig_rogue_1",
            "sender": "@rogue-bot:92.51.16.104",
            "content": {
                "schema": EVT_SIGNAL,
                "node_slug": "rogue",
                "external_uid": "rogue:1",
                "external_url": "https://autism31.infolabs.ru/news/rogue/",
                "title": "Выставка в музее от незарегистрированного узла",
                "lead": "Недоверенный отправитель не должен пройти шлюз реестра.",
                "clean_text": "Текст выставки в художественном музее Белгорода от недоверенного бота.",
            },
        },
        {
            "type": EVT_SIGNAL,
            "event_id": "$sig_autism_101",
            "sender": "@edw-autism31:92.51.16.104",
            "content": {
                "schema": EVT_SIGNAL,
                "node_slug": "autism31",
                "newsroom_name": "БРОО «Синяя птица»",
                "external_uid": "autism31:pub:101",
                "external_url": "https://autism31.infolabs.ru/news/inclusive-ceramic-expo.html",
                "signal_kind": "original_release",
                "published_at": "2027-01-02T08:30:00Z",
                "title": "В художественном музее Белгорода открылась инклюзивная выставка керамики воспитанников «Синей птицы»",
                "subtitle": "Творческие мастерские объединили художников, педагогов и семьи региона",
                "lead": "В залах Белгородского художественного музея представили более 40 керамических работ юных мастеров инклюзивной студии.",
                "clean_text": (
                    "В Белгородском художественном музее открылась инклюзивная выставка художественной керамики и живописи, "
                    "подготовленная воспитанниками творческих мастерских БРОО «Синяя птица» совместно с художниками и педагогами края. "
                    "Для гостей выставки проходят открытые экскурсии и семейные творческие мастер-классы."
                ),
                "origin_mxid": "@edw-autism31:92.51.16.104",
                "hop_count": 0,
                "media": [
                    {
                        "mxc_url": "mxc://92.51.16.104/ceramic_cover_png",
                        "filename": "ceramic-expo.png",
                        "sha256": png_sha256,
                        "mimetype": "image/png",
                        "caption": "Открытие инклюзивной выставки в музее",
                        "credit": "БРОО «Синяя птица» (autism31.infolabs.ru)",
                    }
                ],
            },
        },
    ]
    # Batch 2 tests @edw-governor Red Line #1 (force_publish blocked), ping, pause_node, and retract.v1
    batch_2 = [
        {
            "type": EVT_DIRECTIVE,
            "event_id": "$dir_redline_1",
            "sender": "@edw-governor:92.51.16.104",
            "content": {
                "schema": EVT_DIRECTIVE,
                "action": "force_publish",
                "target_node": "openbelgorod",
                "external_uid": "autism31:pub:101",
            },
        },
        {
            "type": EVT_DIRECTIVE,
            "event_id": "$dir_ping_1",
            "sender": "@edw-governor:92.51.16.104",
            "content": {"schema": EVT_DIRECTIVE, "action": "ping", "target_node": "*"},
        },
        {
            "type": EVT_DIRECTIVE,
            "event_id": "$dir_pause_1",
            "sender": "@edw-governor:92.51.16.104",
            "content": {"schema": EVT_DIRECTIVE, "action": "pause_node", "target_node": "openbelgorod"},
        },
        {
            "type": EVT_RETRACT,
            "event_id": "$ret_1",
            "sender": "@edw-governor:92.51.16.104",
            "content": {
                "schema": EVT_RETRACT,
                "target_event_id": "$sig_autism_101",
                "external_uid": "autism31:pub:101",
                "reason": "Уточнение даты открытия экспозиции организатором",
            },
        },
    ]

    ob_matrix = _FakeMatrixClient(
        user_id="@edw-openbelgorod:92.51.16.104",
        room_state=room_state,
        timeline_batches=[batch_1, batch_2],
        media_blobs={"mxc://92.51.16.104/ceramic_cover_png": (png_1x1, "image/png")},
    )
    res_ob_1 = poll_and_process_bus(cfg=ob_cfg, client=ob_matrix)
    assert res_ob_1["ignored_events"] == 1  # rogue bot dropped fail-closed!
    assert len(res_ob_1["processed_signals"]) == 1
    sig_out = res_ob_1["processed_signals"][0]
    assert sig_out["status"] == "drafted"
    assert sig_out["draft"] is not None
    ob_draft_pub = Publication.objects.get(pk=sig_out["draft"]["publication_id"])
    assert ob_draft_pub.status == "draft"
    assert ob_draft_pub.is_live() is False
    assert ob_draft_pub.entityimage_set.count() == 1
    ob_blocks_html = "\n".join(
        str(b.data.get("html") or "")
        for b in ContentBlock.objects.filter(entity_id=ob_draft_pub.pk).order_by("position")
    )
    assert "https://autism31.infolabs.ru/news/inclusive-ceramic-expo.html" in ob_blocks_html
    assert any(
        e["type"] == EVT_ACK and e["content"]["decision"] == "draft_created"
        for e in ob_matrix.sent_events
    )

    # Process Batch 2 (`@edw-governor` directives & Red Lines)
    res_ob_2 = poll_and_process_bus(cfg=ob_cfg, client=ob_matrix)
    assert any(d.get("blocked_red_line") is True for d in res_ob_2["processed_directives"])
    assert any(
        e["type"] == EVT_ACK and e["content"]["decision"] == "rejected_red_line"
        for e in ob_matrix.sent_events
    )
    assert any(e["type"] == EVT_HEARTBEAT for e in ob_matrix.sent_events)
    ob_newsroom.refresh_from_db()
    assert ob_newsroom.inbound_bus_paused is True
    ob_draft_pub.refresh_from_db()
    assert ob_draft_pub.status == "draft"  # Red line held: still draft!
    assert ob_draft_pub.active is False  # Retracted draft archived safely!
    asgn_101 = EditorialAssignment.objects.get(newsroom=ob_newsroom, signal__external_uid="autism31:pub:101")
    assert asgn_101.status == "rejected"

    # 3. Chain B (`ob.infolabs.ru -> Matrix -> infolabs.ru/references/` press clipping radar)
    infolabs_cfg = IntelligenceSettings(
        bus_enabled=True,
        node_slug="infolabs",
        matrix_homeserver_url="https://mrx.infolabs.ru:18443",
        matrix_user_id="@edw-infolabs:92.51.16.104",
        matrix_access_token="tok_il",
        matrix_room_id="!edwtest:92.51.16.104",
        matrix_governor_mxids=("@edw-governor:92.51.16.104",),
    )
    infolabs_batch = [
        {
            "type": EVT_SIGNAL,
            "event_id": "$sig_ob_no_mention",
            "sender": "@edw-openbelgorod:92.51.16.104",
            "content": {
                "schema": EVT_SIGNAL,
                "node_slug": "openbelgorod",
                "external_uid": "openbelgorod:pub:5100",
                "external_url": "https://ob.infolabs.ru/kultura/5100.html",
                "signal_kind": "media_publication",
                "title": "Вечер камерной музыки прошёл в Белгородской филармонии",
                "lead": "Симфонический оркестр исполнил произведения русских композиторов.",
                "clean_text": "Концерт камерной музыки собрал полный зал ценителей классического искусства в Белгороде.",
                "origin_mxid": "@edw-openbelgorod:92.51.16.104",
                "hop_count": 0,
            },
        },
        {
            "type": EVT_SIGNAL,
            "event_id": "$sig_ob_brand_mention",
            "sender": "@edw-openbelgorod:92.51.16.104",
            "content": {
                "schema": EVT_SIGNAL,
                "node_slug": "openbelgorod",
                "external_uid": "openbelgorod:pub:5101",
                "external_url": "https://ob.infolabs.ru/obyasnyaem/5101.html",
                "signal_kind": "media_publication",
                "title": "Цифровые медиаплатформы региона переходят на нейросетевую маршрутизацию контента",
                "lead": "Новую архитектуру редакционной аналитики представили инженеры белгородской ИТ-компании «ИнфоЛабс».",
                "clean_text": (
                    "Региональные редакции тестируют интеллектуальную систему фильтрации и подготовки материалов. "
                    "Разработчики компании «ИнфоЛабс» интегрировали семантическое ядро django-edw и опыт аналитической "
                    "платформы «Джинн» для ускорения выпуска культурных и городских новостей."
                ),
                "origin_mxid": "@edw-openbelgorod:92.51.16.104",
                "hop_count": 0,
            },
        },
    ]
    il_matrix = _FakeMatrixClient(
        user_id="@edw-infolabs:92.51.16.104",
        room_state=room_state,
        timeline_batches=[infolabs_batch],
    )
    res_il = poll_and_process_bus(cfg=infolabs_cfg, client=il_matrix)
    assert len(res_il["processed_signals"]) == 2
    by_uid = {s["external_uid"]: s for s in res_il["processed_signals"]}
    assert by_uid["openbelgorod:pub:5100"]["status"] == "rejected"
    assert by_uid["openbelgorod:pub:5101"]["status"] == "drafted"

    clip_draft = Publication.objects.get(pk=by_uid["openbelgorod:pub:5101"]["draft"]["publication_id"])
    assert clip_draft.status == "draft"
    assert clip_draft.section_path == "/references/"
    assert "Упоминание в СМИ" in clip_draft.subtitle.replace("\xa0", " ")
    clip_terms = set(clip_draft.terms.values_list("slug", flat=True))
    assert {"smi", "news"}.issubset(clip_terms)

    # Loop & Echo Guard: even if a human later publishes the press clipping in `/references/`,
    # it can NEVER echo back into the Matrix bus!
    clip_draft.status = "published"
    clip_draft.save(update_fields=["status"])
    infolabs_newsroom.outbound_bus_enabled = True
    eligible, loop_reason = check_outbound_eligibility(clip_draft, infolabs_newsroom)
    assert eligible is False
    assert "loop_guard" in loop_reason

    # 4. Verify IntelOperationLog captured security blocks, Matrix bus intake, press clipping, and governor actions
    from django.test import Client
    from edw_intelligence.models import IntelOperationLog

    logged_actions = set(IntelOperationLog.objects.values_list("action", flat=True))
    assert "untrusted_sender_blocked" in logged_actions
    assert "red_line_blocked" in logged_actions
    assert "gov_ping" in logged_actions
    assert "gov_pause_node" in logged_actions
    assert "retract_signal" in logged_actions
    assert "press_clipping" in logged_actions
    assert IntelOperationLog.objects.filter(level="security").count() >= 2

    api_client = Client()
    api_client.force_login(User.objects.get(username="bus_editor"))
    logs_resp = api_client.get("/api/intelligence/mcp/logs/?level=security")
    assert logs_resp.status_code == 200
    logs_json = logs_resp.json()
    assert logs_json["ok"] is True
    assert logs_json["count"] >= 2

    # Admin Command Center dashboard merges RNI & Matrix operational logs into «Последние действия»
    admin_resp = api_client.get("/admin/")
    assert admin_resp.status_code == 200
    admin_html = admin_resp.content.decode("utf-8")
    assert "Лог RNI" in admin_html
    assert "is-matrix" in admin_html or "is-danger" in admin_html

    # 5. Ring-buffer & TTL audit pruning enforces hard row ceiling while prioritizing security incidents
    from edw_intelligence.audit import log_intel_operation, prune_audit_logs

    for idx in range(12):
        log_intel_operation(
            category="ingest",
            action="ingest_batch",
            newsroom_slug="openbelgorod",
            summary=f"Тестовая запись буфера #{idx}",
        )
    prune_stats = prune_audit_logs(max_rows=6, retention_days=90, security_retention_days=365)
    assert prune_stats["remaining_operation_logs"] <= 6
    assert prune_stats["remaining_bus_audit_entries"] <= 6
    assert IntelOperationLog.objects.filter(level="security").count() >= 2
