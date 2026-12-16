# fedtail: протоколы и нормализованная модель

Статус: **согласовано 20 окт 2026, выполнено**: этапы 0–6 к 0.18, этап 7 — логика самого
ядра без полей протокола — 23 ноя 2026. Дальше — план, как он был написан, и где что
стоит; как это устроено — в architecture.md.

## Зачем

Сейчас fedtail знает ровно один протокол — Mastodon API, и знает его везде:

| где | как прибито |
|---|---|
| `core/api.py` | REST-клиент Mastodon — это нормально, транспорт изолирован |
| `core/store.py` | в базе лежит сырой JSON сервера (`statuses.data`) |
| ядро (`threads`, `stream`, `counters`, `app`, `health`) | прямые пути `/api/v1…`, поля `reblog`, `in_reply_to_id` |
| фронтенды (13 файлов, ~77 мест) | читают поля Mastodon напрямую: `account`, `spoiler_text`, `reblog`… |
| порядок | `id_after()` и `sort_key()` полагаются на то, что id — snowflake или ULID |

Цель: Mastodon-совместимые сервера становятся **первым протоколом**, а не устройством
программы. Второй протокол (Misskey/Sharkey, Lemmy, Bluesky) добавляется
новым модулем, без правки фронтендов. Заодно на нормализованной модели строится
ростер для QIP-раскладки.

Чего **не** делаем сейчас: не пишем второй протокол. Только убираем Mastodon из всего,
что не адаптер.

**Мерило — словарь ActivityPub**, а не форма JSON Мастодона: `Note` — пост,
`Announce` — буст, `Like`, `Follow`, `Question` — опрос, `Article` — длинный пост,
`Group` — сообщество (Lemmy). Клиентский API любого сервера этой семьи ложится на
модель адаптером. Matrix, комнаты и E2EE не проектируем.

## Три слоя

```
фронтенды (qt, gtk, tui, web, cli, потом flet)
      │   видят только fedtail.model: Post, Account, Thread, Activity…
      ▼
ядро (Core: ленты, прочитанное, подписки на треды, черновики, короткие id, ростер)
      │   зовёт только интерфейс Protocol
      ▼
протоколы: protocols/mastodon (api.py + адаптер)   [потом: misskey, lemmy, bluesky]
```

Правило, как сейчас «ядро не импортирует Qt»: **вне `protocols/` нет ни одного поля
протокола**. Как с ним сейчас: для фронтендов оно выполняется, и это проверяет тест
(`tests/test_layering.py`: grep по `"reblog"`, `"spoiler_text"`, `/api/v1` и т. п. во
`frontends/` и в питоне телефона) — сырых данных они не видят вообще: обмен идёт только по
шине модели, отладочный «показать JSON» берёт данные через ядро.
Для ядра оно тоже выполняется, с 23.11 (этап 7 ниже): база хранит сырой JSON сервера
(решение ниже), а ядро спрашивает его через модуль `raw` протокола — `raw.reply_to(st)`,
`raw.boosted(st)`, `raw.handle(acc)` — и никогда по именам Mastodon; тот же тест считает
эти имена в каждом модуле ядра и не допускает ни одного (строка, где названы собственные
слова fedtail — свой файл, словарь конфига, — помечена `# ours:`).

## Нормализованная модель (`fedtail/model/`)

Датаклассы, неизменяемые; изменение счётчиков — новый объект через `replace()`.

| тип | главные поля | Mastodon API | ActivityPub |
|---|---|---|---|
| `Ref` | `proto`, `profile`, `native_id` | id статуса | `id` объекта (URI) |
| `Account` | `ref`, `handle`, `name`, `avatar`, `bot`, `locked`, `fields`, `url` | account | `Person` / `Service` (бот) / `Group` |
| `Post` | `ref`, `author`, `created`, `text` (HTML-подмножество), `plain`, `warning` (CW), `visibility`, `reply_to`, `thread_root`, `media`, `poll`, `quote`, `counts`, `my` (fav/boost/bookmark), `lang`, `url`, `edited` | status | `Note` / `Article` / `Page` |
| `Share` | `by`, `post`, `created`, `sort` | boost (`reblog`) | `Announce` |
| `Media` | `kind`, `url`, `preview`, `alt`, `size` | attachment | `Image` / `Video` / `Document` |
| `Poll` | `options`, `multiple`, `expires`, `voted` | poll | `Question` |
| `Activity` | `kind` (fav/share/follow/mention/…), `who`, `post`, `when` | notification | `Like` / `Announce` / `Follow` / `Create` с упоминанием |
| `Conversation` | `ref`, `title`, `kind` (лента/тред/список/тег/сообщество), `unread` | — | `OrderedCollection` / `Group` |
| `Capabilities` | набор флагов, см. ниже | по версии сервера и 404 | по протоколу |

Текст: общий язык — **санитизированное HTML-подмножество** (то, что уже понимает
`richtext.py`). Mastodon и ActivityPub отдают HTML, MFM Misskey и фасеты Bluesky
переводятся в HTML адаптером. Фронтенды парсят один формат.

### Порядок и id

`native_id` для ядра непрозрачен. Порядок даёт **протокол**: у `Post` есть `sort`
(строка, сравнимая как текст). Для Mastodon это нынешний `sort_key(created_at, id)`. `id_after()` уходит в адаптер Mastodon.

Короткие id Point-стиля (`#a3f`) остаются в ядре и выдаются на `Ref` — им всё равно,
какой протокол.

## Возможности протокола (`Capabilities`)

Зародыш уже есть: событие `unsupported`, когда сервер отвечает 404. Делаем из этого
явный набор, который протокол объявляет при подключении и уточняет по ходу.

| флаг | Mastodon/GTS | Misskey | Lemmy | Bluesky |
|---|---|---|---|---|
| `share` (буст) | да | да | нет | да |
| `quote` | зависит от сервера | да | нет | да |
| `warning` (CW) | да | да | NSFW-метка | метки |
| `visibility` | 4 уровня | 4+ | только публично | только публично |
| `edit` | да | да | да | нет |
| `poll` | да | да | нет | нет |
| `lists`, `filters`, `followed_tags` | да | частично | сообщества | фиды |
| `threads_tree` | да | да | да | да |
| `markdown_input` | GTS/Akkoma/Pleroma | MFM | да | нет |

Фронтенд прячет кнопки и пункты меню по флагам — так же, как сейчас по `unsupported`.
Это ложится на принцип «каждая фича выключаема».

## Интерфейс протокола (`protocols/base.py`)

Обязательная часть и необязательные расширения (не умеет — не объявляет).

| группа | методы | обязательно |
|---|---|---|
| вход | `login_start`, `login_finish`, `logout`, `me` | да |
| источники | `sources()` → какие ленты есть; `page(source, before/after)` | да |
| треды | `thread(ref)` → предки + потомки | да |
| пост | `get`, `send(draft)`, `delete` | да |
| реакции | `favourite`, `share`, `bookmark`, `vote` | по флагам |
| люди | `account`, `relationship`, `follow`, `mute`, `block`, `followers/following` | да (кроме блоков) |
| уведомления | `activity(page)`, `mark_seen` | да |
| поток | `stream()` → генератор событий протокола | нет (тогда опрос) |
| поиск | `search(q, kind)` | нет |
| расширения | `lists`, `filters`, `tags`, `announcements`, `translate`, `scheduled`, `report`, `markers` | нет |

Кроме клиента, `Protocol` несёт то, что ядру нужно вокруг него: `address` (то, что набрал
человек → URL сервера), `tune` (настройки клиента), `probe`, `counters`, `urls` (публичные
страницы чужих серверов, их берут без токена через `core/remote.py`). Ядро добирается до
всего этого только через `core/proto.py`.

Протокол — **синхронный**, как сейчас `api.py`: ядро само гоняет его в рабочих потоках.
Это сохраняет нынешнюю модель потоков без async-переделки.

## Friendica: тонкий протокол поверх Mastodon (`protocols/friendica/`)

Friendica отдаёт клиентский API Mastodon (`/api/v1`, приложения OAuth, без потока) и добавляет
своё: объект `friendica` у каждого статуса (`title`, `dislikes_count`, `disliked`, `platform`…),
`POST /api/friendica/statuses/{id}/dislike` и `/undislike`, `GET …/disliked_by`, заголовок как
`friendica[title]` и круги, которые есть списки Mastodon (пост в круг — пост, у которого
видимость равна id круга). Второго адаптера в пакете нет: `FriendicaApi` наследует клиент
Mastodon, добавляя три маршрута и заголовок, а адаптер Mastodon читает объект `friendica`
рядом с `pleroma`.

* **Распознавание.** `software_of` знает «friendica» в версии instance («2.8.0 (compatible;
  Friendica 2026.05)»). `Capabilities.software = "friendica"` даёт возможности `dislike`,
  `title`, `circle_visibility` (`OPT_IN`) и убирает то, чего у сервера нет (`KNOWN`: фильтры,
  история правок, тренды, рекомендации, цитаты…); клиент ядро делает при подключении
  (`proto.client_for(software)`), когда capabilities и nodeinfo сказали, что за сервер.
* **Модель.** `Post.title`, `dislikes`, `disliked`, `origin` — программа сервера, откуда пост,
  одним словом в нижнем регистре. Friendica говорит её сама (`friendica.platform`); для остальных
  постов адаптер берёт то, что ядро знает о хосте автора
  (`adapter.post(raw, software=core.origin_word)`): кэш nodeinfo в памяти (`core/software.py`),
  его в фоне наполняет `ask_origins` после круга или ветки — по несколько хостов, если
  позволяют `card.origin_mark` и `feed.server_info`; узнав хост, ядро шлёт `status_updated`.
* **Действия.** `Core.dislike`/`undislike` (`core/dislikes.py`): пост меняется сразу
  (`status_updated`), сервер отвечает, отказ возвращает как было. `who_reacted(…,
  "disliked_by")` — список. Можно ли поставить дизлайк — мой аккаунт на Friendica, а пост из
  Friendica или Hubzilla — решает одна функция `dislikes.can_dislike`, доступная как
  `View.can_dislike`; окна сами ничего не считают. Сервер не Friendica отвечает `NotSupported`.
* **Редактор.** `Core.post(…, title=…, circle=…)`: возможности `title` и `circle_visibility`;
  поля в редакторах придут вместе с интерфейсами.
* **Что показала лабораторная Friendica (2026.05).** `/api/v1/lists` отдаёт и её каналы
  (`channel:foryou`…): это не круги, участников нет — `FriendicaApi.lists` оставляет только
  числовые (вопрос об участниках канала был 404 и валил весь круг запросов о списках).
  Заголовок поста приходит ещё и как `spoiler_text`; адаптер не принимает его за предупреждение.
* **Страница.** `post_json` несёт `title`, `dislikes`, `disliked`, `origin`, `can_dislike`,
  `origin_mark`; `/api/act` принимает `dislike` и `undislike`.

## GtS++: форк GoToSocial с расширениями Friendica и Pleroma (`protocols/gtspp/`)

GtS++ отдаёт Mastodon API GoToSocial и перечисляет, что включил его админ, в
`gtspp_capabilities` (instance v1 и v2; пустой список не отдаётся): `dislikes`,
`friendica_status` (`title` поста), `status_location`, `inline_media_marker`,
`streaming:emoji_reaction`, `notification:gtspp:*`… Чего он не перечисляет — круги,
антенны, события, папки закладок, пузырь, — то узнаётся по 404. `GtsppApi` — клиент
Mastodon с маршрутами дизлайков Friendica (`DislikeRoutes`) и собственными GtS++; адаптер —
мастодоновский.

* **Опознание.** `api.is_gtspp(instance)`: список `gtspp_capabilities` или версия с gtspp
  («gtspp-0.1.0+git-…», «3.5.3+gtspp-…», когда он притворяется Mastodon); nodeinfo говорит
  «gtspp». `Capabilities.extensions` хранит список (запоминается с остальным: `CAPS_KEPT`);
  `base.EXTENSION_OF` сопоставляет возможность и расширение, которое её даёт, и на GtS++ это
  единственный ответ — нет расширения в списке, нет и возможности. То, чего он не объявляет, —
  `OPT_IN` для gtspp и уходит после первого 404 (`_api`).
* **Антенны притворяются списками.** `GtsppApi.lists` добавляет `/api/v1/antennas` как списки
  с id `antenna:<id>` и «📡 » перед названием; маршруты списков отправляют такие id к антеннам
  (`PUT account_ids[]`). Антенна никого не отделяет (`raw.is_antenna`:
  `silence._hidden_authors` её пропускает) и не круг для поста (`View.circles`);
  `servers.antennas` их прячет.
* **Круги** — `/api/v1/circles`, хранятся в `Core.circles`; пост в круг —
  `visibility=circle` + `circle_id` (у Friendica — id круга вместо видимости).
* **События.** У поста есть `event_participation`; адаптер делает из него `Post.event`
  (going / pending / maybe / declined / rejected). `Core.event_answer` → `POST
  /api/v1/gtspp/statuses/:id/join` (`tentative` для «может быть»), `decline`, `leave`; меню ⋯
  предлагает это у поста, похожего на событие (`actions.looks_like_event`: уже отвечен или
  ссылка на `/events/`…) — `servers.event_answers`.
* **Отчёт о доставке** своего поста: `GET /api/v1/statuses/:id/gtspp_delivery_report`,
  приводится `raw.delivery` (неудачные серверы первыми), показывается `links.delivery_shown` —
  `servers.delivery_report`.
* **Подписка на тред.** `subscribe`/`unsubscribe` в фоне зовут ещё `follow_thread`/
  `unfollow_thread` (`servers.thread_follow`), и сервер присылает то, что приходит в тред.
* **Уведомления.** `gtspp:dislike`, `gtspp:friend_request`, `gtspp:emoji_request` приходят,
  только если названы в `types[]`: `activity._server_extra_types` просит те, что сервер
  перечислил (`servers.own_notifications`). На заявку в друзья отвечают из её строки
  (`answer_interaction` → `/api/v1/gtspp/friend_requests/:id/accept|reject`).
* **Реакции вживую.** `emoji_reaction` из потока (`payload.status_id`) зовёт
  `Core.post_changed`: пост запрашивается снова и показывается заново, если счётчики сменились.
* **Текст и картинки.** Вложение с `gtspp_inline: true` — картинка, которую сервер поставил в
  текст: `inline.own_inline` раскладывает пост по его же HTML, без запроса к серверу автора
  (`servers.server_inline_images`).
* **Ещё от Pleroma и Akkoma:** реакции по маршрутам Pleroma, папки закладок (`folder_id`;
  источник `bookmarks:<id>`), лента пузыря (`server_bubble`). `Post.place` модели
  (`location`, `card.place_mark`) и `Account.pronouns` (`gtspp.pronouns`,
  `people.profile_pronouns`) — любого сервера, который их присылает.
* **Пока нет:** черновики на сервере, метки, удаление по времени, статус актора, `default_cw`,
  закрытие ответов по времени, видимости `login`/`self`/`friends_of_friends`/`mutual`,
  групповые личные, заявки на эмодзи из fedtail.

## База (`state.db`): скорость и рост

**Решено:** храним сырые данные протокола + колонку `proto`, нормализуем при чтении.

Скорость: JSON и сейчас разбирается при каждом чтении; сборка датакласса поверх —
микросекунды на пост, в окне сотни постов. Плюс кэш нормализованных объектов по
`status_version`, как кэш лент. Медленнее не станет.

**Рост — реальная проблема уже сейчас, независимо от переделки.** `prune()` чистит
только `items` (3000 на ленту) и `first_seen`, а таблица `statuses` не чистится
никогда: каждый пост, увиденный в ленте, треде или профиле, лежит вечно. Так же растут
`read`, `activity`, `sub_members`. За год активной ленты это сотни мегабайт — гигабайты.

Чинится сборкой мусора (этап 0, до переделки):

| что | правило |
|---|---|
| `statuses` | удалять посты, на которые никто не ссылается: ни `items`, ни `sub_members`, ни `activity`, ни черновик-ответ, ни открытый тред; удалённый пост при надобности перекачивается с сервера |
| `read` | отметки для постов, которых больше нет в базе и которые старше N дней |
| `activity` | держать последние M уведомлений, как ленты |
| `sub_members` | у отписанных и заглохших тредов |
| `aliases` | не трогаем: короткие id стабильны навсегда, строки крошечные |
| файл | `auto_vacuum = INCREMENTAL` и `incremental_vacuum` после чистки, чтобы файл реально худел |

Сколько хранить — флагами в конфиге, по умолчанию разумно, как всё остальное.

## Мультиаккаунт и смешанные протоколы

Уже есть: один профиль — один аккаунт, `accounts.merge` собирает несколько `Core` в одно окно
(`core/merged.py`). Это и есть путь для разных протоколов: **один `Core` = один аккаунт =
один протокол**, окно смешивает. `Ref` несёт `profile`, поэтому объекты разных аккаунтов
не путаются. Ничего нового придумывать не надо.

## Ростер для QIP-раскладки (поверх модели)

`View.roster()` → `[RosterGroup]` из `RosterItem`: ленты, списки, подписанные треды,
личные беседы, взаимные («Люди», `Core.refresh_mutuals` раз в сутки); позже сообщества
Lemmy. Раскладки (`window.layout = single | columns | split`) — забота фронтенда; ростер —
данные модели, одинаковые для всех.

## План работ (пачками, пуш в конце каждой)

| этап | что | как проверяем |
|---|---|---|
| 0 ✓ | сборка мусора в базе + incremental vacuum | тест: база не растёт на прогоне тысяч постов |
| 1 ✓ | `fedtail/model/` + адаптер Mastodon → модель; никто ещё не пользуется | тесты адаптера на `tests/fakes.py` и образцах GTS/Mastodon/Akkoma; `tools/model_check.py` — прогон адаптера по своей базе |
| 2 ✓ | ядро отдаёт фронтендам модель (`core/view.py`: View поверх Core); фронтенды по одному: cli ✓ → tui ✓ → web ✓ (переписан) → qt ✓ | `tests/test_layering.py`: во всём `frontends/` нет полей протокола и базы |
| 3 ✓ | `api.py`, поток, честные счётчики и проверка возможностей уехали в `protocols/mastodon/`; ядро берёт клиента, его ошибки, поток и `Capabilities` из `Protocol` (`protocols/base.py`), а методы клиента, которые оно зовёт, перечислены там же (`CLIENT`). С 29.10 у ядра одна дверь — `core/proto.py`: кроме этого, `Protocol` даёт разбор адреса, настройки клиента, проверку возможностей, счётчики и адреса публичных страниц чужих серверов — ни один модуль ядра больше не импортирует `protocols.mastodon` | `tests/test_protocols.py`: путей `/api/v…` в коде вне `protocols/` нет, ядро зовёт только `CLIENT`, у Mastodon-клиента есть весь `CLIENT`, модули протокола вне `protocols/` импортирует только `core/proto.py` |
| 4 ✓ | `Capabilities` (`protocols/base.py`) — одно место: что сервер сказал о себе, ответы проверки, отказы «такого нет» и известное о софте (`KNOWN`); `Core.supports` спрашивает его, ответы переживают переподключение, последняя проверка действует с запуска; событие `capabilities_changed` — фронтенды прячут кнопки сразу | `tests/test_protocols.py`, `test_social.py`, smoke: «Очистить» уходит, как только сервер отказал |
| 5 ✓ | ростер (`View.roster()` → `RosterGroup` / `RosterItem`) и `window.layout = "split"` на Qt: окно-ростер, окно сообщений со своими вкладками, строка ввода, лица — [layouts.md](layouts.md) | `tests/test_roster.py`, smoke + скриншоты `tools/screenshots.py` |
| 6 ✓ | темы в духе QIP, Psi+ и Агента; тема задаёт и вид раскладки (`shape.faces`, `roster_rows`, `tab_rows`, `icons`) | `tests/test_themes.py`, `test_icons.py`, скриншоты |
| 7 ✓ | логика ядра без полей протокола. Как (решено 23.11): база хранит то, что дал сервер, а ядро спрашивает это через модуль `raw` протокола — `raw.reply_to(st)`, `raw.boosted(st)`, `raw.handle(acc)` (`protocols/mastodon/raw.py`, через одну дверь `core/proto.py`) — вместо имён Mastodon; другой протокол приносит те же функции над своими объектами. То, что ядро само строит в форме сервера (запись RSS, строка, которую оно говорит себе), и обратный путь модели (`adapter.account_out`, `post_out`, `shape`) — тоже протокола. То, что у любого протокола называется одинаково (id, аккаунт, текст, кому видно, когда), ядро читает как есть | `tests/test_layering.py` `CoreRawTest`: ни один модуль ядра не называет поле протокола |

Этапы 0–4 пользователь не должен заметить вообще: поведение то же, CHANGELOG пишет
«внутренняя переделка». Каждый этап отдельно выпускается как dev-сборка, ты гоняешь
с подробными логами.

## Решения

| вопрос | решение |
|---|---|
| хранение | сырой JSON + `proto`, нормализация при чтении; рост лечим сборкой мусора |
| сырые данные во фронтендах | нет, только шина модели |
| название слоя | `protocols/` |
| мерило | словарь ActivityPub; Matrix не проектируем |
