"""Term tree, DataMart and the single root Entity for «Открытый Белгород»."""
from django.utils.translation import gettext_lazy as _

from edw.models.data_mart import ApiReferenceMixin as DataMartApiReferenceMixin
from edw.models.data_mart import BaseDataMart
from edw.models.defaults.term import Term  # noqa: F401
from edw_publisher.models import PublicationQuerySetMixin


class DataMart(DataMartApiReferenceMixin, BaseDataMart):
    ENTITIES_VIEW_COMPONENTS = (
        (BaseDataMart.ENTITIES_VIEW_COMPONENT_LIST, _("List view")),
        ("tile", _("Tile view")),
    )

    class Meta:
        abstract = False
        verbose_name = "Витрина данных"
        verbose_name_plural = "Витрины данных"


from edw.models.entity import ApiReferenceMixin, BaseEntity, BaseEntityManager, BaseEntityQuerySet  # noqa: E402


class EntityQuerySet(PublicationQuerySetMixin, BaseEntityQuerySet):
    """Normalises polymorphic ``publication__*`` / ``person__*`` orderings across REST and SSR."""

    def order_by(self, *field_names):
        model_slug = self.model.__name__.lower()
        if model_slug in ("publication", "person"):
            prefix = f"{model_slug}__"
            normalized = []
            for field in field_names:
                if isinstance(field, str):
                    sign = "-" if field.startswith("-") else ""
                    raw = field[1:] if sign else field
                    if raw.startswith(prefix):
                        raw = raw[len(prefix) :]
                    normalized.append(sign + raw)
                else:
                    normalized.append(field)
            return super().order_by(*normalized)
        return super().order_by(*field_names)


class EntityManager(PublicationQuerySetMixin, BaseEntityManager):
    queryset_class = EntityQuerySet


class Entity(ApiReferenceMixin, BaseEntity):
    ORDERING_MODES = (
        ("-created_at", "Сначала новые"),
        ("created_at", "Сначала старые"),
    )
    VIEW_COMPONENTS = (
        ("tile", "Плитка"),
        ("list", "Список"),
    )

    objects = EntityManager()

    class Meta:
        verbose_name = "Объект хранилища данных"
        verbose_name_plural = "Объекты хранилища данных"

    @property
    def entity_name(self):
        return f"#{self.pk}"
