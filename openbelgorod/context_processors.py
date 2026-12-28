"""Template context variables for «Открытый Белгород» (ob.infolabs.ru) editorial layouts."""
from __future__ import annotations

from django.utils import timezone

_RU_WEEKDAYS = (
    "Понедельник",
    "Вторник",
    "Среда",
    "Четверг",
    "Пятница",
    "Суббота",
    "Воскресенье",
)
_RU_MONTHS = (
    "",
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)


def _format_masthead_date() -> str:
    now = timezone.localtime(timezone.now())
    return f"{_RU_WEEKDAYS[now.weekday()]}, {now.day} {_RU_MONTHS[now.month]} {now.year}"


def media_portal_context(request) -> dict:
    return {
        "ob_brand_title": "Открытый Белгород",
        "ob_brand_tagline": "Городская интернет-газета о людях, истории, культуре и экономике Белгородской области",
        "ob_age_badge": "12+",
        "ob_masthead_date": _format_masthead_date(),
        "ob_region_label": "Белгород · 12+",
        "ob_editorial_email": "redactor@openbelgorod.ru",
        "ob_editorial_phone": "+7 (4722) 36-37-00",
        "ob_editorial_phone_href": "tel:+74722363700",
        "ob_editorial_address": "г. Белгород, Народный бульвар, 79",
        "ob_top_rubrics": [
            ("/novosti/", "Новости"),
            ("/gorod/", "Город"),
            ("/territoriya/", "Территория"),
            ("/istoriya/", "История"),
        ],
        "ob_extra_rubrics": [
            ("/kultura/", "Культура"),
            ("/obyasnyaem/", "Объясняем"),
            ("/tochka-zreniya/", "Точка зрения"),
            ("/biznes/", "Бизнес"),
            ("/eda/", "Еда"),
            ("/zdorove/", "Здоровье"),
            ("/razvlecheniya/", "Развлечения"),
            ("/rabota/", "Работа"),
            ("/likbez/", "Ликбез"),
            ("/puteshestviya/", "Путешествия"),
        ],
        "ob_special_formats": [
            ("/obyasnyaem/cifra-dnya/", "Цифра дня", "Ключевой показатель региона"),
            ("/istoriya/zemlyak-dnya/", "Земляк дня", "Люди в истории Белгорода"),
            ("/biznes/ofis-dnya/", "Офис дня", "Где и как работают компании"),
            ("/eda/recept-dnya/", "Рецепт дня", "Гастрономия и местные вкусы"),
            ("/obyasnyaem/infografika/", "Инфографика", "Факты и разборы в цифрах"),
            ("/kultura/yazyk-simvolov/", "Язык символов", "Код городской культуры"),
        ],
        "ob_microrubric_strip": [
            ("/istoriya/zemlyak-dnya/", "Земляк дня", "zemlyak-dnya"),
            ("/obyasnyaem/cifra-dnya/", "Цифра дня", "cifra-dnya"),
            ("/puteshestviya/za-tri-morya/", "За три моря", "za-tri-morya"),
            ("/biznes/ofis-dnya/", "Офис дня", "ofis-dnya"),
            ("/eda/recept-dnya/", "Рецепт дня", "recept-dnya"),
            ("/obyasnyaem/infografika/", "Инфографика", "infografika"),
            ("/kultura/horoshie-manery/", "Хорошие манеры", "etiket-dnya"),
            ("/likbez/po-russki/", "По-русски", "po-russki"),
            ("/kultura/yazyk-simvolov/", "Язык символов", "yazyk-simvolov"),
        ],
        "ob_editorial_links": [
            ("/rekomenduem/", "Рекомендуем"),
            ("/chitaemoe/", "Читаемое"),
            ("/avtory/", "Авторы"),
            ("/vse-publikacii/", "Архив"),
            ("/about/", "О проекте"),
            ("/contacts/", "Контакты"),
        ],
        "ob_social_links": [
            ("https://vk.com/open_bel", "ВКонтакте", "fa-vk"),
            ("https://t.me/open_bel", "Telegram", "fa-telegram"),
        ],
    }
