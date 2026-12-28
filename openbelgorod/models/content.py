"""«Открытый Белгород» (ob.infolabs.ru) content and service models on edw-publisher mixins."""
from django.db import models

from edw.ai.models import BaseAIDecisionTrace, BaseAIJob, BaseAIModelArtifact
from edw_publisher.models import (
    BaseContentBlock,
    BaseContentRevision,
    BaseEditorialEvent,
    BaseExternalPublicationSync,
    BaseFormDefinition,
    BaseFormField,
    BaseFormSubmission,
    BaseKnowledgeChunk,
    BaseLegacyRedirect,
    BasePoll,
    BasePollOption,
    BasePollVote,
    BaseSitePortalSettings,
    BaseSyndicationFeed,
    BaseTelemetryRollup,
    LayoutTemplateMixin,
    PageMixin,
    PersonMixin,
    PublicationMixin,
)

from .core import Entity, EntityManager


class Page(PageMixin, Entity):
    objects = EntityManager()

    class Meta:
        verbose_name = "Страница"
        verbose_name_plural = "Страницы"


class Publication(PublicationMixin, Entity):
    ORDERING_MODES = (
        ("-publication__published_at", "Сначала новые"),
        ("-publication__pinned,-publication__published_at", "Закреплённые и новые"),
        ("-publication__statistic,-publication__published_at", "По популярности"),
        ("publication__published_at", "Сначала старые"),
        ("publication__title", "По алфавиту"),
    )

    objects = EntityManager()

    class Meta:
        verbose_name = "Публикация"
        verbose_name_plural = "Публикации"

    def pre_save_entity(self, origin, *args, **kwargs):
        super().pre_save_entity(origin, *args, **kwargs)
        from django.utils import timezone

        now = timezone.now()
        is_expired = self.unpublish_at is not None and self.unpublish_at <= now
        if self.status != "published" or is_expired:
            self.active = False
        elif origin is not None and origin.status != "published" and self.status == "published":
            self.active = True

    def get_summary_extra(self, context=None):
        data = super().get_summary_extra(context=context)
        if self.pk and hasattr(self, "terms"):
            try:
                all_terms = list(self.terms.all())
                ribbon_genre_names = {
                    str(getattr(t, "name", "") or "").strip()
                    for t in all_terms
                    if getattr(t, "active", True) and str(getattr(t, "path", "") or "").startswith("publication-genre/zhanr/")
                }
                primary_rubrics: list[str] = []
                origin_rubrics: list[str] = []
                seen: set[str] = set()
                for t in all_terms:
                    if not getattr(t, "active", True) or getattr(t, "parent_id", None) is None:
                        continue
                    t_path = str(getattr(t, "path", "") or "")
                    if t_path.startswith((
                        "entity/",
                        "added-year",
                        "added-month",
                        "added-day",
                        "person-",
                        "view-layout/",
                        "content-shape/",
                        "publication-rel/",
                        "gradient/",
                        "publication-genre/",
                    )):
                        continue
                    if t_path == "emocionalnaya-okraska/default":
                        continue
                    vc_tokens = set(str(getattr(t, "view_class", "") or "").split())
                    if vc_tokens & {"hidden", "hide-in-tags"}:
                        continue
                    t_name = str(getattr(t, "name", "") or "").strip()
                    if not t_name or t_name in seen or t_name in ribbon_genre_names:
                        continue
                    seen.add(t_name)
                    if t_path.startswith("publication-origin/"):
                        if not t_path.endswith("/own"):
                            origin_rubrics.append(t_name)
                    else:
                        primary_rubrics.append(t_name)
                data["rubrics"] = (primary_rubrics + origin_rubrics)[:3]
            except Exception:
                pass
        return data


class Person(PersonMixin, Entity):
    ORDERING_MODES = (
        ("person__name", "По алфавиту"),
        ("person__sort_order,person__name", "По роли в редакции"),
        ("-created_at", "Сначала новые"),
    )

    objects = EntityManager()

    class Meta:
        verbose_name = "Персона"
        verbose_name_plural = "Авторы и редакция"

    def pre_save_entity(self, origin, *args, **kwargs):
        super().pre_save_entity(origin, *args, **kwargs)
        if self.is_service_agent or (not self.is_published and not self.is_anonymous):
            self.active = False

    def validate_terms(self, origin, **kwargs):
        super().validate_terms(origin, **kwargs)
        if not self.pk:
            return
        from edw.models.term import TermModel

        # Sync legacy Alder system facets under entity/person_wrapper/ required by DataMart #53 (/avtory/)
        state_parent = TermModel.objects.filter(path="entity/person_wrapper/state").first()
        if state_parent is not None:
            role_term = (
                TermModel.objects.filter(path=f"entity/person_wrapper/state/{self.role}").first()
                or TermModel.objects.filter(path="entity/person_wrapper/state/journalist").first()
            )
            stale_roles = list(
                state_parent.get_children().exclude(pk=role_term.pk if role_term else None).values_list("id", flat=True)
            )
            if stale_roles:
                self.terms.remove(*stale_roles)
            if role_term is not None:
                self.terms.add(role_term.pk)

        anon_parent = TermModel.objects.filter(path="entity/person_wrapper/is-anonymous").first()
        if anon_parent is not None:
            anon_slug = "is-anonymous-true" if self.is_anonymous else "is-anonymous-false"
            anon_term = TermModel.objects.filter(path=f"entity/person_wrapper/is-anonymous/{anon_slug}").first()
            stale_anon = list(
                anon_parent.get_children().exclude(pk=anon_term.pk if anon_term else None).values_list("id", flat=True)
            )
            if stale_anon:
                self.terms.remove(*stale_anon)
            if anon_term is not None:
                self.terms.add(anon_term.pk)

    def get_summary_extra(self, context=None):
        data = super().get_summary_extra(context=context)
        if self.pk and not data.get("competencies"):
            try:
                from openbelgorod.templatetags.ob_tags import ob_author_rubrics

                data["competencies"] = [r["label"] for r in ob_author_rubrics(self, limit=5) if r.get("label")]
            except Exception:
                pass
        return data


class LayoutTemplate(LayoutTemplateMixin, Entity):
    objects = EntityManager()

    class Meta:
        verbose_name = "Шаблон вёрстки"
        verbose_name_plural = "Шаблоны вёрстки"


class ContentBlock(BaseContentBlock):
    class Meta(BaseContentBlock.Meta):
        abstract = False


class SiteSettings(BaseSitePortalSettings):
    class Meta(BaseSitePortalSettings.Meta):
        abstract = False


class SyndicationFeed(BaseSyndicationFeed):
    class Meta(BaseSyndicationFeed.Meta):
        abstract = False


class ExternalPublicationSync(BaseExternalPublicationSync):
    class Meta(BaseExternalPublicationSync.Meta):
        abstract = False


class EditorialEvent(BaseEditorialEvent):
    class Meta(BaseEditorialEvent.Meta):
        abstract = False


class AIJob(BaseAIJob):
    class Meta(BaseAIJob.Meta):
        abstract = False


class AIDecisionTrace(BaseAIDecisionTrace):
    class Meta(BaseAIDecisionTrace.Meta):
        abstract = False


class TelemetryRollup(BaseTelemetryRollup):
    class Meta(BaseTelemetryRollup.Meta):
        abstract = False
        indexes = [models.Index(fields=["bucket", "route"])]


class Poll(BasePoll):
    class Meta(BasePoll.Meta):
        abstract = False


class PollOption(BasePollOption):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="options", verbose_name="Опрос")

    class Meta(BasePollOption.Meta):
        abstract = False


class PollVote(BasePollVote):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="votes", verbose_name="Опрос")
    option = models.ForeignKey(PollOption, on_delete=models.CASCADE, related_name="votes", verbose_name="Вариант")

    class Meta(BasePollVote.Meta):
        abstract = False
        constraints = [
            models.UniqueConstraint(
                fields=["poll", "option", "voter_token"],
                name="openbelgorod_poll_vote_unique",
            ),
        ]


class FormDefinition(BaseFormDefinition):
    class Meta(BaseFormDefinition.Meta):
        abstract = False


class FormField(BaseFormField):
    form_definition = models.ForeignKey(
        FormDefinition,
        on_delete=models.CASCADE,
        related_name="fields",
        verbose_name="Форма",
    )

    class Meta(BaseFormField.Meta):
        abstract = False
        constraints = [
            models.UniqueConstraint(
                fields=["form_definition", "name"],
                name="openbelgorod_form_field_unique_name",
            ),
        ]


class FormSubmission(BaseFormSubmission):
    form_definition = models.ForeignKey(
        FormDefinition,
        on_delete=models.CASCADE,
        related_name="submissions",
        verbose_name="Форма",
    )

    class Meta(BaseFormSubmission.Meta):
        abstract = False
        indexes = [
            models.Index(fields=["form_definition", "status", "-created_at"]),
        ]


class ContentRevision(BaseContentRevision):
    class Meta(BaseContentRevision.Meta):
        abstract = False
        indexes = [
            models.Index(fields=["state", "-revision_number"]),
        ]


class KnowledgeChunk(BaseKnowledgeChunk):
    class Meta(BaseKnowledgeChunk.Meta):
        abstract = False


class AIModelArtifact(BaseAIModelArtifact):
    class Meta(BaseAIModelArtifact.Meta):
        abstract = False


class LegacyRedirect(BaseLegacyRedirect):
    class Meta(BaseLegacyRedirect.Meta):
        abstract = False
