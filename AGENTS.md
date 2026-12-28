# AGENTS.md — Регламент разработки и ИИ-вебмастера медиапортала «Открытый Белгород» (`ob-infolabs-site`)

Открытый референсный демонстрационный портал (`BSD-3-Clause`) городского сетевого издания **«Открытый Белгород»** (`ob.infolabs.ru`), работающий на стеке **Django 6.1 + [`django-edw 0.2.0`](https://github.com/infolabs/django-edw) + [`edw-publisher 0.5.0`](https://github.com/infolabs/edw-publisher) + PostgreSQL 16 + Redis 8 + Bootstrap 5.3**.

---

## 1. Регламент управления редакционным контентом через MCP (`edw-publisher` + `edw-mcp`)

При подготовке и редактировании новостей, репортажей, карточек спецформатов, рубрик, профилей авторов или опросов через MCP-сервер (`edw_mcp.server` + `edw_publisher.mcp_ext`):

1. **Проверка политики публикации и дизайн-системы на старте**:
   - Вызовите `publisher_get_mcp_policy` для проверки активного режима (`draft_only` по умолчанию) и статуса воркера `Laya-EDW-S1`.
   - Вызовите `publisher_get_design_system` для получения каталога всех **24 типизированных блоков `ContentBlock`** и токенов темы `openbelgorod-editorial-bs5`.
   - Для поиска фактов, героев прошлых публикаций и внутренней перелинковки используйте гибридный поиск **`publisher_knowledge_search`** (`FTS + Qwen3-Embedding-0.6B ONNX`).
2. **Точечное редактирование блоков**:
   - На существующих статьях, страницах и профилях авторов используйте `publisher_patch_block`, `publisher_insert_block`, `publisher_move_block` и `publisher_delete_block`.
   - Не передавайте массив `blocks` в `publisher_upsert_page` или `publisher_upsert_publication`, если меняете только заголовок, лид, `geo_summary`, `key_facts` или термины `term_ids`, чтобы не затереть встроенные витрины `datamart_embed`.
3. **Типизированные блоки вместо ручной HTML-вёрстки в `rich_text`**:
   - Иллюстрации и фоторепортажи оформляйте блоками `figure` (обязательно заполняя осмысленный `alt` и `caption`) и `gallery`;
   - Сюжетные врезки связанных статей оформляйте блоком `related_incut`, цитаты экспертов и героев — `expert_quote` или `official_comment`, ключевые показатели («Цифра дня») — `metrics_kpi` или `callout`, сравнительные данные — `comparison_table` (автоматически оборачивается в `.table-responsive` Bootstrap 5.3), читательские голосования — `poll_embed`, редакционную форму — `form_embed` (`form_slug: "editorial-feedback"`).
4. **Таксономия EDW (`Term`) и витрины издания (`DataMart`)**:
   - Всегда уточняйте актуальные `term_id` через `edw_search_terms` или `edw_datamart_map`:
     - **`publication-subject`** — основные тематические рубрики (`gorod`, `territoriya`, `istoriya`, `culture`, `obyasnyaem`, `tochka-zreniya`, `eda`, `biznes`, `zdorove`, `razvlecheniya`, `rabota`, `likbez`, `puteshestviya`);
     - **`microrubric`** — ежедневные спецформаты (`cifra-dnya`, `zemlyak-dnya`, `ofis-dnya`, `recept-dnya`, `infografika`, `etiket-dnya`, `po-russki`, `rekrut-privet`, `za-tri-morya`, `yazyk-simvolov`);
     - **`publication-genre`** и **`region`** (`belgorodskaya-oblast`, `terra-incognita`).
   - Ключевые витрины главной полосы и разделов: `glavnoe` (`#69`), `novosti` (`#32`), `luchshee` (`#67`), `chitaemoe` (`#33`), `rekomenduem` (`#34`), `tochka-zreniya` (`#70`), `cifra-dnya` (`#58`), `zemlyak-dnya` (`#57`), `ofis-dnya` (`#74`), `recept-dnya` (`#72`), `avtory` (`#53`), `lenta` (`#9`), `vse-pkblikacii` (`#35`).
5. **Контроль качества перед передачей на выпуск**:
   - Запускайте `publisher_preflight_check` (`errors = []`, заполненные `geo_summary` и `alt` у иллюстраций) и `publisher_visual_snapshot` (Desktop `1440×900` и Mobile `430×932`, отсутствие горизонтального скролла).
   - В режиме `draft_only` передавайте главному редактору ссылку предпросмотра `/preview/<token>/` или карточку выпуска `/editorial/review/<token>/`.

---

## 2. Инварианты кода и инфраструктуры репозитория

- **Демо-режим индексации (`noindex`)**: `ob.infolabs.ru` является публичным демо-стендом платформы, поэтому `EDW_PUBLISHER_ALLOW_INDEX` по умолчанию равен `False` (`Disallow: /` в `/robots.txt` и заголовок `X-Robots-Tag: noindex, nofollow, noarchive`). Не включайте поисковую индексацию демо-стенда без явного указания владельца проекта.
- **Доступность ГОСТ Р 52872**: все стили в `openbelgorod/static/openbelgorod/ob-editorial.css` опираются на относительные единицы `rem` и CSS-переменные `--ob-*` / `--bs-*` для корректной работы масштабов `data-ob-scale="85|100|125|150"`, контрастных схем `data-ob-theme="bw|wb|blue"` и режима `data-ob-calm="1"` (`ob_a11y` cookie).
- **Исторические маршруты и Zero-Secrets**: сохраняйте `LegacyRedirect` (`RedirectNode`), редиректы `www → apex` и алиас `/kultura/vystavki/ → /kultura/vysyavki/` в `openbelgorod/middleware.py`. Никогда не коммитьте в Git дампы `dev/`, локальные медиафайлы `media/`, секреты `.env` и персональные данные.
