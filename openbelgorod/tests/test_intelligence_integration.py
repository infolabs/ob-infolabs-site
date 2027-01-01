"""End-to-end integration tests for `edw-intelligence` inside `ob-infolabs-site` («Открытый Белгород»)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model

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
