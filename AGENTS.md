# AGENTS.md — Регламент разработки и ИИ-вебмастера медиапортала «Открытый Белгород» (`ob-infolabs-site`)

Открытый референсный демонстрационный портал (`BSD-3-Clause`) городского сетевого издания **«Открытый Белгород»** (https://ob.infolabs.ru/), работающий на стеке **Django 6.1 + [`django-edw 0.2.0`](https://github.com/infolabs/django-edw) + [`edw-publisher 0.5.0`](https://github.com/infolabs/edw-publisher) + PostgreSQL 16 + Redis 8 + Bootstrap 5.3**.

> **Статус проекта:** портал является публичным референсным демо-стендом издательской платформы `edw-publisher` на архиве материалов 2018–2022 гг., а не действующим средством массовой информации. На страницах `/contacts/` и `/about/` размещены явные дисклеймеры демо-стенда (`callout` `warning`), которые необходимо сохранять при любых редакционных правках.

---

## 1. Регламент управления редакционным контентом через MCP (`mcp__openbelgorod__*`)

При подготовке и редактировании новостей, репортажей, карточек спецформатов, рубрик, профилей авторов, навигации или опросов через MCP-сервер (`mcp__openbelgorod__*` / `edw_mcp.server` с расширением `edw_publisher.mcp_ext`):

1. **Проверка политики публикации и дизайн-системы на старте**:
   - Загрузите навык `edw-webmaster` и вызовите `publisher_get_mcp_policy` для проверки активного режима (`draft_only` или `allow_publish`), ролевого профиля (`webmaster` = 40 инструментов, `full` = 48 инструментов: `14 edw_*` + `34 publisher_*`) и статуса локального ONNX pull-воркера `System-One` (`Laya-EDW-S1`, модель `s1-v0.6.0`).
   - Вызовите `publisher_get_design_system` (или прочитайте ресурс `publisher://design-system/catalog`) для получения каталога всех **24 типизированных блоков `ContentBlock`** и CSS-токенов газетной темы `openbelgorod-editorial-bs5`.
   - Для поиска фактов, героев прошлых публикаций и внутренней перелинковки всегда начинайте с гибридного RAG-поиска **`publisher_knowledge_search`** (`FTS + Qwen3-Embedding-0.6B ONNX + RRF`, покрывает все `6 129` фрагментов архива) вместо чтения страниц подряд.
2. **Точечное редактирование блоков вместо перезаписи массивов**:
   - На существующих статьях, страницах и профилях авторов **всегда** используйте `publisher_patch_block`, `publisher_insert_block`, `publisher_move_block` и `publisher_delete_block`.
   - Никогда не передавайте массив `blocks` в `publisher_upsert_page`, `publisher_upsert_publication` или `publisher_upsert_person`, если меняете только метаданные (`title`, `subtitle`, `lead`, `geo_summary`, `key_facts`, `photo_file_id`, `term_ids`), чтобы не затереть встроенные витрины `datamart_embed`.
3. **Типизированные блоки вместо ручной HTML-вёрстки в `rich_text`**:
   - Не верстайте вручную сетки колонок, таблицы, карточки, таймлайны и фотогалереи внутри `rich_text`.
   - Иллюстрации и фоторепортажи оформляйте блоками `figure` (обязательно заполняя осмысленный `alt` и `caption`) и `gallery` (с поддержкой портретных/квадратных кадров и лайтбокса);
   - Сюжетные врезки связанных статей оформляйте блоком `related_incut`, цитаты экспертов и героев — `expert_quote` или `official_comment`, ключевые показатели («Цифра дня») — `metrics_kpi` или `callout`, сравнительные данные — `comparison_table` (автоматически оборачивается в `.table-responsive` Bootstrap 5.3), читательские голосования — `poll_embed`, редакционную форму — `form_embed` (`form_slug: "editorial-feedback"`).
4. **Конвенция двойных обложек статей и медиагигиена**:
   - Ищите существующие файлы в `django-filer` через `publisher_search_media`; новые фото загружайте через `publisher_attach_media` (для портретов авторов передавайте фокус лица `focal_x=0.5`, `focal_y=0.28..0.36`).
   - В публикациях с двумя вариантами обложки соблюдайте порядок вложений `EntityImage`:
     - `order=0, key=""` — чистая горизонтальная фотография (`16:10` / `3:2`) для карточек витрин, главной полосы и OpenGraph;
     - `order=1, key="hero_thumb"` — квадратная (`1:1`) или кадрированная иллюстрация для правой виньетки `.ob-hero-vignette` в шапке самой статьи (с интерактивным 3D-наклоном и эмоциональным медальоном `.ob-emo-medallion`).
5. **Таксономия EDW (`Term`) и витрины издания (`DataMart` — 52 витрины)**:
   - Всегда уточняйте актуальные `term_id` через `edw_search_terms` или `edw_datamart_map` — никогда не угадывайте числовые ID:
     - **`publication-subject`** (`OR`) — основные тематические рубрики (`gorod`, `territoriya`, `istoriya`, `culture`, `obyasnyaem`, `tochka-zreniya`, `eda`, `biznes`, `zdorove`, `razvlecheniya`, `rabota`, `likbez`, `puteshestviya`) и подрубрики (`level >= 2`);
     - **`microrubric`** (`OR`) — ежедневные спецформаты (`cifra-dnya`, `zemlyak-dnya`, `ofis-dnya`, `recept-dnya`, `infografika`, `etiket-dnya`, `po-russki`, `rekrut-privet`, `za-tri-morya`, `yazyk-simvolov`);
     - **`publication-genre/zhanr`** (`XOR` — строго один жанр на публикацию, `Term #199`): `news` («Новость», `#176`), `article` («Статья», `#278`), `longrid` («Лонгрид», `#255`), `razbor` («Разбор», `#256`), `fotoreportazh` («Фоторепортаж», `#257`), `interview` («Интервью», `#285`), `infografika` («Инфографика», `#201`), `kartochki` («Карточки», `#292`). Жанр выводится синим риббоном поверх миниатюры и автоматически скрывается из текстовых бейджей мета-строки;
     - **`emocionalnaya-okraska`** — эмоциональная иконка материала (`Умничает`, `Радостный`, `Веселый`, `Грустный`, `Удивлен`, `В ярости`, `Страшно`, `Задумчивый`, `Разводит руками`). Техническое значение `default` («Стандартная», `#259`) скрыто из публичных тегов и риббонов;
     - **`region`** (`belgorodskaya-oblast`, `terra-incognita`);
     - **Авторы (`Person`, `/avtory/`, витрина `avtory` `#53`)**: публичным авторам назначаются роль в ветке `entity/person/*` (`Главный редактор`, `Редактор`, `Журналист`) и реальные тематические рубрики `publication-subject/*` (`level >= 1`). Не привязывайте к `Person` корневые узлы `level=0` (`Категория`, `Тематика`) или служебные макеты `view-layout/*`; сервисные профили (`is_service_agent=True`) и `Редакция` (`is_anonymous=True`) в публичный каталог `/avtory/` не выводятся.
   - Ключевые витрины главной полосы и разделов: `glavnoe` (`#69`), `novosti` (`#32`), `luchshee` (`#67`), `chitaemoe` (`#33`), `rekomenduem` (`#34`), `tochka-zreniya` (`#70`), `cifra-dnya` (`#58`), `zemlyak-dnya` (`#57`), `ofis-dnya` (`#74`), `recept-dnya` (`#72`), `avtory` (`#53`), `lenta` (`#9`), `vse-pkblikacii` (`#35`).
6. **Контроль качества, Zero-PII и приёмка в 1 клик (`draft_only`)**:
   - Запускайте `publisher_preflight_check` (`errors = []`, заполненные `geo_summary`, `key_facts` и `alt` у иллюстраций) и `publisher_visual_snapshot` (Desktop `1440×900` и Mobile `430×932`, `horizontal_overflow: false`).
   - Проверяйте `public_reachability`: в режиме `draft_only` передавайте редактору ссылку предпросмотра `/preview/<token>/` и карточку утверждения в 1 клик `/editorial/review/<token>/` (`publisher_manage_approvals`).
   - Не запрашивайте сырые обращения читателей из `FormSubmission` (Zero-PII); для проверки антиспама и маршрутизации формы `editorial-feedback` используйте `publisher_manage_form(action="simulate")`.

---

## 2. Инварианты кода и инфраструктуры репозитория

- **Демо-режим индексации (`noindex`)**: https://ob.infolabs.ru/ является публичным демо-стендом платформы, поэтому `EDW_PUBLISHER_ALLOW_INDEX` по умолчанию равен `False` (`Disallow: /` в `/robots.txt` и заголовок `X-Robots-Tag: noindex, nofollow, noarchive`). Не включайте поисковую индексацию демо-стенда без явного указания владельца проекта.
- **Доступность ГОСТ Р 52872**: все стили в `openbelgorod/static/openbelgorod/ob-editorial.css` и интерактивы в `site.js` обязаны поддерживать масштабирование шрифта `data-ob-scale="85|100|125|150"`, контрастные схемы `data-ob-theme="bw|wb|blue"` и режим **«Без иллюстраций»** (`html[data-ob-calm="1"]` — скрывает иллюстрации статей, миниатюры витрин `.ex-media-stage` / `.wrap-list-item__image`, фото-риббоны, галереи `.blk-gallery` и отключает 3D-наклон карточек).
- **Исторические маршруты и Zero-Secrets**: сохраняйте `LegacyRedirect` (`RedirectNode`) и алиас `/kultura/vystavki/ → /kultura/vysyavki/` в `openbelgorod/middleware.py`. Никогда не коммитьте в Git дампы `dev/`, локальные медиафайлы `media/`, секреты `.env`, внутренние IP-адреса и персональные данные.
