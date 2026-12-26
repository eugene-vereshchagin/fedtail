# fedtail: protocols and a normalized model

Status: **agreed on 20 Oct 2026, carried out**: stages 0–6 by 0.18, stage 7 — the core's
own logic off the protocol's fields — on 23 Nov 2026. What follows is the plan as it was
written, with where each thing stands; how it is built is in architecture.md.

## Why

Right now fedtail knows exactly one protocol — the Mastodon API — and knows it everywhere:

| where | how it's nailed down |
|---|---|
| `core/api.py` | the Mastodon REST client — that's fine, the transport is isolated |
| `core/store.py` | the database holds the server's raw JSON (`statuses.data`) |
| the core (`threads`, `stream`, `counters`, `app`, `health`) | direct `/api/v1…` paths, the fields `reblog`, `in_reply_to_id` |
| frontends (13 files, ~77 places) | read Mastodon's fields directly: `account`, `spoiler_text`, `reblog`… |
| order | `id_after()` and `sort_key()` rely on ids being snowflakes or ULIDs |

The goal: Mastodon-compatible servers become **the first protocol**, not the shape of the
program. A second protocol (Misskey/Sharkey, Lemmy, Bluesky) is added as a new module,
without touching the frontends. On the way, the roster for the QIP layout is built on the
normalized model.

What we **don't** do now: we don't write a second protocol. We only take Mastodon out of
everything that isn't the adapter.

**The yardstick is ActivityPub's vocabulary**, not the shape of Mastodon's JSON: `Note` — a
post, `Announce` — a boost, `Like`, `Follow`, `Question` — a poll, `Article` — a long post,
`Group` — a community (Lemmy). Any server of this family has a client API an adapter can lay
onto the model. Matrix, rooms and E2EE are not designed for.

## Three layers

```
frontends (qt, gtk, tui, web, cli, later flet)
      │   see only fedtail.model: Post, Account, Thread, Activity…
      ▼
core (Core: lanes, read marks, thread subscriptions, drafts, short ids, roster)
      │   calls only the Protocol interface
      ▼
protocols: protocols/mastodon (api.py + adapter)   [later: misskey, lemmy, bluesky]
```

The rule, like today's "the core doesn't import Qt": **outside `protocols/` there isn't a
single protocol field**. Where it stands: for the frontends it holds and a test checks it
(`tests/test_layering.py`: a grep for `"reblog"`, `"spoiler_text"`, `/api/v1` and the like in
`frontends/` and the phone's Python) — they don't see raw data at all: the exchange goes
only over the model's bus, and the debugging "show the JSON" gets the data through the core.
For the core it holds too, since 23.11 (stage 7 below): the store keeps the server's raw
JSON (the decision below), and the core asks it through the protocol's `raw` module —
`raw.reply_to(st)`, `raw.boosted(st)`, `raw.handle(acc)` — never by Mastodon's names; the
same test counts those names in every module of the core and allows none (a line that
names fedtail's own words — a file of its own, the config's vocabulary — is marked
`# ours:`).

## The normalized model (`fedtail/model/`)

Dataclasses, immutable; a change of counters is a new object through `replace()`.

| type | main fields | Mastodon API | ActivityPub |
|---|---|---|---|
| `Ref` | `proto`, `profile`, `native_id` | the status id | the object's `id` (a URI) |
| `Account` | `ref`, `handle`, `name`, `avatar`, `bot`, `locked`, `fields`, `url` | account | `Person` / `Service` (a bot) / `Group` |
| `Post` | `ref`, `author`, `created`, `text` (an HTML subset), `plain`, `warning` (CW), `visibility`, `reply_to`, `thread_root`, `media`, `poll`, `quote`, `counts`, `my` (fav/boost/bookmark), `lang`, `url`, `edited` | status | `Note` / `Article` / `Page` |
| `Share` | `by`, `post`, `created`, `sort` | boost (`reblog`) | `Announce` |
| `Media` | `kind`, `url`, `preview`, `alt`, `size` | attachment | `Image` / `Video` / `Document` |
| `Poll` | `options`, `multiple`, `expires`, `voted` | poll | `Question` |
| `Activity` | `kind` (fav/share/follow/mention/…), `who`, `post`, `when` | notification | `Like` / `Announce` / `Follow` / `Create` with a mention |
| `Conversation` | `ref`, `title`, `kind` (lane/thread/list/tag/community), `unread` | — | `OrderedCollection` / `Group` |
| `Capabilities` | a set of flags, see below | from the server's version and 404s | by protocol |

Text: the common language is **a sanitized HTML subset** (what `richtext.py` already
understands). Mastodon and ActivityPub give HTML; Misskey's MFM and Bluesky's facets are
turned into HTML by the adapter. Frontends parse one format.

### Order and ids

`native_id` is opaque to the core. **The protocol** gives the order: a `Post` has `sort`
(a string, compared as text). For Mastodon it's today's `sort_key(created_at, id)`. `id_after()` moves into the Mastodon adapter.

Point-style short ids (`#a3f`) stay in the core and are given to a `Ref` — they don't care
which protocol it is.

## The protocol's capabilities (`Capabilities`)

The seed is already there: the `unsupported` event, when the server answers 404. We make an
explicit set out of it, which the protocol declares on connecting and refines as it goes.

| flag | Mastodon/GTS | Misskey | Lemmy | Bluesky |
|---|---|---|---|---|
| `share` (boost) | yes | yes | no | yes |
| `quote` | depends on the server | yes | no | yes |
| `warning` (CW) | yes | yes | an NSFW mark | labels |
| `visibility` | 4 levels | 4+ | public only | public only |
| `edit` | yes | yes | yes | no |
| `poll` | yes | yes | no | no |
| `lists`, `filters`, `followed_tags` | yes | partly | communities | feeds |
| `threads_tree` | yes | yes | yes | yes |
| `markdown_input` | GTS/Akkoma/Pleroma | MFM | yes | no |

A frontend hides buttons and menu items by the flags — just as it does now by `unsupported`.
That fits the principle "every feature can be switched off".

## The protocol interface (`protocols/base.py`)

A mandatory part and optional extensions (can't do it — doesn't declare it).

| group | methods | mandatory |
|---|---|---|
| login | `login_start`, `login_finish`, `logout`, `me` | yes |
| sources | `sources()` → which lanes there are; `page(source, before/after)` | yes |
| threads | `thread(ref)` → ancestors + descendants | yes |
| post | `get`, `send(draft)`, `delete` | yes |
| reactions | `favourite`, `share`, `bookmark`, `vote` | by flags |
| people | `account`, `relationship`, `follow`, `mute`, `block`, `followers/following` | yes (except blocks) |
| notifications | `activity(page)`, `mark_seen` | yes |
| stream | `stream()` → a generator of the protocol's events | no (then polling) |
| search | `search(q, kind)` | no |
| extensions | `lists`, `filters`, `tags`, `announcements`, `translate`, `scheduled`, `report`, `markers` | no |

Besides the client, a `Protocol` carries what the core needs around it: `address` (what a
person typed → the server's URL), `tune` (the client's settings), `probe`, `counters`, `urls`
(other servers' public pages, fetched without a token through `core/remote.py`). The core
reaches all of it through `core/proto.py` alone.

The protocol is **synchronous**, as `api.py` is now: the core runs it in worker threads itself.
That keeps today's threading model without an async rewrite.

## Friendica: a thin protocol on top of Mastodon's (`protocols/friendica/`)

Friendica serves the Mastodon client API (`/api/v1`, OAuth apps, no streaming) and adds its
own: a `friendica` object on every status (`title`, `dislikes_count`, `disliked`, `platform`…),
`POST /api/friendica/statuses/{id}/dislike` and `/undislike`, `GET …/disliked_by`, a title
sent as `friendica[title]`, and circles that are Mastodon lists (a post to a circle is a post
whose visibility is the circle's id). The package has no second adapter: `FriendicaApi`
subclasses the Mastodon client with the three routes and the title, and the Mastodon adapter
reads the `friendica` object next to `pleroma`'s.

* **Detection.** `software_of` knows "friendica" in the instance version ("2.8.0 (compatible;
  Friendica 2026.05)"). `Capabilities.software = "friendica"` gives the features `dislike`,
  `title`, `circle_visibility` (`OPT_IN`) and takes away what the server hasn't (`KNOWN`:
  filters, edit history, trends, endorsements, quotes…); the core makes the client at
  connect time (`proto.client_for(software)`) after the capabilities and nodeinfo say who the
  server is.
* **Model.** `Post.title`, `dislikes`, `disliked`, `origin` — the software of the server the
  post comes from, one lower-case word. Friendica says it (`friendica.platform`); for any other
  post the adapter maps it from what the core knows of the author's host
  (`adapter.post(raw, software=core.origin_word)`): the nodeinfo cache in memory
  (`core/software.py`), filled in the background — `ask_origins` after a round or a thread,
  a few hosts at a time, `card.origin_mark`/`feed.server_info` permitting — and `status_updated`
  says the posts again once a host is learned.
* **Actions.** `Core.dislike`/`undislike` (`core/dislikes.py`): the post is changed at once
  (`status_updated`), the server answers, a refusal puts it back. `who_reacted(…,
  "disliked_by")` is the list. Whether a post may be disliked — my account on Friendica and
  the post from Friendica or Hubzilla — is one function, `dislikes.can_dislike`, reached
  through `View.can_dislike`; the interfaces never work it out. A server that isn't Friendica
  answers `NotSupported`.
* **Compose.** `Core.post(…, title=…, circle=…)`: the capabilities `title` and
  `circle_visibility`; the editors' fields come with the interfaces.
* **Two things the lab's Friendica (2026.05) showed.** `/api/v1/lists` also lists its channels
  (`channel:foryou`…): not circles, no members — `FriendicaApi.lists` keeps the numbered ones
  (asking a channel's members was a 404 that failed the whole round of lists). A post's title
  comes back as its `spoiler_text` too; the adapter doesn't take it for a warning.
* **The page.** `post_json` carries `title`, `dislikes`, `disliked`, `origin`, `can_dislike`,
  `origin_mark`; `/api/act` takes `dislike` and `undislike`.

## GtS++: GoToSocial's fork, with Friendica's and Pleroma's extensions (`protocols/gtspp/`)

GtS++ serves GoToSocial's Mastodon API and lists what its admin has switched on in
`gtspp_capabilities` (v1 and v2 instance; omitted when empty): `dislikes`,
`friendica_status` (a post's `title`), `status_location`, `inline_media_marker`,
`streaming:emoji_reaction`, `notification:gtspp:*`… What it doesn't list — circles,
antennas, events, bookmark folders, the bubble — is found by a 404. `GtsppApi` is the
Mastodon client with Friendica's dislike routes (`DislikeRoutes`) and GtS++'s own ones; the
adapter is Mastodon's.

* **Detection.** `api.is_gtspp(instance)`: a `gtspp_capabilities` list, or a version naming
  gtspp ("gtspp-0.1.0+git-…", "3.5.3+gtspp-…" when it poses as Mastodon); nodeinfo says
  "gtspp". `Capabilities.extensions` keeps the list (remembered with the rest:
  `CAPS_KEPT`); `base.EXTENSION_OF` maps a feature to the extension that brings it, and on
  GtS++ that is the only answer — an extension not listed is a feature not offered. Features
  it doesn't announce are `OPT_IN` for gtspp and go away at the first 404 (`_api`).
* **Antennas pose as lists.** `GtsppApi.lists` adds `/api/v1/antennas` as lists with ids
  `antenna:<id>` and a "📡 " before the title; the list routes send such ids to the
  antennas' (`PUT account_ids[]`). An antenna sets no one apart (`raw.is_antenna`:
  `silence._hidden_authors` skips it) and is no circle to post to (`View.circles`);
  `servers.antennas` hides them.
* **Circles** are `/api/v1/circles`, kept in `Core.circles`; a post to one is
  `visibility=circle` + `circle_id` (Friendica's: the circle's id as the visibility).
  Made and filled here (`make_circles`): `Core.create_circle`, then the lists' calls with the
  id `circle:<id>`; `Core.circles_of` — a person's. `Core.create_antenna`, `antenna_words`
  (`antennas`) do the same for antennas. The place is `circles` of `common/places.py`.
* **Events of mine** (`make_events`): `Core.post(event=…)` → `gtspp_event` {`start_time`,
  `end_time`, `all_day`}, a day's dates by UTC. No field for a place (`event_place` is
  Nostr's): the core puts "📍 …" into the text. The adapter says when, over the text.
* **Events.** A post carries `event_participation`; the adapter makes it `Post.event`
  (going / pending / maybe / declined / rejected). `Core.event_answer` → `POST
  /api/v1/gtspp/statuses/:id/join` (`tentative` for maybe), `decline`, `leave`; the ⋯ menu
  offers it on a post that looks like an event (`actions.looks_like_event`: answered
  already, or a link to `/events/`…) — `servers.event_answers`.
* **Delivery report** of my own post: `GET /api/v1/statuses/:id/gtspp_delivery_report`,
  normalised by `raw.delivery` (failed hosts first), shown by `links.delivery_shown` —
  `servers.delivery_report`.
* **Thread follow.** `subscribe`/`unsubscribe` also call `follow_thread`/`unfollow_thread` in
  the background (`servers.thread_follow`), so the server sends what comes in that thread.
* **Notifications.** `gtspp:dislike`, `gtspp:friend_request`, `gtspp:emoji_request` come only
  when named in `types[]`: `activity._server_extra_types` asks for those the server lists
  (`servers.own_notifications`). A friend request is answered from its row
  (`answer_interaction` → `/api/v1/gtspp/friend_requests/:id/accept|reject`).
* **Live reactions.** The stream's `emoji_reaction` (`payload.status_id`) calls
  `Core.post_changed`: the post is fetched again and said again if its counts changed.
* **Text and pictures.** An attachment with `gtspp_inline: true` is a picture placed in the
  text by the server: `inline.own_inline` lays the post out from its own HTML, no request to
  the author's server (`servers.server_inline_images`).
* **Also from Pleroma and Akkoma:** reactions on Pleroma's routes, bookmark folders
  (`folder_id`; the source `bookmarks:<id>`), the bubble timeline (`server_bubble`). The
  model's `Post.place` (`location`, `card.place_mark`) and `Account.pronouns`
  (`gtspp.pronouns`, `people.profile_pronouns`) are any server's that sends them.
* **Not yet:** server drafts, labels, scheduled deletion, actor status, `default_cw`,
  replies closed at a time, the visibilities `login`/`self`/`friends_of_friends`/`mutual`,
  group DMs, emoji requests made from fedtail.

## The database (`state.db`): speed and growth

**Decided:** we store the protocol's raw data + a `proto` column, and normalize on reading.

Speed: the JSON is parsed on every read already; building a dataclass on top is
microseconds per post, with hundreds of posts in a window. Plus a cache of normalized objects
by `status_version`, like the lanes' cache. It won't get slower.

**Growth is a real problem already, rewrite or not.** `prune()` cleans only `items` (3000 a
lane) and `first_seen`, while the `statuses` table is never cleaned: every post seen in a
lane, a thread or a profile stays forever. `read`, `activity`, `sub_members` grow the same
way. A year of an active lane is hundreds of megabytes — gigabytes.

Fixed by garbage collection (stage 0, before the rewrite):

| what | rule |
|---|---|
| `statuses` | delete posts nothing refers to: not `items`, not `sub_members`, not `activity`, not a reply draft, not an open thread; a deleted post is fetched from the server again when needed |
| `read` | marks for posts no longer in the database and older than N days |
| `activity` | keep the last M notifications, like the lanes |
| `sub_members` | of left and gone-quiet threads |
| `aliases` | left alone: short ids are stable for ever, the rows are tiny |
| the file | `auto_vacuum = INCREMENTAL` and `incremental_vacuum` after cleaning, so the file really shrinks |

How much to keep — config flags, sensible by default, like everything else.

## Several accounts and mixed protocols

Already there: one profile — one account, `accounts.merge` gathers several `Core`s into one window
(`core/merged.py`). That's exactly the way for different protocols: **one `Core` = one account =
one protocol**, the window mixes them. A `Ref` carries `profile`, so objects of different
accounts don't get mixed up. Nothing new to invent.

## The roster for the QIP layout (on top of the model)

`View.roster()` → `[RosterGroup]` of `RosterItem`s: lanes, lists, followed threads, private
conversations, mutuals ("People", `Core.refresh_mutuals` once a day); later Lemmy
communities. Layouts (`window.layout = single | columns | split`) are the frontend's business;
the roster is the model's data, the same for all.

## The plan of work (in batches, a push at the end of each)

| stage | what | how we check |
|---|---|---|
| 0 ✓ | garbage collection in the database + incremental vacuum | a test: the database doesn't grow over a run of thousands of posts |
| 1 ✓ | `fedtail/model/` + the Mastodon adapter → model; nobody uses it yet | adapter tests on `tests/fakes.py` and samples from GTS/Mastodon/Akkoma; `tools/model_check.py` — the adapter run over your own database |
| 2 ✓ | the core gives frontends the model (`core/view.py`: View over Core); frontends one by one: cli ✓ → tui ✓ → web ✓ (rewritten) → qt ✓ | `tests/test_layering.py`: no protocol or database fields anywhere in `frontends/` |
| 3 ✓ | `api.py`, the stream, honest counters and the capability probe moved to `protocols/mastodon/`; the core takes the client, its errors, the stream and `Capabilities` from a `Protocol` (`protocols/base.py`), and the client methods it calls are listed there too (`CLIENT`). Since 29.10 the core has one door, `core/proto.py`: besides those, `Protocol` gives the address parser, the client's settings, the probe, the counters and the addresses of other servers' public pages — no module of the core imports `protocols.mastodon` any more | `tests/test_protocols.py`: no `/api/v…` paths in the code outside `protocols/`, the core calls only `CLIENT`, the Mastodon client has all of `CLIENT`, nothing outside `protocols/` but `core/proto.py` imports a protocol's modules |
| 4 ✓ | `Capabilities` (`protocols/base.py`) — one place: what the server said about itself, the probe's answers, "no such thing" refusals and what's known of the software (`KNOWN`); `Core.supports` asks it, the answers survive a reconnect, the last probe counts from the start; the `capabilities_changed` event — frontends hide buttons at once | `tests/test_protocols.py`, `test_social.py`, smoke: "Clear" goes as soon as the server refused |
| 5 ✓ | the roster (`View.roster()` → `RosterGroup` / `RosterItem`) and `window.layout = "split"` on Qt: a roster window, a messages window with its own tabs, an input line, faces — [layouts.md](layouts.md) | `tests/test_roster.py`, smoke + screenshots by `tools/screenshots.py` |
| 6 ✓ | themes in the spirit of QIP, Psi+ and Agent; a theme sets the layout's look too (`shape.faces`, `roster_rows`, `tab_rows`, `icons`) | `tests/test_themes.py`, `test_icons.py`, screenshots |
| 7 ✓ | the core's logic off the protocol's fields. How (decided 23.11): the store keeps what the server gave, and the core asks it through the protocol's `raw` module — `raw.reply_to(st)`, `raw.boosted(st)`, `raw.handle(acc)` (`protocols/mastodon/raw.py`, through the one door `core/proto.py`) — instead of Mastodon's names; another protocol brings the same functions over its own objects. What the core builds in the server's shape (an RSS item, a row it tells itself) and the model's way back (`adapter.account_out`, `post_out`, `shape`) are the protocol's too. What every protocol has under one name (an id, the account, the text, who sees it, when) the core reads as it is | `tests/test_layering.py` `CoreRawTest`: no module of the core names a protocol's field |

The user shouldn't notice stages 0–4 at all: the behaviour is the same, the CHANGELOG says
"an internal rewrite". Each stage ships separately as a dev build, which you run with
detailed logs.


## Nostr — full support (author's decision 2026-12-17)

Nostr is the fourth protocol after Mastodon, Friendica and GtS++ (`protocols/nostr/`), behind the same door
`core/proto.py` and in the same model. There is no server in between: fedtail talks to relays over WebSocket
and builds the lanes itself. An account is a key pair; it mixes with fediverse accounts (multi-account).

| stage | what | NIPs |
|---|---|---|
| N1 | reading: events, profiles, follow list, the user's relays (outbox), threads, reposts, quotes, mentions, `nostr:` links, bech32 (npub/note/nevent/naddr), NIP-05, relay info, deletions, CW, expiry; lanes from relays without duplicates; add a relay and follow without a key (read-only) | 01, 02, 05, 09, 10, 11, 18, 19, 21, 27, 36, 40, 65 |
| N2 | writing: posts, replies, reposts, quotes, reactions, custom emoji, deletion, profile and follow-list edits; signing by a remote signer (NIP-46 "bunker") or a key in the system keyring (Secret Service / Keychain / Android Keystore), never in the config | 01, 07, 25, 30, 46 |
| N3 | long-form articles (Markdown), media (upload to Blossom / NIP-96, metadata), calendar events, polls, reports | 23, 52, 56, 88, 92, 96, 98; Blossom |
| N4 | direct messages: NIP-17 (sealed, gift-wrapped, NIP-44 encryption); NIP-04 read-only for old ones | 04, 17, 44, 59 |
| N5 | lists, bookmarks, mutes, relay sets; communities and groups; search on search relays; relay auth | 28, 29, 42, 50, 51, 72 |
| N6 | zaps: show receipts; sending only through the user's NWC wallet, off by default | 47, 57 |
| N7 | key backup in fedtail-sync (below) | 49 |

Model: Nostr events map onto the lane primitives as they are (post, reply, repost, quote, reaction, article,
event, direct) — lane rules, repost collapsing and read marks work without exceptions. Moderation is
client-side only: filters, mutes, lists, mentions from strangers "followed only" by default. Device sync as
now (fedtail-sync); the follow and relay lists also live in Nostr itself (NIP-02/65), the newer wins. Testing:
own relays in the fedibench lab (strfry or nostr-rs-relay) and the Mostr bridge for mixed threads.

**Key backup in fedtail-sync (N7).** The sync server keeps the private key only encrypted on the device
(NIP-49 `ncryptsec`: scrypt + XChaCha20-Poly1305, the password known only to the user), as one more opaque
account blob; restore on a new device with the password. The server never sees or uses the key. A NIP-46
signer role on the sync server (key decrypted there) is not done without a separate decision of the author.

**N1 as built (17.12.2026).** `protocols/nostr/`: `bech32.py` (NIP-19 names; an nsec is refused),
`schnorr.py` (BIP-340 in pure Python, ~2 ms an event; `coincurve` used when installed), `events.py`
(an event checked, NIP-10 replies, reposts, `q` quotes, CW, expiry, `imeta`, the text → the HTML
subset with `nostr:` names as links inside fedtail), `relay.py` (`Pool.query`: a REQ to every relay
at once over the stdlib WebSocket of `protocols/mastodon/stream.py`, the events until EOSE or the
timeout, deduplicated and checked once), `api.py` (`NostrApi`). The client gives the core what a
Mastodon server would — statuses, accounts, notifications in that dialect — so the store, the
lanes, threads, read marks and the adapter take it unchanged; every other method of `CLIENT`
answers 404 (the core hides the feature), writing 501. `capabilities()` says `software = "nostr"`
and lists what it hasn't (`api.MISSING`).

* **The account.** The login field takes `npub1…`, `nprofile1…`, `nostr:name@domain`, a key in
  hex or the word `nostr` (no key), and relays' `wss://` addresses (`api.parse_login`). The address
  is `nostr:npub1…` (`nostr:` without a key), the token the pubkey; the relays typed go into
  `nostr.relays` (`Core._keep_login_settings`). There is no page to open: `begin_login` gives "" and
  the four interfaces call `finish_login(Core.NO_CODE)` at once.
* **Which client.** `proto.client_at(server)` (`protocols.at`: `nostr:` → Nostr), `proto.of(api)`
  for its capabilities, `proto.login_address(text)`; `Core._client` makes every client and hands
  one that has `use()` the profile's store and settings.
* **Home** is built here: whom I follow — my kind 3 plus `nostr.follows` in the store (followed
  here, never published), less what was let go — asked of the base relays (`nostr.relays`, mine
  by NIP-65) and, outbox, of up to two write relays of each (`nostr.max_relays` in all). A page
  is cut as the Mastodon API's: `max_id` → `until`, `min_id` → `since` and the oldest `limit`
  after it (the core catches up forward). Deletions come with the page (kind 5 of the same
  authors) and count only by the post's own author.
* **Threads**: up the NIP-10 chain, then every note with `#e` = the top or this one, from my
  relays and the authors' read relays. The core's ActivityPub completion skips addresses that
  aren't http(s).
* **Notifications**: mentions (`#p` me) — strangers' only with `nostr.mentions_from = "all"` —,
  reposts and reactions of my notes. Mutes and blocks are the profile's own lists.
* **Reading made whole (after N1).** *Counts*: one more question a page — kinds 1, 6, 7, 16 with
  `#e` = its notes (and the parents fetched with it), at the authors' read relays — gives
  replies (direct ones), reposts and likes (kind 7 but "-", a person once) and whether I liked
  or reposted; remembered for `COUNT_TTL`, so the core's `status()` of each parent asks nothing
  (`nostr.counts`). *Whom to read* (`suggestions`): the people my follows' kind 3 name most;
  with fewer than three follows, the people most named by 100 contact lists the relays carry;
  only those with a profile, the dismissed ones kept in the store. *Words* (NIP-50): people and
  notes, and the `search:` lanes (`search_statuses`), asked only of relays that say they search
  (NIP-11 `supported_nips`, asked once a day and kept in the store) or of
  `nostr.search_relays` — a relay that doesn't would answer anything. *Live*: the client has
  `live(on_wake)` (in `CLIENT_EXTRA`); `poll._start_stream` starts it instead of a server's
  stream: a `relay.Watch` keeps a REQ open (`since` now) for whom I follow and for what names me,
  subscribed again a minute after a relay drops it and made anew every 10 minutes; whatever comes
  wakes the poller (`poll.stream = "off"` turns it off as for a server).
* **Not yet:** the relays' NIP-11 page in Server info, a deletion that comes after the post is
  stored.

**N2 as built (17.12.2026).** Who signs is `signer.py`'s: `LocalSigner` — the key in the system's
keyring (`keystore.py`, `nostr.keyring`: "auto" — `secretstorage`, `secret-tool` (the Secret
Service, unlocked at login), the `keyring` module, `kwallet-query` last (it asks for its own
password) — the first that works; "file": `nostr_key.json` beside `auth.json`, 0600, in
`diag.REPORT_SKIP`, never by itself — the author's choice for encrypted disks, 17.12; a secret goes to a command on stdin; none — no key taken), read at each
signature; `BunkerSigner` — NIP-46 over the signer's relays, kind 24133, NIP-44 v2 (`nip44.py`,
pure Python, checked against RFC 8439 and NIP-44's first vector); `connect` with the address's
secret, `get_public_key`, `sign_event`, an `auth_url` answer shown as an error with the link
(the core's `login_nostr_allow`). Its address and fedtail's own key for it go to
`nostr_signer.json` (0600, in `diag.REPORT_SKIP`). The login field takes `nsec1…` and
`bunker://…`: `parse_login` makes the address from an nsec (a bunker's: `nostr:`, the token
says whose key), and the core hands the typed text to `login_with()` (`CLIENT_EXTRA`) before
the app is registered; every message and log line shows it through `proto.login_shown` (the
nsec and the bunker's secret cut out); `profiles.put_login_address` never writes one down.
Writing (`api.py`): `_publish` signs, sends (`Pool.publish`: the relays' OKs, the others
waited for `GRACE_MIN_S` after the first) to my write relays and the configured ones, plus the
read relays of whom it answers or names (outbox), and fails when no relay took it.
`post_status` (NIP-10 marked tags, `q` quotes with an `nevent` in the text, NIP-27 names, `t`,
`content-warning`; private and direct refused — never published to all), `delete_status`,
`favourite`/`react_status` (kind 7; off: mine deleted), `reblog` (kind 6 with the note inside),
`update_credentials` (kind 0, the newest one's fields kept), `follow` (kind 3 asked afresh, every
other tag and the content kept; not sent when the relays don't give a list seen before).
Counts now carry emoji reactions (`emoji_reactions`; "nostr" is in `OPT_IN["reactions"]`).
Not in N2: pictures (N3), polls, editing (NIP-41 isn't used), Android's Keystore (the phone logs
in through a bunker).

**N3 as built — pictures and polls (19.12.2026).** `media.py`: `upload` tries each server in
turn — Blossom first (BUD-02 `PUT /upload`, `Authorization: Nostr <base64 event>`, kind 24242
with `t upload`, `x <sha256>`, `expiration`; the server's own hash taken), NIP-96 when the
server answers 404/405/501 (`/.well-known/nostr/nip96.json` → `api_url` or `delegated_to_url`,
multipart POST, NIP-98 auth kind 27235 with `u`, `method`, `payload`; a 202's
`processing_url` polled). The servers: my own list (BUD-03, kind 10063) first, then
`nostr.media_servers` (default [] — no third party is chosen for the user; none — refused
before the file goes anywhere). The media dict's id is the file's sha256, kept in `_uploads`
(`update_media` changes the alt there); `post_status` puts the URLs at the text's end and an
`imeta` tag each (NIP-92: url, m, x, dim from Pillow, alt); `max_media` 4. Polls are NIP-88:
`events.POLL` (1068) is one of `events.NOTES`, read with `option <id> <label>`, `polltype`,
`endsAt` into Mastodon's poll dict; answers (1018, `e`, `response`) counted by `_polls` — each
person's newest, none after the end; `vote()`, `post_status(poll=…)` (random option ids,
`relay` tags of my write relays). A poll with pictures is refused (NIP-88's note has no media).

**N3 as built — articles (19.12.2026).** `events.ARTICLE` (30023) is one of `events.OWN` (a
lane's own posts, with notes and polls) and `events.NOTES` (shown, with `COMMENT`, NIP-22's
1111, read in threads and mentions only). `status()` renders the text with `markdown.py` (a
renderer of our own: escaped first, headings as bold paragraphs, emphasis, code, links —
http(s) and nostr: only —, quotes, lists, rules; pictures taken out as attachments, their
alt kept; the plain runs go through the note's own linker, `_linker`), puts the `title` tag
into the dialect's title field (`friendica.title`, read by the adapter), the naddr as its
url, `edited_at` when `published_at` is older. `_newest_versions` keeps one event per
address; `_ref`/`_by_ref` take an naddr (`_addressed`: kind, author, `#d`), so a
`fedtail:thread/naddr1…` link from a note's text opens it. `context()` of an article also
asks `#a`/`#A` and `#E`; an answer by the address alone is put under the article
(`address_answered`). `post_status(title=…)` makes kind 30023 (`d` from the title and the
time, `title`, `published_at`; pictures as Markdown images plus imeta) — capability
"title" ("nostr" in `OPT_IN["title"]`); a reply to an article carries its `a` tag. A
deletion names the address too (`a`), and one read is applied to every version not newer
(`_deleted_at`).

**N3 as built — calendar events (19.12.2026).** `events.CALENDAR` (31922 a day's, 31923 a
timed one) are addressable, in `OWN` and `NOTES`. `calendar_of` reads `title` (or the older
`name`), `start`/`end` (a date, or unix seconds), `start_tzid`, the `location`s;
`calendar_line` says when and where over the description (local time, numbers only: no
language). The status gets the title as the post's, the naddr as its url and an `event` dict
(start, end, all_day, tz, location) — the adapter's `Post.is_event`, which
`actions.looks_like_event` takes, so the menu's answers come with no new screen ("nostr" in
`OPT_IN["events"]`). My answers (kind 31925, `a`, `e`, `status`, a `d` from the event's
address so a newer one replaces it; the older `l … status` read too) are asked by
`_rsvps` and said as GtS++'s `event_participation`. `event_answer` publishes one (newer than
my last and than its deletion: `_publish(after=…)`), or for "none" deletes mine (`e` and
`a`). Making events is not done.

**N3 as built — reports (19.12.2026).** `report()` publishes kind 1984 (`events.REPORT`) to my
relays and the author's: `p <pubkey> <type>`, `e <id> <type>` per post (and `a` for an
addressable one), the comment as content; Mastodon's categories as NIP-56's types
(`REPORT_TYPES`: spam, illegal, other). The forms (Qt's, GTK's, the shared place of the
terminal and the page) ask `actions.report_public(p)` (a post whose url is `nostr:`):
`report_note` says the report is public, `report_reasons` drops "violation", and
`report_forward` offers no forwarding.

**N4 as built — direct messages (19.12.2026).** `dm.py`: `rumor` (kind 14, an id, no
signature; `p` each receiver, `e … reply` the message answered), `seal` (kind 13: NIP-44 to
one receiver through the signer, signed by it, its time up to two days back), `wrap` (kind
1059 by a throwaway key, `p` the receiver, its time made up too), `gift_wraps` (one per
receiver and one to me), `unwrap` (the seal checked and its pubkey the rumor's, the rumor's
id its hash), `legacy` (NIP-04's kind 4 through `nip04.py`: AES-256-CBC in pure Python,
checked against FIPS-197; read only). The signer does the account key's part:
`nip44_encrypt`/`nip44_decrypt`/`nip04_decrypt` — the local one with the keyring's key, the
bunker by NIP-46's methods of those names. `api.py`: `_fetch_dms` asks for 1059 `#p` me and
4 to and from me at my relays for messages (kind 10050) and my base ones (each wrap opened
once: `opened`; the messages kept in the store's kv `nostr.dms`, the newest 3000 — the
store, never synced nor in the report); `conversations()` gives Mastodon's shape, a talk
keyed by its people, `unread` against `nostr.dm_read` (`read_conversation`); `status()` and
`context()` of a message read its talk as a chain (each answers what it names, else the one
before; an answer sorted after what it answers); `post_status(visibility="direct")` →
`_send_dm`: whom the text names and, answering, the talk's people; each wrap to the
receiver's 10050 relays (else their read relays, else mine), refused when one got none.
"followers only" stays refused.

**N5 as built — NIP-51 lists (19.12.2026).** `sets.py`, a mixin of `NostrApi`: `_my_sets(kind)`
(my newest list per `d`, cached `SETS_TTL`; for 30000 my deletions with `#k` read too, and a
follow set deleted by address: `FOLLOW_SET` is in `events.REPLACEABLE_AT`), `_private` (the
content decrypted by the signer, NIP-44 or NIP-04's `?iv=`; None when it can't — then
`_toggle` refuses rather than drop it), `_write_set` (republished `after` the last version),
`_toggle` (an entry out of both parts; in, private when `nostr.private_lists`). Mutes
(10000): `_muted` adds the list's people, `mute()` publishes too (a block stays local:
Nostr has none); bookmarks (10003, `e` or `a`): `bookmark`, `bookmarks` (the last first,
`max_id` the cursor), `bookmarked` set in `_statuses`; follow sets (30000) are Mastodon's lists
(`lists`, `list_accounts`, `create_list`, `update_list`, `delete_list` — kind 5 with `a`,
newer than the list —, `list_add`, `list_remove`, `list_timeline` by outbox).

**N5 as built — NIP-42 (19.12.2026).** `relay.Relay` keeps the `AUTH` challenge a relay sends
(forgotten with the connection); `Pool.authenticator` signs kind 22242 (`relay`, `challenge`)
— `NostrApi._auth_sign`, the account's signer, unless `nostr.relay_auth` is off or the relay is
a remote signer's own. Signed in lazily: `query` on `CLOSED … auth-required:`, `publish` on
`OK false auth-required:`, a `Watch` after such a `CLOSED` — `Pool.authenticate` (once per
connection, the OK waited for), then the REQ or EVENT goes once more.

**N5 as built — channels (19.12.2026).** `channels.py`, a mixin before `SetsMixin`: its
`list_timeline` takes Friendica's `channel:` names (the core's `channel:<name>` source),
others go on to the follow sets. `relay:<url>` — `events.OWN` on that relay; `relays:<d>` —
on my kind 30002's relays (`relay_sets()` lists them); `community:<34550:pk:d | naddr>` —
the definition read (its `relay`s, its `moderator` p tags and owner), kinds 1 and 1111 with
`#a` the address, kept when a moderator's 4550 names them (an `e` tag or the post inside)
or a moderator wrote them, all with `nostr.community_unapproved`; `group:<relay>'<id>` —
kinds 9 and 11 (`events.GROUP_CHAT`, `GROUP_THREAD`, in `NOTES`; 11's title the post's), 1
and 1111 with `#h` on that relay. Writing into them is not done.

**N6 as built — zaps (19.12.2026).** `zaps.py`: receipts (9735, in `INTERACTIONS`) counted by
`_tally` — `receipt` (the `e`, the BOLT-11 amount in sats, the sender from the zap request in
`description`) — into one reaction `chip` "⚡<short sats>" (its count the zaps, `me` when I
sent one, `zap_sats` the sum), so every interface draws it. Sending (`nostr.zaps`, off):
`react_status` with a "⚡…" name calls `zap(sid, nostr.zap_sats)` (taking one back is
refused) — `lnurl_of` (lud16 → `/.well-known/lnurlp/`, lud06 decoded), `invoice` (LUD-06: the
service must allow Nostr; the sum within its bounds; the callback https; the invoice for the
sum asked) with a zap request (9734: `relays`, `amount`, `p`, `e`, `k`, signed, not
published), `pay` (NIP-47: 23194 by the address's own key, NIP-04 — NIP-44 when the wallet's
13194 says `nip44_v2` —, the 23195 answer by `e`, its error said). The wallet: a
`nostr+walletconnect://` word at login (`parse_login` takes it, `login_with` keeps it in
`nostr_wallet.json`, 0600, in `diag.REPORT_SKIP`; `proto.login_shown` cuts its `secret=`).

**N7 as built — the key's backup (19.12.2026).** `nip49.py`: `encrypt`/`decrypt` of
"ncryptsec1…" (scrypt by `hashlib`, log_n 16; XChaCha20-Poly1305 of `hchacha20`, `poly1305`
and nip44's ChaCha20 — `nip44.permute` the rounds both use; checked against RFC 8439's
Poly1305, the XChaCha draft's HChaCha20 and NIP-49's own vector). The client's `key_here`,
`key_backup(password)` → {npub, ncryptsec} (a `LocalSigner`'s key only), `key_restore` (the
same account only; codes `wrong_password`, `not_this_account`, `no_keyring`, `bad_backup`).
The core's `nostr_backup_state`/`_put`/`_take` (core/syncing.py): kv `nostr_backup`, one more
setting carried whole (`engine.SETTINGS`, switch `sync.nostr_key`), so it rides the sealed
journal and its snapshots. The sync place's "Nostr key" row and page (`nostrkeep`,
`nostrtake`), `fedtail sync nostr-keep|nostr-take`.

**Places as built — writing (19.12.2026).** `channels.py` grew the places I belong to: my
kinds 10004 (`a` communities), 10009 (`group` id relay [name]) and 10005 (`e` public chats)
read by `_set_entries`; `_places()` names them (a community's `name`, a chat's kind 40/41 by
its maker, a group's own name or id) as `channel:community:…`, `channel:group:…`,
`channel:chat:<id>` (`_chat`: kinds 42 `#e` the chat, on its relay hint and its maker's) —
`lists()` adds them after the follow sets, `circles()` gives them to the editor (capabilities
`circles`, `circle_visibility` now Nostr's: `base.OPT_IN`; compose's label `place_choice`).
`create_list(title)` joins when the title is a place's address (`_place_named`),
`delete_list` leaves, `update_list` refuses, `list_accounts` is empty. `post_status(circle=)`:
`_place_post` — a community: kind 1111 with `A`/`a`, `K`/`k` 34550, `P`/`p` its owner, sent to
its `relay`s and mine; a group: kind 9 (11 with a title) with `h`, `_publish(only=True)` to
its relay alone; a chat: kind 42 with the root `e`. Answers (`_answer_tags`): a note's NIP-10
kind 1 as before; a chat message's kind 42 (root and reply `e`); a group message's kind 9 with
`q`; anything else a NIP-22 comment — the parent's capitals copied when it is a comment, else
the parent as root (`A` when addressable, `E`, `K`, `P`) — with `h` and the group's relay alone
inside a group. A community lane keeps my own posts while they wait, and asks `#A` too.

**Events and edits as built (19.12.2026).** `Core.post(event=…)` (core/writing.py,
capability `make_events`: `base.OPT_IN` Nostr's) — `event_times(start, end)` reads what was
typed (a date: a day's; a date and time: unix times on the reader's clock, `tz` the system's
IANA zone), the title required, no chain; the sync place's kin `places._p_new_event` (≡ →
"New event", every interface) calls it. The client's `_make_event`: kind 31922 (`start`, `end`
the day after the last — NIP-52's end is exclusive, `events.last_day` shows it so) or 31923
(`start`, `end`, `D` for each day, `start_tzid`), `location`, `t`, an `image` of the first
picture. `edit_status` republishes an addressable post of mine (same kind and tags, the text,
warning and `t` new, after its time); a note refuses — the status's `editable` (model
`Post.editable`) is false there and actions offers no Edit. `status_source` gives the
Markdown back.

**NIP-51 and NIP-25 more, as built (19.12.2026).** `sets.py`: `_entries_of`; `_toggle(…,
shown=True)` — public whatever `nostr.private_lists` (pins). Pins (10001): `pinned(acc)`,
`pin(sid, on)` (mine only). Interests (10015): `followed_tags`, `follow_tag`; `home` adds a
window of `#t` them. The mute list's `word` and `t` tags: `filters()` one filter
(`WORDS_FILTER`, hide, everywhere), `create_filter`/`update_filter`/`delete_filter` change
them, `_filtered` marks statuses (`filtered`, the adapter hides them); its `e` tags:
`mute_conversation` (the core's mute_thread also asks it), notifications drop mentions from
those threads. Bookmark sets (30003, in `REPLACEABLE_AT` with 30002): `bookmark_folders`,
`create_bookmark_folder`, `delete_bookmark_folder`; `bookmark(folder=)` and
`bookmarks(folder=)` (`pleroma.bookmark_folder`). `api.py`: `_tally` counts "-" as dislikes
(`friendica.dislikes_count`, `disliked`), every status says `friendica.platform = "nostr"`,
`dislike`, `disliked_by`; `core.dislikes.can_dislike` — a Nostr account, Nostr posts only;
`favourites` (my "+", `favourites_next` = "t<time>"), `quotes` (`#q`). Capabilities:
`dislike`, `bookmark_folders` Nostr's (`base.OPT_IN`), the rest out of `MISSING`.

**Zaps, old messages, work, as built (19.12.2026).** `serverside.OFF_UNTIL_ON`: the
capability `zaps` (`base.OPT_IN`) is off until `nostr.zaps`; `Core.zap_amounts(status)` —
`nostr.zap_amounts` for another's Nostr post, the react place a button each ("⚡100" →
`react_status` → `zap(sid, 100)`); `Core.zap_account` → `zap_account` (CLIENT_EXTRA; a zap
request with no `e`), the profile's "zap" button. `nostr.dm_legacy`: `_send_dm` to one with
no kind 10050 → `_send_legacy_dm` (kind 4; signers' `nip04_encrypt`). NIP-13:
`events.pow_bits`, `events.mined`; `_publish` mines `nostr.pow` bits (deletions aside) and,
refused by every relay with "pow: …N", mines N (≤ `POW_MAX` 28) and sends again. `reblog`:
a non-note → kind 16 with `k` (and `a`); `events.protected` (NIP-70) → an empty content.

**More kinds read, as built (19.12.2026).** `events.py`: PICTURE 20, VIDEO 21,
SHORT_VIDEO 22, VIDEO_AT 34235/34236, VOICE 1222, VOICE_REPLY 1244, HIGHLIGHT 9802, WIKI
30818, CLASSIFIED 30402, LIVE 30311, WEB_BOOKMARK 39701; `READ_KINDS` go into `OWN` (the
lanes ask them) and `NOTES`; the addressable ones into `ADDRESSABLE` (naddr, newest version),
all but LIVE into `EDITABLE` (`edit_status`). `kind_text(ev)` → (text, media): imeta media
for pictures and video, the content's URL as audio for voice, `❝…❞` with `comment` and
`highlight_source` (r marked source, a, e), LIVE's status/summary/streaming, B0's d as
https; CLASSIFIED goes the article's Markdown way under `classified_line` (price, location,
summary) with its `image` tags attached. `thread_refs`: READ_KINDS answer nothing (their e
names a source), VOICE_REPLY reads NIP-22's E/e, `context` asks it. NIP-14: `subject` (or
`title`) → `friendica.title`. NIP-31: `alt_shown(ev)` — a kind not read here, with `alt`, not
a list or a reaction — shown by `status()` only (`_statuses(alt=True)`).

**Profiles' extras, bridges, as built (19.12.2026).** `api.account` (a profile opened, not
the lanes' authors) adds `_profile_extras`: one question for 30315 (NIP-38), 10011 (NIP-39;
else the cached kind 0's `i` tags) and 30008 `profile_badges`; `_badges` asks the 30009
definitions and the kind 8 awards, a badge kept only if its award is the definition's
issuer's, names its address in `a` and pk in `p`. `events.identities`, `user_status`,
`badge_refs`, `extra_fields`. NIP-48: a `proxy` tag of activitypub/web/rss/atproto with an
https id → the status's `url` (the browser opens the original), `uri` stays nostr.

**Seed phrases, the last kinds, as built (19.12.2026).** `nip06.py`: BIP-39's checksum against
`data/nostr/bip39-english.txt` (sha256 2f5eed53…, the canonical list), PBKDF2 seed, BIP-32
down m/44'/1237'/0'/0/0 (compressed points from `schnorr`); NIP-06's two vectors in the
tests. `api._phrase_apart`: 12–24 plain words typed are a phrase — `wants`, `parse_login`
(ValueError "phrase" → the core's `login_nostr_bad_phrase`), `login_with` (the key → an
nsec's way); `proto.login_shown` shows "…" for a phrase. Kinds: GROUP_THREAD (11) into
`OWN` (NIP-7D; answered by `_answer_tags` as a comment), FILE 1063 (its plain tags as
imeta), CODE 1337 (a fenced block under its `description`, `name` its title), NIP-08's
`#[n]` → nostr:npub/note in kind 1.

**The audit before 0.26, as built (19.12.2026).** Replaceable events of mine are never built
anew on a partial answer: `Pool.query(answered=, patient=)` says which relays sent EOSE and
waits for all of them; `_ask_mine` refuses (503) when none did; `_keep_mine` keeps the newest
kind 0, 3, 1xxxx and 3000x of mine seen (in `_ask` and after `_publish`) in the store (`mine`),
and `_base_for` / `_my_sets(strict=True)` (every `_toggle`, a renamed follow set, a group
left) take it over an older or missing answer; `update_credentials` and `_publish_follow`
pass `after=`. Sites (`nostr.web_checks`): `_web_said(what, key, ask)` — an answer kept a day
(a refusal an hour) in the store, asked by one background thread (`_web_drain`;
`NostrApi.web_background`, off in the tests' fakes): NIP-05 (`_nip05_mark` → `_nip05_ok` in
the profile dict, `events.account` shows the name only then) and the zapper's key
(`_zapper`: the LNURL's `nostrPubkey`). `zaps.receipt` checks the description's 9734 (signed,
same `p` and `e`, `amount` = the invoice), `_tally` and the notifications (9735 as a
"favourite" with "⚡<sats>" from the sender) take only receipts signed by `_zapper`. DMs: a
`SignerAway` (no answer, relays down, keyring locked) → `DmLater`, the wrap not marked opened.
Unliking deletes only "+"/"" reactions, an emoji only itself; a reaction to an addressable
event carries `a`; custom emoji reactions carry their picture; votes go to the poll's
`relay` tags; the zap request has `lnurl`. `update_credentials`: picture/banner through
`upload_media`, the fields Website / ⚡ / NIP-05 (`PROFILE_FIELDS`, `me()`'s `source`).
`_keep_mine` keeps only events valid with their signature (whatever `nostr.verify`) and not
dated past now + `KEEP_AHEAD_S`; `_tomb_mine` keeps a deletion of a set (by address) as its
newest version, which `_my_sets(strict=True)` honours over a relay's older copy.
`_publish_relay_lists` (`nostr.publish_relays`): before my first event, 10050 from
`nostr.relays` when `_base_for` finds none, 10002 only when there's no kind 0 and no kind 3
either (an older account's may be on relays not asked); done once per key (`relay_lists_seen`).
The site checks' answers are written once the queue is empty; the queue holds at most
`WEB_QUEUE_MAX`; search results' names pass `_nip05_mark`, a name found by search is kept
confirmed.

## Decisions

| question | decision |
|---|---|
| storage | raw JSON + `proto`, normalized on reading; growth cured by garbage collection |
| raw data in frontends | no, only the model's bus |
| the layer's name | `protocols/` |
| the yardstick | ActivityPub's vocabulary; Matrix not designed for |
