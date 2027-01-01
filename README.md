# ob-infolabs-site — Открытый референсный медиапортал «Открытый Белгород» (`django-edw` + `edw-publisher`)

Открытый референсный демонстрационный портал городского сетевого СМИ **«Открытый Белгород»** (https://ob.infolabs.ru/), построенный на базе семантического хранилища **[`django-edw 0.2.0`](https://github.com/infolabs/django-edw)** и издательского GEO/MCP-движка **[`edw-publisher 0.5.0`](https://github.com/infolabs/edw-publisher)** (лицензия **`BSD-3-Clause`**).

Проект демонстрирует эталонную миграцию региональной интернет-газеты со старого монолита **Alder EDW `3.1.1`** (`MySQL 5.7` + `django-fluent-pages` + `django-fluent-contents` + `page_builder`) на современный открытый стек **Python 3.12 / Django 6.1 / PostgreSQL 16 / Redis 8 / Bootstrap 5.3** с сохранением всех исторических URL, фасетных витрин, авторских связей и управлением публикациями через диалоговый ИИ-редактор (`Conversational Page Studio` по протоколу MCP).

## Ключевые архитектурные особенности

1. **Газетно-журнальная дизайн-система на базе `Bootstrap 5.3.3` (`MIT`) + `CSS Grid` (`BSD-3-Clause`)**:
   - нативная совместимость со всеми **24 типизированными блоками `edw-publisher`** (`feature_cards`, `comparison_table`, `step_timeline`, `related_incut`, `figure`, `gallery`, `poll_embed`, `form_embed`, `datamart_embed`) и реактивными витринами `django-edw` без Node.js-сборки темы (`Zero-Build` поверх стандартного `collectstatic`);
   - локальные свободные шрифты **`PT Serif`** и **`Golos Text`** (`OFL-1.1`, `.woff2` без обращений к внешним CDN), адаптивная векторная айдентика «Открытого Белгорода» и маркировка СМИ `12+`;
   - многоколоночная главная полоса интернет-газеты (`layouts/home.html`): главный разворот номера, оперативная колонка «Картина дня · Новости», полоса ежедневных спецформатов (**«Цифра дня»**, **«Земляк дня»**, **«Офис дня»**, **«Рецепт дня»**), аналитика, колонка **«Точка зрения»**, рейтинг **«Самое читаемое»** и блок авторов редакции;
   - встроенная панель **доступности по ГОСТ Р 52872**: масштаб шрифта `85 % / 100 % / 125 % / 150 %`, цветовые схемы (`Газетная`, `Ч/Б`, `Инверсная`, `Голубая`), текстовый режим **«Без иллюстраций»** и долгоживущее сохранение настроек в cookie `ob_a11y`.
2. **Семантическое ядро `django-edw` и 52 динамические витрины СМИ (`DataMart`)**:
   - многомерная тематическая таксономия из **203 терминов** (`publication-subject`, `microrubric`, `publication-genre`, `region`, темпоральные оси `added-year` / `added-month` / `added-day` и структурные признаки формы `content-shape/*`);
   - двухуровневый рубрикатор из **39 разделов** (`/novosti/`, `/gorod/`, `/territoriya/`, `/istoriya/`, `/kultura/`, `/obyasnyaem/`, `/tochka-zreniya/`, `/biznes/`, `/eda/`, `/zdorove/`, `/razvlecheniya/`, `/rabota/`, `/likbez/`, `/puteshestviya/` и тематические подрубрики);
   - полиморфная нормализация всех **5 режимов сортировки Alder** (`-publication__published_at`, `-publication__pinned,-publication__published_at`, `-publication__statistic,-publication__published_at`, `publication__published_at`, `person__name`) как в клиентском REST API, так и в серверном SSR-снимке `.dm-snapshot` для GEO и поисковых роботов.
3. **Идемпотентный ETL-конвейер `import_ob_alder` и 100 % сохранность исторических ссылок**:
   - перенос `965` публикаций (`913` открытых материалов с точным совпадением канонических URL `sitemap.xml` + `52` редакционных черновика/архивных записи), `13` профилей авторов и редакции, `6 124` элементов медиатеки `django-filer`, встроенных сюжетных врезок (`alder_block_subjects` → `related_incut`), контекстных ссылок `HotTag` и `RawHTMLItem`-вставок;
   - автоматическая нормализация всех **44 исторических редиректов `RedirectNode`** (`/top/*`, `/extra/*`, `/sidebar/*`, `/footer/*` → `BaseLegacyRedirect` `301`) и поддержка обоих вариантов написания исторического раздела выставок (`/kultura/vystavki/` → `/kultura/vysyavki/`).
4. **Локальный ИИ-контур `edw.ai` (`Laya-EDW-S1`) и гибридный смысловой поиск (`⌘K` / `/search/`)**:
   - интеграция с локальным ONNX-классификатором [`EagerBeager/laya-edw-s1`](https://huggingface.co/EagerBeager/laya-edw-s1) для авторазметки рубрик и `S1`-антиспама редакционной формы обратной связи (`/contacts/`, защита `WebCrypto SHA-256 Micro-PoW` + политика 152-ФЗ `/personal-data/`);
   - гибридный RAG-поиск (`PostgreSQL FTS + Qwen3-Embedding-0.6B ONNX`) по всему редакционному архиву;
   - централизованный брендинг издания в `SiteSettings` (`{% site_branding %}`, векторные логотипы, `favicon`, вотермарка) и автогенерация брендированных Open Graph карточек `1200×630` (`photo_overlay` с совместимостью пресетов Alder `NV1` / `NV2` / `BP1`) для всех публикаций и 39 опорных рубричных страниц (`Page`, с центрированной `1:1` композицией на главной `/`);
   - потоковая Zero-Base64 загрузка фото, документов (`PDF`/`DOCX`/`XLSX`/`PPTX`) и видеороликов до `50 МБ` через `publisher_attach_media(source_path=...)` (`EDW_MCP_UPLOAD_ROOTS`, `client_max_body_size 60m`, дедупликация по `client_sha256`) и криптографический превью-доступ к вложениям черновиков без сессии `/admin/` через подписанную `HttpOnly` cookie `edw_preview_access` в `openbelgorod/media_gate.py` (`Cache-Control: private, no-store`);
   - режим демо-стенда по умолчанию (`EDW_PUBLISHER_ALLOW_INDEX=False` → `X-Robots-Tag: noindex, nofollow, noarchive` и `Disallow: /` в `/robots.txt`), исключающий дублирование демонстрационного архива в поисковых системах.
5. **Контур мониторинга и исполняемой редакционной политики `edw-intelligence` (RnD Итерация 1 Regional Media OS)**:
   - подключён платформенный модуль **`edw-intelligence`** (`/api/intelligence/mcp/` и MCP-расширение `edw_intelligence.mcp_ext` — 8 инструментов `intel_*`);
   - версионируемая булева редакционная политика `EditorialPolicy` («глянец о культуре, истории и городской среде») на трёхзонном каскаде **`Laya S1` → `Qwen 3.8 27B`** (с поддержкой переключения через `INTEL_LLM_*` на любой OpenAI-compatible API вроде `DeepSeek` или `GigaChat`): автоматический отсев ЧП, ДТП, криминала, телепрограммы и рекламы (`erid`), арбитраж спорной «серой зоны» с записью эталонов в `AIDecisionTrace` и выпуск адаптированных статей со скачиванием иллюстраций в `django-filer` и обязательным шлюзом ссылки на первоисточник.

## Структура репозитория

- `ob_site/` — настройки Django 6.1, конфигурация `EDW_REST`, `EDW_AI`, `EDW_PUBLISHER` и корневые маршруты.
- `openbelgorod/` — приложение медиапортала (`EDW_APP_LABEL = "openbelgorod"`):
  - `models/` — материализованные модели связей, таксономии (`Term`, `DataMart`, `Entity`) и контента (`Page`, `Publication`, `Person`, `ContentBlock`, `LayoutTemplate`, `FormDefinition`, `Poll`, `KnowledgeChunk`, `LegacyRedirect`, `AIJob`);
  - `templates/` и `static/openbelgorod/` — газетные макеты, таблица стилей `ob-editorial.css` поверх `Bootstrap 5.3.3`, контроллер `site.js`, локальные шрифты `PT Serif` / `Golos Text` и векторные логотипы;
  - `management/commands/import_ob_alder.py` — идемпотентный перенос архива Alder `3.1.1` в PostgreSQL 16;
  - `middleware.py`, `media_gate.py`, `policy.py` — канонические `301`-редиректы, защита от индексации демо-стенда, шлюз `X-Accel-Redirect` для `django-filer` и политика записи `PublisherEdwWriteBackend`;
  - `tests/` — интеграционные автотесты портала, редиректов, режимов сортировки витрин и функций ETL (`pytest`).
- `Dockerfile.ope` и `deploy/ope/` — многостадийная сборка фронтенда `django-edw` + Python 3.12 (с опциональной офлайн-установкой нативного Rust/PyO3-ускорителя `edw_accel 0.3.0` из `django-edw/rust/edw-core-rs/dist/` для `TermICIndex` `<yandex:related>`, резидентного `Float16VectorIndex` RAG-поиска и однопроходной Aho-Corasick автоперелинковки `SurfaceAutolinker` по всему архиву издания) и конфигурация `docker-compose.yml` / `nginx` для продакшен-контура `infolabs-ope`.

## Быстрый старт и проверка качества

```bash
uv venv && source .venv/bin/activate
uv pip install -r requirements.txt --group dev

python manage.py migrate
# При наличии локального среза архива в dev/legacy/alder_ob_bundle.json.gz:
python manage.py import_ob_alder

# Статический анализ (Astral Ruff + ty) и автотесты:
uvx ruff check --no-cache .
uvx ty check
pytest
```

## Лицензия

Программный код портала и дизайн-системы распространяется под открытой лицензией **[BSD-3-Clause](LICENSE.txt)**. Архивные редакционные материалы и товарные знаки сетевого издания «Открытый Белгород» принадлежат правообладателям и используются в демонстрационных целях.
