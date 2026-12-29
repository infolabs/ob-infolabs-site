"""Integration test for multipart media upload, deduplication, and preview cookie media gate on ob.infolabs.ru."""
from __future__ import annotations

import base64
import hashlib
import io
from urllib.parse import urlparse

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from PIL import Image

from edw_publisher import roles
from edw_publisher.preview_access import PREVIEW_MEDIA_COOKIE
from edw_publisher.views.public import preview_url
from openbelgorod.models import ContentBlock, Entity, Page, Person, Publication, SiteSettings, Term

User = get_user_model()


@pytest.mark.django_db
def test_ob_multipart_attach_and_draft_preview_media_gate():
    root, _ = Term.objects.get_or_create(
        slug="entity", parent=None, defaults={"name": "Объект", "semantic_rule": Term.OR_RULE}
    )
    for subcls in Entity.get_all_subclasses():
        Term.objects.get_or_create(
            slug=subcls.__name__.lower(),
            parent=root,
            defaults={"name": str(subcls._meta.verbose_name), "semantic_rule": Term.XOR_RULE},
        )
    Entity.get_entities_types(from_cache=False)

    SiteSettings.objects.create(
        site_name="Открытый Белгород",
        site_url="https://ob.infolabs.ru",
        canonical_hosts=["ob.infolabs.ru"],
    )
    home = Page.objects.create(slug="", path="/", title="Главная", is_published=True, active=True)
    sec = Page.objects.create(parent=home, slug="gorod", path="/gorod/", title="Город", is_published=True, active=True)

    mcp_u = User.objects.create_user(username="mcp_agent", password="pw", is_staff=True)
    Person.objects.create(
        name="MCP Agent",
        user=mcp_u,
        role=roles.EDITOR_IN_CHIEF,
        is_anonymous=True,
        is_service_agent=True,
    )
    auth = "Basic " + base64.b64encode(b"mcp_agent:pw").decode("ascii")

    buf = io.BytesIO()
    Image.new("RGB", (800, 500), (25, 90, 140)).save(buf, format="WEBP")
    webp_raw = buf.getvalue()
    sha256_hex = hashlib.sha256(webp_raw).hexdigest()

    c = Client()
    r_up = c.post(
        "/api/publisher/mcp/media/attach/",
        data={
            "file": SimpleUploadedFile("belgorod-dog.webp", webp_raw, content_type="image/webp"),
            "filename": "belgorod-dog.webp",
            "kind": "image",
            "folder": "Редакция MAX",
            "client_sha256": sha256_hex,
        },
        HTTP_AUTHORIZATION=auth,
    )
    assert r_up.status_code == 201, r_up.content
    up_data = r_up.json()
    assert up_data["width"] == 800 and up_data["height"] == 500

    # Duplicate upload with same client_sha256 reuses existing FilerImage
    r_dup = c.post(
        "/api/publisher/mcp/media/attach/",
        data={
            "file": SimpleUploadedFile("belgorod-dog.webp", webp_raw, content_type="image/webp"),
            "filename": "belgorod-dog.webp",
            "kind": "image",
            "folder": "Редакция MAX",
            "client_sha256": sha256_hex,
        },
        HTTP_AUTHORIZATION=auth,
    )
    assert r_dup.status_code == 200
    assert r_dup.json()["reused"] is True
    assert r_dup.json()["file_id"] == up_data["file_id"]

    draft = Publication.objects.create(
        title="Собака — друг человека",
        section_path=sec.path,
        status="draft",
        active=True,
    )
    ContentBlock.objects.create(
        entity_id=draft.pk,
        position=0,
        block_type="figure",
        data={"file_id": up_data["file_id"], "caption": "Герой репортажа"},
    )
    img_path = urlparse(up_data["url"]).path

    anon = Client()
    assert anon.get(img_path, HTTP_X_OPE_MEDIA_GATE="1").status_code == 404

    prev = anon.get(preview_url(draft))
    assert prev.status_code == 200
    assert PREVIEW_MEDIA_COOKIE in prev.cookies

    gate_ok = anon.get(img_path, HTTP_X_OPE_MEDIA_GATE="1")
    assert gate_ok.status_code == 200
    assert gate_ok["Cache-Control"] == "private, no-store"
