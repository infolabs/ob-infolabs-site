from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from django.core.management.base import BaseCommand
from django.db import transaction
from PIL import Image as PILImage, ImageChops, ImageStat

from edw_publisher.blocks import registry as block_registry
from openbelgorod.models import ContentBlock, Publication

THUMB_PAT = re.compile(
    r"(миниатюр|миниматюр|иконк|икон(?![а-яa-z])|ikonk|miniat|инст|insta|квадрат"
    r"|(?<![а-яa-z])кв(?![а-яa-z])|1[xх]1|превью|preview|обложк|vk_|вк_|соцсет|сойсет"
    r"|цитата|для[ _-]?сайта|Монтажная область|с рамкой)",
    re.IGNORECASE,
)
SMM_TEXT_PAT = re.compile(
    r"(инст|insta|цитата|Монтажная область|с рамкой|для[ _-]?сайта|соцсет|сойсет|vk_|вк_|1[xх]1)",
    re.IGNORECASE,
)
MAIN_PAT = re.compile(
    r"(главн|glavn|на[ _-]?главн|(?<![а-яa-z])гл(?![а-яa-z])|_gl\b|гориз)",
    re.IGNORECASE,
)


def _dims(im) -> tuple[float, float]:
    return (
        float(getattr(im, "_width", 0) or 0),
        float(getattr(im, "_height", 0) or 0),
    )


def _is_square(im) -> bool:
    w = float(getattr(im, "_width", 0) or 0)
    h = float(getattr(im, "_height", 0) or 0)
    return w > 0 and h > 0 and (0.92 <= (w / h) <= 1.08)


def _pixel_area(im) -> float:
    w = float(getattr(im, "_width", 0) or 0)
    h = float(getattr(im, "_height", 0) or 0)
    return w * h


def _img_identity(fid: int, img_map: dict[int, Any]) -> str:
    im = img_map.get(fid)
    sha = getattr(im, "sha1", "") if im is not None else ""
    return f"sha:{sha}" if sha else f"id:{fid}"


def _visual_crop_mae(im_a, im_b) -> float:
    """Return minimum normalized RGB MAE (0..255) across full & square-crop windows."""
    try:
        with im_a.file.open("rb") as fa, im_b.file.open("rb") as fb:
            pa = PILImage.open(fa).convert("RGB")
            pb = PILImage.open(fb).convert("RGB")
    except Exception:
        return 999.0

    def _vec(img):
        return img.resize((24, 24), PILImage.Resampling.BILINEAR)

    def _crops(img):
        out = [img]
        w, h = img.size
        if w > h * 1.1:
            s = h
            for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
                x0 = int((w - s) * frac)
                out.append(img.crop((x0, 0, x0 + s, h)))
        return out

    best = 999.0
    for ca in _crops(pa):
        va = _vec(ca)
        cwa, cha = ca.size
        va_mid = _vec(ca.crop((int(cwa * 0.08), int(cha * 0.22), int(cwa * 0.92), int(cha * 0.78))))
        for cb in _crops(pb):
            vb = _vec(cb)
            cwb, chb = cb.size
            vb_mid = _vec(cb.crop((int(cwb * 0.08), int(chb * 0.22), int(cwb * 0.92), int(chb * 0.78))))
            for x1, x2 in ((va, vb), (va_mid, vb_mid)):
                diff = ImageChops.difference(x1, x2)
                mae = sum(ImageStat.Stat(diff).mean) / 3.0
                if mae < best:
                    best = mae
    return best


def _classify_pair(item0: dict, item1: dict, img_map: dict[int, Any]) -> tuple[dict, dict, str] | None:
    """Return (thumb_item, main_item, reason) if the 2-item pair is a (cropped/thumb + large/main) pair."""
    f0, f1 = int(item0["file_id"]), int(item1["file_id"])
    im0, im1 = img_map.get(f0), img_map.get(f1)
    if im0 is None or im1 is None:
        return None

    n0 = str(getattr(im0, "original_filename", "") or "")
    n1 = str(getattr(im1, "original_filename", "") or "")
    h0 = float(getattr(im0, "_height", 0) or 0)
    h1 = float(getattr(im1, "_height", 0) or 0)
    if 0 < min(h0, h1) <= 200:
        # Legacy desktop/mobile thin ad banners (2000x150) — skip splitting
        return None

    t0, t1 = bool(THUMB_PAT.search(n0)), bool(THUMB_PAT.search(n1))
    m0, m1 = bool(MAIN_PAT.search(n0)), bool(MAIN_PAT.search(n1))
    sq0, sq1 = _is_square(im0), _is_square(im1)
    a0, a1 = _pixel_area(im0), _pixel_area(im1)

    if t0 and not t1:
        return item0, item1, "explicit_thumb_name"
    if t1 and not t0:
        return item1, item0, "explicit_thumb_name"
    if t0 and t1:
        if sq0 and not sq1:
            return item0, item1, "both_thumb_square_wins"
        if sq1 and not sq0:
            return item1, item0, "both_thumb_square_wins"
        return (item0, item1, "both_thumb_smaller_wins") if a0 <= a1 else (item1, item0, "both_thumb_smaller_wins")

    if sq0 and not sq1:
        return item0, item1, "square_vs_rect"
    if sq1 and not sq0:
        return item1, item0, "square_vs_rect"

    if m0 and not m1:
        return item1, item0, "explicit_main_name"
    if m1 and not m0:
        return item0, item1, "explicit_main_name"

    mae = _visual_crop_mae(im0, im1)
    if mae <= 26.0:
        return (item0, item1, "visual_crop_match") if a0 <= a1 else (item1, item0, "visual_crop_match")

    if a0 > 0 and a1 > 0 and (max(a0, a1) / min(a0, a1)) >= 1.75:
        return (item0, item1, "resolution_ratio") if a0 < a1 else (item1, item0, "resolution_ratio")

    return None


def _build_figure_data(item: dict, pub_title: str, img_map: dict[int, Any], align: str = "wide") -> dict[str, Any]:
    fid = int(item["file_id"])
    im = img_map.get(fid)
    cap = (item.get("caption") or (getattr(im, "default_caption", "") if im else "") or "").strip()
    alt = (
        item.get("alt")
        or (getattr(im, "default_alt_text", "") if im else "")
        or cap
        or pub_title
        or f"Иллюстрация #{fid}"
    ).strip()[:240]
    author = (item.get("author") or (getattr(im, "author", "") if im else "") or "").strip()
    payload: dict[str, Any] = {"file_id": fid, "align": align, "alt": alt}
    if cap:
        payload["caption"] = cap[:300]
    if author:
        payload["author"] = author[:160]
    return block_registry.validate("figure", payload)


class Command(BaseCommand):
    help = (
        "Deduplicate publication images and split legacy cropped/thumbnail + main-photo pairs so "
        "the cropped image renders as the right-hand split-hero thumbnail and the large image leads the article body."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report exact counts and sample transformations without writing to PostgreSQL.",
        )

    def handle(self, *args, **options):
        from filer.models import Image as FilerImage

        dry_run = bool(options.get("dry_run"))
        EntityImageModel = Publication.entityimage_set.rel.related_model

        pubs = {p.pk: p for p in Publication.objects.all().only("id", "title", "section_path")}
        blocks_by_pub: dict[int, list[ContentBlock]] = defaultdict(list)
        for b in ContentBlock.objects.filter(entity_id__in=pubs.keys()).order_by("entity_id", "position", "id"):
            blocks_by_pub[b.entity_id].append(b)

        all_fids: set[int] = set()
        for blks in blocks_by_pub.values():
            for b in blks:
                d = b.data or {}
                if b.block_type == "figure" and str(d.get("file_id", "")).isdigit():
                    all_fids.add(int(d["file_id"]))
                elif b.block_type == "gallery":
                    for it in d.get("items") or []:
                        if str(it.get("file_id", "")).isdigit():
                            all_fids.add(int(it["file_id"]))
        for fid in EntityImageModel.objects.filter(entity_id__in=pubs.keys()).values_list("image_id", flat=True):
            if fid:
                all_fids.add(int(fid))

        img_map = {im.pk: im for im in FilerImage.objects.filter(pk__in=all_fids)}

        stats: dict[str, int] = defaultdict(int)
        reason_counts: dict[str, int] = defaultdict(int)

        ctx = transaction.atomic() if not dry_run else _NullContext()
        with ctx:
            for pid, blks in blocks_by_pub.items():
                pub = pubs[pid]
                pub_title = (pub.title or "").strip()
                pub_modified = False

                # 1. Deduplicate identical files inside every gallery block first
                for b in blks:
                    if b.block_type != "gallery":
                        continue
                    items = list((b.data or {}).get("items") or [])
                    deduped: list[dict] = []
                    seen_idx: dict[str, int] = {}
                    for it in items:
                        if not str(it.get("file_id", "")).isdigit():
                            continue
                        fid = int(it["file_id"])
                        ident = _img_identity(fid, img_map)
                        if ident in seen_idx:
                            prev = deduped[seen_idx[ident]]
                            for k in ("caption", "author", "alt"):
                                if not prev.get(k) and it.get(k):
                                    prev[k] = it[k]
                            stats["intra_gallery_dups_removed"] += 1
                            pub_modified = True
                        else:
                            seen_idx[ident] = len(deduped)
                            deduped.append(dict(it))
                    if len(deduped) != len(items):
                        if len(deduped) == 1:
                            b.block_type = "figure"
                            b.data = _build_figure_data(
                                deduped[0], pub_title, img_map, align="wide" if b.position == 0 else "center"
                            )
                            stats["galleries_collapsed_to_figure"] += 1
                        elif len(deduped) >= 2:
                            new_d = dict(b.data or {})
                            new_d["items"] = deduped
                            b.data = block_registry.validate("gallery", new_d)
                        if not dry_run:
                            b.save(update_fields=["block_type", "data"])

                # 2. Split leading entitygallery:<pk> into hero_thumb + body figure/gallery
                hero_thumb_fid: int | None = None
                existing_ht = (
                    EntityImageModel.objects.filter(entity_id=pid, key="hero_thumb")
                    .order_by("order", "id")
                    .values_list("image_id", flat=True)
                    .first()
                )
                if existing_ht:
                    hero_thumb_fid = int(existing_ht)

                if (
                    existing_ht is None
                    and blks
                    and blks[0].block_type == "gallery"
                    and (blks[0].legacy_ref or "").startswith("entitygallery:")
                ):
                    b0 = blks[0]
                    items0 = [dict(it) for it in ((b0.data or {}).get("items") or []) if str(it.get("file_id", "")).isdigit()]
                    # If any slide in entitygallery:<pk> already belongs to a body gallery (e.g. card 1 of a carousel),
                    # keep it in the body gallery rather than stealing card 1 into hero_thumb!
                    body_gallery_idents = {
                        _img_identity(int(it["file_id"]), img_map)
                        for gb in blks[1:]
                        if gb.block_type == "gallery"
                        for it in ((gb.data or {}).get("items") or [])
                        if str(it.get("file_id", "")).isdigit()
                    }
                    non_body_items0 = [
                        it for it in items0 if _img_identity(int(it["file_id"]), img_map) not in body_gallery_idents
                    ]
                    if non_body_items0 and len(non_body_items0) < len(items0):
                        items0 = non_body_items0
                        pub_modified = True
                        if len(items0) == 1:
                            b0.block_type = "figure"
                            b0.data = _build_figure_data(items0[0], pub_title, img_map, align="wide")
                            stats["galleries_collapsed_to_figure"] += 1
                            if not dry_run:
                                b0.save(update_fields=["block_type", "data"])
                    if len(items0) == 2:
                        pair = _classify_pair(items0[0], items0[1], img_map)
                        if pair is not None:
                            thumb_it, main_it, reason = pair
                            hero_thumb_fid = int(thumb_it["file_id"])
                            main_fid = int(main_it["file_id"])
                            reason_counts[reason] += 1
                            stats["pairs_split_thumb_and_main"] += 1
                            pub_modified = True

                            b0.block_type = "figure"
                            b0.data = _build_figure_data(main_it, pub_title, img_map, align="wide")
                            if not dry_run:
                                b0.save(update_fields=["block_type", "data"])
                                self._assign_hero_thumb_ei(
                                    EntityImageModel, pid, hero_thumb_fid, main_fid, img_map
                                )
                    elif len(items0) >= 3:
                        thumb_cands = [
                            it
                            for it in items0
                            if THUMB_PAT.search(str(getattr(img_map.get(int(it["file_id"])), "original_filename", "") or ""))
                        ]
                        non_thumbs = [it for it in items0 if it not in thumb_cands]
                        if thumb_cands and non_thumbs:
                            # Prefer clean миниатюра/иконка over SMM text card when multiple thumb candidates exist
                            thumb_cands.sort(
                                key=lambda it: (
                                    1
                                    if SMM_TEXT_PAT.search(
                                        str(getattr(img_map.get(int(it["file_id"])), "original_filename", "") or "")
                                    )
                                    else 0,
                                    _pixel_area(img_map.get(int(it["file_id"]))),
                                )
                            )
                            chosen_thumb = thumb_cands[0]
                            hero_thumb_fid = int(chosen_thumb["file_id"])
                            # Place any explicit MAIN_PAT photo first among remaining photos
                            non_thumbs.sort(
                                key=lambda it: (
                                    0
                                    if MAIN_PAT.search(
                                        str(getattr(img_map.get(int(it["file_id"])), "original_filename", "") or "")
                                    )
                                    else 1
                                )
                            )
                            main_fid = int(non_thumbs[0]["file_id"])
                            reason_counts["multi_gallery_thumb_extracted"] += 1
                            stats["multi_galleries_extracted_thumb"] += 1
                            pub_modified = True

                            if len(non_thumbs) == 1:
                                b0.block_type = "figure"
                                b0.data = _build_figure_data(non_thumbs[0], pub_title, img_map, align="wide")
                            else:
                                new_d = dict(b0.data or {})
                                new_d["items"] = non_thumbs
                                b0.data = block_registry.validate("gallery", new_d)
                            if not dry_run:
                                b0.save(update_fields=["block_type", "data"])
                                self._assign_hero_thumb_ei(
                                    EntityImageModel, pid, hero_thumb_fid, main_fid, img_map
                                )

                # 3. Remove cross-block duplicates of leading image(s) (hero_thumb + b0 figure) from blocks[1:]
                top_idents: set[str] = set()
                if hero_thumb_fid:
                    top_idents.add(_img_identity(hero_thumb_fid, img_map))
                b0_figure = blks[0] if (blks and blks[0].block_type == "figure") else None
                b0_ident: str | None = None
                if b0_figure is not None and str((b0_figure.data or {}).get("file_id", "")).isdigit():
                    b0_ident = _img_identity(int(b0_figure.data["file_id"]), img_map)
                    top_idents.add(b0_ident)

                if top_idents and len(blks) > 1:
                    blocks_to_delete: list[ContentBlock] = []
                    for b in blks[1:]:
                        if b.block_type == "figure" and str((b.data or {}).get("file_id", "")).isdigit():
                            fid = int(b.data["file_id"])
                            ident = _img_identity(fid, img_map)
                            if ident in top_idents:
                                # Preserve rich caption/author on b0_figure before removing duplicate body figure
                                if b0_figure is not None and ident == b0_ident:
                                    b0_d = dict(b0_figure.data or {})
                                    changed_b0 = False
                                    for k in ("caption", "author"):
                                        if not b0_d.get(k) and (b.data or {}).get(k):
                                            b0_d[k] = b.data[k]
                                            changed_b0 = True
                                    if changed_b0:
                                        b0_figure.data = block_registry.validate("figure", b0_d)
                                        if not dry_run:
                                            b0_figure.save(update_fields=["data"])
                                blocks_to_delete.append(b)
                                stats["cross_block_figure_dups_removed"] += 1
                                pub_modified = True
                        elif b.block_type == "gallery":
                            items = list((b.data or {}).get("items") or [])
                            filtered = [
                                it
                                for it in items
                                if not str(it.get("file_id", "")).isdigit()
                                or _img_identity(int(it["file_id"]), img_map) not in top_idents
                            ]
                            if len(filtered) != len(items):
                                stats["cross_block_gallery_items_removed"] += len(items) - len(filtered)
                                pub_modified = True
                                if not filtered:
                                    blocks_to_delete.append(b)
                                elif len(filtered) == 1:
                                    b.block_type = "figure"
                                    b.data = _build_figure_data(filtered[0], pub_title, img_map, align="center")
                                    if not dry_run:
                                        b.save(update_fields=["block_type", "data"])
                                else:
                                    new_d = dict(b.data or {})
                                    new_d["items"] = filtered
                                    b.data = block_registry.validate("gallery", new_d)
                                    if not dry_run:
                                        b.save(update_fields=["data"])

                    if blocks_to_delete and not dry_run:
                        del_ids = [b.pk for b in blocks_to_delete]
                        ContentBlock.objects.filter(pk__in=del_ids).delete()
                        remaining = [b for b in blks if b.pk not in set(del_ids)]
                        for idx, rb in enumerate(remaining):
                            if rb.position != idx:
                                ContentBlock.objects.filter(pk=rb.pk).update(position=idx)

                # 4. Ensure clean horizontal photo leads order=0 ahead of any square/portrait hero_thumb
                eis_cur = list(EntityImageModel.objects.filter(entity_id=pid).order_by("order", "id"))
                if len(eis_cur) >= 2:
                    first_ei = eis_cur[0]
                    im0 = img_map.get(first_ei.image_id)
                    w0, h0 = _dims(im0)
                    first_is_sq_or_smm = (
                        (w0 > 0 and h0 > 0 and w0 <= h0 * 1.18)
                        or bool(SMM_TEXT_PAT.search(str(getattr(im0, "original_filename", "") or "")))
                    )
                    if first_ei.key == "hero_thumb" and first_is_sq_or_smm:
                        horiz_ei = next(
                            (
                                x
                                for x in eis_cur[1:]
                                if (x.key or "") == ""
                                and _dims(img_map.get(x.image_id))[0] > _dims(img_map.get(x.image_id))[1] * 1.18
                            ),
                            None,
                        )
                        if horiz_ei is not None:
                            reason_counts["horizontal_cover_promoted_order0"] += 1
                            stats["horizontal_covers_promoted"] += 1
                            pub_modified = True
                            if not dry_run:
                                horiz_ei.order = 0
                                horiz_ei.save(update_fields=["order"])
                                first_ei.order = 1
                                first_ei.save(update_fields=["order"])

                if pub_modified:
                    stats["publications_restructured"] += 1

        mode = "DRY-RUN" if dry_run else "APPLIED"
        self.stdout.write(
            self.style.SUCCESS(
                f"[{mode}] Restructured {stats['publications_restructured']} publications: "
                f"pairs_split={stats['pairs_split_thumb_and_main']}, "
                f"multi_gallery_thumbs={stats['multi_galleries_extracted_thumb']}, "
                f"intra_gallery_dups={stats['intra_gallery_dups_removed']}, "
                f"collapsed_to_figure={stats['galleries_collapsed_to_figure']}, "
                f"cross_block_figures={stats['cross_block_figure_dups_removed']}, "
                f"cross_block_gallery_items={stats['cross_block_gallery_items_removed']} | "
                f"reasons={dict(reason_counts)}"
            )
        )

    @staticmethod
    def _assign_hero_thumb_ei(EntityImageModel, entity_id: int, thumb_fid: int, main_fid: int, img_map: dict[int, Any]):
        """Mark thumb_fid as key='hero_thumb' and keep horizontal main photo at order=0 whenever thumb is square/portrait or SMM card."""
        thumb_im = img_map.get(thumb_fid)
        main_im = img_map.get(main_fid)
        thumb_name = str(getattr(thumb_im, "original_filename", "") or "")
        tw, th = _dims(thumb_im)
        mw, mh = _dims(main_im)
        prefer_main_for_catalog = bool(SMM_TEXT_PAT.search(thumb_name)) or (
            tw > 0 and th > 0 and tw <= th * 1.18 and mw > mh * 1.18
        )

        # Clear any previous hero_thumb tag on this publication
        EntityImageModel.objects.filter(entity_id=entity_id, key="hero_thumb").exclude(image_id=thumb_fid).update(key="")

        thumb_rows = list(EntityImageModel.objects.filter(entity_id=entity_id, image_id=thumb_fid).order_by("id"))
        if thumb_rows:
            keep = thumb_rows[0]
            keep.key = "hero_thumb"
            keep.order = 1 if prefer_main_for_catalog else 0
            keep.save(update_fields=["key", "order"])
            if len(thumb_rows) > 1:
                EntityImageModel.objects.filter(pk__in=[r.pk for r in thumb_rows[1:]]).delete()
        else:
            EntityImageModel.objects.create(
                entity_id=entity_id,
                image_id=thumb_fid,
                key="hero_thumb",
                order=1 if prefer_main_for_catalog else 0,
            )

        if main_fid != thumb_fid:
            main_rows = list(EntityImageModel.objects.filter(entity_id=entity_id, image_id=main_fid).order_by("id"))
            if main_rows:
                mkeep = main_rows[0]
                mkeep.order = 0 if prefer_main_for_catalog else 1
                if mkeep.key == "hero_thumb":
                    mkeep.key = ""
                mkeep.save(update_fields=["key", "order"])
                if len(main_rows) > 1:
                    EntityImageModel.objects.filter(pk__in=[r.pk for r in main_rows[1:]]).delete()


class _NullContext:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False
