# What fedtail does, what it doesn't yet, and what's next

[По-русски](/docs/ru/features.md)

As of version **0.26.3 and what is done after it**. This is the full list of fedtail's features: what each one does,
what turns it on and off, since which version it's there, which API or protocol it stands on
and how other clients do the same. The plans are here too, and what was turned down, with the
reasons.

The full settings reference is [config.md](/docs/en/config.md), in tables by chapter. The same
as one "fedtail and other clients" matrix — [comparison.md](/docs/en/comparison.md). How the
code is built — [architecture.md](/docs/en/dev/architecture.md); the spec and the queue —
[design.md](/docs/en/dev/design.md).

> **This file is built** from `docs/src/features/*.toml` by `python3 tools/docs_build.py` —
> edit there, not here. A test checks this file keeps up.

## How to read it

Each chapter is a table: the feature, its status, since which version, the config key, the API
or protocol, how others do it. Under the table, in "In detail", is what each one does, in words.

- **Statuses:** *has* · *partly* · *no* · *planned*; at the end — *won't do* and *not decided*.
- **Since** — the fedtail version it first came in. For the very first features it's 0.1.0–0.3.0
  roughly: not everything was written down then.
- **Config** — the key as `section.key`. "—" means there's no key of its own: the feature is
  simply in a menu or a window and does nothing until you call it. For *planned* features the
  key's name is tentative and may change once it's made.
- **Others** — the same things in other clients: Mastodon web, Tusky, Ivory, Phanpy, Elk,
  Tokodon, Ice Cubes, Fedilab, Sengi, Megalodon, tut, Tuba, Whalebird. From their READMEs and
  release notes (as of autumn 2026) and general knowledge about them, without trying each one
  live. **Only in fedtail** means none of those listed has it so.
- What a particular server supports (GoToSocial above all), check on yours. fedtail itself
  hides what the server can't do: it explains an empty lane and draws no needless buttons.

The main principles everything else grows from:

<!-- include: parts/principles -->
1. **Nothing jumps.** Open a lane and you stand at the first unread. New posts come and your
   place doesn't move, only the counter grows. You read in order, like RSS.
2. **Every reply knows what it answers.** Over a reply, a strip with the start of the original
   post; under someone's comment, what you said back to it: come back to a thread a week later
   and you see at once where you were. A click opens the whole thread as a tree.
3. **Lanes are apart.** People apart, bots apart, replies to me apart from other mentions.
4. **Private by default.** A new post goes to followers only. A reply is never more public than
   the original.
5. **Every behaviour is a config key.** The settings window is a face of the same
   `config.toml`: it shows its keys and writes back into it. The defaults are as the author
   likes them; "like everyone else" is a flag away. New features come switchable. Every visible
   control — a button, a bar, a counter, a mark — can be hidden by a setting, whether or not
   there is another way to what it does. Only the main menu never goes (≡ in the windows and
   on the page, ⋮ on the phone, the menu key in the terminal, the menu bar in tv): it is the
   way back to the settings.
6. **Other servers get no token of yours.** Whatever fedtail takes straight from the author's
   server over ActivityPub goes anonymously: they see only your IP.
7. **One core, many faces.** The Qt window, the GTK window, the terminal, the browser and the
   phone show the same things and behave the same: the core decides, the interfaces only
   draw.
8. **One profile, one account.** A second account is a second profile (`--profile`); if you
   like, all accounts come together in one window (`accounts.merge`).
9. **Grown-ups sort things out themselves.** Arts mode (after @arts, the founder of Point.im):
   everything as the author posted it, no nannying. Anyone can be told where to go, an admin
   too — and the admin can say the same back.
<!-- /include -->

This is the list of what there is **now**, not a history: what changed in each version is in the
[CHANGELOG](/CHANGELOG.md).

**Contents:** [Lanes](#lanes) · [Threads](#threads) · [Read marks and place](#read-marks-and-place) · [The post card](#the-post-card) · [Pictures and video](#pictures-and-video) · [Profiles](#profiles) · [Writing](#writing) · [People and order](#people-and-order) · [Notifications and activity](#notifications-and-activity) · [Several accounts](#several-accounts) · [The application](#the-application) · [Interfaces](#interfaces) · [Builds and installing](#builds-and-installing) · [Five interfaces](#five-interfaces) · [Android: what the phone has and hasn't yet](#android-what-the-phone-has-and-hasnt-yet) · [ActivityPub directly](#activitypub-directly) · [Plans](#plans) · [Won't do](#wont-do) · [Not there and not decided](#not-there-and-not-decided)

---

## Lanes

On the left, the lanes in groups: “Timelines” (from the widest down to your own), “Personal”, “Lists”. Which lanes to show and in what order — `lanes.enabled`. Group headings go with `window.sidebar_groups = false`. The column's width — `window.sidebar_width`; its edge drags with the mouse, and the dragged width is kept until the number in the config changes.

| What | Status | Since | Config | API / protocol | Others |
|---|---|---|---|---|---|
| Federated, Home, Local | has | 0.2.0 | `lanes.enabled` (`"federated"`, `"home"`, `"local"`), `lanes.browse_keep`, `lanes.browse_hole`, `lanes.browse_fill_pages`, `lanes.browse_start`, `lanes.browse_start_hours` | `timelines/home`, `timelines/public` | everyone |
| Lane names in the config match their titles | has | 0.15.0 | `lanes.enabled`, `notify.lanes`, `sound.lanes`, `window.icon_count` take the words `home`, `replies`, `federated`, `my_posts`, `my_likes`; the old `people`, `comments`, `global`, `mine`, `favourites` are understood too; a lane's word is in its tooltip on the left | — | — |
| Bots in a lane of their own | has | 0.1.0 | `lanes.enabled` (`"bots"`), `lanes.extra_bots` | the `account.bot` field | only in fedtail |
| Personal lanes | has | 0.1.0 | `lanes.preset`, `lanes.enabled`, `lanes.hidden` | notifications, `visibility=direct` | everyone, but laid out differently |
| Lists as lanes | has | 0.2.0 | `lists.enabled`, `lists.refresh_minutes`, `lists.hide_members`, `lists.hide_posts`, `lists.hide_in` | `lists`, `timelines/list/:id` | Mastodon web, Tusky, Ivory, Phanpy, Elk, Tokodon, Ice Cubes, Megalodon |
| Whose replies a list shows | has | 0.20.0 | — (an action: the server's setting of a list; `lists.enabled` hides the lists altogether) | `lists` `replies_policy` | Mastodon web, Ivory, Phanpy, Elk, Ice Cubes |
| Who is in a list leaves the general lanes | has | 0.3.0 | `lists.hide_members`, `lists.hide_posts`, `lists.hide_in` | own | only in fedtail |
| Who is in a list; your own order of lists | has | 0.13.0 | — (an action from a list's menu; `lists.enabled` hides the lists) | `lists/:id/accounts` | Mastodon web, Ivory (who is in a list); the order — only in fedtail |
| Into a list — the author or the booster; only people you follow | has | 0.13.0 | — (items of a post's ⋯ menu, only on demand; `lists.enabled`) | `lists/:id/accounts` | only in fedtail |
| Into a list right after a follow | has | 0.11.0 | `lists.refresh_minutes` | `lists/:id/accounts` | only in fedtail |
| Hashtag lane, following tags | has | 0.2.0 | — (an action: “#tag everywhere” and the tag click, `card.tag_click`; the Follow button of the tag lane's header and of the tag list — `window.lane_tools`, the word `"follow_tag"`) | `timelines/tag/:name`, `tags/:name/follow`, `followed_tags` | everyone |
| A tag as its author writes it, as on Point | has | 0.22.0 | `card.tag_click` (`author`) | `accounts/:id/statuses?tagged=` | Point (each blog has its own tags) |
| A tag's menu on a click | has | 0.22.4 | `card.tag_click` (`menu`) | `tags/:name/follow`, `filters` | Mastodon web |
| My likes | has | 0.8.0 | `"my_likes"` in `lanes.enabled` | `/api/v1/favourites` | Mastodon web, Tusky, Ivory, Megalodon, tut |
| Bookmarks | has | 0.3.0 | `"bookmarks"` in `lanes.enabled`, `card.bookmark_button` | `/api/v1/bookmarks` | everyone |
| Trends | has | 0.11.0 | — (an item of the ≡ menu, only on demand) | `/api/v1/trends` (tags, links, statuses) | Mastodon web, Tusky, Ivory, Phanpy, Elk, Ice Cubes |
| An empty live lane says why it's empty | has | 0.11.0 | `window.explain_empty` | `timelines/public` | only in fedtail |
| Filtering a lane by media and boosts | has | 0.11.0 | `lanes.funnel_fill_pages` (kept until restart) | own | only in fedtail |
| The tools over a lane, each apart | has | 0.25.3 | `window.lane_tools` | own | none |
| The window's own tools beside the lanes, each apart | has | 0.25.3 | `window.sidebar_parts` | own | none |
| Repeated boosts don't bring an old post up again | has | 0.15.0 | `card.repeat_boosts` | own | only in fedtail (a Mastodon server drops a repeat only among the freshest posts) |
| A boost of a post that came in another lane doesn't come again | has | 0.25.0 | `card.repeat_across_lanes` | own | only in fedtail |
| All / Posts only / New; Feed / Conversations | has | 0.3.0 | `lanes.posts_only`, `reading.remember_choices`, `[[lanes.custom]]`: `switches` | own | Phanpy — similar to “Conversations” |
| Find in a lane | has | 0.2.0 | `keys.find`, `keys.find_next`, `keys.find_previous`; the bar appears only on Ctrl+F | own, in the local database | only in fedtail |
| Sending to a slow server without doubles | has | 0.16.0 | `post.send_timeout` | `Idempotency-Key`, `accounts/:id/statuses` | only in fedtail |
| Find in every lane at once | has | 0.16.0 | a tick in the `Ctrl+F` bar (the bar appears only on demand; the tick is remembered) | own, in the local database | only in fedtail |
| Finding people, tags and posts | has | 0.2.0 | `people.search_limit` | `/api/v2/search` | everyone |
| A lane of several tags | has | 0.14.0 | `[[lanes.tag_groups]]`; from the search — “＋ to lanes” | `timelines/tag/:name` for each tag, put together here | Phanpy, Ice Cubes (“tag groups”), tut (`:tag a b`) |
| Columns side by side | has | 0.14.0 | `window.open_columns`, `window.columns`, `window.column_width`, `window.default_columns`; the ❯ button at the top left | own | Sengi, Phanpy, tut, Whalebird, Mastodon web (advanced mode) |
| A messenger's layout: a roster and a messages window | has | 0.17.0 | `window.layout = "split"` or for one run `fedtail --layout split`; `window.roster_on_top`, `window.roster_threads`, `appearance.faces`, `window.dock_commands`, `window.split_tabs`, `appearance.icons` | own | — |
| Collections of people (Mastodon 4.6) | has | 0.20.0 | — (≡ → “My collections”; on a profile — “Add to collection…”, “Collections”: only on demand; the profile's buttons hide with `window.profile_tools`) | `/api/v1/collections`, `/api/v1/accounts/:id/collections`, `…/in_collections` | Mastodon 4.6, Fedilab |
| Another server's public timeline | has | 0.20.0 | — (≡ → “Another server's lane…”, only on demand) | that server's `timelines/public?local=true` without a token, `search?resolve=true` on yours | Ice Cubes |
| A link's timeline (Mastodon 4.3+) | has | 0.20.0 | — (an item of a post's ⋯ menu, only on demand) | `/api/v1/timelines/link` | Mastodon web |
| Free lanes: a lane you assemble yourself | has | 0.21.0 | `[[lanes.custom]]`, `lanes.unsorted`, `people.following_max` | own | — |
| Federated and tags wider than your server | has | 0.21.0 | `lanes.federated_extra`, `lanes.tags_extra`, `lanes.extra_minutes`, `lanes.extra_posts` | other servers' public lanes without a token; `search?resolve=true` on yours | — |
| The lane editor | has | 0.21.0 | `lanes.enabled`, `[[lanes.custom]]` (writes them) | own | — |
| “Unsorted”: no post gets lost | has | 0.21.0 | `lanes.unsorted` | own | — |
| How fresh the lanes are, in the status line | has | 0.20.1 | `window.poll_state`; in the windows the status bar goes with `window.status_bar` | own | — |
| Only the languages you read | has | 0.21.0 | `lanes.languages`, `lanes.languages_in`, `lanes.detect_language`, `lanes.detect_min_words`, `lanes.detect_among` | the post's `language` field; our own guess | Mastodon — by the author's tag, in the server's settings |
| Sets of lanes “as in other clients” | has | 0.21.0 | `lanes.preset` (`"fedtail"`, `"mastodon"`, `"tusky"`, `"phanpy"`, `"fedilab"`), `--lanes-to-config` | own | — |
| “To me”: replies and mentions in one lane | has | 0.21.0 | `lanes.enabled` (`"to_me"`) | `notifications?types=mention` | Notifications everywhere, mixed with likes |
| Home's quick filters: tags, boosts, threads with news | has | 0.21.0 | `window.lane_tools` (the word `"filters"`) | own; followed threads (`/context`) | — |
| Home without other people's conversations | has | 0.22.9 | Home's rule in the `fedtail` set (`[[lanes.sets.fedtail]] name = "home"`, `carry = ["subs", "mentions"]`: the answers in your threads from the checks of threads and the mentions are carried into its stream); `kind = "self_thread"` — an author going on with their own thread | `timelines/home`, `notifications`, `statuses/:id/context` | Mastodon and Tusky — a “Show replies” switch (all of them or none) |
| Important people | has | 0.21.0 | `lanes.enabled` (`"important"`) | `notifications?types=status` (the bell on a profile) | — |
| Lanes of rules: order by counts, “what did I miss”, “Why is it here?” | has | 0.21.0 | `[[lanes.custom]]`: `sort`, `mode`, `window`, `filter_context`, `any` inside a condition | own; the server's filters (`filters`), sources `trends`, `conversations`, `timelines/link`, `statuses/<id>/quotes`, other servers' public lanes | — |
| Lanes from someone's wall, a search and RSS | has | 0.21.0 | `[[lanes.custom]]`: `source = "account:<id>/posts"`, `"search:…"`, `"rss:…"`; `lanes.tags_one_request`, `lanes.rss_items`, `lanes.rss_summary_chars` | `accounts/<id>/statuses` with `exclude_replies`, `only_media`, `exclude_reblogs`, `tagged`, `pinned`; `/api/v2/search`; RSS and Atom without a token | Fedicat, Subway Tooter, Phanpy, Fread |
| Rules: for a while, by name, at most N per author, by author, "Not in Home" | has | 0.21.0 | `[[lanes.custom]]`: `until`, `text_in = "name"`, `per_author`, `bundle`; `people.home_hide` | own | feather, Ivory, Subway Tooter (regexes, temporary), Raccoon for Friendica (a cap per author), Phanpy (by author), Fedilab (out of Home) |
| A library of pictures for your own lanes | has | 0.21.0 | `icon = "…"` in `[[lanes.custom]]`, "Picture" in the lane editor | own | only in fedtail |
| Sidebar sections of your own, in your order | has | 0.24.0 | `group` of a lane of rules, `lanes.section_order` | own | none |
| A lane marks itself: notes, sound, the count on the icon | has | 0.24.0 | `marks` of a lane of rules; the word `"marked"` in `notify.lanes`, `sound.lanes`, `tray.icon_count`, `lanes.languages_in`, `lists.hide_in` | own | none |
| A set of lanes of your own, the sets in the config itself | has | 0.24.0 | `lanes.preset`, `[[lanes.sets.<set>]]`, `[lanes.words.<lane>]` | own | none |

<details><summary>In detail</summary>

**Federated, Home, Local.** “Home” (`home`) — the people you follow, without bots; it opens by default. A reply in it is only yours, one to you, or one in a thread you wrote in or follow. What the followed reply to each other in threads not yours (Mastodon puts that into the home timeline) and an author going on with their own thread under the post go to Unsorted: the thread opens from its post, and a condition `kind = "self_thread"` in Home's rule brings the continuations back. In the `mastodon`, `tusky`, `fedilab` and `phanpy` sets Home is the server's, as in those clients. “Local” — your whole server. “Federated” — everything your server knows from all servers. Federated and Local are fetched only while open and have no unread counts: they are for browsing, not for reading to the end; they hold the newest `lanes.browse_keep` (200) of the whole stream, however fast a relay pours in. When the languages filter leaves less than a page in one, it asks pages older by itself while open (`lanes.browse_fill_pages`). It opens where you stood last, and when that place is gone, at the first post of the last hours (`lanes.browse_start`, `browse_start_hours`; or at the newest at once). A gap between a fresh page and what was there before is allowed in them — unlike Home, which catches up with no holes (see Catching up with no holes). When such a hole comes as the lane opens, what lies past it goes (`lanes.browse_hole`): old posts don't stand right above today's as if the stream went on; and till the server answers, a lane holding only old posts says “loading…”.

**Bots in a lane of their own.** Posts of accounts with the “bot” tick leave Home for a lane of their own, “Bots”. A bot without the tick goes into `lanes.extra_bots`: on your server — `"nick"`, on another — `"nick@server"`.

**Personal lanes.**

- “My posts” (`my_posts`) — my posts and comments.
- “Direct” (`direct`) — messages visible to the mentioned only, as a dialogue: incoming and your own outgoing ones (sent from here, from another client, met in a thread), by the post's time. Yours are read at once and don't swell the count (since 0.20). While the lane is on, the incoming ones live only here and don't double up in the others (in the sets' rules that's `apart = "direct"`); yours never go there.
- “Replies to me” (`replies`) — replies to my posts and comments, even if they @ me.
- “Mentions” (`mentions`) — where I was tagged in someone else's conversation. Both lanes are in no set by default (there it's “To me”); `lanes.enabled` turns them on.
- “Subscriptions” (`subs`) — what's new in threads I'm subscribed to (see Thread subscriptions).
- “Bookmarks” (`bookmarks`), “My likes” (`my_likes`, off by default), “Activity” (`activity`), “Follow requests” (`requests`) — below, each in its own section.

Splitting “replies to me” from “mentions” is what other clients don't do: usually it all lands in one notifications lane.

**Lists as lanes.** The server's lists are lanes of their own in the “Lists” group. Create, rename, delete, make exclusive — from the menu; add a person — with a right click on their post. fedtail rereads the lists and who is in them every `lists.refresh_minutes` minutes.

**Whose replies a list shows.** A list has a choice of which replies go into its lane: replies to anyone you follow, only to the list's members, or none. It's the server's setting, the same in every client.

**Who is in a list leaves the general lanes.** Put a person or a bot in a list — their posts, their boosts and others' boosts of their posts are read in the list's lane and disappear from the general lanes, so they don't clutter them. `hide_members`: `"all"` — so with any list; `"exclusive"` — only with exclusive ones (the server itself takes such people out of Home, fedtail carries that to the other lanes); `"off"` — don't take out. Which lanes — `lists.hide_in` (by default Home, Bots, Federated, Local). `hide_posts` (on) takes out of them whatever a list's timeline brought too, whoever wrote it: a post of someone who moved to another account while the list still names the old one.

**Who is in a list; your own order of lists.** Right click on a list on the left: “Who is in it…” — a tab with its people (and those waiting for a follow to be confirmed), each with “Take out of the list”; “Move up” and “Move down” — your own order of lists. Servers keep no order of lists; fedtail remembers it, new ones go to the end.

**Into a list — the author or the booster; only people you follow.** A boost's ⋯ menu has two items: “Author to a list (@…)” and “Booster to a list (@…)” — a relay bot is a person too, as far as a list goes. The server takes into lists only people you follow: for the rest the lists in the submenu are dead (they don't click at all), signed “follow first”, with a “Follow” item. Right click on the “♻ boosted by …” line — the booster's profile or “To a list”; the name on that line links to the profile.

**Into a list right after a follow.** The server won't take into a list someone you don't follow yet (the request waits with a locked account). fedtail remembers which list you wanted them in and adds them itself as soon as the follow is confirmed.

**Hashtag lane, following tags.** "#tag everywhere" opens a tag's lane (and a click on a tag with `card.tag_click = "everywhere"`). Follow a tag — with the button in its lane's header; the server mixes followed tags into Home, and fedtail offers them first when you type `#`.

**A tag as its author writes it, as on Point.** That author's posts with the tag — the first item of the tag's menu, and with `tag_click = "author"` a click on the #tag opens them at once; on top — "#tag everywhere" (the tag's lane on your server) and the author's profile. `tag_click = "everywhere"` — a click opens the tag's lane at once. Every interface and the phone.

**A tag's menu on a click.** A click on a #tag in a post (a right click, a long press on the phone — always) opens the tag's menu: that author's posts with it, #tag everywhere, follow the tag or stop, into the lanes…, mute it or show it again — each as it stands now. In the windows — by the mouse, on the web page and the phone — by the word, in the terminal — as a list.

**My likes.** The posts you liked. The lane is off by default.

**Bookmarks.** “Bookmark” — with the button under a post (`card.bookmark_button = false` moves it into the ⋯ menu), the `m` key or the command `~ #a3f`. The server keeps bookmarks, so they are shared with other clients.

**Trends.** Popular tags, links and posts, as your server counts them. GoToSocial doesn't count trends.

**An empty live lane says why it's empty.** If the server turned the public timelines off (or gives them to its own users only), Federated and Local don't hang empty in silence: fedtail says the server turned them off.

**Filtering a lane by media and boosts.** Over a lane you can leave only text, only pictures, gifs, video or only boosts. It's a quick look, not a setting: after a restart everything is as it was. Something rare (video) doesn't come a post at a time: "Older" with the funnel on asks several pages at once till some ten pass it — `lanes.funnel_fill_pages`; a browse lane fills itself so too.

**The tools over a lane, each apart.** `lane_tools` is a list: info (the lane's note and "N new" by the title; in the terminal, the line over the lane), filters (All / Posts only / Unread, Home's quick filters), conversations (Feed / Conversations), media (the funnel), to_new ("↓ To new"; on the phone the floating "↓ N" — `phone.to_new` also places it, both must allow), read_all ("Mark all read"; on the page the ✓ in the top bar), clear ("Clear" in event lanes), refresh (the refresh button; pulling a lane down on the phone still refreshes), older ("Older…" at a lane's end; with `older_ahead` the lane still loads by itself). The lane's title stays; a header left with nothing is not drawn. The terminal knows only info. In the settings, a tick for each word.

**The window's own tools beside the lanes, each apart.** `sidebar_parts` is a list: account (my picture, name and @handle at the top of the column; on the phone the picture and the line of the overview), write ("Write" / ✎ everywhere outside the editor, the phone's ✎ too), search (the search box in the column), wide (↔ full width), columns (❯ columns), counts (the unread numbers by the lanes and by a folded group; the window title's count has `icon_count`). The ≡ menu button never goes. The page and the phone have no search box in the column, the phone no ↔ and ❯, the terminal knows only counts. In the settings, a tick for each word.

**Repeated boosts don't bring an old post up again.** A post comes into a lane once — as itself or with its first boost. A boost of a post this lane has had already, or one already read (in a thread, in another lane), is not shown and not counted as unread; the post stays where it first came. `repeat_boosts = true` — every boost again, as everyone does. The server (Mastodon) drops a repeat only if the original was among the last ~40 posts of the feed — that's why old posts kept surfacing again and again.

**A boost of a post that came in another lane doesn't come again.** A post comes into fedtail once for every lane: if it was somewhere already as itself (its author followed — it is in home) or with someone's boost, its boosts in other lanes (a list of bots, a second and a third bot boosting the same) are not shown and not counted as unread. The very same boost come into home and a list at once is no repeat; a boost of yours always shows. `repeat_across_lanes = true` — a repeat only within one lane.

**All / Posts only / New; Feed / Conversations.** Over a lane, two switches. “All / Posts only / New”: with all the comments, only top-level posts, or only what's unread. “Feed / Conversations”: “Conversations” gathers a thread into one card, like conversations on Point. Which of them stand over a lane — its rule: `switches = ["posts_only", "unread_only"]` (“Switches” in the editor). In which lanes “posts only” is on from the start — `lanes.posts_only`. Every quick filter — these, a lane's own, the media funnel, Activity's — holds until the program closes; kept between runs with `reading.remember_choices = true`.

**Find in a lane.** `Ctrl+F` finds in the open lane by text, nick, `#id` and picture captions. It searches its own database and doesn't ask the server, so it works offline too. `Enter`, `↓`, `F3` or `Ctrl+F` again — to the next match, `Shift+Enter` — to the previous one.

**Find in every lane at once.** The “In every lane” tick in the `Ctrl+F` bar: you remember a phrase but not where you saw it. It searches everything stored in every lane at once (in the sidebar's order, newest to oldest in each, a post once), the counter says which lane the match is in; the next match opens its lane by itself and loads it down to the post. The tick is remembered.

**Finding people, tags and posts.** Search on the server: people, tags, posts (as far as the server indexes them), and a link to a post or a profile — the server finds it and fetches it.

**A lane of several tags.** Type `#грузия #georgia -#politics` in the search: one lane of all these tags opens — any of them, `+#tag` must be there, `-#tag` — without. The “＋ to lanes” button keeps it on the left, in the “Tags” group; it is fetched while open, like Federated. The same lanes can be described in the config, `[[lanes.tag_groups]]` (name, any, all, none). The server needs a request per tag (GoToSocial reads only one tag at a time), fedtail puts them together itself, without repeats.

**Columns side by side.** Several lanes on screen at once, in columns. By default — one lane at a time; the ❯ button at the top left (next to ≡ and ↔) turns columns on for now, and the window starts as `window.open_columns` says. A click on a lane on the left adds a column (or scrolls to it), ✕ takes it away, ‹ › move it; the set is remembered. These are the same lanes as in the single view: place, filters and read marks are each their own, and Federated and the other browse lanes keep updating while they stand in a column. On the web page (since 0.20) the same, by ❯ on the lane's bar: the lane in focus has its bar, keys and Ctrl+F, a click on a column beside brings it into focus; whether columns are on the browser remembers, at first as `window.open_columns` says; at a phone's width, one lane.

**A messenger's layout: a roster and a messages window.** fedtail as a messenger of the 2000s — QIP, the Mail.ru Agent, Psi. The **roster** is a narrow window, and fedtail starts with it: me and “N new in Activity” on top, a search line, folding groups — the lanes, followed threads and private talks (“Threads”, “Talks”, the freshest `window.roster_threads`) and “People” — whom I follow who follows me back (asked once a day). A group says “(15)”, or “(2/15)” when two of its items have something new; an item has its count, a line of its newest post and a face. A double click or Enter opens it, hovering a person shows their card, as in QIP. At the bottom the menu, the accounts and ⚙ — how the roster looks: compact, without the header, the search or the buttons, only what's new, without groups, above other windows (`window.roster_on_top`). Closing the roster closes fedtail (to the tray with `window.close_to_tray`); the tray icon hides and brings back both windows. The **messages window** is the main window without the sidebar: every lane, thread, profile and talk opened is a tab of its own, in more rows when they don't fit; ×, the middle button or Esc close one, and with the last the window goes (`window.split_tabs` — whether to keep the tabs for next time). A person opens as a talk with only our private messages. The **input line** is always under the posts, a bar that drags between them: in a thread it answers the thread (a private talk stays private), in a talk it writes to that person privately, in a lane — a new post; Reply on a card leads here too. Who sees it, a content warning, pictures, the language, the spelling checked; “⋯” — emoji, from which account, sensitive media, and the full editor with what is typed (a poll, “Later”, drafts, the preview). What is typed is kept as a draft (`post.drafts_autosave`); a picture without a description or a text in another language than marked goes to the full editor, which asks. It also takes the command line's commands (`window.dock_commands`: “#a3f text”, “! #a3f”, “?” — Enter). **Faces** (`appearance.faces`): over a lane, in one line, the author of the post under the pointer (or the cursor, or the newest whole on screen): name, address, whether we follow each other, Follow, Add to list, a private message, the profile; by the input line — whom I write to. The Agent's themes have a column on the right instead: theirs by the posts, mine by the input line. A grey silhouette while there's no face. **Pictures on buttons** — the messengers', from the theme's set (`appearance.icons`): on the input line, the author's bar, the roster (only in the split layout, or anywhere with `"additional"`), and on Reply, Favourite, Boost, Thread, Bookmark, who sees a post, the menu and the lanes in any layout; a flower for a person in the QIP themes, an “@” in the Agent's, a star in Psi's; the `psi` theme brings Psi+'s own pictures (the Crystal and Stellar iconsets, GPL). The theme decides how it all looks: the faces — `shape.faces`, the roster's items — `roster_rows`, the tabs — `tab_rows`, the pictures — `shape.icons` and the theme's `icons/` folder (docs/en/dev/layouts.md).

**Collections of people (Mastodon 4.6).** Shared sets of accounts (Mastodon 4.6): yours — made, named, described, shown on the profile or not, deleted; someone into one from their profile (if they allow being in collections) and out again; other people's from their profile; the ones you're in — leave them. A server without collections (GoToSocial) — no item.

**Another server's public timeline.** ≡ → “Another server's lane…”: a server's name — and its Local, as anyone sees it without logging in, page by page. The posts come through your server, so liking, replying and opening threads work as usual. Many servers close their lane to strangers (GoToSocial always) — fedtail says so. That server sees your address, as a browser opening it would.

**A link's timeline (Mastodon 4.3+).** “Who else shared this link” in a post's menu — see the line of that name under “Profiles”. GoToSocial can't do it.

**Free lanes: a lane you assemble yourself.** A lane made of rules, first version: where a post came from (home, local, federated, mentions, mine, bookmarks, likes, followed threads, lists, tags), who (me, the followed, my server, bots, `@nick@server`, a domain), what it is (a post, a reply, a reply to oneself, a boost, a self-boost, a quote), whether it's to me (a reply to my post or comment, a mention, private), what is in it (pictures, video, a CW, links, tags, the language, words), what a boost is of (mine, someone's, seen already), its age, its likes. A lane stands in “Personal” (or `group = "standard"` — in “Timelines”), in its place in `lanes.enabled` (`"custom:name"`) or at the end, and fills from what is stored already; anew when the rule changes. Quick filters: a condition with `switch` is a choice in the lane's header, one with `shown = false` is hidden (from the counts too) until chosen; “Older” — a page from each source through the rule; “Unsorted” (`lanes.unsorted`) — what came and no lane took. Events (likes, boosts, follows, polls) — a condition with `event`: a line among the posts, by time, never unread; follow requests stay in Activity. Whether someone follows me, mutually, the bell and hidden boosts are asked of the server only when a rule asks about them. The plan — `docs/en/dev/feeds.md`.

**Federated and tags wider than your server.** Servers in `lanes.federated_extra` — their public lane comes into Federated while it's open; in `lanes.tags_extra` — their tag lanes come into your lanes of tags (a lane of #linux takes #linux from them too). Each new post is fetched into your server by its address, so it is answered and liked as any other, and your server knows it from then on (its Federated, a tag search). Gently: a server every `extra_minutes`, up to 20 posts; lanes closed to strangers (GoToSocial always, many Mastodons) are left alone for a few hours. Your server can take a tag's posts from a relay itself, too: a matcher `#linux` on the relay subscription.

**The lane editor.** The ≡ menu → “Lanes…” (and a right click on a lane → “Edit the lane…”; on the phone ⋮ → “Lanes…” and ⚙ on a lane): on top the set — “as in” fedtail (the default), Mastodon, Tusky, Phanpy, Fedilab — “Take” and “Take all of yours away” (the set as it is); then every lane in its order — up, down, hide, show, a new lane, delete one's own, “As in the set” for a changed one. “Edit…” — the lane as a form: title, picture, section, sources, how it's read, the order; over the form its conditions in words (“The author: I follow · Kind: a reply”), “Takes” and “Keeps out”. A condition is put together from parts with no syntax at all: “Ask” at the key wanted (the author, the kind, what the post has, the event, the language, words…) and tick the values, typing what the list hasn't (@nick@host, tag:x, “>10”); every “Takes” has its quick filter and “hidden till chosen”; a whole condition can be typed as a line too (“author: me, followed; kind: post”, “*” — every post). What doesn't read is said, and nothing is written. Everything goes into config.toml at once (a set's lane changed here becomes one of your own, of its name) and shows at once; the same in the windows, the terminal, the web page and on the phone.

**“Unsorted”: no post gets lost.** A safety net for the rules: whatever came from a read-through source (home, mentions, mine, lists…) and no lane took lands here. Not here: what another lane holds; posts of people put in a list (read in the list's lane); browse sources (federated, local while lazy) — they'd drown it. A post a lane takes later leaves. The lane is shown only while something is in it; `lanes.unsorted = false` hides it for good and stops collecting — when you deliberately don't want it.

**How fresh the lanes are, in the status line.** “⟳ updating the lanes…” while a round asks the server, “updated at 14:32” once it came through, “⚠ no answer from the server since 14:20” when rounds fail — so a lane with nothing new reads as nothing new, not as a dead network. In the windows — at the right of the status bar, in the terminal — in the header, on the web page — on the lane's bar, on the phone — under the lane's title and on the overview; with slow mode — beside its time.

**Only the languages you read.** Posts in languages not in `lanes.languages` leave Federated, Local and the tag lanes (`lanes.languages_in`; not Home: whom you follow, you read whole). When the author didn't tag the language or tagged it wrong, fedtail guesses: the script gives away Chinese, Japanese, Korean, Arabic, Georgian, Cyrillic (Ukrainian and Belarusian by their own letters) at any length; Latin text — python3-langdetect, if installed, on posts of `lanes.detect_min_words` words and more; its dictionaries are loaded only when a guess is needed, and only the Latin and Cyrillic ones (`lanes.detect_among`, some 11 MB instead of 60, since 0.22.0). A post whose language can't be told stays. Not an exact sorting — a guard against floods in languages you don't read.

**Sets of lanes “as in other clients”.** Every lane is a rule, and the sets are sets of rules ready to use: fedtail's (Point-style), as in Mastodon (web), Tusky, Phanpy; chosen with `lanes.preset`, on the settings page too. Every set is written out in `config.toml` itself (`[[lanes.sets.<set>]]`, the first chapter): to read and to change, and a set of your own goes beside them, named in `lanes.preset`. A `[[lanes.custom]]` of the same name takes one lane of a set's place. Other clients' one “Notifications” is two lanes here for now, Mentions and Activity.

**“To me”: replies and mentions in one lane.** Replies to me and mentions of me — one lane with the quick filters “Replies” and “Mentions”; by default instead of the two lanes (they stay — whoever wants them apart puts them in `lanes.enabled`). Private ones — in “Direct”, while it's on.

**Home's quick filters: tags, boosts, threads with news.** Beside “All / Posts only”: “Tags” — what followed tags brought, not people; “Boosts”; “Threads with news” — posts whose threads have unread replies (followed threads; your own are followed by themselves), the replies themselves inside the thread.

**Home without other people's conversations.** Mastodon puts into the home timeline what the people you follow reply to each other — bits of conversations you have nothing to do with. Home keeps a reply that is yours, to you (or mentioning you), in a thread you wrote in, or in one you follow — whoever wrote it, followed or not: such answers come from the checks of followed threads and from the mentions, the server's home timeline doesn't give them. A stranger's post mentioning you outside a thread stays in To me. Home's rule as an older version wrote it into the config, unchanged since, reads as the new one, and `--update-config` rewrites it in the file; an author going on under their own post is read in the thread. The rest waits in Unsorted. The `mastodon`, `tusky`, `fedilab` and `phanpy` sets keep the server's Home, as those clients do.

**Important people.** Posts of those you rang the bell on, as a lane of their own. Shown once there is anything in it: while no bell is on, it isn't in the sidebar either.

**Lanes of rules: order by counts, “what did I miss”, “Why is it here?”.** `sort = "likes"` (or `replies`, `boosts`, `density` — all per hour of age) — the best on top; `mode = "catch_up"` with `window = "12h"` — only what came within the window; `filter_context` — the server's filters of that context hide or fold the lane's posts. A condition may hold an `any` of its own — an AND of ORs (`author: followed; any: [has: image] [kind: reply]`). Sources `trends`, `direct`, `bubble`, `account:<id>`, `link:<url>`, `quotes:<id>`, `remote:<host>`. “Why is it here?” in a card's menu and `fedtail --explain-lane NAME` — which condition took the post or what kept it out; a lane no source can fill is marked ⚠ in the editor. A post in several lanes rings once, by its most personal lane; replies whose rules ask about the parent get it fetched before they are sorted.

**Lanes from someone's wall, a search and RSS.** Sources of lanes of rules: `account:<id>` filtered by its server — `/posts` (no replies), `/media`, `/noboosts`, `/pinned`, `/tag:linux`; `search:words` — what a search finds; `rss:https://…` — a site's feed (RSS 2.0, RSS 1.0, Atom), each item a read-only post: open it, bookmark it (here), not like or answer it. The "extra" set has the "Network" lane (Federated without your server) and "Strangers' mentions". `lanes.tags_one_request` — a lane of tags in one request where the server can (Mastodon).

**Rules: for a while, by name, at most N per author, by author, "Not in Home".** A condition's `until = "2026-11-01"`: after that date it's as if it weren't there (a mute for a week, a lane for a trip). `text_in = "name"` — words (and regexes) in the author's name and @nick too. A lane's `per_author = 3`: at most three newest posts of one person; `bundle = "author"`: each one's posts together, the busiest first ("At most from one author" and "Put together" in the editor). `people.home_hide` — on the profile of someone you follow, "Not in Home": their posts leave Home, the follow, lists and the bell stay. The "extra" set has "Strangers' mentions".

**A library of pictures for your own lanes.** 44 pictures — people, a heart, fire, a newspaper, RSS, a magnifier, a camera, film, notes, a book, code, a gamepad, mountains, a fish, a car, a plane, a cup… Each theme colours them in its own style, as its own pictures; a theme's own file of that name wins. In the lane editor — with the picture and its name.

**Sidebar sections of your own, in your order.** A lane stands in the sidebar section its `group` names: `standard`, `personal` or any word of your own — it makes a section called that (in the lane editor: "…or a new section"). `lanes.section_order = ["personal", "Work", "standard"]` sets the sections' order: those not named follow in the sets' order, your own after them. The server's lists and the lanes of tags are the sections `lists` and `tags`, and can be moved too. The sets' sections, their order and titles live in the sets' file, not in the code.

**A lane marks itself: notes, sound, the count on the icon.** The options that pick lanes name none by default: they say `marked` — the lanes whose rules mark themselves for it. `marks = ["notify", "sound", "icon_count"]` on a lane of your own (in the file or in the lane editor) — and its news brings a note and a sound, and its unread goes into the number on the icon, whatever the lane is called; `languages` turns the languages filter on in it, `hide_listed` takes out the posts of people put in lists. The sets mark the very lanes those options used to list. A list of lanes by name of your own works as before, and together with `marked`.

**A set of lanes of your own, the sets in the config itself.** The first chapter of `config.toml` is the lanes, its first option `preset`: which set is at work. Every set fedtail comes with is written out there, a table a lane: to read and to change. A set of your own — copy any under your name and name it in `preset`, or in the lane editor put the lanes as you want them and press "Save as a set…": it writes the lanes as they are now (the order, the hidden, the changed ones) and chooses the set. A set written in your file stays yours: a later version's changes to that set do not reach it. With `sync.lane_rules` a set of your own travels to the other devices with its name.

</details>

---

## Threads

| What | Status | Since | Config | API / protocol | Others |
|---|---|---|---|---|---|
| A thread as a tree, comments numbered | has | 0.1.0 | `card.thread_indent_max` | `statuses/:id/context` | Phanpy — indented; numbers only in fedtail |
| Over a reply — what it answers | has | 0.1.0 | `card.show_reply_context`, `card.reply_context_chars` | `in_reply_to_id` | Sengi and Megalodon — similar |
| A reply comes into a lane with what it answers | has | 0.22.7 | `card.parents_first` | `GET /api/v1/statuses/:id` | no: elsewhere the strip fills in later or isn't there |
| A whole thread: replies from the author's server | has | 0.3.0 | `threads.complete_threads` | the `replies` collection over ActivityPub, `search?resolve=true` | only in fedtail (Mastodon 4.5+ does it on the server) |
| A thread grows when Mastodon has gathered the replies | has | 0.8.0 | `threads.complete_threads` | the `Mastodon-Async-Refresh` header | Mastodon web |
| Thread subscriptions, as on Point | has | 0.2.0 | `threads.auto`, `threads.interval_minutes`, `threads.active_days`, `threads.max_threads`, `threads.leave_mutes`; the thread header's button — `window.thread_tools` (`"subscribe"`) | own | only in fedtail |
| Mute a thread | has | 0.11.0 | — (an item of a post's ⋯ menu, only on demand; `card.hover_tools` has a tool for it too, `threads.leave_mutes` — what it does to the subscription) | `statuses/:id/mute` and own | Mastodon web, Tusky, Ivory |
| Long texts and events | has | 0.14.0 | `card.long_form` | ⋯ → “📄 Read it whole”: `Article`, `Page`, `Event` from the author's server | — |
| A thread with new replies shows on its card | has | 0.21.0 | `card.thread_news` | own (followed threads) | — |
| Threads: where replies come from, growing by itself, only the followed, by branch, "Around this post" | has | 0.21.0 | `threads.thread_from`, `threads.thread_recheck_minutes`, `threads.thread_recheck_for_minutes`, `threads.thread_followed_only`, `threads.thread_progress`, `card.around_post` | `statuses/<id>/context`; the replies collection on the author's server; `timelines/home` with `max_id`/`min_id` | Fedilab, Ivory, Mona (thread modes), Tuba (checks by itself), Pipilo (only the followed), Voyager, Thunder (branches), Subway Tooter (around a post) |
| Comments: a thread a card, opened at the first new comment | has | 0.21.0 | the `commented` word in `lanes.enabled` (fedtail's set has it; the others: the extra set); `view = "threads"` and `threads_shown` on a lane of your own; `threads.auto` | own | Point (subscriptions), Juick |
| Where a thread opens: at the post or at the first new comment | has | 0.21.0 | `threads.open_at`; a lane of rules — its own `open_at` | own | Point, Juick (not fediverse clients) |
| A thread's folded branches remembered | has | 0.24.0 | `threads.remember_folded` | own | Voyager, Thunder (Lemmy clients) |
| A thread as a flat list: in the order they came, the newest at the bottom | has | 0.24.1 | `threads.thread_layout`, `threads.reply_to_number` | own | Point, Juick, forums |
| "To the next new one" in a thread | has | 0.23.4 | `threads.next_new` | own | Point, Juick (not fediverse clients) |
| Following the replies to all of someone's posts | has | 0.22.0 | `people.watch_replies` | own (their posts and their threads' `/context`) | only in fedtail |
| A thread's new comments stay lit while it is open | has | 0.24.0 | `threads.highlight_new` | own | Point, Juick (not fediverse clients) |
| A thread opened again is opened anew | has | 0.25.3 | `threads.reopen_anew` | own | — |

<details><summary>In detail</summary>

**A thread as a tree, comments numbered.** A thread opens as a tree: every reply under what it answers, every comment numbered `/1`, `/2`, `/2/1`, as on Point and Juick. The command line can address a comment by its number.

**Over a reply — what it answers.** Over a reply in a lane, a strip “↪ in reply to…” with the start of the original post; a click opens the whole thread. No reply in a lane hangs as a scrap.

**A reply comes into a lane with what it answers.** A poll's posts and an "Older" page show once the parents of their replies are fetched (30 seconds at most, the rest after): the “in reply to…” strip is there from the start and doesn't grow under the reader later, the lane doesn't move. On a slow server the new posts come a few seconds later.

**A whole thread: replies from the author's server.** Your server knows only the replies that reached it, so other people's threads have holes. Open a thread — fedtail reads the list of replies straight from the author's server and asks your server to fetch what's missing; the thread grows by itself a couple of seconds later. Requests to other servers go without your token. `false` — make do with what your own server knows.

**A thread grows when Mastodon has gathered the replies.** Mastodon 4.5+ gathers missing replies itself and says when it's done; fedtail waits for that signal and rereads the thread.

**Thread subscriptions, as on Point.** The server tells you only of replies that mention you: if two people answer each other under your post, you won't know. fedtail itself rereads the threads you're subscribed to every `threads.interval_minutes` minutes (a thread quiet for an hour — three times less often, for a day — 12 times, for three days — 36) and puts what's new into the “Subscriptions” lane. Threads take at most a quarter of what the server still allows in its rate-limit window: the lanes come first. Subscribe — in a post's ⋯ menu, with the button in the thread's header or the command `S #a3f` (`U #a3f` — unsubscribe). `threads.auto` — what to subscribe to by itself: `"posts"` — your own posts, `"comments"` — threads you comment in; since 0.22 also the threads of posts you boosted (`"boosts"`), liked (`"likes"`), bookmarked (`"bookmarks"`), quoted (`"quotes"`), voted in (`"votes"`) — news in them from then on. A thread quiet for `threads.active_days` days is not checked any more; one round checks at most `threads.max_threads` threads. Replies to you come to “Replies to me”. Unsubscribing mutes the thread's mentions as well (replies there tag everyone in it by themselves); `threads.leave_mutes = false` — leave “Subscriptions” only.

**Mute a thread.** Notifications from the thread stop coming and its subscription goes. A server that can do it remembers it for all clients; where it can't (GoToSocial), fedtail mutes the thread itself: its mentions are dropped as they come — even replies to posts of the thread it never saw. The item in a post's ⋯ menu is always there.

**Long texts and events.** Articles from WriteFreely, Ghost, Plume, Lemmy posts, Mobilizon events. The Mastodon API flattens them into an ordinary post with the text cut. The ⋯ menu of such a post has “📄 Read it whole”: fedtail takes the full text straight from the author's server over ActivityPub, for an event — also the time and the place.

**A thread with new replies shows on its card.** A post whose thread you follow and which has unread replies has a highlighted line “🔔 3 new in the thread” under it, in any lane; the line opens the thread. Read the replies — the line goes.

**Threads: where replies come from, growing by itself, only the followed, by branch, "Around this post".** `thread_from`: "local" — only what your server knows; "mixed" — at once, the missing ones fetched from the author's server and the thread grows; "remote" — the author's server first, the thread opens whole. `thread_recheck_minutes` — an open thread asks about new replies by itself. `thread_followed_only` — only the replies of people you follow and yours (and what they answer). In a thread `]` / `[` — between top-level comments, `-` — fold a branch (the windows, the terminal). `thread_progress` — "⇣ fetching replies: 3 of 12" in the thread's head, then how many came. `card.around_post` — the post menu's "Around this post": what was in Home just before and after it.

**Comments: a thread a card, opened at the first new comment.** Your posts, threads you commented in (`subs.auto`) and those followed by hand: a card a thread, under it "14 comments · 1 new · who: “…”". A click opens the thread right at the first new comment. In fedtail's set (since 0.22) every such thread, those with something new together where reading starts, past the "new below" line (newest first — over the "read below" line): `threads_shown = "all"`. In the extra set, as on Point, only the threads with news: one read stays while you're in the lane and goes when you come back. Shown by default in fedtail's set, turned on in the lane editor for the others; the same thing — `view = "threads"` on a lane of rules of your own.

**Where a thread opens: at the post or at the first new comment.** One setting for every card: `"post"` — the thread stands at the post, `"first_unread"` — at the first unread comment (none — at the post). A lane of rules may decide for itself ("Commented posts" — at the first new one); "🔔 N new in the thread" always goes to the first new one. Every interface and the phone.

**A thread's folded branches remembered.** A comment's branch folds: `-` in the windows and the terminal, “− N” on the web page and the phone. While the thread is open it stays folded, even as the thread grows; “to the next new one” into a folded branch shows it again. With `remember_folded = true` (off by default) what is folded is remembered between runs too, one for every interface of the profile; kept for the last 300 threads.

**A thread as a flat list: in the order they came, the newest at the bottom.** `thread_layout = "flat"` — every comment of a thread in the order they came — by their numbers: /1, /2, /3 in a row, one level under the post, the newest always at the bottom (by the time written the numbers would jump: an answer from a slow server gets the next number and goes to the end); who answers whom — by the number: "/34 in reply to /12", a click goes to /12 (in the terminal the ^ key; `threads.reply_to_number`: `"flat"` — in a flat thread, `"always"` — in a tree too, `"off"` — never), the numbers the same as in the tree. `"tree"` (the default) — branches, each under the one it answers. The core decides — every interface and the phone.

**"To the next new one" in a thread.** In an open thread's head — "↓ To the next new one (N)": the new comment after the one on top of the screen, none after it — the first new one above. A branched thread's news is not sought by eye. A button in the windows and on the web page, a floating "↓ N" on the phone (the arrow up when the next new one is above), the N key in the terminal; which comment is next, the core decides.

**Following the replies to all of someone's posts.** A rare one: seeing who answers some account — a bot of yours, say. With `people.watch_replies = true` a profile has "Follow replies to all their posts": their latest 10 posts' threads followed at once, each new one's as soon as a round brings it (their posts are asked every round). The replies go to the lanes of followed threads — Comments, Subscriptions. Off by default — not even the button.

**A thread's new comments stay lit while it is open.** The comments that were new when a thread opened keep a tinted background until the thread is closed — though on screen they count as read at once and lose their mark of the new. New is unread, or come since this thread was last open — even if already read in Home or “To me” (fedtail remembers the last 300 threads). Those that come while it is open are lit too. The colour is the theme's colour of the new. `false` — only the usual mark of the new.

**A thread opened again is opened anew.** A thread opened again while its tab is still open (from a card, a notification, a link) is opened anew in the same tab: read again from the server, lit what is new now — not what was new the first time —, standing on the post it is opened from now (or its first unread, as `threads.open_at` says), "you came from here" over it. The tab is found whichever post of the thread opened it. `false` — the tab is only brought forward, as it was left. The terminal, the web page and the phone have no tabs — a thread is opened anew there anyway.

</details>

---

## Read marks and place

| What | Status | Since | Config | API / protocol | Others |
|---|---|---|---|---|---|
| Oldest on top, nothing jumps | has | 0.1.0 | `reading.order`, `reading.start_at`, `reading.on_new` | own | only in fedtail |
| Catching up with no holes | has | 0.1.0 | `reading.page_size`, `reading.catch_up_limit`, `reading.late_hours`, `reading.late_minutes`, `reading.late_at_end` | `min_id`, `max_id` | only in fedtail |
| When a post counts as read | has | 0.1.0 | `reading.mark_read`, `reading.read_button`, `reading.dwell_ms`, `reading.unfocused_seconds`, `reading.replied_is_read` | own | only in fedtail (the manual mode) |
| Your own posts are always read | has | 0.13.0 | `reading.own_posts` | own | — |
| The first run doesn't start with a pile | has | 0.1.0 | `reading.first_run_mark_read` | own | — |
| The reading place is shared with other clients | has | 0.8.0 | `sync.sync_markers`, `sync.mentions_by_marker` | `/api/v1/markers` | Mastodon web, Tusky, Ivory, Phanpy, Ice Cubes |
| Read marks, thread subscriptions and lane order shared by all your devices | has | 0.18.0 | `sync.url` or `sync.folder` (none — no sync), `sync.read`, `sync.threads`, `sync.lanes`, `sync.drafts`, `sync.activity`, `sync.tiles`, `sync.lane_rules`, `sync.interval_seconds`, `sync.net_quiet_minutes`; `fedtail sync status\|key\|join\|login\|now` | own: a fedtail-sync server (one file, `fedtail_sync.py`, fedtail-syncserver), a shared folder or WebDAV; on a server the journal is the key's, made with an invite code — no login | only in fedtail (markers are just the place in Home and notifications) |
| Only the cards near the screen are in memory | has | 0.11.0 | `reading.render_limit` | own | only in fedtail |
| Esc draws a curtain instead of closing the window | has | 0.3.0 | `window.esc`, `window.start_lane`, `window.tiles` | own | only in fedtail |
| A draft's pictures travel with it | has | 0.22.0 | `sync.drafts`; the server: `max_media_kb`, `media_quota_mb`, `media_keep_days`, `media_per_minute` | own: `PUT/GET/DELETE /v1/media/<name>` of fedtail-sync, `media/` in a folder | only in fedtail |
| Sync: WebDAV spoken directly, the journal packed | has | 0.22.0 | `sync.webdav`, `sync.webdav_user` | — | — |
| New posts wait for Refresh | has | 0.21.0 | `reading.on_new = "hold"` | own | Elk |
| News behind the filters still counts | has | 0.22.4 | `reading.count_filtered` | own | only in fedtail |
| Sync set up in the window step by step, a new device by a password alone | has | 0.21.0 | ≡ → Sync (or a click on "⇅"); `sync.url`, `sync.folder`, `sync.webdav`; `fedtail sync keep` / `unlock`; the "⇅" mark goes with `window.status_bar` | own: the key in the journal, sealed by a password (scrypt + AES-GCM) | only in fedtail |
| Sync through a folder on the phone — by picking the folder | has | 0.23.0 | ≡ → Sync → "Choose a folder" (`sync.folder` = a `content://…` address) | Android's Storage Access Framework (the folder picker, a lasting permission) | — |
| "A device joined" in Activity — on it and on the others | has | 0.22.3 | `sync.device_name`; `event = "device"`; can't be turned off | own: the device's name in every batch of the journal (sealed by the key) | only in fedtail |
| A lane without a seam: older posts come by themselves | has | 0.21.0 | `reading.older_ahead` | own | Mastodon web, Tusky, Phanpy, Ivory |

<details><summary>In detail</summary>

**Oldest on top, nothing jumps.** `reading.order = "oldest_first"` — oldest on top, you read downwards, like RSS or Point (`"newest_first"` — as everyone does). `reading.start_at = "first_unread"` — open a lane and you stand where you stood in it last, in any interface (read in the window — the terminal, the web page and the phone open there too); read on further on another device (sync brings the read marks) — at the first unread after them; else at the first unread (`"newest"` — at the freshest). `reading.on_new = "keep_position"` — new posts come and the place doesn't move, only the counter grows (`"jump_to_newest"` — jump to the new).

**Catching up with no holes.** Lanes meant to be read to the end catch up forward from the last known post, page by page (`page_size` posts a request, up to `catch_up_limit` a poll — the rest on the next one). A server numbers a post by when it was written, so one delivered late stands back among what was fetched already, and "newer than the newest" never brings it: every `late_minutes` the lane is looked `late_hours` back and the late ones are picked up; one the live stream has named, standing behind the newest, at once (without it a device asking often lost them, one asking seldom had them, and the phone's counts and the desktop's differed); at a start what is new is shown first and the late ones looked for after, and the time of the last look is kept between starts. A late one goes to the lane's end — after what was last in it when it came (what comes later goes below) — marked "came late, at 15:12" — where you read, not back among what was read, where it goes unseen (`late_at_end`; false — back, by when it was written). So the local copy has no holes and you can read strictly in order. The “load what's missing” button other clients keep fixing (Fedilab in 2026 — half a dozen fixes about holes and jumps, some on GoToSocial) isn't needed here.

**When a post counts as read.** `"on_scroll"` — when you've scrolled past the whole post and the feed stood `reading.dwell_ms`, or the screen went over all of it while you scrolled by hand (pictures flipped through quickly too); a window without focus — only while scrolled by hand and `reading.unfocused_seconds` after (one rule in every interface, since 0.22.0); `"on_open"` — the whole lane as soon as you open it; `"manual"` — by hand only: “All read” over the lane, “Mark read” and “Read up to here” (this one and everything older) in the ⋯ menu. In the manual mode a lane always waits exactly where you stopped, even reading one post at a time. `reading.read_button = true` — a ✓ button under each unread post. The menu items work in any mode. A post you answered (from any client) counts as read; `replied_is_read = false` — it doesn't.

**Your own posts are always read.** A post you wrote is read, wherever it came from: from Tusky at night, through a thread, fetched after a restart.

**The first run doesn't start with a pile.** At the very first run, everything fetched counts as read.

**The reading place is shared with other clients.** Read Home or mentions to the end on the phone — here it's read too, and the other way round. Works with Mastodon, GoToSocial, Akkoma — if that client tells the server its place: Mastodon's web, Ivory, Phanpy do; Tusky keeps its place in Home to itself and shares only notifications. The notifications' place another client moved doesn't mark mentions and replies read here (`sync.mentions_by_marker`): a glance at Tusky's notifications isn't reading the answers. `false` — read marks live in fedtail only.

**Read marks, thread subscriptions and lane order shared by all your devices.** Read a post on the laptop — it's read on the desktop; follow a thread, leave it or mute it, move a list or save a tag lane — so it is on the other devices. Sync is a service of its own: it works only when the config has `sync.url` (or `sync.folder`); without it there is none, and the right of the status bar says so (“⇅ off”, “⇅ 21:40”, “⇅ !”), as does About. Marks fedtail makes by itself (everything read on the first run, older history, your own posts) stay home: a new device won't read the desktop for you. Each device writes a journal of what it did; the journals meet on a fedtail-sync server or in a folder all the devices see (a NAS share, WebDAV, Syncthing; on the phone the folder is picked with “Choose a folder” — Android lets an app only into one picked so). The journals are sealed with a key only your devices have: the store doesn't see what you read. The first device makes the key; `fedtail sync key` shows it, `fedtail sync join` carries it to another. To the sync server fedtail gives not its own token but a separate one that can only tell “who am I” (`fedtail sync login`). Setting up a server of your own — docs/en/sync.md. With `sync.lane_rules` the lanes themselves travel too — which, in what order, your own, their languages and the counting window, so the devices' numbers agree; ≡ → Sync — "Send my lanes to the other devices", and for each device whether it takes the lanes. No network for a moment (a lift, a tunnel) shows on the Sync page, but a message pops up only once it lasts `sync.net_quiet_minutes` in a row.

**Only the cards near the screen are in memory.** A lane of any length keeps widgets only for the cards on screen and a screen above and below (since 0.22: before, 40 to 120 cards with all their pictures, some 18 MB a lane); the other posts are only a place of their height. Scrolling builds the cards coming near and lets go of those gone far, remembering what was done to them (a warning opened, a translation shown). What you read doesn't move: the card on top of the screen holds it. At most `render_limit` latest posts are kept, older ones with the “older” button; where you stopped and a page above it stay, however many new ones come. A thread and a profile are built whole.

**Esc draws a curtain instead of closing the window.** Esc closes what's on top (a picture, the search), and the last Esc with `window.esc = "curtain"` draws a curtain over all lanes: the window stays, the counts on the left, nothing on the right, and nothing is marked read — open it in the morning and the new has piled up. `"tray"` — off to the tray, `"off"` — nothing. What to start with — `window.start_lane`: `"none"` (the curtain, Enter opens the last one), `"last"` or a lane's name. `window.tiles` — the lanes as tiles under the opossum, by the sidebar's sections, as the phone's overview (`"lanes"` — the set's own lanes as tiles, lists and tags as buttons; `"all"`; `"none"` — no tiles, the default): while the curtain is up the lanes' list on the left steps aside; a tile opens its lane, and the list is back.

**A draft's pictures travel with it.** A draft begun with a picture is finished on another device with the same picture, its description and focus point. Each picture is sealed with the account's key and named by its hash: it goes once however often the draft is saved; a sent or emptied draft takes its pictures off the store too. One too big for the store, or dropped by it, stays on its own device; the rest travels. The sync server keeps pictures under a quota of their own where the least used go first, so drafts made in a loop churn only their own pictures, not the journal or the disk.

**Sync: WebDAV spoken directly, the journal packed.** A WebDAV folder (Nextcloud, ownCloud, a NAS) without mounting: the password is asked once and kept in the profile's data folder, not in the config. Every device now and then packs its own journal into a snapshot and drops its older files or blobs (a fedtail-sync server 0.22+: `DELETE /v1/devices/<id>`), so the journal doesn't grow to the quota.

**New posts wait for Refresh.** What comes after the lane is drawn doesn't go into it: the lane's header says "N new — Refresh shows them", and ⟳ / F5 lets them in. Older posts (paging down) come at once.

**News behind the filters still counts.** A lane's quick filters ("Posts only", a tag, "New"…) and its content filter ("only gifs") hide posts from the screen, not from the count: new ones behind them still go into the lane's number and its notifications, and the lane's line says "N more new ones hidden by the filters". A filter forgotten no longer makes a lane look dead. "Mark all read" takes them too. `false` — only what shows counts.

**Sync set up in the window step by step, a new device by a password alone.** Steps marked ✓ / ▶ / ·: where the devices meet (a server's address or a folder — into config.toml at once, no restart), a login — to a WebDAV folder only, and the fork — "this is my first device" (the key made here) or "adding to those set up" (the key from another device — there "Show the key" gives a QR code the phone scans, and the text to paste; with a sync server the QR code carries its address too, so it can be scanned at once, with no first step; or the key taken out of the journal with the password for new devices). Until the setup is done, the page says so: "Sync doesn't work yet". The password is optional: one you make up, not the account's. The same in the terminal, on the web page and on the phone.

**Sync through a folder on the phone — by picking the folder.** Android 11 and newer let an app into a shared folder — Syncthing's, say — only through the system's folder picker: a path typed by hand can't be read. "Choose a folder" beside the field opens that picker, and the permission stays after the phone restarts; lost, sync says so: choose the folder again.

**"A device joined" in Activity — on it and on the others.** A device took the key (or the first began the journal) — a row in Activity, "Android · Pixel 7 — joined sync": on it at once, on the others with its first batch. The name is `sync.device_name`, empty — the system and the machine's name (a phone: its model); two of one name — with a bit of the id after it. A click on the name — ≡ → Sync. What is old in the journal (taking the key reads it from its start) is no news; a rename neither. A lane of rules takes it as `event = "device"` (Activity: under "Other"). There is no switch on purpose: a device nobody expected in the journal is exactly what must be said.

**A lane without a seam: older posts come by themselves.** Read nearly to the end of what a lane shows — fedtail fetches a page of older posts itself, as the "older" button does. One page at a time; an empty one — it asks no more by itself (the button stays). The old isn't counted as new.

</details>

---

## The post card

| What | Status | Since | Config | API / protocol | Others |
|---|---|---|---|---|---|
| Arts mode | has | 0.11.0 | `card.arts_mode` (on by default, recommended) | — | nobody has it as one switch |
| Content warnings (CW) | has | 0.1.0 | `card.expand_cw` | `spoiler_text` | everyone can set it |
| Open every CW in a thread at once | has | 0.18.0 | `window.thread_tools` (the word `"cw_all"`) | own | Sengi, Megalodon (the same CW across a thread) |
| Sensitive pictures | has | 0.8.0 | `card.sensitive_media` | `status.sensitive` | everyone |
| Link cards | has | 0.8.0 | `card.link_cards` | `status.card` | everyone |
| Servers' emoji as pictures | has | 0.8.0 | `appearance.custom_emoji`, `appearance.emoji_from_origin` | `emojis` of the post and the account; `custom_emojis` of the author's server | everyone |
| No emoji at all | has | 0.15.0 | `appearance.emoji = false` — no server pictures, no Unicode ones, no reactions; a name made only of emoji shows the login | — | Tusky (animation only), Fedilab (only servers' own emoji) |
| Quotes: showing them | has | 0.8.0 | `card.quotes` | `status.quote` | Mastodon 4.5+, Ivory, Phanpy, Elk, Ice Cubes, Fedilab |
| Polls: seeing and voting | has | 0.3.0 | — (the poll is the post's own content; voting — only when you press) | `polls/:id`, `polls/:id/votes` | everyone |
| Poll results without voting | has | 0.3.0 | — (the “Results” button of a poll, a part of the poll) | — | Fedilab |
| Edit history | has | 0.3.0 | `card.post_parts` (the word `"edited"`) | `statuses/:id/history` | Mastodon web, Ivory, Phanpy, Elk, tut |
| Translation by the server | has | 0.8.0 | `card.translate`, `card.translate_all` | `statuses/:id/translate` | Mastodon web, Ivory, Phanpy, Elk, Ice Cubes, Fedilab |
| Translating on the phone itself, offline | partly | 0.22.7 | `card.translate_backend = "device"` | the Offline Translator app's AIDL interface (`dev.davidv.translator`) | Fedilab |
| Fact-check a post | has | 0.22.4 | `card.fact_check`, `card.fact_check_private` | none: a link opened in the browser | — |
| Emoji reactions | has | 0.11.0 | `card.post_parts` (the word `"reactions"`), `appearance.emoji` | `pleroma.emoji_reactions` | Phanpy, Elk, Fedilab |
| Who liked and boosted | has | 0.11.0 | `card.post_counts`; the lists open only on a click | `favourited_by`, `reblogged_by` (and from the author's server) | Mastodon web, Tusky, Ivory, Phanpy, Elk, tut |
| Honest counters | has | 0.2.0 | `card.honest_counters` (off), `card.counters_via_accounts` | the author's server's API without a token | only in fedtail |
| The post under the mouse lit | has | 0.22.0 | `card.additional_highlight` (true) | own | point.im |
| Private messages stand out in a lane | has | 0.22.8 | `card.direct_highlight` ("theme"), `[shape] direct`, `[colors] direct` | own | Fedilab |
| Which buttons stand under a post, the ⋯ among them | has | 0.25.3 | `card.post_buttons` | own | none |
| The numbers by the buttons can go | has | 0.25.3 | `card.post_counts` | own | Tusky, Ivory, Phanpy: counters can be turned off |
| What a post's card is made of, each part apart | has | 0.25.3 | `card.post_parts` | own | none |
| The mark of who sees a post: always, only on non-public ones, or never | has | 0.25.3 | `card.visibility_mark` | own | Ivory, Phanpy: the visibility icon is not on every post |
| Tools over the post instead of a long menu | has | 0.22.4 | `card.hover_tools` | own | Mastodon web |
| A post's menu in submenus | has | 0.22.4 | `card.menu_groups` | own | — |
| The numbers under the posts on screen kept fresh | has | 0.22.0 | `card.counts_minutes` (5) | `GET /api/v1/statuses?id[]=` (Mastodon 4.3+), else one by one | only in fedtail |
| The Thread button counts the whole thread's comments | has | 0.24.0 | `card.thread_size_minutes` (60) | `GET /api/v1/statuses/:id/context` | only in fedtail |
| Who quoted my post | has | 0.11.0 | — (an item of a post's ⋯ menu, only on demand; `card.quotes` — the quotes themselves) | `statuses/:id/quotes`, `…/quotes/:id/revoke` | Mastodon 4.5+ |
| Folding hashtag padding | has | 0.14.0 | `card.collapse_tags` | own | Phanpy |
| Markdown in posts when the server knows none: **bold**, *italic*, `code`, ~~struck~~, lists, quotes | has | 0.14.0 | `appearance.text_markup` | own | — |
| Labels on the card | has | 0.14.0 | `card.old_days`; “bot” — always | own | Sengi |
| Sending emoji reactions | has | 0.20.0 | ⋯ → “React…” (only on demand) | `PUT/DELETE /api/v1/pleroma/statuses/:id/reactions/:emoji`, `POST /api/v1/statuses/:id/react\|unreact/:emoji` | Phanpy, Elk, Fedilab |
| A post's character count | has | 0.23.1 | `card.char_count` | own | none: clients show the count only while writing |
| A long post folded | has | 0.23.1 | `card.fold_chars` | own | Tusky and Phanpy fold long posts too; Mastodon's web doesn't |
| The buttons under a post follow the lane and what the item is | has | 0.24.0 | `buttons` of a lane of rules; `card.bookmark_button`, `reading.read_button` | own | none |
| Copying the author's name and the post's time | has | 0.25.4 | `card.post_parts` (the words `"handle"`, `"time"`); the menu items only on demand | own | — |
| Dislikes (Friendica, Hubzilla) | has | 0.25.6 | — | `POST /api/friendica/statuses/{id}/dislike`, `undislike`, `GET …/disliked_by` | Raccoon for Friendica |
| A mark of which software a post comes from | has | 0.25.6 | `card.origin_mark` | `friendica.platform` on Friendica; elsewhere the author's server's nodeinfo | none |

<details><summary>In detail</summary>

**Arts mode.** Everything as the author posted it, no nannying. Turns on at once: content warnings (CW) open, “sensitive” pictures without a cover, server filters neither hide nor fold posts, no “Report” item. Your own mutes and blocks work as usual; what the server itself cuts off (domain blocks) never reaches a client — that can't be got round. `false` — everything as everyone has it, and then each of these is set on its own (`card.expand_cw`, `card.sensitive_media`).
Named after @arts — the founder of Point.im and the author of its rules. The principle comes from there too: on a grown-up site grown-ups sort things out themselves. Anyone can be told where to go, an admin too — and the admin can say the same back.

**Content warnings (CW).** `true` — text and pictures under a CW open at once; `false` — folded, opened with the “show” button.

**Open every CW in a thread at once.** Not needed with arts mode on. If people who turned it off ask — a button in the thread's header.

**Sensitive pictures.** Pictures the author marked sensitive (without a CW): `"hide"` — under a cover, a click shows them; `"show"` — seen at once. Under a CW they are hidden together with the text anyway.

**Link cards.** The title, description and picture of the page a post links to (the server collects them): `"full"` — with the picture, `"text"` — a line or two, `"off"` — not shown. A post with its own pictures has no card.

**Servers' emoji as pictures.** `:blobcat:` and the rest — as pictures in posts, their warnings and names. `false` — leave them as text and don't fetch the pictures. An emoji your server passed on without its picture (GoToSocial does) is taken from the author's server's list of emoji — once a week, without your token (`emoji_from_origin`); every interface and the phone.

**Quotes: showing them.** A post inside a post (Mastodon 4.5+, Akkoma, Misskey and others): `"card"` — framed inside, `"link"` — a line with a link, `"off"` — as the server sent it (usually “RE: link”). A quote that quotes too — a line “❝ quotes …'s post” under it, a link to its thread, as Mastodon shows it (since 0.22.0).

**Polls: seeing and voting.** Options, percentages, the deadline; voting for one or several options, as the author set.

**Poll results without voting.** The “Results” button next to “Vote” — look without voting.

**Edit history.** An edited post is marked so and has all its earlier versions.

**Translation by the server.** “Translate” in the ⋯ menu of a post in another language — if your server can (Mastodon with DeepL or LibreTranslate). The translation is right in the card, with an “original” button. With `card.translate_all = true` (since 0.19) — on every post, as in Fedilab: in your own language too, and with none given. A profile — the bio and fields — is translated by “🌐 Translate” among its buttons, but only by a translator of your own (LibreTranslate: `card.translate_backend`, `card.translate_url`): a server translates posts only.

**Translating on the phone itself, offline.** On the phone the Offline Translator app translates (F-Droid, Bergamot's models from Firefox Translations): posts by “Translate”, the translation by itself, profiles — offline and with no one else's server, so private posts too. The languages' models are downloaded in that app; no app or no language — fedtail says so. The text is translated paragraph by paragraph: links and markup are the original's. A computer has no such translator: there `"device"` means the server.

**Fact-check a post.** In a post's menu (a right click, ⋯, a long press on the phone): “Fact-check — Google Fact Check” opens a search among claims already checked, in the browser. It searches for the title of the link the post shares, and without one its first sentence (no mentions, tags or addresses, up to 120 characters). Public posts only: the words of followers-only and direct posts don't go to a stranger's service unless `card.fact_check_private` is on. The list is templates, `"Name|https://…{query}"` (also `{link}` — the post's link, `{lang}` — the interface's language); `[]` — no such item.

**Emoji reactions.** Reactions from Akkoma, Pleroma, Misskey and their forks show under the post. Giving your own — see “Sending emoji reactions”.

**Who liked and boosted.** Lists of people at the counters. If your server doesn't know everyone, the rest is read from the author's server.

**Honest counters.** Your server knows only the likes and boosts that reached it, so the numbers on other people's posts are low. With `honest_counters = true`, when a thread opens fedtail asks the author's server for the real numbers — without a token, but with your IP. If that server won't give numbers without a login and you have other accounts (profiles), `counters_via_accounts` lets it ask as them: the author's server, if you have an account there, or a server that already has the post. Each account's token goes only to its own server.

**The post under the mouse lit.** As on point.im: the post under the mouse has its buttons brighter. In every theme; Qt, GTK and the web page, the terminal tints the post under the mouse. A phone has no mouse.

**Private messages stand out in a lane.** A private message among the usual posts is seen at once, as in Fedilab: "frame" — a rounded frame with a light glow inwards, "fill" — the whole card lightly tinted, "badge" — a plate "DM" by the name, "none" — like any post. By default ("theme") the theme decides: a frame in most, a red plate in terminal, bnw and contrast, a plate in the terminal interface. The colour is the theme's `[colors] direct` (without it — a violet for a light or a dark background). In a lane of private messages only (its rule takes nothing else, as "Private") they don't stand out; nor in a thread whose every message is private. In every interface and on the phone.

**Which buttons stand under a post, the ⋯ among them.** `post_buttons` is a list: reply, boost, like, thread and more (the ⋯ button, ⋮ on the phone, the post's menu). A word the list leaves out is gone everywhere, from a lane's `buttons` rule too; what the post can still do goes into the menu. The bookmark and read buttons have their own keys (`bookmark_button`, `read_button`). Without "more" the post's menu opens on a right click on the card (Qt, GTK, the page) or a long press (the phone); the terminal's counters under a post follow the same list. `[]` — no strip and no padding under the post. In the settings, a tick for each word.

**The numbers by the buttons can go.** `post_counts = false` — the reply, like, boost and thread buttons carry no numbers, in every interface; the terminal's line of counters under a post loses its numbers and keeps only my own marks (★ liked, ♻ boosted), and goes if there is nothing to mark. Who liked and who boosted — a right click on the button and the post's menu.

**What a post's card is made of, each part apart.** `post_parts` is a list of parts: avatar (the author's picture), handle (@user@host by the name; the name stays), time (the post's time; the thread opens from its button or Enter all the same), unread (the mark of an unread post), alias (the short #abc), via ("→ @account" when accounts are merged), reactions (the emoji reactions), replied ("you replied" and the conversation line under a post; a thread's news have `feed.thread_news`). A part left out is gone in every interface; where a theme decides its shape (the unread mark, where #abc stands, pictures on a card) it is drawn when both allow. The terminal has no author pictures. The "DM" plate of a private message has its own key, `direct_highlight`. In the settings, a tick for each word.

**The mark of who sees a post: always, only on non-public ones, or never.** `visibility_mark`: "always" (the default) — the visibility icon or word on every post; "private" — only on those that are not public (unlisted, followers only, direct), so the usual public post stays quiet; "off" — nowhere. In every interface and on the phone. The plate and frame of private messages are apart, `direct_highlight`.

**Tools over the post instead of a long menu.** The post under the mouse has the theme's icons at its top right: open in the browser, copy the link, translate (a post in another language), quote (where the author allows), reply quoting it, follow the thread and mute it (lit when on), read up to here (an unread post), and on my own one edit and delete. Each is an item of the ⋯ menu and leaves it: the menu a third shorter. Which and in what order — `hover_tools`; `[]` — none, the whole menu. Qt, GTK and the web page; the terminal and the phone have no mouse — all of it in the menu.

**A post's menu in submenus.** What's left in the ⋯ menu after the tools over the post — in submenus: "Author @…" (the address, a list, mute, their tags, block, the server, report), "Thread" (call someone in, follow, mute, read up to here — where they aren't over the post) and "More" (who liked and boosted, the link's posts, quotes, hide, why it's here, JSON); the frequent ones on top (open in the browser, copy the link and the post's text). No bookmark in the menu when it's a button under the post. Qt, GTK, the web page, the phone (there a submenu unfolds in place) and the terminal (a menu over the menu). `false` — one list.

**The numbers under the posts on screen kept fresh.** A lane keeps each post as it came — with the numbers of that moment, mostly none. Every `counts_minutes` minutes the posts that were on screen are asked of your server again in one request, and replies, boosts and likes change in place (only the row of buttons is redrawn). With `honest_counters`, the authors' servers are asked too. A post with more replies in a thread you follow: that thread is checked at the very next round, and "Commented posts" learn of the new at once. Every interface and the phone.

**The Thread button counts the whole thread's comments.** Mastodon counts only a post's direct replies, so a boosted comment from a busy thread showed none. For a post on screen in a thread (a reply, or a post with replies) fedtail asks your server for the thread once (one or two requests, 30 a minute at most) and the Thread button says all its comments; after `thread_size_minutes` minutes it asks again. An opened thread updates the number too. The phone has no Thread button: the number is on Reply. `0` — the direct replies only, no requests.

**Who quoted my post.** The list of quotes of my post and “take my post out of this quote”.

**Folding hashtag padding.** A paragraph of nothing but hashtags (more than three) in a lane folds into the first three and “… +N” in small type (press the “+N” for a list of the other tags; in the terminal ⋯ → “The other tags”); in an open thread it's whole, but small too. Hashtags inside the text aren't touched.

**Markdown in posts when the server knows none: **bold**, *italic*, `code`, ~~struck~~, lists, quotes.** Mastodon knows no Markdown, and what was typed comes as it is. fedtail draws it as the author meant: **bold**, *italic*, `code`, ~~struck~~, lists of two lines and more ("- ", "* ", "1. "), quotes ("> "), ```code``` blocks. Not in links and not in code; one line with a hyphen is no list; a post its server marked up itself (Akkoma, Misskey) as it came. The windows, the page, the phone (there lists and quotes as lines); the terminal shows the text as typed.

**Boost carousel.** Boosts in a row — as one strip scrolled sideways (as in Phanpy). Won't do: sideways is awkward to read, and it fits badly with “nothing jumps” and read marks. The same job is done by the “Boosts” tick in the filter, “without their boosts” on a profile and relays in a list of their own.

**Labels on the card.** Next to the date: “old, N days” — a post older than `card.old_days` (30) days; such posts come from someone's outbox or an old thread; “[bot]” — on bots. There is no “from another server” label yet.

**Sending emoji reactions.** ⋯ → “React…”: the usual emoji and the ones already on it as buttons (tapped again, yours comes off), any other or the server's own emoji typed (`:blobcat:`). The item is there where the server has reactions (Akkoma, Pleroma — their API; Misskey, Sharkey, Iceshrimp, Fedibird — Fedibird's), and on a post that has reactions already; GoToSocial and Mastodon don't support them.

**A post's character count.** On the left of the row under a post, before "Reply" — how many characters its text has (`312 chars`; the warning not counted). In every interface; in the terminal, first on the line under the post. Off by default.

**A long post folded.** A post longer than `fold_chars` characters (2000; a text of fifteen hundred reads whole in a lane) shows its beginning in a lane — whole paragraphs or lines, about half — and "Show all · N chars", which opens the rest in place. An open thread always shows it whole. In the terminal the beginning ends in "▾ Show all… — Enter": Enter opens the thread. `0` — never folded.

**The buttons under a post follow the lane and what the item is.** Which buttons stand under a post and in which order is one rule for every interface. A lane of rules names its own: `buttons = ["reply", "like"]` (the words: reply, like, boost, thread, bookmark, read, open; `[]` — none) — in the file or in the lane editor. Without the key they follow what the item is: a server's post gets reply, like, boost, thread, bookmark; an RSS item, which no server knows, gets “open in the browser” and bookmark. A button the post cannot take is not drawn; what a lane took off the row stays in the ⋯ menu. The phone has no “thread” button: a tap on the card opens the thread.

**Copying the author's name and the post's time.** The author's name, handle and time in a card's head are selected with the mouse (the windows and the web page; a click on the link acts as before), and a post's ⋯ has “Copy the name “…”” and “Copy the time …”; in the terminal the same two are in the menu. ⋯ → “The other tags (+N)…” picks from the post's tags that didn't fit `card.mute_tags_shown`.

**Dislikes (Friendica, Hubzilla).** When your account is on Friendica, a post from Friendica or Hubzilla has a 👎 with its count next to the like, lit when pressed; a right click (⋯ → “Who disliked” where there is no right click) lists who did. In the terminal — the `z` key. The core offers it (`View.can_dislike`), not each window: no button on Mastodon or GoToSocial. Windows, terminal, page and phone alike.

**A mark of which software a post comes from.** A post has an `origin` — what the server it comes from runs (friendica, mastodon, gotosocial, hubzilla, misskey…). The card's head shows a quiet word naming the software (tip: “From a Friendica server (example.org)”); the names are the same in every interface. Friendica says it itself; for the rest the core takes the author's server's nodeinfo (no token, a few servers at a time, kept a week), in the background, and redraws the posts once it knows. `card.origin_mark = false` — no word and no asking (`feed.server_info = false` stops the asking too). The phone's word has no tip.

</details>

---

## Pictures and video

| What | Status | Since | Config | API / protocol | Others |
|---|---|---|---|---|---|
| Picture viewer | has | 0.1.0 | `media.image_viewer`, `media.image_upscale`, `media.image_height` | — | everyone |
| Picture grid | has | 0.9.0 | `media.media_grid` | `meta.focus` | Mastodon web, Tusky, Phanpy, Elk |
| Picture descriptions (alt) | has | 0.9.0 | `media.alt_text` | `description` | everyone |
| Video, audio, gifs inside the window | has | 0.11.0 | `media.video_player`, `media.links_in_player`, `media.gifv`, `media.gifv_max`, `media.gifv_fps` | `media_attachments` | everyone |
| Video without a hardware decoder (the default) | has | 0.16.0 | `media.video_decode` | — | only in fedtail |
| A video your server wouldn't take: its picture from the author's server | has | 0.25.3 | `appearance.media_from_origin` | the post's ActivityPub object (`icon`, `duration`); the author's server's public `/api/v1/statuses/<id>` | — |
| A video with no picture anywhere: a frame taken from the video itself, and the file's size | has | 0.25.3 | `appearance.frame_from_video` | `ffmpeg` on a computer, `MediaMetadataRetriever` on the phone; a `HEAD` of the file (`Content-Length`) | — |
| Save a picture, video, gif | has | 0.2.0 | `media.save_dir` | — | Tusky, Ivory |
| Search the web for a picture | has | 0.22.4 | `media.image_search` | none: a link opened in the browser | — |
| Pictures and video ahead of time, a disk cache | has | 0.13.0 | `media.prefetch`, `media.image_disk_mb`, `media.video_disk_mb`, `media.video_via`, `media.video_max_mb` | own | only in fedtail |
| Pictures in the text, where the author put them | has | 0.25.6 | `media.inline_images` | the post's ActivityPub object from the author's server (`contentMap`, no token) | Friendica, Hubzilla, Akkoma — at home; through a Mastodon-like server the pictures come as a grid at the end |
| Memory for pictures | has | 0.2.0 | `media.image_cache_mb`, `media.image_decode` | own | — |
| A mark on an attachment the server didn't fetch | has | 0.25.3 | `media.far_mark` | GoToSocial's "not downloaded" note in the post's text | none |
| Files attached, text ones read inside | has | 0.23.1 | — (the file is the post's own content; opened only on a click) | `media_attachments` of type `unknown` (Akkoma, Misskey, GoToSocial and others take any file) | Mastodon's web shows a link to the file; none reads it inside |

<details><summary>In detail</summary>

**Picture viewer.** A click on a picture — its own viewer (`"internal"`: ← → to flip, Esc to close) or the browser (`"browser"`). Small pictures are enlarged to the window at most `image_upscale` times. The height of a single picture in a lane — `image_height`.

**Picture grid.** Several pictures in a post: `"natural"` — each whole, its own shape; `"square"` — an even grid of squares cut around the author's focus point. A single picture is never cut.

**Picture descriptions (alt).** `"tooltip"` — on hover; `"caption"` — also as a caption under the pictures. Descriptions are found by `Ctrl+F`.

**Video, audio, gifs inside the window.** A video plays over the window (Space — pause, ← → — seek, M — sound, O — to the browser, Esc — close), audio — with a player in the card. Needs QtMultimedia (Debian: `python3-pyside6.qtmultimedia python3-pyside6.qtmultimediawidgets`); without it — a still frame with ▶ and the browser. Mastodon's gifs (short silent videos): `"play"` — loop in the card while it's on screen (at most three at once), `"click"` — a still frame, a click plays it over the window. A link in the text to a .mp4, .mp3… (a server that didn't take a big attachment leaves it) plays there too — `media.links_in_player`.

**A video your server wouldn't take: its picture from the author's server.** A video that is too big for your server, or of a type it doesn't take, arrives as a file line (`unknown`, no picture). fedtail asks the author's server — once per post, in the background, without your token (it sees only the IP), the answer kept: first the post's ActivityPub object (PeerTube: the video itself, its `icon` in several sizes — the smallest one at least 480 px wide is taken; Mastodon: the attachment's `icon`, when the author set a cover), then, with no picture, the author's server's public API (Mastodon). The length, the size and the blurhash are taken too. The attachment is drawn as a video with the picture and ▶ and plays from the author's server on a click, as any video; no picture found — a video tile with ▶ (by the file's name, or the type the author's server names). `appearance.media_from_origin = false` — a file line, as before. Every interface and the phone.

**A video with no picture anywhere: a frame taken from the video itself, and the file's size.** Akkoma and Pleroma make no picture for a video, the author's server hands none either, and the video was a grey tile. Now, with no picture anywhere, a frame from the video's first second is taken from the video itself on the author's server, in the background (one video at a time): `ffmpeg` on a computer (a recommended package; without it the tile stays), the system's own decoder on the phone. The frame, up to 640 px wide, goes into the shared picture cache and is drawn as the video's ordinary picture. fedtail downloads the video itself (the first 64 MB, by the pictures' way: https only, public addresses only, every redirect checked, never your own server); the decoder gets a local file only and never opens the network; your token goes nowhere. A failure is not tried again for a day. The file's server is also asked a `HEAD` (no token): the size goes into the tile, "▶ video · 12 MB". `appearance.frame_from_video = false` — the tile only (the size is still asked). Every interface and the phone.

**Save a picture, video, gif.** The ⤓ button, the S key in the viewer, a right click on a picture in a lane. `""` — into the desktop's Downloads.

**Search the web for a picture.** A right click on a picture in a lane (a long press on the phone, `f` on the terminal's picture screen): “Search for it — Google Lens”, “— Yandex”, “— TinEye”, “— Bing”; opened in the browser, the service gets only the picture's address (a video's still frame). The list is templates, `"Name|https://…{image}"`; add your own, `[]` — no such items.

**Pictures and video ahead of time, a disk cache.** As soon as a poll brings new posts, their pictures are fetched to disk by background workers of their own — open a lane and everything is there. `"previews"` (the default) — previews (of videos too), avatars and link pictures; `"all"` — also originals, the videos themselves and gifs (videos one at a time, up to 300 MB each); `"off"` — only when a post is on screen. Where the server counts the files it gives out (GoToSocial: 300 in 5 minutes), fetching ahead stops while a third is left; a video it refuses for now waits and plays by itself, the player saying till when. The picture cache keeps within `image_disk_mb` (1 GB), videos — in their own folder, `video_disk_mb` (10 GB); over the limit go the ones not opened the longest. A video opened once plays from disk the next time. A video or sound file bigger than `video_max_mb` (300 MB) isn't fetched: it opens in the browser. Through a proxy (`net.proxy` or the system's) a video is fetched to disk through it first and played from there: the windows' player (FFmpeg, GStreamer) doesn't go through a SOCKS proxy and waited for a blocked server directly (`media.video_via`: `auto`, `server` — always straight, `disk` — always from disk).

**Pictures in the text, where the author put them.** Friendica, Hubzilla and Akkoma let an author put pictures between paragraphs, while Mastodon and GoToSocial pass such a post on with the pictures taken out of the text, in a grid at the end. For a post with pictures from a server in `media.inline_images` (by default `friendica`, `hubzilla`, `akkoma`; `[]` — never) fedtail asks the author's server for the post's object once — without your token, only for such posts — and shows the text as the author wrote it: paragraphs and pictures in turn, with their description and link when the author gave them. The pictures are your server's copies (matched by address; a size suffix `-0`/`-1` in the file's name doesn't matter); those not placed in the text stay in the grid. An edit of the post drops the result, an answer of "nothing" is asked again once a day at the most.

**Memory for pictures.** Decoded pictures are held in memory up to `image_cache_mb` MB, the oldest thrown out first (reread from disk at once). `image_decode = "box"` — decode to the size of the frame, minding the screen's density: several times less memory; `"full"` — up to 1200 pixels on the longer side, sharper when the window is stretched.

**A mark on an attachment the server didn't fetch.** GoToSocial won't take a file that is too big and says so at the end of the text; fedtail puts the link back as an attachment (it plays in the player) and writes under it: too big for your server, plays from the author's. `media.far_mark = false` — no caption.

**Files attached, text ones read inside.** A file that is no picture, video or sound — a line "📄 name.txt" under the post. A text one (txt, md, log, csv, json, xml, yaml, srt and the like) opens in a fedtail window: up to 1 MB, without the token, public addresses only; "Open in the browser" there too. Any other — in the browser. In the terminal — its name under the post, and `v`.

</details>

---

## Profiles

| What | Status | Since | Config | API / protocol | Others |
|---|---|---|---|---|---|
| Your own and other people's profiles | has | 0.2.0 | `people.profile_show`, `people.profile_pinned`, `people.profile_featured`, `people.remote_profiles`; the buttons — `window.profile_tools` | `accounts/:id`, `accounts/:id/statuses` | everyone |
| In a profile: posts, posts and replies, media | has | 0.20.0 | `people.profile_show` | `accounts/:id/statuses` `exclude_replies`, `only_media` | Mastodon web, Tusky, Ivory, Phanpy, Elk, Ice Cubes, Fedilab |
| Who else shared a link | has | 0.20.0 | — (an item of a post's ⋯ menu, only on demand) | `/api/v1/timelines/link` | Mastodon web |
| Pinned posts | has | 0.8.0 | `people.profile_pinned` | `statuses?pinned=true` | everyone |
| Featured tags and recommended people | has | 0.9.0 | `people.profile_featured` | `featured_tags`, `endorsements` | Mastodon web |
| A little-known person's profile — from their server | has | 0.8.0 | `people.remote_profiles`, `people.remote_posts` | ActivityPub outbox | Megalodon — partly (the lists) |
| Posts older than my server knows | has | 0.11.0 | `people.remote_profiles` | ActivityPub outbox | only in fedtail |
| Followers and follows from the person's server | has | 0.8.0 | `people.remote_people` | ActivityPub `followers`, `following` | Megalodon |
| “Following since …” | has | 0.11.0 | `people.follow_date_note` | `accounts/:id/note` | only in fedtail |
| The person has moved | has | 0.14.0 | `card.show_moved` | `account.moved`, ActivityPub `Move` | Mastodon web |
| The author's server software | has | 0.14.0 | `people.server_info` | nodeinfo, in the profile “🖥 GoToSocial 0.17” | — |
| What my server can do | has | 0.17.0 | ≡ → account → “Server info” → “What it can do” → “Check” | one harmless GET with `limit=1` per feature | — |

<details><summary>In detail</summary>

**Your own and other people's profiles.** The header, bio, fields, counts, posts; “followed by people you follow” (`familiar_followers`); follows and followers.

**In a profile: posts, posts and replies, media.** Above a person's posts, a switch: “Posts” (without their replies to others; replies in their own threads stay), “Posts and replies”, “Media” (only with pictures and video). Which one first — `people.profile_show`, “Posts” by default, as in other clients. The server does the picking.

**Who else shared a link.** In the ⋯ menu of a post with a link — “Who else shared this link”: posts with it, page by page. The server (Mastodon 4.3+) keeps only links that were trending; where it can't, there's no such item.

**Pinned posts.** At the top of a profile, marked 📌. `false` — the profile simply in time order.

**Featured tags and recommended people.** “Often writes about: #tags” and whom the person recommends (Mastodon 4.4+).

**A little-known person's profile — from their server.** If your server knows almost nothing about a person from another server, fedtail reads their latest public posts straight from there (`remote_posts` of them, at most 40) and asks your server to fetch them. Without a token; servers that require signed requests simply give nothing.

**Posts older than my server knows.** Your server knows a person's posts only from the moment someone on it followed them. fedtail pages through older ones straight from the author's server.

**Followers and follows from the person's server.** At the bottom of such lists — a “more from their server” button: fedtail reads them there and finds these people through your server.

**“Following since …”.** Servers don't keep the day you followed someone. When you follow through fedtail, the date is written as the last line of your private note on the person (`[fedtail followed 2026-10-18]`): it's seen from any device and in other clients. In fedtail the line is hidden and kept when the note is edited. `false` — remember it locally only.

**The person has moved.** A moved person's profile has a “📦 Moved to @new” banner with “Open” and “Follow there” buttons.

**The author's server software.** fedtail asks the person's server for its nodeinfo (Mastodon, GoToSocial, Akkoma, Misskey, Lemmy…) and writes “🖥 GoToSocial 0.17.3” in the profile. The answer is kept a week per server.

**What my server can do.** A score of “show me one” requests (nothing changes on the server), a few seconds in the background — the window doesn't freeze. Each feature gets an answer: yes, no, there but closed to me, unclear; limits (characters, attachments, poll options) as numbers. What can't be asked without changing something (dismissing one notification, muting a thread) is told from what server this is. The last check is kept and shown at once; the answers also tell fedtail which buttons to show.

</details>

---

## Writing

| What | Status | Since | Config | API / protocol | Others |
|---|---|---|---|---|---|
| A video's cover; picture descriptions in a post's edit | has | 0.20.0 | — (items “Cover…” and “Describe…” of a post's menu, only on demand) | `/api/v2/media` `thumbnail`; `PUT /api/v1/statuses/:id` `media_attributes` | Mastodon web, Ivory, Elk |
| The compose panel and drafts | has | 0.1.0 | `post.compose`, `post.compose_size`, `post.drafts_autosave`, `post.autosave_ms` | `statuses` | everyone |
| Visibility: private by default, a reply never wider than the post | has | 0.1.0 | `post.default_visibility`, `post.reply_never_wider` | `visibility`, `/api/v1/preferences` | only in fedtail (never wider) |
| Markdown | has | 0.1.0 | `post.markdown`, `post.plain_posts` | `content_type` | GoToSocial and Akkoma clients |
| Preview before sending | has | 0.14.0 | `post.preview` | own | Fedilab |
| The editor by one idea: what is in the post by the text, how it goes at the bottom | has | 0.25.3 | `post.format_bar` | own | — |
| Formatting buttons | has | 0.22.0 | `post.format_bar` | own (Markdown) | Fedilab, Phanpy |
| Which buttons and strips stand in the post editor | has | 0.25.3 | `post.editor_parts` | own | none |
| The character counter: always, near the limit or never | has | 0.25.3 | `post.char_counter` | the server's limit (`max_characters`) | Tusky, Ivory: always shown |
| Content warning (CW) | has | 0.2.0 | `post.cw_field`, `post.reply_warning` | `spoiler_text` | everyone |
| Whom a reply mentions | has | 0.25.4 | `post.reply_mentions` | `status`, `in_reply_to_id` | Mastodon fills in everyone mentioned |
| Pictures: drag, paste, description, focus | has | 0.2.0 | `post.alt_reminder`, `post.focus_point` | `/api/v2/media`, `focus` | everyone (focus — Mastodon web, Ivory) |
| Shrinking pictures to the server's limit | has | 0.14.0 | `post.resize_images` | `instance.configuration.media_attachments` | Fedilab |
| Lighter pictures before the upload: WebP, size, no EXIF | has | 0.24.1 | `post.photo_format`, `post.photo_quality`, `post.photo_max_side`, `post.png_format`, `post.png_quality`, `post.png_max_side` | `instance.configuration.media_attachments.supported_mime_types` | Fedilab (compression, on or off), Tusky (to the server's limit) |
| One post's pictures otherwise: presets and one's own | has | 0.25.3 | `post.picture_choice`, `post.picture_presets` | own | — |
| A simple picture editor before sending | has | 0.25.3 | `post.picture_editor`, `post.picture_edit_button` | own | Fedilab (crop), Moshidon |
| A file the server won't take — said at once | has | 0.22.6 | `post.check_media_types` | `instance.configuration.media_attachments.supported_mime_types` | none |
| Completing #tags, @nicks, :emoji: | has | 0.7.0 | `post.complete_tags`, `post.complete_mentions`, `post.complete_emoji`, `post.emoji_standard` | `accounts/search`, `custom_emojis` | everyone |
| An emoji picker in the editor: the standard ones and the server's | has | 0.23.3 | `post.emoji_standard`, `post.complete_emoji` | `custom_emojis` | many have it |
| CamelCase hint for hashtags | has | 0.2.0 | `post.camelcase_hint` | own | only in fedtail |
| The post's language | has | 0.3.0 | `post.language`, `post.languages` | `language` | everyone |
| A poll in a post | has | 0.8.0 | `post.editor_parts` (the word `"poll"`) | `poll[options]` | everyone |
| Call someone into a thread | has | 0.16.0 | `post.invite` | a reply with a mention | only in fedtail (in others — by hand) |
| Reply with quotes, piece by piece | has | 0.17.0 | `post.quote_prefix` | own (the reply's text) | Thunderbird and mail clients — for mail; no fediverse client |
| Copy the handle @user@server | has | 0.16.0 | `window.profile_tools` (the word `"copy_handle"`); the ⋯ menu item only on demand | own | Mastodon web (Copy handle) |
| A private message from a profile | has | 0.24.4 | `window.profile_tools` (the word `"message"`) | `POST /api/v1/statuses` (visibility=direct) | Mastodon web (Privately mention) |
| Quoting a post; who may quote mine | has | 0.8.0 | `post.quote_action`, `post.quote_policy` | `quoted_status_id`, `quote_approval_policy` | Mastodon 4.5+, Ivory, Phanpy |
| Quote as a link — where quoting isn't | has | 0.24.0 | `post.quote_link` | — | only in fedtail |
| Who may reply, boost, like (GoToSocial) | has | 0.8.0 | `post.who_can_reply`, `post.who_can_boost`, `post.who_can_like` | `interaction_policy` | GoToSocial clients |
| A scheduled post | has | 0.8.0 | `post.schedule` | `scheduled_at`, `scheduled_statuses` | Mastodon web, Ivory, Phanpy, Megalodon |
| Edit, delete, pin your own post | has | 0.3.0 | — (items of a post's ⋯ menu, only on demand; `card.hover_tools` has tools “edit” and “delete”) | `PUT statuses/:id`, `statuses/:id/source`, `statuses/:id/pin` | everyone |
| Delete and redraft | has | 0.14.0 | `post.redraft` | `statuses/:id/source` + `DELETE statuses/:id` | Mastodon web, Megalodon |
| A thread as a chain | has | 0.14.0 | `post.chain` | `in_reply_to_id` | Ice Cubes (up to five posts) |
| A command line as on Point | has | 0.3.0 | `window.command_line`, `post.plain_posts` | own | only in fedtail (tut — vim-style commands) |
| Short post names the same on every device | has | 0.18.0 | `card.code_click` (`auto`) | own | only in fedtail (Point had the server's post numbers) |
| A comment is #post/N, as on Point | has | 0.22.0 | `threads.comment_ids` | own | Point, Juick |
| Spell checking in the compose panel | has | 0.20.0 | `post.spellcheck`, `post.spell_languages` | own: the system's dictionaries through Enchant | Tuba, Tusky, Mastodon web (the browser) |
| Language check, link → quote, sending in the background, scheduled → editor, Drafts | has | 0.21.0 | `post.lang_check`, `post.link_quote`, `post.send_in_background`, `post.scheduled_to_draft`, `post.drafts_place` | `/api/v2/search`, `/api/v1/scheduled_statuses` | Fedilab (language), Tuba (a quote from a link, draft ↔ scheduled), Milktea (sending in the background), Pachli (a drafts tab) |
| A post's title (Friendica) | has | 0.25.6 | — | `friendica[title]` in `POST /api/v1/statuses` | Raccoon for Friendica |
| GtS++: make a circle, an antenna, an event | has | next | `servers.antennas` | `/api/v1/circles`, `/api/v1/antennas`, `gtspp_event` in `POST /api/v1/statuses` | — |
| Posting to a circle (Friendica) | has | 0.25.6 | — | circles are Mastodon lists; `visibility` = the circle's id | Raccoon for Friendica |

<details><summary>In detail</summary>

**A video's cover; picture descriptions in a post's edit.** A video or a sound among the attachments gets “Cover…”: a picture shown until it's played. Editing your post, its pictures can be described anew and their focus set (in the terminal — the description only).

**The compose panel and drafts.** `post.compose = "inline"` — a panel inside the main window (the keyboard layout isn't reset: KDE keeps it per window); `"window"` — a window of its own. The panel's size — in percent of the window (`compose_size`), the ⤡ button switches normal and big. Drafts are saved as you type and survive closing. What was begun isn't written over: "Write privately", "Mention" or a redraft set it aside in Drafts; a chain cut short leaves its unsent parts as a draft, a reply to the last one that went out. The panel is dragged by its title anywhere in the window — off the lane you read — and the next one stands there too; a double click on the title — the middle again.

**Visibility: private by default, a reply never wider than the post.** A new post goes to followers by default (`"private"`); `"server"` — as set on the server. A reply is never more public than the original post.

**Markdown.** `"auto"` — ask the server; GoToSocial and Akkoma understand Markdown, vanilla Mastodon doesn't.

**Preview before sending.** The “👁 Preview” button in the panel: the Markdown already rendered (if the server understands it), the CW, visibility, language, each part of a chain, how many pictures; “Send” or “Edit” from there.

**The editor by one idea: what is in the post by the text, how it goes at the bottom.** The editor of the Qt and GTK windows and of the page is laid out alike. The bar by the text is what goes into the post: the formatting marks and, after a line, what is put in (a file, an emoji, a poll, a warning) — equal squares with tooltips. The attachments strip comes when something is attached and holds what is theirs alone: "Pictures: …", "Sensitive", the description, the focus, the editing, "Remove". The bottom row is how the post goes: from whom, who sees it, its language, "Later"; at the right "⋯" (a new draft, the drafts, discard, close), the preview and "Send". The split layout and the terminal are as they were.

**Formatting buttons.** Buttons by the text (in the editor and in the split layout’s input line): bold, italic, strikethrough, code (several lines — a block), a link, a quote, a list. They put the Markdown marks around the selection, pressed again — take them off; Ctrl+B, Ctrl+I, Ctrl+K. Where they stand: left (the default) or right — a column, top or bottom — a row, or none; only when the server understands Markdown. In the windows' and the page's editor the same bar holds, after a line, what is put into the post: a file, an emoji, a poll, a warning; when the column doesn't fit the text's height, they move to a column on the other side.

**Which buttons and strips stand in the post editor.** `editor_parts` is a list: attach (📎), emoji (☺), poll (📊), cw (⚠), visibility (who sees the post), language, title (the strip over the inline editor: ⤡, the title, ✕), more (the ⋯ button: a new draft, the drafts, discard, close) and hints (the general tips under the text). A word left out is gone from every interface; what it did stays by its other ways: a file dropped or pasted into the text, the ":name:" completion, Esc, Ctrl+Enter. Without visibility the post goes with `default_visibility` (a reply is never more public than the post it answers), without language — with `language`. The warnings (a text over the limit, a private answer bringing in someone new, a chain's parts) stay without hints. `[]` — the text and Send alone. In the settings, a tick for each word.

**The character counter: always, near the limit or never.** The number of characters by a post's text: "always" (the default), "near" — from 80 % of the limit, over it and when the text splits into a chain's parts, "off" — never. Over the limit it is told all the same — a line "Over the limit by N" (when the number itself is not there); the server will not take such a post, as before. In every interface and on the phone. The number under a post in a lane has its own key, `card.char_count`.

**Content warning (CW).** The CW field is open at once or hidden behind the “⚠ Warning” button. In a reply, the original post's CW is filled in by itself, as Mastodon does — or not (`post.reply_warning = "none"`, since 0.22.0).

**Whom a reply mentions.** A reply starts with the post's author, the cursor right after, and everyone else the post mentions stands as a copy on a line of its own after the text (`"cc"`, the default): the same people Mastodon mentions, so the thread stays compatible. Or all of them in front, as Mastodon does (`"all"`), the author only (`"author"`), or nobody (`"none"`; the reply still goes in reply to that post). Never yourself, no one twice. A private message always takes everyone, so nobody falls out of the conversation.

**Pictures: drag, paste, description, focus.** Drag a file in or paste from the clipboard. A double click on a picture — the description and the focus point. A picture without a description — before sending, ask “Describe” or “Send as is”. Marking pictures sensitive — with a tick.

**Shrinking pictures to the server's limit.** The server says what picture it takes (in pixels and bytes). Bigger — before the upload fedtail shrinks a copy to the pixel limit and recompresses it as JPEG (with transparency — PNG) under the byte limit, instead of being refused. Your file isn't touched, gifs aren't flattened. `post.resize_images = false` — as is.

**Lighter pictures before the upload: WebP, size, no EXIF.** Photos (JPEG, HEIC, AVIF, TIFF) and PNGs (screenshots, drawings) — each kind by its own settings: what to make it (WebP, JPEG, PNG or as it is), the quality (80 by default) and the longest side (2560 px by default). WebP only where the server says it takes it, JPEG otherwise. The copy is made anew from the pixels: no EXIF goes (where and when it was taken, the camera), the photo stands as it was held, its colours (ICC) are kept. A 4–8 MB photo off a phone becomes a few hundred KB. Your file isn't touched; GIF, WebP, video and sound go as they are.

**One post's pictures otherwise: presets and one's own.** "Pictures:" in the editor — how this post's pictures are made lighter, the settings untouched: "whole, without loss" (PNG at full size: a long screenshot readable), "crushed" (JPEG 40, 1024 px), "small (480)", "original, with EXIF" (the file as it is — made smaller only if the server won't take it) or one's own — "jpeg 70 480". The presets are lines `name = format quality side` in `post.picture_presets`. The choice is kept in the draft. On the phone the chip comes once a picture is attached.

**A simple picture editor before sending.** "Edit the picture…" — a button by an attached picture (in the Qt and GTK windows also in the menu of a right click on the picture, and in the description window with the focus point; `post.picture_edit_button = false` — no button: in Qt and GTK it stays in the description window, as a double click opened it before; on the page and the phone the picture is then not editable): crop, turn, lighter or more contrast, mark it with a rectangle, an oval, a line, an arrow, a pencil, words — the colour and width yours to pick, "Undo" and "As it was". The core makes the picture (Pillow) — the same in the windows, on the page and on the phone; a copy goes, your file isn't touched. The terminal has no editor: nothing to draw with there.

**A file the server won't take — said at once.** The server says which file types it takes (usually pictures, video, sound). PDF, EPUB, FB2 and anything else not on its list fedtail doesn't upload but says at once: “The server doesn't take such files: book.pdf (it takes: pictures, video, sound)” — the text stays in the draft. fedtail knows a file's type itself, the same on every system (.md, .fb2, .epub — on Windows too), so a server that takes documents (Akkoma, Pleroma) gets them with the right type. A server that gives no list decides itself. `post.check_media_types = false` — no check.

**Completing #tags, @nicks, :emoji:.** `#ge` — first the tags you follow, then the frequent ones in the lanes. `@ar` — first the people seen most in the lanes, then those the server finds. `:co` — the server's emoji, then the standard ones (`:smile` → 😄, `post.emoji_standard`), Tab or Enter puts it in.

**An emoji picker in the editor: the standard ones and the server's.** “☺ Emoji” by the text — in every interface: the “Standard” tab — every Unicode emoji by group (faces, people and hands, nature, food, places, things, symbols), the “Server's” tab — your server's own emoji as pictures (in the terminal, by name). The search takes English words: smile finds 😄 and the “smiling” ones too. A standard emoji goes into the text itself, a server's as `:name:`. The standard ones come from the Unicode Python knows, plus the short names of GitHub and Slack (`:smile:`, `:+1:`, `:tada:`). `post.emoji_standard = false` — the server's only.

**CamelCase hint for hashtags.** A hashtag in one case (`#georgianews`) gets a hint: screen readers read `#GeorgiaNews` word by word.

**The post's language.** The default language and a list in the post window (any ISO 639 code; “Another language…” adds to the list for good).

**Call someone into a thread.** A post's ⋯ menu → “Call into the thread…”: a reply to this post with only “@” in it so far and the people list open at once — pick whom (several are fine), write a couple of words. The person gets a notification, a click — and the thread is open on their side, on their server, ready for a reply; no scary links with service ids. The thread's other participants aren't mentioned, the call has its own draft. If the thread isn't public, the person called sees your reply, and the rest only as far as they could anyway. The same from the command line: `#a3f @whom take a look`.

**Reply with quotes, piece by piece.** A post's ⋯ menu → “Reply with quote”: a reply with the post's text already in it as a quote (`> `, the leading mentions left out), or only what's selected in the post. A right click on a selection → “Quote in reply”. With a reply to this post already open, the quote goes where its cursor is, an empty line after it: select a sentence, quote, answer, select the next one — and so on through the post. The quote's line start is `post.quote_prefix`; `""` — no such items.

**Copy the handle @user@server.** The “Copy handle” button on a profile, the “Copy handle @…” item in a post's ⋯ menu (the author and, for a boost, the booster) and in the menu of the “♻ boosted by” line. Always the full `@user@server`: people from your server come as just `user`, your server's name is added — any client can find and mention a person by such a handle.

**A private message from a profile.** The “✉ Private message” button on a profile, in every interface: a new message with `@handle` and the visibility “direct” already set. In the windows' layout with talks at the side — the tab of your talk with them and its input line.

**Quoting a post; who may quote mine.** “Quote” in the ⋯ menu of a post its author lets quote. Who may quote my new posts: `"public"`, `"followers"`, `"nobody"` or `""` — as on the server.

**Quote as a link — where quoting isn't.** A public post that can't really be quoted (a server without quotes — GoToSocial, Mastodon before 4.5 — or an author who didn't allow it) has "Quote as a link" in its ⋯ menu (or as a tool over it): a new post opens with that post's address, the cursor a line below for your words. Every interface and the phone.

**Who may reply, boost, like (GoToSocial).** `"everyone"`, `"followers"` (and the mentioned), `"following"` (and the mentioned), `"mentioned"`, `"me"` or `""` — as in the account's settings. Not sent to other servers.

**A scheduled post.** The “⏰ Later” button: the post waits on the server, even if fedtail is closed. The list of waiting ones — ≡ → “Scheduled”.

**Delete and redraft.** An item in the ⋯ menu of your own post: the post is deleted, and its text (as typed), CW, visibility, language and what it answered open in the panel as a new draft; the server deletes the pictures with the post, you add them again — for servers without editing and for when an edit won't do (changing visibility).

**A thread as a chain.** A line of nothing but `---` splits the text into posts: they go at once, each a reply to the one before, with the same visibility, CW and language; pictures and the poll go with the first. The character counter counts each part on its own. `post.chain = false` — `---` stays text.

**A command line as on Point.** At the bottom of the window on `Ctrl+L` (`:` in the terminal and tv; it goes after Enter or Esc; `window.command_line = true` — always there): `#a3f` — open, `#a3f text` — reply, `S`/`U #a3f` — subscribe to a thread, `S`/`U @nick` — follow a person, `!` — boost, `~` — bookmark, `D` — delete your own, `@nick` — profile, `?` — help. Plain text without a command — a new post (`post.plain_posts = false` — commands only, no accidental posts).

**Short post names the same on every device.** A name like `#kq3zt` is derived from the post's id, so the same post is called the same on the desktop, the laptop and the phone — read it out on one, open it on another. Five characters; when two known posts begin the same, their names are shown longer. Names fedtail gave earlier (three or four characters, by a counter) stay with their posts and still open them. A click on a post's name puts it into the command line when that's on (as on point.im), and without it opens the post's thread (`code_click = "auto"`; `"thread"`, `"line"` — always that).

**A comment is #post/N, as on Point.** A comment has not a #id of its own but its post's and its number in the thread: `#kq3zt/2` — on its card in the thread, in Home, in To me, everywhere. The number is given once — in the order the comments were first seen (a thread opened for the first time: by their time) — and never moves, whatever comes later. The command line takes it: `#kq3zt/2 text` answers that comment. This device counts them: another that saw the thread in another order may number it otherwise. `threads.comment_ids = "own"` — a #id of its own, as a post's.

**Spell checking in the compose panel.** Words with mistakes are underlined; a right click — suggestions and “Add to dictionary” (your own one — `spelling.txt` next to the config). It checks in the post's language, the interface's and English — a word is fine if any dictionary knows it; links, @names, #tags, :emoji: and `code` are left alone. The dictionaries are the system's (Debian: `libenchant-2-2`, `hunspell-en-us`, `hunspell-ru`); none — no checking. In the terminal — a list on F7, in the web page — the browser's checker.

**Language check, link → quote, sending in the background, scheduled → editor, Drafts.** `lang_check` — before sending: the text is plainly in another language than the post's (by its script, and with langdetect by its words too) — "Mark it …", "Send as is" or back to the text. `link_quote` — a post's link at the end of the text becomes a quote (when its author allows) and leaves the text. `send_in_background` — the editor closes at once, the post with its pictures goes in the background; if it fails the editor comes back (on the web page and the phone, a notification, the draft kept). `scheduled_to_draft` — a scheduled post's "To the editor": off the schedule and into the editor whole — text, warning, visibility, language, poll (a reply — in its thread); one with pictures stays scheduled: they can't be had back from the server. `drafts_place` (on) — "Drafts" in the ≡ menu: every draft, to open (a reply's in its thread) or delete; new posts can be several — the editor's "New draft" sets the one in it aside there and gives a clean one, and "🗂 Drafts (N)" beside it opens their list right from the editor; "Open" brings a set-aside one back into the editor; off — the item shows only while something is set aside there.

**A post's title (Friendica).** On Friendica a post can have a title (`Post.title`): the card shows it as a bold line over the text (unless it only repeats the warning), and the editor has an optional “Title” field above the text, seen only on Friendica; `Core.post(…, title=…)` sends it. Not in the quick input line and not kept in a draft. Other servers say "not supported" (the `title` capability).

**GtS++: make a circle, an antenna, an event.** ≡ → “Circles and antennas”: make, rename, delete, see and take out the people, change an antenna's words; a person goes into a circle from their “Add to list”. ≡ → “New event”: for a day (or days) or for a time; the place goes into the text as a line, the server has no field for it. Over an event's text — when it is. In a window of several accounts: the main one's circles and antennas.

**Posting to a circle (Friendica).** On Friendica a circle is a Mastodon list, and a post to a circle is a post whose `visibility` is the circle's id. The editor's visibility choice (windows, terminal, page, phone) gets “Circle: name” for each circle of the account; `Core.post(…, circle=id)` sends it. Not in the quick input line and not in a draft (a circle comes back as “followers”). Other servers say "not supported" (the `circle_visibility` capability).

</details>

---

## People and order

| What | Status | Since | Config | API / protocol | Others |
|---|---|---|---|---|---|
| Follows and follow requests | has | 0.1.0 | `"requests"` in `lanes.enabled` | `follow`, `follow_requests` | everyone |
| Hide a person's boosts; the languages of a follow | has | 0.14.0 | `people.per_person_follow` | `follow` with `reblogs=false`, `languages[]` | Mastodon web, Tusky, tut |
| Mute, block, word filters | has | 0.3.0 | `window.profile_tools` (the words `"mute"`, `"block"`); the rest — ≡ → “For the tender and sensitive”, only on demand; `card.arts_mode` | `mutes`, `blocks`, `/api/v2/filters` | everyone |
| Mute a hashtag in one click | has | 0.22.0 | `card.mute_tags_shown` | `/api/v2/filters` | Fedilab — one click; Mastodon web — by hand, with a filter |
| Mute for a while; posts only | has | 0.20.0 | — (asked when you press Mute, only on demand) | `accounts/:id/mute` `duration`, `notifications` | Mastodon web, Ivory, Fedilab |
| Hide a single post | has | 0.20.0 | — (an item of a post's ⋯ menu, only on demand) | `/api/v2/filters/:id/statuses` | Mastodon web |
| Editing a filter | has | 0.20.0 | — (≡ → “For the tender and sensitive” → “Edit…”, only on demand) | `PUT /api/v2/filters/:id` | Mastodon web, Ivory, Fedilab |
| Report: which rules it breaks | has | 0.20.0 | — (a step of the report dialog, only on demand) | `/api/v1/reports` `rule_ids` | Mastodon web, Ivory, Tusky |
| Block a whole server | has | 0.8.0 | — (an item of a post's menu, only on demand) | `/api/v1/domain_blocks` | Mastodon web, Ivory, Phanpy |
| Report to the moderators | has | 0.8.0 | `post.report_forward` | `/api/v1/reports` | everyone |
| A private note on a person | has | 0.8.0 | `window.profile_tools` (the word `"note"`) | `accounts/:id/note` | Mastodon web, Ivory, Ice Cubes |
| A bell on a person's posts | has | 0.8.0 | `"status"` in `activity.types` | `follow notify=true` | Mastodon web, Tusky, Ivory, Megalodon |
| Remove from followers without a block | has | 0.11.0 | `window.profile_tools` (the word `"relations"`) | `remove_from_followers` | Mastodon web, Ivory |
| Recommend people and tags on your own profile | has | 0.11.0 | `window.profile_tools` (the word `"relations"`) | `endorse`, `featured_tags` | Mastodon web |
| The server's suggestions, the profile directory | has | 0.11.0 | — (≡ → the people places, only on demand) | `/api/v2/suggestions`, `/api/v1/directory` | Mastodon web, Tusky, Ivory |
| About the server | has | 0.11.0 | — (≡ → “About the server”, only on demand; `people.server_info` — the server's name in the lane) | `instance`, `instance/rules`, `extended_description` | Mastodon web, Ivory, Phanpy |
| Your profile | has | 0.2.0 | `window.profile_tools` (an own profile: its buttons; “Edit profile” stays) | `update_credentials` | Mastodon web, Ivory, Phanpy, Elk, Tokodon, Ice Cubes |
| Profile: hide follows, posts found by search, article authorship, tag suggestions | has | 0.20.0 | — (the profile editor, only on demand) | `update_credentials` `hide_collections`, `indexable`, `attribution_domains`; `featured_tags/suggestions` | Mastodon web |
| About the server: terms, whom it cut off, its translator | has | 0.20.0 | — (inside “About the server”, only on demand; the “Translate” item shows where `card.translate` allows) | `instance/terms_of_service`, `instance/domain_blocks`, `instance/translation_languages` | Mastodon web |
| Post visibility as set on the server | has | 0.11.0 | `post.default_visibility = "server"` | `/api/v1/preferences` | Mastodon web, Ivory |
| Unfollowed — gone from Home | has | 0.21.0 | `people.forget_unfollowed` | `GET /api/v1/accounts/relationships` | — |
| Your own names and colours for people, why a post is in Home, a post's JSON | has | 0.21.0 | `people.aliases`, `people.nick_colors`, `sync.people`, `card.why_home`, `debug.raw_json` | own | Tokodon and Fedilab (own names), Phanpy (why in the feed), Tuba (a post's JSON) |

<details><summary>In detail</summary>

**Follows and follow requests.** Follow, unfollow, accept or reject a follow request (the “Follow requests” lane).

**Hide a person's boosts; the languages of a follow.** On the profile of someone you follow: “♻ without their boosts” and “🌐 languages” — only their posts in these languages. The server keeps it, so it works in every client.

**Mute, block, word filters.** Word filters are the server's, v2: where they apply, for how long, hide or fold. All this — in the ≡ menu → “For the tender and sensitive”: word filters, muted, blocked, blocked servers and filtered notifications; with `card.arts_mode`, a line on top says the server's filters don't apply there.

**Mute a hashtag in one click.** A post's ⋯ → “Mute #tag” (for each of its tags, up to `card.mute_tags_shown`, three by default), and on a tag's page “Mute the tag” / “Show the tag again”. The tag goes into one server filter, “fedtail: hashtags” (hide everywhere), as Fedilab does it — so it works in other clients too. Posts with it leave at once, those already here too; a tag written “#tag” in any “hide” filter of yours counts as muted as well. A tag muted by hand hides with `ui.arts_mode` too.

**Mute for a while; posts only.** “Mute” asks for how long: for good, an hour, a day, a week, a month — then the server lifts it by itself. The “Posts only” tick keeps their notifications coming. Word filters get a term too.

**Hide a single post.** “Hide this post” in the ⋯ menu: the post goes at once and everywhere — into the server's filter “fedtail: hidden posts”, so other clients don't show it either. To bring it back, remove the filter in “For the tender and sensitive”. A server that can't (Mastodon before 4.0) gets no such item.

**Editing a filter.** Each filter in “For the tender and sensitive” has “Edit…”: title, words, hide or fold, where it works and for how long more. Words taken out the server drops, new ones it adds.

**Report: which rules it breaks.** The reason “breaks the server's rules” shows your server's rules as ticks; at least one is needed — the moderators see which.

**Block a whole server.** Nobody from there in any lane, follows across the border are cut.

**Report to the moderators.** About a person from another server — a “forward to their server too” tick (they won't learn who reported). In arts mode the item isn't there.

**About the server.** The description, rules, privacy policy.

**Your profile.** Name, bio, fields, avatar, header.

**Profile: hide follows, posts found by search, article authorship, tag suggestions.** In the profile editor: hide whom you follow and who follows you; whether a search of words finds your public posts; which sites may name you the author of their articles (Mastodon 4.4). And the tags you often write about — added to your profile with one click.

**About the server: terms, whom it cut off, its translator.** “About the server” has the terms of service (4.4), the servers it cut off or limited (if it shows them) and what its translator can do. “Translate” isn't offered in a post's menu where your server's translator can't turn that language into yours.

**Unfollowed — gone from Home.** The posts and boosts of someone you stop following leave Home, as they leave your server's Home: at once when you unfollow here; within a few hours when you do it in another client or on the server's web page (fedtail asks the server about the people whose posts Home holds). Someone you never followed (a followed tag's posts) is left alone. `false` — what came stays.

**Your own names and colours for people, why a post is in Home, a post's JSON.** `people.aliases` — "My name for them…" on a profile: a name you see instead of theirs on cards and the profile (yours only, never sent to the server; empty — their own again). `people.nick_colors` — "Name colour…": their name in your colour (a name or #rrggbb). `sync.people` — those names, colours and the people taken out of Home travel to your other devices. `card.why_home` — a post in Home by someone you don't follow says "# tag": it came by a followed tag. `debug.raw_json` — the post menu's "Post JSON": as the server gave it, with a Copy button — for bug reports.

</details>

---

## Notifications and activity

| What | Status | Since | Config | API / protocol | Others | Note |
|---|---|---|---|---|---|---|
| Desktop notifications with privacy levels | has | 0.2.0 | `notify.enabled`, `notify.lanes`, `notify.except`, `notify.privacy`, `notify.max_lines`, `notify.seconds`, `notify.when_focused`, `notify.backend`, `notify.filtered` | own | only in fedtail (Tokodon — without privacy) | — |
| Activity: likes, boosts, follows | has | 0.2.0 | `activity.types`, `activity.names_shown` | `/api/v1/notifications` | everyone | — |
| Grouping notifications | has | 0.2.0 | `activity.types`, `activity.server_groups` | its own grouping; since 0.18 the server's too, `/api/v2/notifications` (Mastodon 4.3+) | Mastodon web, Ivory, Phanpy, Ice Cubes | — |
| Approve a reply, like, boost (GoToSocial) | has | 0.13.0 | `activity.approvals` | `/api/v1/interaction_requests` | only in fedtail | — |
| Notifications from strangers apart | has | 0.9.0 | `notify.filtered` | `/api/v2/notifications/policy`, `notifications/requests` | Mastodon 4.3+ | — |
| Severed relationships and moderators' warnings | has | 0.14.0 | `activity.server_notices` | notifications `severed_relationships`, `moderation_warning` | Mastodon web | — |
| Dismiss a notification, clear them all | has | 0.11.0 | — (a button of the Activity lane's bar; it goes with `window.lane_tools`, the word `"clear"`) | `notifications/:id/dismiss`, `notifications/clear` | everyone | — |
| Server announcements | has | 0.9.0 | `notify.announcements`, `server.announcements_minutes` | `/api/v1/announcements` | Mastodon web, Phanpy, Elk, Megalodon | — |
| The unread number on the icon | has | 0.3.0 | `window.icon_count`, `window.icon_count_except`, `appearance.app_icon`, `appearance.themed_icon` | own | Tokodon | — |
| Direct messages read here are read on the server too | has | 0.11.0 | `"direct"` in `lanes.enabled` | `/api/v1/conversations/:id/read` | only in fedtail | — |
| Activity's quick filters | has | 0.21.0 | `switch` in the rule of `[[lanes.custom]]` | own | — | — |
| Who stopped following you | has | 0.21.0 | `activity.unfollows`, `activity.unfollows_minutes`, `activity.unfollows_max`, `activity.unfollows_mass`, `activity.unlikes`, `activity.unlikes_days`, `activity.unlikes_posts` | `accounts/:id/followers`, `accounts/relationships` | only in fedtail (no server says it) | — |
| Activity says whom you followed | has | 0.21.0 | `activity.my_follows` | own (and `accounts/:id/following`) | only in fedtail | — |
| Someone new in a private talk — shown at once | has | 0.21.0 | `window.dm_newcomer` | own | only in fedtail | — |
| Push notifications (Web Push, UnifiedPush) | has — Web Push in the web version, UnifiedPush on Android | 0.20.0 | `phone.push` | `/api/v1/push/subscription` | Mastodon web, Elk, Phanpy, Tusky, Ivory | — |
| The server's grouped notifications (v2) | has | 0.18.0 | `activity.server_groups` | `/api/v2/notifications`, `/api/v2/notifications/:group_key/dismiss` | Mastodon web, Ivory, Phanpy | Mastodon 4.3+; where the server can't (GoToSocial) — fedtail's own grouping, see “Grouping notifications”. |
| Slow mode and “notify at most every…” | has | 0.20.0 | `server.slow_minutes`; ≡ → “Slow mode…” — with “notify at most every…” for each lane | own | only in fedtail (others have only the poll interval) | — |
| “Of them new”: what the last update brought | has | 0.20.0 | `window.fresh_counts`; the numbers themselves — `window.sidebar_parts` (the word `"counts"`) | own | only in fedtail | — |
| Follow requests in any lane | has | 0.21.0 | `activity.requests`, `event = "follow_request"` in a lane's rule | `follow_requests`, `follow_requests/<id>/authorize\|reject` | Mastodon web, Ivory, Phanpy — among notifications | — |

<details><summary>In detail</summary>

**Desktop notifications with privacy levels.** Which lanes to notify about — `notify.lanes` (the same names as in `[lanes]`; `"lists"` — all lists, `"list:Friends"` — one, `"all"` — everything); which never — `notify.except` (a blacklist over `lanes`, say with `["all"]`). `privacy`: `"full"` — who and what, `"sender"` — only who (fine to read with others around), `"count"` — only how many. About the lane in front of your eyes it keeps quiet by default (`when_focused`). `backend`: `"auto"` (notify-send, else the tray), `"desktop"`, `"tray"`.

**Activity: likes, boosts, follows.** The “Activity” lane: who liked, boosted, followed, a poll ended, a post you boosted was edited, a new post under a bell — with the time of each event. `["all"]` — everything there is and what will be added.

**Grouping notifications.** Neighbouring notifications of one kind about one post are one row: who (the first few, “and N more”), what, when. Where the server groups them itself (Mastodon 4.3+), fedtail takes its groups: 300 likes of one post are one request and one row with the count, not 300 notifications in eight pages; × on such a row dismisses the whole group on the server. GoToSocial and older Mastodon can't group — there fedtail groups them itself, as before. `activity.server_groups = false` — always itself.

**Approve a reply, like, boost (GoToSocial).** Interaction requests waiting for approval under your who-may-do-what settings come with “Approve” and “Reject” buttons.

**Notifications from strangers apart.** Mastodon holds back mentions from unknown and new accounts until you allow them. ≡ → “For the tender and sensitive” → “Filtered notifications…”: who waits, “Let in” / “Dismiss”, what to filter. `"remind"` — also a line at start, `"menu"` — in the menu only, `"off"` — not at all.

**Severed relationships and moderators' warnings.** When your server blocks another one (or the other way round) and your follows are cut, Mastodon sends a notification with the list of what was lost; moderators may send a warning. fedtail shows them in “Activity” (`activity.server_notices`).

**Server announcements.** `"banner"` — a strip over the lane until you press “Got it” (the server remembers that for other clients too); reactions to announcements. `"off"` — not shown.

**The unread number on the icon.** In the tray and on the task bar button (KDE: needs the entry from `--install-desktop` and `python3-pyside6.qtdbus`). Which lanes to count — a list, as for notifications: `"lists"` — all lists, `"list:Friends"` — one, `"all"` — everything, plus `icon_count_except` — what not to count. The icon itself — an opossum holding its own tail (`app_icon = "possum"`, also in the menu and in About), or the drawn thread bubble (`"bubble"`), which `themed_icon` paints in the theme's colours.

**Activity's quick filters.** Over Activity — its rule's switches: Likes & boosts · Followers (who followed and who stopped) · Requests (waiting for your answer) · Mine (whom you followed) · Other (polls, edits, important people's posts, the server's notices); none pressed — everything. Since 0.22 these are the lane rule's ordinary switches (`switch`), as on any lane: rename them, drop them or make your own in the lanes' editor. The empty ones aren't shown: requests in a lane of their own — no “Requests”, without `activity.my_follows` — no “Mine”. In the terminal — `s`.

**Who stopped following you.** Every hour fedtail compares the whole list of your followers with the last one: missing from two lists in a row and not following when asked — a row “stopped following you” in Activity; an account that is no more — “gone”. So as not to lie: a list that didn't come whole (fewer than the server counts) is thrown away; the first snapshot is the start, no events; the ones you removed or blocked yourself aren't news; more than `unfollows_mass` of one server at once — one row about the server. A lane of rules takes them as `event = "unfollow"` (`"unfollowed_back"`: one you follow too), `"gone"`, `"lost"`. A follower who moved is “moved”, not an unfollow (`"moved"`). With `activity.unlikes` — likes taken back too (`"unliked"`): your last `unlikes_posts` posts of `unlikes_days` days, a request a post — so it is off. A post deleted on its server is marked on its card.

**Activity says whom you followed.** Followed someone — Activity has a row “@who — you followed”, beside what others did: what you did yourself is there. Followed in another client — fedtail notices it in whom you follow (every 6 hours). No unread number for it; × takes it away here only. A lane of rules takes it as `event = "i_followed"`.

**Someone new in a private talk — shown at once.** A private message that answers a private one and brings in someone who wasn't in it (its author or one it mentions) is marked “👤 New in this private talk: @who” — they now read this message and whatever it quotes. The reply box says the same before sending: write a private answer adding `@someone` from outside the talk, and under the text — “👤 You add to the private talk: @who”. Compared with the message answered: who wrote it and whom it mentioned.

**Push notifications (Web Push, UnifiedPush).** The web page subscribes the browser to push right at your server (≡ → “Push notifications…”): notifications come with the tab closed and fedtail off. Needs https or localhost. The phone — through UnifiedPush (`phone.push = "auto"`): with a distributor installed (ntfy, Sunup, NextPush…) the server pushes to it, the app wakes and does a round — the same notes as the windows' (`notify.lanes`, `notify.privacy`); without one — a round every 15 minutes. The windows and the terminal don't need push — the live stream and polling are enough.

**Slow mode and “notify at most every…”.** The news piles up and comes in one batch every 5, 10, 15, 30, 60 minutes or more — with its counts, notifications and sound; nothing stirs between batches to get in the way of work. The live stream wakes no poll meanwhile, Refresh asks at once; on the phone a push and the background round wait for their batch too, and the overview says when the next one comes. Each lane that notifies or chimes gets its own “notify at most every N minutes”: the lane updates as usual, its notifications and sound pile up and come in one batch (what was read meanwhile stays out of it); after a long quiet the first comes at once.

**“Of them new”: what the last update brought.** Beside the unread count, smaller — how many of them the last update that brought anything brought: “300” with “56 of them new” under it on the phone's tile, “300 +56” in the sidebar (the words on hover). What's read of the batch leaves the number. With slow mode — exactly what the last batch brought.

**Follow requests in any lane.** A follow request is an event like a like or a follow: any lane whose rule has `event = "follow_request"` takes it. By default — Activity, on top, with “Approve” / “Reject” (in the terminal — a / d), counted in its number; × leaves it be. With the “Follow requests” lane on, requests are there, not in Activity (`apart`). A request's row and buttons are the same in every lane and interface.

</details>

---

## Several accounts

| What | Status | Since | Config | API / protocol | Others |
|---|---|---|---|---|---|
| Profiles and the switcher | has | 0.3.0 | `accounts.switch_closes`, the launch key `--profile` | — | every multi-account client |
| The main profile ★ | has | 0.14.0 | ≡ → “Account and server” → “Make it the main one”; the mark `~/.config/fedtail/main-profile` (the ★ shows only in the list of profiles, on demand) | own | — |
| No account? — where to get one, right on the login screen | has | 0.22.2 | `server.signup_url` | — | Tusky, Ivory, Mona — “Sign up” with a choice of servers |
| Log in again, log out | has | 0.14.0 | ≡ → “Account and server”, with a question | OAuth | everyone |
| All accounts in one window | has | 0.3.0 | `accounts.merge` | own | Ivory, Phanpy, Elk, Tokodon, Sengi, Whalebird |
| An account's colour in the shared window | has | 0.14.0 | `accounts.account_colors` | own | Fedilab |
| Acting as another account | has | 0.14.0 | `accounts.act_as` | the shared window, ⋯ → “From another account”: the post is looked up on its server | Sengi, Tokodon |
| A Friendica server | partly — the core and the page's JSON have it; the windows, the terminal and the phone draw it later | 0.25.6 | `servers.dislike_button`, `servers.dislike_count`, `servers.post_title`, `servers.circles` | Friendica's Mastodon API + `/api/friendica/*` | Raccoon for Friendica |
| Nostr: read and follow without a key | partly — stage N1: reading only; writing (a key, signatures) is stage N2 | 0.26.0 | `nostr.relays`, `nostr.gone_relays`, `nostr.verify`, `nostr.web_checks`, `nostr.outbox`, `nostr.max_relays`, `nostr.timeout_seconds`, `nostr.mentions_from`, `nostr.search_relays`, `nostr.counts` | Nostr relays over WebSocket; NIP-01, 02, 05, 09, 10, 11, 18, 19, 21, 27, 36, 40, 50, 65, 92 | Damus, Amethyst, Primal, Coracle, Gossip |
| Nostr: writing — with a key from the system's keyring, or a remote signer | has | 0.26.0 | `nostr.keyring`, `nostr.media_servers`, `nostr.relay_auth`, `nostr.publish_relays` | NIP-01, 02, 06, 09, 10, 18, 25, 27, 36, 42, 44, 46, 88, 92, 96, 98; Blossom (BUD-02, 03) | Damus, Amethyst, Primal, Coracle, Gossip |
| Nostr: articles — long posts with a title and Markdown | has | 0.26.0 | `servers.post_title` | NIP-23, 22, 19 (naddr), 09 | Habla, Yakihonne, Highlighter, Primal |
| Nostr: calendar events — read, answer, make | has | 0.26.0 | `servers.event_answers` | NIP-52 | Flockstr, Coracle, Amethyst |
| Nostr: reports — public ones | has | 0.26.0 | — | NIP-56 | Amethyst, Damus, Primal |
| Nostr: direct messages — sealed and gift-wrapped | has | 0.26.0 | `nostr.dm_legacy` | NIP-17, 44, 59; NIP-04 | Amethyst, 0xchat, Coracle, Damus |
| Nostr: mutes, filters, bookmarks and folders, pins, hashtags, lists — on the relays | has | 0.26.0 | `nostr.private_lists` | NIP-51, 09, 44 | Amethyst, Coracle, Primal, listr |
| Nostr: communities, groups, public chats, relays' lanes — read and write | has | 0.26.0 | `nostr.community_unapproved`, `servers.circles` | NIP-51 (10004, 10005, 10009, 30002), 72, 29, 28, 22, 42 | Coracle, Amethyst, 0xchat, Flotilla |
| Nostr: zaps — shown on each post, sent to a post or a person | has | 0.26.0 | `nostr.zaps`, `nostr.zap_sats`, `nostr.zap_amounts`, `nostr.web_checks` | NIP-57, 47; LUD-06, LUD-16; BOLT-11 | Damus, Amethyst, Primal, Zeus |
| Nostr: the key carried to another device by sync, under its own password | has | 0.26.0 | `sync.nostr_key` | NIP-49 (ncryptsec); fedtail-sync | Amethyst, nostr-tools (ncryptsec exported by hand) |
| Nostr: dislikes, my likes, a post's quotes | has | 0.26.0 | `servers.dislike_button`, `servers.dislike_count` | NIP-25 ("-"), NIP-18 (`q`) | Amethyst, Primal |
| Nostr: proof of work and protected events | has | 0.26.0 | `nostr.pow` | NIP-13, NIP-70, NIP-18 | Amethyst, noStrudel |
| Nostr: pictures, video, voice, highlights, wiki, ads, live streams | has | 0.26.0 | — | NIP-68, 71, A0, 84, 54, 99, 53, B0, 7D, 94, C0, 08, 14, 31 | Olas, Primal, Amethyst, Highlighter, Shopstr, zap.stream |
| Nostr: status, accounts elsewhere, badges, a bridged post's original | has | 0.26.0 | — | NIP-38, 39, 58, 48 | Amethyst, Damus, noStrudel |

<details><summary>In detail</summary>

**Profiles and the switcher.** One profile — one account with its own config, theme, database and window. A right click on the avatar (or ≡ → “Account and server”) — the list, “My profile”, “About the server…” (it has the “Edit profile” button), “Add an account…”; `switch_closes` — whether to close the current window when switching. Which profile and account this is — on the left of the status bar: “default: @nick@server ★”. The phone has one icon, so the app opens on the account it was switched to last time (“Accounts” → “Open”).

**The main profile ★.** The one started without `--profile` and from the “fedtail” menu entry. It isn't a folder with a special name but a mark — the `main-profile` file next to the profile folders; without the mark the main one is `default`. “Make it the main one” in the accounts menu moves it; in the list (and in `--profiles`) the main one is marked ★.

**No account? — where to get one, right on the login screen.** Under the server field (the windows, the terminal, the web page, the phone): an account is made on a server, not in fedtail — pick a server, sign up on its site, then type its address here; “Pick a server” opens a list of servers (joinmastodon.org/servers by default). `signup_url = ""` — not said. Not shown when logging in again to the same account.

**Log in again, log out.** Both are in the accounts menu, both ask first. “Log in again…” — for a revoked token or new permissions: the old token lives until you're in, cancelling changes nothing, and you can log in this way only to the same account (another one — “Add an account…”). “Log out…” deletes the token (read marks, drafts and the config stay); if that was the main profile, ★ goes to another one you're logged in to and the window switches to it; if there are none — the login window. In the window of all accounts both items are unavailable.

**All accounts in one window.** Lanes of the same name merge, posts of other accounts are marked “→ @nick” — a reply, a like and a boost go from the account that received the post. Lists — lanes of their own. `["all"]`, profile names or `[]` — as chosen in the menu.

**An account's colour in the shared window.** A coloured strip or mark on the posts that came to each account — to see in a merged window whose it is without reading “→ @nick”.

**Acting as another account.** Like, boost or reply not as the account that received the post: in the shared window, a post's ⋯ menu has “From another account”: fedtail finds the post through that account's server and does it from there; a reply opens in the editor as that account.

**A Friendica server.** A server whose version in `/api/v1/instance` reads “… (compatible; Friendica …)” is recognised as `friendica`: no live stream (polling), no filters, polls, edit history, trends or suggestions — those are not offered; but it has dislikes, a post's title and circles (its lists; they take nobody out of the general lanes: it puts everyone you follow into one by itself) — each switched off in the chapter “Server software” (`[servers]`); its channels (`foryou`, `discover`…) are the lanes' source `channel:<name>`. A thin protocol on top of Mastodon's (`fedtail/protocols/friendica/`): the same adapter, a client of its own.

**Nostr: read and follow without a key.** A Nostr account — in the login window instead of a server's address: your `npub1…`, an `nprofile1…`, `nostr:name@domain` (NIP-05) or just the word `nostr` for no account; after it, separated by spaces, the relays' `wss://…` addresses (kept in `nostr.relays`). No server, no browser, no code: fedtail asks the relays itself and builds the lanes — the same Home, replies, threads as trees, read marks and short ids as a Mastodon account's; it can sit beside fediverse accounts in one window.
To follow, find a person (their npub, nprofile, NIP-05 or the name of someone met already) and press Follow: the follow is kept in the profile and, without a key, not published. Your own follow list (NIP-02) and relays (NIP-65) are read when you log in with your npub; each person's posts are taken from their own relays too (outbox, `nostr.outbox`). Every event is checked — its id and its BIP-340 signature (`nostr.verify`); a person's name@domain (NIP-05) is shown only once the domain itself confirms their key (fedtail asks it in the background, once a day; `nostr.web_checks`) — till then, and for a name not theirs, the npub is: anyone can write any name into a profile; deletions (NIP-09) and expiry (NIP-40) are honoured; reposts, quotes, CW, pictures with descriptions, `nostr:` links stay inside fedtail. Mentions come only from people you follow (`nostr.mentions_from`); muting is done here, on the client.
New posts come at once: fedtail keeps its subscriptions on the relays open, like a server's live stream (`poll.stream`). Each post shows its number of replies, reposts and likes (`nostr.counts`). "Whom to follow" suggests the people your follows follow most — and while you follow nobody, whom the people on your relays follow most. Words find people and posts and make search lanes — on relays that can search (NIP-50; they say so themselves, or `nostr.search_relays`).
To write, log in with your key or through a remote signer (the entry "Nostr: writing").

**Nostr: writing — with a key from the system's keyring, or a remote signer.** To write, put your `nsec1…` in the login window instead of the npub: the key goes straight into the system's keyring (`nostr.keyring`: the Secret Service first — GNOME Keyring, KeePassXC, unlocked when you log in, so nothing asks; then the `keyring` module; KWallet last, it asks for its own password; or `file` — a file of the profile's beside `auth.json`, the owner's only, as the servers' tokens) and nowhere else: not in the config, the profile's files, the log or the bug report. No keyring — the key isn't taken. A seed phrase (NIP-06: the 12–24 words some clients give instead of an nsec) works the same: its checksum is checked, so a mistyped word is refused rather than taken for another, empty account; the key it gives is kept as an nsec is, the words nowhere. The other way is a remote signer (NIP-46): a `bunker://…` address from nsec.app, Amber and the like; the key stays there, fedtail asks it to sign each event, the talk encrypted (NIP-44); fedtail keeps only the signer's address and its own key for talking to it (`nostr_signer.json`, readable by the owner only).
Everything is written in the usual window: posts, replies (NIP-10), quotes (NIP-18), CW (NIP-36), mentions and hashtags (NIP-27); likes and emoji reactions (NIP-25), reposts, taking them back, and deleting your posts (NIP-09); your profile — the name, "about", the picture and the banner (through a media server, as attachments are), the Website, ⚡ (a Lightning address) and NIP-05 fields; following and unfollowing publish your follow list (NIP-02) with everything else in it kept. The profile, the follow list and every NIP-51 list are built anew only on a full answer: fedtail waits for all your relays, keeps the newest version it saw and takes that when the relays give an older one or none, and when no relay answers it publishes nothing — a slow relay wipes no follow and no list. When none of your relays has a follow list of yours, fedtail asks whether to begin a new one before the first follow is published. Only what your key signed is kept (checked always, whatever `nostr.verify` says), nothing dated in the future; a deleted list is kept as deleted and doesn't come back. Before your first post, `nostr.relays` are published as your relays for messages (NIP-17, kind 10050) when you have none, and as your relay list (NIP-65, kind 10002) only for a new account, with no profile and no follows: an older account's may sit on relays fedtail doesn't ask, and a new one would replace it; a list that exists is left alone (`nostr.publish_relays = false` — never). A Nostr post is either public or a direct message: a "followers only" one isn't sent at all. Editing comes later.
Pictures, videos and sounds are attached as usual, up to four, with descriptions: the file goes to a Blossom media server (or, when the server can't, NIP-96), the request signed with your key; the servers are your own list's first (BUD-03, kind 10063), then `nostr.media_servers`; with none, fedtail says so and sends the file nowhere. The post carries the file's address and its description, size and hash (NIP-92). Polls (NIP-88) are read, made and voted in through the same window as Mastodon's: one answer or several, an end; each person's latest vote counts, votes after the end don't. Nostr can't have a poll and pictures in one post.
A relay that lets only its own people read or write (relays for direct messages, paid, private ones) asks you to sign in (NIP-42): fedtail signs in with your key only when the relay refused for want of it, and asks or sends again; `nostr.relay_auth = false` — never sign in.

**Nostr: articles — long posts with a title and Markdown.** Articles (NIP-23) come into lanes, profiles and threads as posts: the title in bold over the text, the Markdown made a post's usual text — headings, emphasis, links, lists, quotes, code; the article's pictures become its attachments with their descriptions. Of an article's versions the newest is shown, marked edited when it is one. A `nostr:naddr1…` link opens the article in fedtail. Answers under an article — plain ones (by its id) and NIP-22 comments (by its address) — make one thread; comments on your articles come as mentions.
To write one, use the usual post window: fill in the "Title" field and the post goes out as an article (the text its Markdown, pictures in it). Your article can be changed ("Edit" in its ⋯ menu): a new version goes out under the same address. A plain Nostr note can't be changed — the protocol has no edits — so its menu has no such item. Deleting an article takes every version of it away.


**Nostr: calendar events — read, answer, make.** Calendar events (NIP-52) — for a day (or several) and for a time — come into lanes and profiles as posts: the name in bold, over the description when (the time by your own clock) and where. Of an event's versions the newest is shown. Its ⋯ menu has "Going", "Maybe", "Not going" (`servers.event_answers`): the answer is published (one per event, a new one replaces the last), "Take my answer to the event back" deletes it; the menu shows what you answered. Your own: ≡ → "New event" — a name, the start (`2026-12-24` for the whole day, `2026-12-24 19:00` at a time by your clock), the end (the last day or a time), where, and a description; it can be changed later, as an article.


**Nostr: reports — public ones.** "Report" on a Nostr post opens the same report window, but there is no server with moderators: the report (NIP-56) is published on the relays under your name, and the window says so first. The reasons are spam, illegal, other; there are no server rules and no "forward to the moderators". What to do with it is for the clients and relays that read reports.


**Nostr: direct messages — sealed and gift-wrapped.** A direct message on Nostr is the same post with the "✉ Mentioned only" visibility: it goes to the people you name (`nostr:npub…`), and an answer in a talk to everyone in it. As NIP-17 has it, the message is sealed with your key and wrapped again by a throwaway key, for each receiver apart: the relays see neither who wrote, nor when (the wrap's time is made up), nor what. The wraps go to each receiver's relays for messages (kind 10050), and a copy to yours.
Messages come into the direct messages lane as conversations, as Mastodon's: a talk opens as a thread, the read mark is kept in the profile. Opened messages are kept in the profile's database (the bug report never takes it), each opened once. Old NIP-04 messages are read too; and with `nostr.dm_legacy = true` a message to one person with no NIP-17 inbox (kind 10050) goes the old way, NIP-04 — their old client shows it, but who writes to whom and when is open to all. With a remote signer (bunker://) it encrypts and decrypts — the key stays there.


**Nostr: mutes, filters, bookmarks and folders, pins, hashtags, lists — on the relays.** Muting someone, bookmarking a post, making a list — the same buttons and windows as Mastodon's, but everything is kept on the relays (NIP-51), so your other Nostr clients see it: mutes are kind 10000, bookmarks 10003, lists follow sets 30000 (a list has its lane of its people's posts). Also there: a filter — the words and #hashtags of the mute list (kind 10000) as one filter, "Nostr", hiding posts everywhere and for good (it can't warn, work in some places only or end — fedtail refuses that, saying why); a muted thread goes there too, and its mentions stop coming; bookmark folders — bookmark sets 30003; "Pin" — your pinned notes (10001, public: shown on your profile); following a hashtag — the interests list 10015, its posts coming into Home. What fedtail adds goes into the list's private part, encrypted to you (`nostr.private_lists`; false — public tags, as most clients write); both parts are read, and when the private one can't be read the list isn't changed, so nothing is lost. A block on Nostr is each client's own: it stays in fedtail only.


**Nostr: communities, groups, public chats, relays' lanes — read and write.** The places you belong to — communities (NIP-72), groups (NIP-29) and public chats (NIP-28) from your NIP-51 lists — come as lists ("🏘", "👥", "💬" before the name): each has its lane. Join one by making a list named with its address: a community's `naddr1…` or `34550:…`, a group's `host'id`, a chat's `nevent1…`; leave by deleting that list. In the editor they stand in "who sees it" ("Into 🏘 …"): the post goes into the community (a NIP-22 comment with its address, to its relays), the group (to its relay only; with a title, a thread) or the chat. Answers stay in their place: under anything but a plain note, a NIP-22 comment; in a group with its tag and on its relay; in a chat, in that chat. A community's lane shows what its moderators approved, and yours (`nostr.community_unapproved = true` — everything). Also the lanes `channel:relay:wss://…` (everything of one relay) and `channel:relays:<set>` (your relay set, kind 30002) in a lane's rule.


**Nostr: zaps — shown on each post, sent to a post or a person.** Zaps are bitcoin over Lightning to a post's author (NIP-57). Each post shows them as one "⚡<sum>" reaction, its count how many zaps there were (the sum by the invoices themselves, BOLT-11); a zap to your post comes among the notifications too. A receipt counts only when it is genuine (NIP-57, appendix F): it carries a signed zap request to the same person and post, its invoice is for the sum asked, and it is signed by the key the recipient's Lightning address names (fedtail asks it in the background, once a day; `nostr.web_checks = false` — not asked, and then no zaps are counted). fedtail sends none by default: with `nostr.zaps = true`, reacting ⚡ to a post sends `nostr.zap_sats` sats (21): fedtail asks the author's Lightning address (lud16 or lud06) for an invoice with its signed zap request inside, and your wallet pays it over Nostr Wallet Connect (NIP-47). The wallet's `nostr+walletconnect://…` address is typed into the login window after your key and kept in a file of the profile's own (`nostr_wallet.json`, the owner's only) — not in the config, the log or the bug report. The sum can be chosen: the post's reactions window has "⚡21", "⚡100", "⚡1000" (`nostr.zap_amounts`), and a person's profile "⚡ Zap" with the sum you type (a zap to them, not to a post). A zap can't be taken back: it is paid.


**Nostr: the key carried to another device by sync, under its own password.** ≡ → Sync → "Nostr key" (or `fedtail sync nostr-keep`): the account's key this device holds goes into the sync journal sealed by a password of its own (NIP-49: scrypt + XChaCha20-Poly1305) — neither the store nor the sync key opens it. Another device logged in to the same account by its npub — "Take the key" (`fedtail sync nostr-take`) with that password: the key goes into its keyring, and it can write. Only the same account's key; a remote signer's (bunker://) stays with the signer.


**Nostr: dislikes, my likes, a post's quotes.** Nostr posts have 👎, as Friendica's do: a dislike is a reaction "-" (NIP-25), their number and "Who disliked it" in the ⋯ menu (a Nostr account, on Nostr posts only). The "Likes" lane is what you liked (your "+" reactions), the latest first. "Quotes" in a post's menu — who quoted it (its `q` tag).


**Nostr: proof of work and protected events.** Some relays take only events with proof of work (NIP-13): so many zero bits at the start of the id. With `nostr.pow = N` fedtail does that work for everything it publishes; and when a relay refuses saying how many bits it wants ("pow: …"), the work is done and the event sent again (up to 28 bits) — with `nostr.pow = 0` too. A post marked "its author only" (NIP-70, a `-` tag) isn't copied into a repost of it — only a reference goes. An article, a calendar event or any other non-note is reposted as a generic repost (kind 16) with its kind and address.


**Nostr: pictures, video, voice, highlights, wiki, ads, live streams.** Nostr posts aren't only notes, and fedtail reads them all in the lanes as posts: pictures (NIP-68) and videos (NIP-71, short ones too) as attachments with their captions and sizes; voice messages (NIP-A0) as audio, their answers in a thread under them; a highlight (NIP-84) as "❝…❞", its comment and where it is from (a page, a note, an article); a wiki article (NIP-54) with its title (AsciiDoc shown as text); an ad (NIP-99) with its price, place, summary and pictures over its text; a live stream (NIP-53) — is it on (🔴), what about, and a link to the stream; a web bookmark (NIP-B0) — the link and what's said of it; a thread (NIP-7D) with its title, its answers comments; a file (NIP-94) as an attachment; a code snippet (NIP-C0) as a code block with its file name. The old `#[0]` mentions (NIP-08) become links to people and notes. A note's subject (NIP-14) is its title. An event of a kind fedtail doesn't know, opened by a link, shows its `alt` description (NIP-31). Your own wiki pages, ads, videos and bookmarks can be edited, as articles.


**Nostr: status, accounts elsewhere, badges, a bridged post's original.** A Nostr person's profile shows, beside the website and Lightning address, their status (NIP-38: "💬" what they're doing, "🎵" what they're listening to; an expired one isn't shown), their accounts elsewhere (NIP-39: GitHub, Mastodon, Telegram… as links; fedtail doesn't check the proofs) and badges (NIP-58: "🏅" — only those whose award their maker signed). A post come into Nostr over a bridge (NIP-48, a `proxy` tag: from ActivityPub, Bluesky, RSS, the web) opens in the browser at its original's address.


</details>

---

## The application

| What | Status | Since | Config | API / protocol | Others |
|---|---|---|---|---|---|
| Themes as files | has | 0.1.0 | `appearance.theme`, `appearance.font_size`, `appearance.fonts`, `appearance.font`, `appearance.mono_font`, `appearance.max_width`, `window.sidebar_width`, `card.actions` | a TOML format of its own | others — light and dark, Ice Cubes and Megalodon — colours of your own |
| Square corners and a relief for buttons and fields | has | 0.25.1 | `appearance.corners`, `appearance.relief` | own | none |
| Line spacing in posts | has | 0.24.3 | `appearance.line_spacing` | own | Ice Cubes |
| Trying a theme without a restart | has | 0.15.0 | ≡ → “Try a theme”; for good — `appearance.theme` | — | Phanpy, Elk, Ice Cubes (they have few) |
| A theme as one file: take it out, change it, bring it in | has | 0.22.7 | ≡ → “Try a theme” → “Save the theme to a file…” / “Add a theme from a file…” (on the phone — in ≡ itself); `fedtail --theme-export NAME FILE.zip`, `--theme-import FILE.zip` | a zip laid out as the themes folder | no |
| The config as a file in chapters | has | 0.6.1 | ≡ → Settings → “Add the new options”; the launch keys `--update-config`, `--rebuild-config` | — | tut — TOML too, but not built by chapters |
| The settings reference | has | 0.13.0 | — (a reference to read, only on demand) | `tools/docs_build.py` | tut (a man page and a site), MediaWiki (an article per setting) |
| Window, tray, keys | has | 0.8.0 | `window.tray`, `window.close_to_tray`, `window.post_keys` | — | keys — Mastodon web, Phanpy, Elk, Ivory, tut |
| The windows' status bar and tabs can go | has | 0.25.3 | `window.status_bar`, `window.tab_bar`, `window.tab_close` | — | none |
| Looks: “full”, “standard” and “minimal” in one press | has | 0.25.3 | ≡ → Settings → “Look of the whole interface: Full · Standard · Minimal”; `fedtail --look full\|standard\|minimal`; a look has no key of its own — it writes the ordinary ones | — | none |
| Settings in two levels: “Main” and “Advanced” | has | 0.25.4 | `window.settings_advanced`; ≡ → Settings → “Main · Advanced” | — | none |
| Keys of your own | has | 0.24.0 | `[keys]`, `tui.keys`, `web.keys` | own | tut |
| Links to posts and profiles — inside | has | 0.2.0 | `card.links_in_app`, `card.link_chars` | `search?resolve=true` | Ivory, Phanpy, Elk, Megalodon, Fedilab |
| Open a link in the running fedtail | has | 0.14.0 | `fedtail open URL`; `--install-desktop` installs a `web+ap://` handler | own | Megalodon (share a link into the app) |
| Everything is stored locally, readable offline | has | 0.1.0 | — (the architecture: the program reads its own store; its size is bounded by `storage.max_mb`, `storage.keep_per_lane`) | SQLite in the profile's data folder | Tusky — partly, Ice Cubes — a Home cache |
| Open for days without bloating | has | 0.11.0 | `media.unload_hidden_minutes`, `media.keep_hidden_lanes`, `media.image_cache_mb`, `debug.trim_memory`, `phone.free_memory` | own | — |
| Polling the server and the live stream | has | 0.9.0 | `server.interval_seconds`, `server.stream`, `server.stream_gap_seconds`, `server.slow_minutes` | streaming (WebSocket) | Mastodon web, Phanpy, Elk, Tokodon, Whalebird, Ice Cubes |
| Errors in plain words and without spam | has | 0.13.0 | `server.error_repeat_minutes` | own | — |
| Update check: a newer version as a row of Activity; "Check now" in About | has | 0.22.3 | `updates.check`, `updates.url`, `updates.every_hours`; `event = "release"` | own: the project's website, {"version": "X.Y.Z"} | — |
| Back up your lists: follows, mutes, bookmarks, lists… from the server into a folder | has | 0.25.4 | `backup.dir`, `backup.days`, `backup.keep`, `backup.pause_ms`; `fedtail --backup [DIR]` | Mastodon: `/accounts/:id/following`, `/followers`, `/mutes`, `/blocks`, `/domain_blocks`, `/bookmarks`, `/lists`, `/followed_tags`, `/api/v2/filters` | — |
| A detailed log for bug reports | has | 0.2.0 | `debug.mode`, `debug.level`, `debug.stats_minutes`, `debug.watchdog_seconds`, `debug.stall_ms`; the launch keys `--debug`, `--bug-report` | own | — |
| A bug report straight into your private repository | has | 0.19.0 | `debug.report_repo`, `tools/selfcheck.py --send` | — | — |
| Report a bug on GitHub — checked first | has | 0.19.0 | `debug.issue_repo` | — | Fedilab, Tusky (a mail to the developer) |
| Federation status: how my server is doing and what fails | has | 0.16.0 | ≡ → “Debugging” → “Federation status” | own (from what this run saw) | — |
| Leak hunting: trends, an object census, memory snapshots | has | 0.14.0 | `debug.leak_samples`, `debug.object_census`, `debug.tracemalloc`, `debug.memory_map`; ≡ → “Debugging” → “A full snapshot into an archive” | own (gc, tracemalloc) | — |
| The database doesn't grow for ever: cleanup and a size budget | has | 0.17.0 | `storage.max_mb`, `storage.keep_per_lane`, `storage.keep_activity`, `storage.gc_hours`, `storage.grace_hours` | SQLite, incremental vacuum | — |
| Screen readers | partly | 0.9.0 | `media.alt_text`, `appearance.accessibility`, `window.message_percent` | — | Mastodon web, Tusky, Ivory |
| Interface language | has | 0.1.0 | `appearance.language` | — | everyone |
| Help inside, in two languages | has | 0.17.0 | ≡ → “Help” (only on demand) | own: `fedtail/data/help/<lang>/` | — |
| “What's this?”: a longer hint about any button | has | 0.17.0 | ≡ → “What's this?” for now; `window.whats_this` — from the start | own: `hints.toml` | KDE apps (What's This) |
| A sound scheme | has | 0.19.0 | `sound.*`, `tui.sound`; in the theme — `[sound] source`, `from` | own: the theme's `sounds/` folder | QIP, ICQ, Mail.ru Agent, Psi |
| A proxy, Ctrl+1…9, pinned tabs, the stream on Wi-Fi only, statistics, LibreTranslate and translating by itself | has | 0.21.0 | `server.proxy`, `server.proxy_at_login`, `window.number_keys`, `window.pin_tabs`, `phone.stream`, `reading.stats`, `card.translate_auto`, `card.translate_backend`, `card.translate_url`, `card.translate_key`, `server.retry_seconds`, `server.idle_seconds`, `web.login_days` | `/api/v1/statuses/:id/translate` or LibreTranslate's `/translate` | Tokodon (a proxy before login), FastSMRW (Ctrl+digit, pinned lanes), iMast (the stream on Wi-Fi only), Ivory (statistics), Fedilab and Scatto (translating by itself, another translator) |
| `fedtail --check`: what the system lacks — and one apt line | has | 0.21.0 | `fedtail --check` | own | only in fedtail |
| A hung copy doesn't stop a start | has | 0.22.0 | `window.hung_copy_seconds` | own | only in fedtail |
| Ctrl+C ends a hung program too | has | 0.24.3 | `window.ctrl_c_force` | own | only in fedtail |

<details><summary>In detail</summary>

**Themes as files.** Built in: `system` (as in KDE), `terminal`, `juick`, `juick-classic`, `bnw`, `point`, `night`, `contrast` (for weak eyes), `pink`, `nord`, `solarized`, `paper`, `qip-retro`, `qip-modern`, `mra`, `mra-blue`, `mra-green`, `mra-violet`, `psi` (in the spirit of messengers: “Name (time)” over a post, `card_header = "chat"`; with `window.layout = "split"` the theme sets the layout too: the faces — `shape.faces`, the roster's items — `roster_rows`, tabs in more rows — `tab_rows`), `debug` (for debugging: each state of a post — unread, the j/k cursor, found, “not seen whole yet, not read yet”, the keyboard focus — in a loud frame of its own; `shape.debug = true` turns the same on in any theme of your own). Your own — a file in `~/.config/fedtail/themes/`. A field to type in looks switched on in every theme: its frame stands at least 3:1 (WCAG) apart from the field and from what it stands on, two pixels wide at a fractional screen scale, the focused field’s frame 3:1 too, a field switched off has a colour of its own (`[colors] field_border`, `field_focus`, `field_off`; “auto” works them out) — in the windows, on the web page and on the phone. A theme sets the card's layout too: the avatar's shape (`avatar_shape`), the header in a line or the name over the date (`card_header = "stacked"`), where the #id stands (`short_id`: by the name or under the post with the reply count), which side the buttons are on (`actions_align`), the line between posts (`rule`: solid or dashed), a hatched band under the titles of the lane and the post window (`header_stripes`) and a dark strip over it (`header_bar`), the colour of the main buttons, of the lane's title strip and of names. A theme sets the look of the whole app, not only colours; that's why separate card templates aren't needed (see Won't do). Fonts — `appearance.fonts`: the theme’s (the built-in ones bring their own with fedtail: PT Serif, PT Sans, IBM Plex, Source Sans, Open Sans, Arimo, Comfortaa, Nunito, Fira Mono — all with Cyrillic), the system’s, or your own (`appearance.font`, `appearance.mono_font`); a theme of yours can bring fonts (`[font] files`), and .ttf/.otf files in `~/.config/fedtail/fonts/` are picked up without installing them system-wide. The width of the posts column — `max_width` (`0` — the full width; the ↔ button at the top left switches it for now and remembers the choice until the next start), labels on buttons — `actions`.

**Square corners and a relief for buttons and fields.** Over any theme: `corners = "square"` — not a rounded corner anywhere (buttons, fields, cards, tabs; `"theme"` — as the theme has them); `relief = true` — buttons raised and fields sunk, a frame of light and shade in their own colours, a pressed button sinking — as on the desktops of old. In the Qt and GTK windows, on the web page and on the phone; the terminal draws with characters.

**Line spacing in posts.** In percent of the font's own spacing: `100` — as the font has it, `130` — roomier, `150` — one and a half. A post's text only, in the Qt and GTK windows and on the web page; the terminal writes in its own lines.

**A theme as one file: take it out, change it, bring it in.** Any theme, a built-in one too, into a zip: its `.toml`, pictures and sounds, fonts, the themes of yours it rests on, and a manual (`README.ru.md`, `README.en.md`): how to change it, rename it so it stands next to the one it came from, and bring it back. That is how a theme gets onto a phone and off it, where the themes folder is shut to a file manager. Only a theme's kinds of files are taken from an archive, paths only inside the themes folder, 64 MB at most; a theme of the same name is replaced only on a “yes”.

**The config as a file in chapters.** The program only reads the config. A new version brought settings — the “Add the new options (N)” button in the settings (the windows, the web page, the terminal and the phone; shown while the file lacks them) or `--update-config` adds them to the right chapters with explanations, your values untouched; `--rebuild-config` rebuilds the file anew, keeping your values. A value written by hand stays yours when the default changes. The file edited in a text editor — in the windows ≡ → “Restart — apply the config” (and Restart in the settings window once it sees the file changed): most options are read at the start. In the settings window an option changes only after a double click on it and is written by its Save: the wheel or a stray click touches nothing (`window.settings_edit`: `double_click`, `direct` — at once, as before).

**The settings reference.** The config reference, built from the example configs: every setting with its description, choices and default, in tables by chapter, in Russian and in English. A test makes sure it keeps up with the files.

**Window, tray, keys.** The cross hides to the tray; the tray icon can go altogether (`window.tray = false`, since 0.19). `j`/`k` — through posts, `r` — reply, `f` — like, `b` — boost, `m` — bookmark, `o`/Enter — the thread. `post_keys = false` — the letters do nothing.

**The windows' status bar and tabs can go.** `status_bar`: "on" (the default) — the bar at the window's foot is always there; "messages" — hidden, it comes while a message is shown ("Sent", "Link copied") and goes again; "off" — never, messages are not seen except an error ("Error: …"): it has no other place, so it shows for its time. The sync mark, slow mode and the debugging corner go with the bar. `tab_bar`: "auto" (the default) — the tab bar shows with a second tab (in the messenger layouts the conversations' tabs are always there); "off" — never; a tab closes by Ctrl+W and Esc. `tab_close = false` — no × on a tab (the middle button and Ctrl+W close; `pin_tabs` works as before). The Qt and GTK windows; the terminal, the web page and the phone have no such bar or tabs.

**Looks: “full”, “standard” and “minimal” in one press.** A look is the name of a group of display settings: pressing one writes them into your `config.toml` as ordinary lines (the comments and the rest stay), and each can be changed apart after. “Full” puts all of them back to their defaults (the lines commented out). “Standard” (since next) is what Mastodon's web page and Tusky show: reply, boost, like and ⋯ under a post, no thread button (`ui.post_buttons = ["reply", "boost", "like", "more"]`), the bookmark and the counters stay, the avatar, name, time and reactions in the head (`ui.post_parts = ["avatar", "handle", "time", "reactions"]`), the visibility mark only on a post that is not public (`ui.visibility_mark = "private"`), no hover tools (`ui.hover_tools = []`), only the filters and “Refresh” over a lane (`ui.lane_tools = ["filters", "refresh"]`), the account, “Write”, the search and the counts in the window's column (`ui.sidebar_parts`), the status bar only with a message, attach, emoji, poll, warning, visibility and language in the editor (`post.editor_parts`), the character counter always, no formatting bar (`post.format_bar = "off"`), “Older…” gone (`feed.older_ahead = true`); the × on tabs, the terminal's key line and tv's shadows as in “Full”. “Minimal” sets: `ui.post_buttons = []`, `ui.post_counts = false`, `ui.post_parts = ["time"]`, `ui.visibility_mark = "private"`, `ui.hover_tools = []`, `ui.bookmark_button = false`, `ui.lane_tools = ["filters"]`, `ui.sidebar_parts = ["counts"]`, `ui.status_bar = "messages"`, `ui.tab_close = false`, `post.editor_parts = ["visibility"]`, `post.char_counter = "near"`, `post.format_bar = "off"`, `tui.key_hints = false`, `tv.shadows = false`, `tv.desk = false`, `feed.older_ahead = true` (the "Older…" button leaves the lane's tools, so older posts come by themselves); the main menu stays. Which look it is now is read back from those settings: “Full” when all are at their defaults, “Standard” or “Minimal” when all are so, else the label says “Look: custom”. The buttons sit over the “Presets” page in the Qt and GTK windows, as a row at the top of the settings place in the terminal, tv and the page, and at the top of the settings page on the phone. The settings are read at the start: after a press — “Restart” (on the phone, when the page is left).

**Settings in two levels: “Main” and “Advanced”.** The settings window (Qt, GTK), the settings place in the terminal, tv and on the web page, and the settings page on the phone come in two levels, a switch at the top. “Main”: “Presets” — “Lanes as in:” (`lanes.preset`: fedtail, Mastodon, Tusky, Phanpy, Fedilab or a set of your own, each with its words from `[lanes.about]`) and “Look of the whole interface:” (Full · Standard · Minimal); then the chapters with only what most people want (language, theme, font, window, reading order, the card, threads, pictures, writing, notifications, sync, the server, server software…) — every chapter of the file has something main, the numbers go on without a gap. The switch is labelled: “Show settings: Main · Advanced”; “Look of the whole interface” is a card of the “Presets” page, over “Lanes as in:”, with words on what it changes. “Advanced”: “What is on the screen” (the detailed choice of what is drawn: a post's buttons and parts, the tools of a lane and of the column, the status bar, the editor, the terminal, tv, the phone; unnumbered — gathered from many chapters), “1. Own lane sets” (chapter 1's advanced part: the rules of the lanes, `lists.*`, and the “Edit the lanes…” button — the lane editor) and every other setting in its own chapter, numbered as the file's. The level the window opens at is `window.settings_advanced` (by default “Main”); the search looks through both levels and puts “Advanced ·” before an advanced hit. The settings are the same lines of `config.toml`; the level is only a way of showing them.

**Keys of your own.** Which key does what is in the config: `[keys]` — twenty actions (a new post, send, search, find and next/previous, the command line, refresh, close the tab, quit; the next/previous post, reply, like, boost, bookmark, open the thread, a thread's comments, fold a branch). A key is written as `Ctrl+N`, `Shift+F3`, `j`; several — by spaces (`o Enter`); `""` — no key. The Qt and GTK windows take all of them; the terminal and the web page — the posts' keys (the rest is a terminal's and a browser's own). The terminal besides lets any of its keys be set by name: `tui.keys = ["quit = Ctrl+Q"]`, the web page — its seven own ones (`web.keys = ["new = c"]`); `fedtail --keys` lists the names and the keys of now. F1 and Shift+F1 are never keys (they sit next to Esc): such a one is dropped and the start says so.

**Links to posts and profiles — inside.** @mentions, #tags and links to fediverse posts and profiles open in fedtail. Not found — the browser. Only web addresses go outside (and mailto:, xmpp:, gemini://, magnet:): fedtail won't open a link to a file or a network share from someone's post.

**Open a link in the running fedtail.** `fedtail open URL` from a terminal or a browser opens a post or a profile in the window already open (or starts it and opens it there). `--install-desktop` makes fedtail the handler of `web+ap://` links — the “open in your app” buttons on servers' pages.

**Open for days without bloating.** A lane not opened for `unload_hidden_minutes` minutes lets its cards go from memory; only the `keep_hidden_lanes` opened last keep them (since 0.22: one opened before lets them go the moment another comes to the front); the one open is never unloaded. fedtail gives the freed memory back to the system (`trim_memory`: otherwise glibc keeps the peak after a night of lanes and pictures). On the phone too (bionic's purge), and when the phone asks to spare memory — the app out of sight (`phone.free_memory = "background"`) or the phone short of it (`"low"`) — the lanes' made lists let go as well, made again when you come back.

**Polling the server and the live stream.** A poll every `interval_seconds` (at least 30). The live stream (`"auto"`, if the server offers it) wakes the poll at once, but not more often than every `stream_gap_seconds`. The stream only wakes, so if it drops (a laptop asleep, a proxy) nothing is lost.

**Errors in plain words and without spam.** A server behind a proxy is down — instead of Cloudflare's HTML page one line “Bad Gateway — the server is down or not answering”; the same error of every poll is shown and logged once, again only when it changes or ten minutes later.

**Update check: a newer version as a row of Activity; "Check now" in About.** At start (the very first run too, before any login) and then once a day fedtail asks the project's website whether a newer version is out. All that goes there is this version's number, the interface and the system — no account, no token, no id of any kind. One is out — a row in Activity, "FedTail 0.22.4 — a new version is out", its name leading to the release's page (what's in it, the files). One version, one row. About has an "Updates" row in every interface: what the website said last and when ("you have the latest version · checked 10:15", a newer one with its release's page, "couldn't check") and "Check now", which asks at once, even with the check off. `updates.check = false` — never asks by itself; a lane of rules takes it as `event = "release"`.

**Back up your lists: follows, mutes, bookmarks, lists… from the server into a folder.** ≡ → "Back up my lists…" (in every interface) or `fedtail --backup [DIR]` reads from the server page by page, gently (a pause, `backup.pause_ms`, and a wait when it says "too many requests") and puts into a folder `name@server_date_time` inside `backup.dir` (by default `backups/` in the profile's data folder): `following_accounts.csv` (with "show boosts", "notify" and languages), `followers_accounts.csv`, `mutes_accounts.csv`, `blocked_accounts.csv`, `domain_blocks.csv`, `bookmarks.csv`, lists.csv — in the formats of Mastodon's own data export, so Settings → Import and export on any Mastodon server takes them back — and `followed_tags.json`, `filters.json` (what Mastodon doesn't export as CSV), and backup.json with the totals. The folder is written as `….part` and renamed whole, so a finished folder is always whole. `backup.days` — by itself once in so many days (0 — by hand only), `backup.keep` — how many of its own folders stay (nothing else is touched). What the server hasn't is left out and said in the result. Not on the phone yet: the app's folder isn't reachable by the user.

**A detailed log for bug reports.** In the debugging mode (`mode = "auto"` — on in development versions, off in releases): a log of requests, polls, actions (without the posts' texts), errors with tracebacks, memory and thread stats every `stats_minutes`, a freeze watchdog (`watchdog_seconds`, `stall_ms`), slow requests, memory growth. `crash.log` — the stacks on a crash, `kill -USR1` — the stacks on demand. The new version deletes the old version's logs itself, but for their last day. `--bug-report` packs two days of it, without the token and the database. The phone: when the app closes on an error, its trace is kept, goes into `crash.log` at the next start, and the app offers to send a report; a config with an error (a value of an older version, say) doesn't stop the start — that run goes with the defaults, and says so. In detail — [debugging.md](/docs/en/dev/debugging.md).

**A bug report straight into your private repository.** With `debug.report_repo` set (`"user/repo"` on GitHub or any git address), the report from the Debugging menu, `--bug-report` and the nightly selfcheck's archive go there by themselves over ssh with your own keys: a commit of its own in `reports/YYYY-MM/` (`selfcheck/…`). The older reports aren't downloaded; ssh asks nothing — no key or no access, it says so. The repository must be private: a report holds the logs and the config (never the token or the database).

**Report a bug on GitHub — checked first.** ≡ → “Report a bug on GitHub…” in all four interfaces: a draft issue — what happened, how to repeat it, the version, the system, the latest errors of the log. Server addresses, nicknames, IPs, tokens and paths are already replaced by placeholders, and all of it is shown before anything leaves: the text can be edited. Then GitHub opens with it all filled in, and you send it yourself. The tracker — fedtail's own, or `debug.issue_repo`.

**Federation status: how my server is doing and what fails.** ≡ → “Debugging” → “Federation status”: problems that don't depend on the client. My server — what it runs, how many answers and how many with errors, how fast it answers (typical and slow ones), polling (the last good one, how many times it failed and why), the live stream (open since when, how many times it dropped). What the server can't do (asked and got “no”). Who waits to go into a list: the name linked to the profile (opens in a tab, with “Follow”) and why they wait — a request unanswered, no follow (refused or withdrawn), or followed and going in by itself. What fails on my server and on other servers — grouped by request (ids folded: `/api/v1/lists/:id/accounts`), how many times, when last, and what it most likely means (“deleted on that server”, “won't give strangers anything without a signature”, “lists take only people you follow”…). Other servers — who answered how much and with what errors. The window updates by itself while open; “Copy” — as text for an issue, “Count anew” — start from zero. For the window only your own server is asked — who those waiting in lists are; the rest is what this run saw. Addresses without parameters, no tokens.

**Leak hunting: trends, an object census, memory snapshots.** For days-long runs. With every stats line — a `trend` line: memory, Python objects, widgets, cards, pictures, threads, files — how many at start, how many now, how many an hour. Something that grew on each of the last `leak_samples` checks (12 — an hour) and by more than crumbs — a `possible leak` warning with the numbers; the first half hour doesn't count. In the debugging mode — a census: which Python objects and Qt widgets were added since the last check and since the start (`object_census`). `tracemalloc = true` — memory tracing from the start; a snapshot — ≡ → “Debugging” → “Memory snapshot”: a file with who holds the most and what grew, by line of code. There too: “What grows: stats and census now”, “Give free memory back to the system”, tracing on/off. The session's last line — `session summary`: hours, memory, peak, freezes, polls. How to leave it overnight — [debugging.md](/docs/en/dev/debugging.md). With `memory_map` every stats line says where the memory lies: the process's own pages by kind (heap, the rest of the anonymous, stacks, libraries, files, the graphics driver; on the phone the Java heap and the native heap), the libraries holding most, what the C allocator hands out and holds freed, Python's blocks; `trend` says how each part grew.

**The database doesn't grow for ever: cleanup and a size budget.** Every `gc_hours` (the time is kept between starts) posts nothing points at are forgotten: no lane, followed thread, “Activity” entry or reply draft. My own posts stay, and so do the boosted post, the quoted one and the parents up the whole thread of every post that stays, so visible replies aren't fetched again. Whatever was stored recently (an open thread, a profile) lives `grace_hours` more. “Activity” keeps the latest `keep_activity` entries. The file really shrinks (incremental vacuum). If the database is still over `max_mb` (1 GB by default), lanes get 30 % shorter until it fits (never below 300) and grow back to `keep_per_lane` once there is room. Short ids (`#a3f`) are never forgotten. What was forgotten and how big the database is — the `storage gc` line in the log.

**Screen readers.** Picture descriptions and button names for screen readers are there, but the interface hasn't been tried live with Orca. The GTK window talks to the accessibility bus only while a screen reader is on (`appearance.accessibility = "auto"`; `"on"` — always): KDE runs that bus always, and with no reader a menu took two seconds to open.

**Interface language.** `"auto"` (from LANG), `"ru"`, `"en"`.

**Help inside, in two languages.** A panel in the main window, like the compose panel: the contents on the left, search through the whole help, Back and Forward. Short, by section, and at the end of each — “In detail →” into the full feature list and the settings reference: they are right here and work offline. No shortcut on purpose — F1 is next to Esc.

**“What's this?”: a longer hint about any button.** Turn it on, and hovering shows a longer hint instead of the short one: what the button does, which config key changes it and which help section says more. The same menu item turns it off.

**A sound scheme.** Sounds are part of a theme, as its pictures are. The messenger themes bring their own sets: `qip-retro` (and `qip-modern`) — bright “pip-pip” and a knock at the door when signing in, `mra` (and its colours) — round “blop”s and a xylophone, `psi` — soft chimes, `point` (and `juick`) — dry wooden ticks; `system` plays the desktop's sounds (the KDE/GNOME sound theme through `canberra-gtk-play`; without it a quiet set of fedtail's own), `terminal` and `bnw` — a beep. Your own sounds — a `sounds/` folder by the theme (`message.wav`, `reply.wav`, `mention.wav`, `direct.wav`, `thread.wav`, `request.wav`, `activity.wav`, `online.wav`, `sent.wav`); a missing one comes from the parent theme, from `[sound] from`, then a lighter sound of the same set. By default (`sound.enabled = "auto"`) development versions sound and releases are silent; `"on"` / `"off"` — always / never. A batch of news chimes once, with the weightiest sound (private → reply → mention → thread → request → activity → message), no more often than `sound.min_gap_seconds`; lanes — `sound.lanes` / `sound.except`, signing in and sending — `sound.online`, `sound.sent`; another theme's scheme whatever the look — `sound.scheme`, volume — `sound.volume`, the player — `sound.player` (by default pw-play, paplay, aplay; afplay on macOS; Windows itself). Qt and GTK alike; the terminal beeps (`tui.sound`), the web plays in the browser. ≡ → Debug → “Test the sound”. Every set is synthesised by `tools/make_sounds.py` — our own, GPL.

**A proxy, Ctrl+1…9, pinned tabs, the stream on Wi-Fi only, statistics, LibreTranslate and translating by itself.** `proxy` — a proxy for everything: the API, pictures, the live stream (through an HTTP proxy), sync, the login; `socks5h://…` (and socks5, socks4, socks4a) — with PySocks. `proxy_at_login` — a "Proxy" field in the login window (Qt, GTK, the terminal, the web page, the phone): what you type is written into config.toml and used at once. `number_keys` — "ctrl" or "both": a lane by its number with Ctrl+1…9 too (the windows). `pin_tabs` — right-click a thread's or a profile's tab: a pinned one won't close by ×, Ctrl+W or Esc (the windows). `phone.stream = "wifi"` — the live stream on Wi-Fi only, polling on a mobile network. `stats` — "Statistics" in the ≡ menu: the week day by day (Home, my posts, activity) who fills Home the most and what was shared most. `translate_backend = "libretranslate"` with `translate_url` (and `translate_key`) — "Translate" through LibreTranslate, even when the server can't. `translate_auto` — posts in languages you neither read nor write translate by themselves, marked "translated from …". A connect that failed is tried again after `server.retry_seconds` (20 s); a connection to the server idle longer than `server.idle_seconds` (30 s) isn't used again — a new one is made (a router or a proxy drops idle ones silently, and a request on one waited to its timeout); a browser stays logged in to the web page for `web.login_days` days (400).

**`fedtail --check`: what the system lacks — and one apt line.** What is a must, what each interface needs and what the extras give (the emoji font, WebP, the language check…) — whether it's there, and a ready `sudo apt install …` line for what's missing. Started without a must-have — the same line instead of a traceback.

**A hung copy doesn't stop a start.** A profile has one copy of fedtail: a second start raises the first one's window. When the first one's window hasn't answered for `window.hung_copy_seconds` seconds (20), the new start ends it — asked, then made to — and takes its place; before, nothing opened till the process was killed by hand. 0 — leave a hung one be.

**Ctrl+C ends a hung program too.** Started from a terminal and hung for good (the window stuck inside Qt), the program doesn't hear Ctrl+C: Python's handler waits for that same stuck thread. A tiny process beside it does: the program still there 3 seconds later, it says it hangs, and a second Ctrl+C dumps the threads' stacks into `stacks.log` and ends it by force. Not without a terminal, nor in the terminal interface.

</details>

---

## Interfaces

The core knows nothing about a GUI; interfaces are plugins. Which one to start — `window.frontend` (by default `"auto"` — the window installed: Qt, else GTK), or `--ui` for one run.

| What | Status | Since | Config | API / protocol | Others |
|---|---|---|---|---|---|
| A Qt window | has | 0.1.0 | `window.frontend = "qt"` | — | the main one |
| Commands in a terminal | has | 0.9.0 | `cli.enabled`, `cli.color`, `cli.max_lines`, `cli.tail_lanes` | — | tut (TUI), toot (CLI) |
| Android: a phone and a tablet | partly | 0.19.0 | `[phone]`: `overview`, `layout`, `to_new`, `lane_strip` | — | Tusky, Fedilab, Moshidon |
| A terminal interface (Textual) | has | 0.10.0 | `window.frontend = "tui"`, `[tui]`: `theme`, `lanes_width`, `cursor`, `mouse`, `pictures`, `picture_rows`, `viewer`, `video` | — | tut |
| The mouse in the terminal: all of it, clicks only, or none | has | 0.25.3 | `tui.mouse` | own | — |
| The terminal in Turbo Vision's clothes | has | 0.25.0 | `window.frontend = "tv"` (`--ui tv`), `[tv]`: `theme`, `beside`; `tui.theme`: `turbo`, `amiga` | — | — |
| The terminal's line of key hints can be hidden | has | 0.25.3 | `tui.key_hints` | own | — |
| tv's shadows, desk pattern and window frames, each apart | has | 0.25.3 | `tv.shadows`, `tv.desk`, `tv.frames` | own | — |
| The phone's strip of lanes and the thread's reply bar can be hidden | has | 0.25.3 | `phone.lane_strip = "off"`, `phone.thread_reply_bar` | own | — |
| Web on localhost | has | 0.10.0 | `window.frontend = "web"`, `[web]`: `host`, `port`, `open_browser`, `lan_login_days` | — | Phanpy, Elk — web clients |
| The terminal — everything the windows have | partly | 0.19.0 | `window.frontend = "tui"`, `tui.sound` | — | — |
| The web — everything the windows have | partly | 0.19.0 | `window.frontend = "web"` | — | — |
| GTK4 + libadwaita | has | 0.17.0 | `window.frontend = "gtk"`, `appearance.adwaita` | — | Tuba |
| Toga (BeeWare) | planned | — | — | — | — |

<details><summary>In detail</summary>

**Commands in a terminal.** `fedtail lanes`, `fedtail show replies -n 20`, `fedtail tail` (the new as it comes), `fedtail post "text"`, `fedtail post --reply a3f "text"`, `fedtail read replies`. The same profile, database and read marks as the window; works without Qt.

**Android: a phone and a tablet.** An APK in every release (`fedtail-X.Y.Z-android.apk`), dev builds from CI. Native screens (Kotlin, Jetpack Compose) over the same Python core the desktop runs. Home is the overview of lanes (your account's avatar in its corner: your profile, or the accounts when there are more) by the windows' sidebar sections (“Timelines”, “Personal”, “Lists”, “Tags”): the set's own lanes as tiles four in a row, lists and tags as rows (`phone.overview`: `lanes`, `all` — every one a tile, `list` — a list with each lane's first unread post); tiles of your own — which and in which order — are picked with a long press and travels to the other devices with sync (`sync.tiles`), “Read in a row” — yours first. Over a lane — one bar: ⊞ (the overview), the strip of lanes — first the main ones (your tiles or the set's lanes) as their picture and count, after a line the others with news by name, the open one as picture, name and count (`phone.lane_strip`) — the filters as one button, and ⋮; reading, it folds into a pill, a little scroll back brings it whole. In a lane — a post's text the card's whole width under the line with the avatar (as in the windows), “↓ N” to the new over the “write” button, by the thumb (`phone.to_new`: `bottom`, `top` — in the ⋮ menu of the lane's bar), the lanes with news as a strip, a switcher with a search, “read → next” at the end and a swipe there. Threads as trees, replies, likes, pictures with a viewer, video and sound in a player of its own; every place of the windows' ≡ menu (search, lists, filters, silence, trends, the server, help, editing the profile, accounts), profiles with their buttons, pinned posts and “more” as far back as their own server, the windows' ⋯ menu on every card (a long press on the card opens it too, as a right click in the windows; a long press on a post's words selects them to copy, `phone.hold_text`: `select`, `menu` — the menu there too), voting, quotes; the editor — pictures with descriptions, a warning, the language, a poll, edits and quotes. Refresh — ⟳ on every screen and a pull: from the top, or, read “as a forum” (oldest first), up from the bottom; the place in the lane doesn't jump. Notifications into the shade (the windows' `notify.*`), with the app closed — every 15 minutes. The windows' themes as colours (`appearance.theme`); settings as a page (each option of the config with its explanation, written into the same file) or the file itself, read marks synced. On a tablet — two or three columns, as on the desktop (`phone.layout`). Point's command line is off on the phone (`window.command_line`).

**A terminal interface (Textual).** Lanes on the left, posts on the right, the command line at the bottom. The same keys, `x` — the lane is read, `:` — the command line, Home / End / PgUp / PgDn take the cursor to the first post, the last one and a screenful on; the post under the cursor — a bar down its left side and a faint tint, its words in their own colours (`tui.cursor`: `bar`, `fill` — the whole post in the theme's cursor colour). Lanes — `[` / `]`, digits `1`…`9`, `h` — into the lane list (`j` / `k` there), `l` — back to the posts, Tab — to and fro. “Activity” and “Follow requests” have rows of their own (in requests `a` — accept, `d` — reject). Pictures — the first one small right in the lane (`tui.pictures`, `tui.picture_rows`), `v` — all of them full screen, ← / → between them, `o` — the original in the browser; needs Pillow (`python3-pil`). Since 0.19 real ones (sixel in Konsole, WezTerm, foot; the kitty protocol in kitty) through `textual-image` (fedtail carries it: Debian has none), otherwise chafa's symbols or half blocks in any true colour terminal; with `chafa`, `timg` or kitty's `icat` there, `v` hands the picture to them, the interface stepping aside until Enter (`tui.viewer`). Video and gifs play in `mpv` (since 0.19): right in the terminal, a console player (space, arrows, `q` back), when the terminal shows pictures (sixel in Konsole, kitty), else in a window of their own on a desktop or as coloured text; no mpv — the browser (`tui.video`). Works over ssh. Needs `python3-textual`.

**The mouse in the terminal: all of it, clicks only, or none.** What the terminal tells fedtail of the mouse (in `tv` too): `all` — clicks, the wheel and its moves (the post under the mouse lit); `clicks` — clicks and the wheel only: the terminal isn't asked for the moves — where moving the mouse scrolls or does things of its own (a tester's urxvt and xterm did); `off` — the mouse stays the terminal's, its own selection of text works.

**The terminal in Turbo Vision's clothes.** The same terminal interface dressed as Borland's programs of the nineties: a menu bar on top (F10, Alt+letter, the mouse; ← → — the menu beside, a letter — its item), a grey desk, windows side by side in double frames with their shadows — “Lanes” (1) and the open lane (2), a thread or a profile as a third window at the right (`tv.beside` — how much of the lane's room it takes, 0 — over everything; a click on the lane or Alt+2 — back), a place or the editor as a window over them with [■] to close it; questions, lines to type and the ≡ / ⋯ menus as grey dialogs with a shadow and buttons; the status line at the bottom — the window's keys. Windows are tiled, not free: F6 — the next one, Alt+1…9 — window N, F5 — over the whole desk. Every key, `[tui]` switch, place and command is `--ui tui`'s. Colours — `tv.theme`: `turbo` (blue windows on grey, a cyan choice) or `amiga` (AmigaOS / AROS grey windows on blue); Window → turbo / amiga tries one. Both themes are in the plain terminal too (`tui.theme`).

**The terminal's line of key hints can be hidden.** The line of keys at the foot of every screen of the terminal (the lane, a thread, a profile, the editor, the places, the dialogs, the login) and, in `tv`, its status line. `key_hints = false` — it is gone everywhere, and the hint of the command palette with it; the keys work as before and the ≡ menu key stays bound (it is the way to the menu and the settings). The windows, the page and the phone have no such line.

**tv's shadows, desk pattern and window frames, each apart.** `shadows = false` — windows, dialogs, dropped menus and buttons without shadows, the room goes to the window; `desk = false` — a plain background in the desk's colour instead of the ░ pattern; `frames = false` — a window without its frame and title bar (the number, [■], the title): it is only its content, and the lane's title is shown by its own title line, as in the terminal (with frames that line doesn't repeat the window's title, only its note stays). Dialogs keep their frame: without one they are unreadable over the lane. The menu bar is never hidden.

**The phone's strip of lanes and the thread's reply bar can be hidden.** `lane_strip = "off"` — no strip of lanes over a lane, the open one's name alone (⊞, the filters and ⋮ stay; lanes change by the overview, swipes and the switcher in ⋮). `thread_reply_bar = false` — no "Reply in thread to @…" bar at a thread's foot (the ↩ by each comment stays). The ⋮ always stays.

**Web on localhost.** fedtail in a browser tab: lanes, threads as trees, profiles, a “Write” button (content warning, who sees it, language, drafts), pictures in a grid with a viewer, video and audio, polls with voting, link cards, quotes, custom emoji, “More” at a lane's end, the Point command line; on a phone the lanes slide in from the side, light and dark follow the system. At start a one-time link (15 minutes) is printed; the browser gets a pass with a last day in a cookie, signed with the key in the profile's folder (`web.key`; delete it and every browser is out). `host = "0.0.0.0"` — from the phone on the home network too; no encryption, for your own network only (a warning at start; the browser stays logged in for `web.lan_login_days`, 1 day, not `web.login_days`). The ≡ menu (write, my profile, refresh, all read, help, keys, about); a post's ⋯ menu — the same as the Qt and GTK windows', the same items in the same order (since 0.18: open, copy the link, the #id and the handle, reply with quote, call into the thread, bookmark, who quoted, subscribe / mute the thread, mute / block the author and the server, report, edit, pin, delete, delete and redraft — the risky ones ask first); a profile's buttons as in the windows too (follow, the bell, boosts and languages in Home, mention, mute, block, remove from followers, endorse, a note). A reply shows the whole post: select a piece and “❝ Quote in reply” puts it where the cursor is. The viewer goes through a post's pictures with ← / →.

**The terminal — everything the windows have.** Since 0.19: a post's menu `.` (⋯) — the windows' items, doing the same (links through the shared `common/links.py`, “sure?” asked); the `g` menu (≡) — every place: search (`/`), lists, tags, silence, held-back notifications, scheduled, follow requests, activity, trends, suggestions, the directory, the server, editing my profile, the help (Markdown, links between its pages), what's new, about, the federation status, a bug report, testing the sound; a profile — the windows' buttons under `1`…`9`; the post editor `w` (the warning, who sees it, the language, drafts — as in the windows; Ctrl+O — attachments with descriptions, “sensitive”, a poll, later; Ctrl+S — send); a lane as in the windows: the “new below” divider, `s` — all / posts only / new, feed / conversations, what to show; a card in the windows' words (who boosted, edited, old, what it answers, “you replied”, the quote, reactions); find in the lane Ctrl+F (again — the next one, `N` — the one before, `D` — deeper, through everything stored, `E` — in every lane, Esc — closed); `J` — to the new, `j` past the last post — older ones from the server; a poll — `u`: vote (Space, Enter), `r` — the results, refresh; a thread — how many answers, `c` — every warning at once, `s` — follow it, “comes because…”; the lane list's sections fold (Enter on a heading, one state with the windows); the editor — the count, “a chain of N posts”, the #CamelCase hint, Ctrl+R — preview, Ctrl+O — “Another language…”, “Discard” (asked first), the alt-text reminder; the picture viewer — `s` saves the original into `media.save_dir`; notifications — notify-send, and without a desktop the terminal's own code (kitty, Ghostty, WezTerm, foot, iTerm2); ≡ → “Debugging” — the corner, a test notification, the census, giving memory back, tracing, a snapshot, the config and the data folder, “every account in one window” (and “⇄ @account” on a card). The places are the web's (`common/places.py`). The behaviour is held against the windows by one scenario (`tools/behaviour.py`). What's still missing — `tools/parity.py`.

**The web — everything the windows have.** Since 0.19 the ≡ menu has every place (since 0.20 the menu is a window over the page, in groups as the windows' submenus, and the places open in a window over the page): search (`/`), lists (new, rename, exclusive, members, delete), tags, silence (word filters, muted, blocked, servers), held-back notifications, scheduled, follow requests, activity, trends, suggestions, the directory, the server, editing my profile, the help right on the page, what's new, about, the federation status; “Activity” and “Follow requests” have the windows' groups and buttons; the ⋯ menu has “Add to list”, “Read it whole”, “Translate”; a profile has all the windows' buttons (lists, whom they follow, followers, editing my own); find in the lane Ctrl+F; over the lane — “all / posts only / new”, “feed / conversations”, “show”, “to new”, the “new below” divider; a card in the windows' words (who boosted and when, edited → versions, old, what it answers, “you replied”, the quote, reactions); the editor — pictures and files with descriptions (pasted too), “sensitive”, a poll, sending later, the languages, the count against the server's limit; the browser's notifications (≡ → “Notifications in the browser” — allow) in the windows' words (`notify.privacy`); the theme's sounds. The places are the terminal's (`common/places.py`). The behaviour is held against the windows by one scenario (`tools/behaviour.py`). What's still missing — `tools/parity.py`.

**GTK4 + libadwaita.** To look native in GNOME and other GTK desktops. It has: login, lanes in groups with their unread counts, posts as cards (the face, what a reply answers, the content warning, pictures, a poll's results, the quoted post, the link's card, “you replied”), the post's buttons and menu — the same as Qt's, asking before the risky ones, seen means read, “All read”, “earlier”, threads in tabs, writing / replying / quoting / calling in / correcting with drafts, who sees it, the warning, pictures with descriptions, a poll and Tab completion, the Point command line (Ctrl+L), profiles in tabs, Activity, follow requests, notifications, fedtail's themes. Since 0.18 also: find in the lane (Ctrl+F), the split layout, the picture viewer, help as a panel, voting in polls, translating a post, “read it whole”, an edit's history, reporting, who liked and boosted, quotes of my post, “read up to here”, a profile with all of Qt's buttons and editing my own, quotes saying why one can't be shown. Also since 0.18: a thread's header (subscribe, “open every CW”, why its replies show), a profile paging back and on — from the author's server, pinned posts and featured on a profile, lists (add, members, rename, delete, exclusive), groups of tags, a tag's follow and “feature on my profile”, the server's announcements, the curtain on Esc, a video player over the window (needs `libgtk-4-media-gstreamer`), the tray (StatusNotifierItem over D-Bus), selecting text with “Quote in reply”, a contact card on hover in split, a picture's focus point and description, the account mark in the merged window, pictures and files into a post by dragging and from the clipboard (Ctrl+V, screenshots too; dropped on the window — a new post with them). In the deb package GTK is in Recommends, and the GTK window is “FedTail (GTK)” on a right click on the menu entry. What Qt has and GTK doesn't — `tools/parity.py` (but menu items' tooltips: GTK menus have none). Needs `python3-gi gir1.2-gtk-4.0`; libadwaita (`gir1.2-adw-1`) is optional.

**Toga (BeeWare).** Native widgets of Windows, macOS, GTK, Android from one code. To try out.

</details>

---

## Builds and installing

| What | Status | Since | Note |
|---|---|---|---|
| From the source: `python3 -m fedtail` | has | 0.1.0 | PySide6 and requests |
| Linux: one file | has | 0.5.0 | `fedtail-X.Y.Z-linux-x86_64`, built on Debian 12 |
| Deb packages, one per interface | has | 0.10.0 | built in CI on Debian 13; since 0.22 `fedtail-common` (the program, no toolkit), `fedtail-qt`, `fedtail-gtk`, `fedtail-tui` and `fedtail` (the program and a window: Qt or GTK) — GNOME pulls no Qt, KDE no GTK; each way of installing tried in a clean Debian; with Qt and GTK both, the GTK window is an action of the menu entry (“FedTail (GTK)”, right click) |
| Windows: one .exe | has | 0.5.0 | `fedtail-X.Y.Z-windows.exe` |
| A menu entry with the icon | has | 0.2.0 | by itself when a window starts (`window.desktop_entry`), or `--install-desktop`; named `online.dmesg.fedtail.desktop` (since 0.18) |
| An apt repository of its own | has | 0.20.0 | CI puts every release's deb packages into it and signs it (`packaging/apt_repo.py`); how to add it — in the README |
| An installer for Windows (and a signature) | has | 0.20.0 | `fedtail-X.Y.Z-windows-setup.exe` (Inno Setup): for you alone, no administrator, a Start menu entry, an uninstaller; signed once CI has a certificate |
| AppImage | has | 0.23.6 | `fedtail-X.Y.Z-x86_64.AppImage`: Python, Qt and the terminal interface inside, built on Debian 12; mounted, not unpacked at every start; updates by delta (`.zsync`, AppImageUpdate); a menu entry — AppImageLauncher, Gear Lever or `--install-desktop` (`packaging/appimage.py`) |
| Flatpak | has | 0.23.6 | `fedtail-X.Y.Z-x86_64.flatpak` in the release (`flatpak install --user …`): the Qt window on KDE's runtime, sync and languages inside; the manifest is `packaging/flatpak/online.dmesg.fedtail.yml`; on Flathub once it is accepted there |
| An Arch Linux package | has | 0.23.6 | `fedtail-X.Y.Z-1-any.pkg.tar.zst` (`sudo pacman -U …`) and the AUR's PKGBUILD in the release: dependencies from Arch's repositories (PySide6, requests), the rest as optdepends with what each gives; built with `makepkg` and checked by namcap in CI (`packaging/arch.py`); `fedtail --check` there says `pacman -S` |
| An RPM for Fedora | has | 0.23.6 | `fedtail-X.Y.Z-1.fcNN.noarch.rpm` (`sudo dnf install ./…`) and the spec in the release: Qt from Fedora, WebP, sync and languages as Recommends, GTK and the terminal as Suggests; built in a clean Fedora in CI (`packaging/rpm.py`); `fedtail --check` there says `dnf install` |
| PyPI: `pipx install fedtail` | has | 0.23.6 | any system with Python ≥ 3.11: `pipx install "fedtail[qt]"` (or `[tui]`, `[sync]`); the wheel in every release, on PyPI once publishing is set up there |
| A Docker image with the web interface | has | 0.23.6 | `ghcr.io/eugene-vereshchagin/fedtail`: the page on port 8765, the profile in the `/data` volume, the login link in `docker logs`; plain HTTP on the way — behind a TLS proxy or a VPN (`packaging/docker/`) |
| Nix: `nix run github:eugene-vereshchagin/fedtail` | has | 0.23.6 | a flake at the repository's root (`packaging/nix/package.nix`): the Qt and GTK windows, the terminal, the web, sync and languages; built in CI |

---

## Five interfaces

fedtail is a Qt window (KDE, Windows), a GTK window (GNOME), a terminal, a web page and an Android app; they share one core. Below is only what isn't everywhere, and why. ✓ — has it, ◐ — in part, — — no, · — doesn't belong there. A test keeps the table honest: a function that appears or goes in one of the desktop interfaces doesn't pass without its line here; the phone has screens and words of its own — its column is checked against its code by hand, and all the phone lacks so far is in the next chapter.

### The window, accounts, logging in

| What | Qt | GTK | Terminal | Web | Android | Why |
|---|---|---|---|---|---|---|
| The start says what it waits for | ◐ | ◐ | ◐ | ◐ | ✓ | The phone says under the opossum step by step: starting, connecting to the server, which lane the first round is getting (3 of 12). The windows, the terminal and the web page show the lanes at once and say only "Connecting…" and "Getting the lanes from the server…" in the status line: they wait for nothing but the connect. |
| Keys of your own ([keys]) | ✓ | ✓ | ◐ | ◐ | · | `[keys]` in the config: the Qt and GTK windows take all twenty actions. The terminal and the web page take the posts' keys from it (next/previous, reply, like, boost, bookmark, the thread; the terminal — a thread's comment keys too): a terminal and a browser keep Ctrl+N, Ctrl+W, F5 for themselves. Instead their own keys are set by name: any of the terminal's (`tui.keys`), the page's seven (`web.keys`: new, profile, all_read, refresh, quote, search, command); `fedtail --keys` lists the names. Android: The phone has no keyboard. |
| Hide the lane's and the window's own tools (`lane_tools`, `sidebar_parts`) | ✓ | ✓ | ◐ | ◐ | ◐ | What each interface draws of the two lists. Qt and GTK: everything. The page: everything but the search box in the column — it has none. The terminal: only "info" (the line over the lane) and "counts" (the numbers by the lanes) — the rest are keys there, not visible buttons; the menu on its key never goes. Android: The phone: everything but the search box, ↔ and ❯ — it has none of them; the ⋮ always stays. |
| The windows' status bar and tab bar (`status_bar`, `tab_bar`, `tab_close`) | ✓ | ✓ | · | · | · | The bar at the window's foot and the tab bar belong to the Qt and GTK windows only. The terminal shows messages in a pop-up line, the page in its own notices, a thread and a profile open over the lane and go with "back": nothing to take away. Android: No status bar and no tabs: messages pop up, screens stack. |
| The terminal's and tv's line of key hints (`tui.key_hints`) | · | · | ✓ | · | · | The line of keys at a screen's foot belongs to the terminal only (in `tv` it is the status line). The windows and the page have their hints in buttons and menus, taken away by their own switches; the ≡ menu key stays. Android: The phone has no keyboard and no such line. |
| tv's shadows, desk pattern and window frames (`tv.shadows`, `tv.desk`, `tv.frames`) | · | · | ✓ | · | · | This is the clothes of `--ui tv` (Turbo Vision): the windows, the page and the phone have no frames with title bars, shadows or desk pattern. Dialogs keep their frame, the menu bar is never hidden. Android: The phone has no tv. |
| The phone's strip of lanes and thread reply bar (`phone.lane_strip`, `phone.thread_reply_bar`) | · | · | · | · | ✓ | Both bars are the phone's own: the windows have their lanes in the side column (hidden by `ui.sidebar_parts`), a reply to a thread is a button or a key. |
| Pinned tabs | ✓ | ✓ | · | · | · | ui.pin_tabs: right-click a thread's or a profile's tab. The terminal, the web page and the phone have no such tabs — a thread and a profile open over the lane and go with "back". Android: No tabs: screens stack, "back" is the one before. |
| A thread opened again while its tab is open | ✓ | ✓ | · | · | · | threads.reopen_anew: in the Qt and GTK windows a thread opened again is opened anew in the same tab — read again, lit what is new now, standing on the post it is opened from. The terminal, the web page and the phone have no tabs: a thread is opened anew every time anyway. Android: No tabs: a thread is a screen, opened anew every time. |
| The tray icon | ✓ | ✓ | · | · | · | A terminal and a browser tab have no tray. The unread number the windows put on the icon the web page writes into the tab's title ("(3) Home") and on the installed page's icon; the phone has it on the app's icon; the terminal shows it nowhere. Android: a phone has no tray |
| The curtain (Esc closes the lanes) | ✓ | ✓ | · | · | · | In the terminal and on the web page Esc steps back; there is nothing to close. The curtain is there at start (`window.start_lane = "none"`), Enter opens the last lane. Android: a phone has no Esc |
| Lanes in columns | ✓ | ✓ | · | ✓ | ✓ | The terminal — one lane at a time. The web page — columns by ❯, as the windows' (at a phone's width, one lane); the phone — on a tablet (the overview, a lane, a thread side by side). |
| The roster and the messages window, as in QIP (`window.layout = "split"`) | ✓ | ✓ | · | · | · | The two-window layout is Qt's and GTK's only. Android: a desktop's window layout |
| The lanes as tiles on the curtain | ✓ | ✓ | ◐ | ✓ | ✓ | `window.tiles`: on the curtain (every lane closed) the lanes as tiles by the sidebar's sections, the lanes' list on the left stepping aside; on the phone it is its overview (`phone.overview`). The terminal is lines of text: its curtain (the common words, `common/sidebar.curtain`) draws no tiles, its sidebar is the list. |
| The messages window above others and its tabs (`window.roster_on_top`, `window.split_tabs`) | ✓ | — | · | · | · | Qt only: GTK 4 can't keep a window above others (the desktop decides that), and closing the messages window with its tabs is Qt's for now. Android: a desktop's window layout |
| Switching the account closes this window (`accounts.switch_closes`) | ✓ | ✓ | · | · | · | The terminal and the web page are one window: another account opens in it, there's nothing to keep both in. Android: one app, one account on screen, switched in place |

### Reading

| What | Qt | GTK | Terminal | Web | Android | Why |
|---|---|---|---|---|---|---|
| A thread's keys: ] [ and − | ✓ | ✓ | ✓ | — | · | `]` / `[` — the next / previous top-level comment, `-` — fold the branch and unfold it again: in the Qt and GTK windows and the terminal, by one rule (common/postkeys). On the web page a thread opens at the side, and the keys' cursor (j / k) walks only the lane there — a thread has none yet; the phone needs none: it has no keyboard. Folding a branch on the page and on the phone is a click or a tap: the "− N" button on a top-level comment. Android: The phone has no keyboard. |
| The character count's tooltip | ✓ | ✓ | · | ✓ | ✓ | Every interface shows a post's character count (`card.char_count`); the tooltip "Characters in the post's text" under the mouse — the windows and the web page. The terminal and the phone have no mouse: the number stands alone. |
| Servers' emoji as pictures | ✓ | ✓ | · | ✓ | ✓ | The Qt and GTK windows and the web page draw :blobcat: as its picture — in posts, names, the boost's line, a quote and Activity. The terminal — text: a picture doesn't go into a line of text. |
| Tools over the post under the mouse | ✓ | ✓ | · | ✓ | · | ui.hover_tools: in the Qt and GTK windows and on the web page the post under the mouse has at its top right — open in the browser, copy the link, translate, quote, follow the thread, mute it, read up to here, and on my own one edit and delete; its ⋯ menu has them no more there. The terminal has no mouse — all of it in the post's menu. Android: a phone has no mouse: all of it in the card's ⋯ menu |
| Someone's older posts from their own server | ✓ | ✓ | ◐ | ✓ | ✓ | The web page as the windows: the page's addresses at once, the posts four at a time, a live “n of N” on the button. The terminal fetches a whole page with “more” and then says how many came — no live count. In the terminal's profile itself — the `M` key (“more”): my server first, then theirs. |
| The buttons under a post: pictures, words or both (`card.actions`), ✓ “read” (`reading.read_button`) | ✓ | ✓ | · | ✓ | — | The terminal has no buttons under a post: all is letters and the post's menu (“Mark read” is there). Android: a phone's row has room for pictures only; the words are in the ⋯ sheet |
| How long the line over a reply and the links are (`card.reply_context_chars`, `card.link_chars`), Markdown in posts (`appearance.text_markup`) | ✓ | ✓ | ◐ | ✓ | ✓ | The terminal cuts the line over a reply to its own width, writes links whole (the terminal itself picks them out), and leaves Markdown (bold, italic, lists, struck) as typed. On the phone lists and quotes are lines. |

### Pictures and video

| What | Qt | GTK | Terminal | Web | Android | Why |
|---|---|---|---|---|---|---|
| A link to a video or sound file — into the own player | ✓ | ✓ | ✓ | · | ✓ | A link in a post's text to a .mp4, .webm, .mp3, .opus… (a server that didn't take a big attachment leaves it so) plays in the same player as attachments: over the window in Qt and GTK, mpv in the terminal, the phone's player on the phone (`media.links_in_player`). The web page needs none: the browser plays such a file itself. |
| A video through a proxy — to disk first | ✓ | ✓ | ◐ | · | · | media.video_via: the Qt and GTK windows fetch a video to disk through the proxy and play it from there (their player doesn't speak SOCKS). The terminal hands the address to mpv, which goes through an HTTP proxy from the environment, not a SOCKS one. The web page plays in the browser, through its own proxy. Android: video plays in the phone's own player, on the system's network |
| The picture viewer: leaf through, 1:1, the original, save | ✓ | ✓ | ◐ | ◐ | ✓ | The terminal shows a picture full screen (chafa, kitty) and saves the original (`s`); the web page has its viewer with Save and 1:1. The window's words about Qt's formats and “the original is loading” aren't theirs. |
| Video and sound inside the program | ✓ | ✓ | ◐ | ◐ | ✓ | The terminal plays in mpv (a window, or in the terminal itself), the web page — in the browser's player. |
| The player's settings: decoding, gifs in a lane (`media.video_decode`, `media.gifv_max`, `media.gifv_fps`) | ✓ | — | · | · | · | These are Qt's player's (FFmpeg, Qt Multimedia). GTK plays through GStreamer, the web page in the browser's player, the terminal in mpv: they have decoders of their own, and three gifs loop at once, as Qt's default. Android: video plays in the system's player (ExoPlayer) |

### The editor

| What | Qt | GTK | Terminal | Web | Android | Why |
|---|---|---|---|---|---|---|
| Hide the post editor's buttons and strips (`editor_parts`) | ✓ | ✓ | ◐ | ✓ | ◐ | Qt, GTK and the page draw everything by the list. The terminal: ☺ (the button), "more" (the "New draft" and "Drafts" buttons), the title line, the tips, who-sees-it and the language (the fields are hidden but hold their value); it has no 📎 📊 ⚠ buttons — they are in the Ctrl+O menu, and menus' entries are never trimmed. The split layout's one-line input is not run by the list: it is minimal as it is. Android: The phone: everything but the title strip — its editor has none (a bar with "back"); "more" takes away the "New draft" and "Drafts" chips and the bin. |
| The picture editor before sending | ✓ | ✓ | — | ✓ | ✓ | The windows, the page and the phone: crop, turn, brightness, contrast, marks and words — the core makes the picture (common/imageedit). The terminal has nothing to draw with: the picture goes as it is. |
| A picture's focus for previews | ✓ | ✓ | · | ✓ | ✓ | A terminal has nothing to click a picture with; the focus stays in the centre. |
| Formatting buttons in the editor | ✓ | ✓ | ◐ | ✓ | ✓ | post.format_bar: bold, italic, strikethrough, code, a link, a quote, a list — Markdown marks around the selection. In the terminal — by the buttons with the mouse only: Ctrl+B/I/K belong to the text field there (Ctrl+I is Tab). |
| Spell checking in the post window | ✓ | ✓ | ◐ | ◐ | ◐ | The windows underline mistakes and fix them with a right click; the terminal — as a list on F7 (its input has no underline); the web page — the browser's own checker in the post's language. Android: the phone's keyboard checks |
| The post's language from a list (`post.languages`, “Another language…”) | ✓ | ✓ | ◐ | ✓ | ✓ | In the terminal the language is a field: a code is typed (`en`, `ka`); empty — `post.language`. |
| Friendica: dislike, title, circle | ◐ | ◐ | ◐ | ◐ | ◐ | Everywhere except the quick input line (Qt, GTK: one line, no title or circle field — they are in the full editor from ⋯). The terminal has no buttons under a post: a dislike is the `z` key and the count at the card's foot, “who disliked” — ⋯ → More. On the page “who disliked” is in the ⋯ menu only (no right click on the button there). Android: The word naming a post's software has no tip; “who disliked” is in the card's ⋮ menu, with no long press on the 👎. |

### The server, settings, help, debugging

| What | Qt | GTK | Terminal | Web | Android | Why |
|---|---|---|---|---|---|---|
| Square corners and a relief for buttons and fields | ✓ | ✓ | · | ✓ | ◐ | appearance.corners = "square" and appearance.relief: the Qt and GTK windows, the web page and the phone drop the rounded corners and draw buttons raised, fields sunk. The terminal draws with characters: it has neither. Android: the corners everywhere; the relief as a frame of light and shade on buttons and fields, but a pressed button doesn't sink (Material's own feedback) |
| An option changes only after a double click and Save | ✓ | ✓ | · | · | · | ui.settings_edit: in the Qt and GTK windows an option's control is locked till its card is double-clicked, and written by its Save — the wheel or a stray click changes nothing. In the terminal and on the web page the settings are a form written by its own Save button anyway. Android: a finger scrolls without touching the values: an option changes by a tap on it |
| The sync folder — through the system's folder picker | · | · | · | · | ✓ | On a computer a program reaches any folder of its user: the path is typed into the field. Android 11+ lets an app into a shared folder (Syncthing) only through its own picker — there a “Choose a folder” button stands beside the field. |
| The settings window: search, restart, “open the file”; ≡ → “Restart — apply the config” | ✓ | ✓ | ◐ | ◐ | ✓ | The terminal and the web page edit the same config.toml with a form by chapters, with a search and “Open the file” (the terminal: in $EDITOR, the web page copies its path). No restart: they're restarted the way they were started; “the file changed outside” isn't needed — the place reads the file anew each time it opens. |
| “Edit the lanes…” in the settings (the “Own lane sets” chapter) | ✓ | ✓ | ✓ | ✓ | — | The lanes' window (the order, the sets, the rules of each lane) is in Qt, GTK, the terminal and the web page. Android: The phone edits one lane at a time (a lane's menu → Edit); it has no window of all the lanes, so a button in the settings would lead nowhere. |
| Themes: try one | ✓ | ✓ | ◐ | ◐ | ◐ | The terminal has themes of its own (`tui.theme`). The web page takes the windows' themes' colours and font and tries them from the ≡ menu, but doesn't open the themes folder: the page is a guest in the browser. Android: the windows' themes' colours, fonts and pictures, “try” in the menu; the themes folder is shut, themes of your own come as a zip (≡ → “Add a theme from a file…”) |
| A theme as one file: out and in | ✓ | ✓ | · | ✓ | ✓ | In the Qt and GTK windows — two items in "Try a theme" (a file dialog), on the web page the same two: the theme comes down as an archive and goes up from a file, on the phone — through the system's file picker; one rule (frontends/themepack). The terminal is drawn by a Textual theme (`tui.theme`), not by a fedtail theme file — the items have no use there; the command line makes and takes the archive (`--theme-export`, `--theme-import`). |
| Back up the lists from the server into a folder | ✓ | ✓ | ✓ | ✓ | — | One "Back up my lists…" item in the ≡ menu of every interface and the `fedtail --backup` command; the copy is written on the computer fedtail runs on — the web page too: the page's server puts it into `backup.dir`, the browser downloads no files. Android: not yet: the app's folder on a phone isn't reachable by the user (it needs a folder picker or "Share") |
| Desktop notifications and testing them | ✓ | ✓ | ✓ | ✓ | ◐ | The terminal — through notify-send or the terminal's own code (kitty, WezTerm, foot…); the web page — the browser's notifications, if allowed. Android: Notifications go into the phone's shade, but there is no test one ("Debugging → Test a notification"): Android itself shows whether they are allowed |
| Debugging: a full snapshot into an archive, the log, the sound | ✓ | ✓ | ✓ | ◐ | ◐ | On the web page the snapshot comes down as an archive (the server packs it) and the browser plays the theme's sound; only the debugging corner is missing — how the window is drawn the page has nothing to say of: the browser draws it. Android: The report — ⋮ → "Send a report" (the log inside); the phone has no sound — nothing to test |
| Tooltips and “What's this?” | ✓ | ✓ | · | ◐ | · | A terminal has no pointer to hover — its hints are in the key line at the bottom. The web page has tooltips on buttons, lanes and menu items; no “What's this?” mode (the browser shows a tooltip on hover anyway), and none for what the page doesn't have (the editor's size and its dragging: there it is the browser's dialog in the middle of the page; tracing). Android: nothing to hover with |
| What shows the notifications (`notify.backend`: the desktop or the tray) | ✓ | ◐ | · | · | · | GTK shows them through the desktop (Gio, else notify-send): its tray icon (StatusNotifierItem) has no balloons. Android: a phone's notifications are its shade |
| Fonts of your own and their size (`appearance.fonts`, `font`, `mono_font`, `font_size`) | ✓ | ✓ | · | ✓ | — | The terminal writes in the terminal's own font and size. Android: the phone takes the theme's font, and the size from Android's settings |
| Line spacing in posts (`appearance.line_spacing`) | ✓ | ✓ | · | ✓ | — | A terminal's lines are its own: no spacing between them can be set. Android: not yet: the phone takes the theme font's own spacing |
| The buttons' pictures: the system's, the theme's or your own (`appearance.icons`) | ✓ | ✓ | · | — | ✓ | The web page draws its buttons as signs (↩ ★ ♻ 🔖): a browser can't see the desktop's icons. The terminal is text. |
| The window's hang watchdog (`debug.watchdog_seconds`, `debug.stall_ms`) | ✓ | ✓ | · | · | · | The watchdog minds the main loop of the Qt and GTK window; the terminal and the web page have no window that freezes that way. Android: Android itself watches an app for hangs (ANR) |

---

## Android: what the phone has and hasn't yet

The features of the list above that the Android app lacks or has in part (◐ — in part, — — no, · — a phone doesn't need it). All the rest the phone has.

### Lanes

| What | Android | Why |
|---|---|---|
| A messenger's layout: a roster and a messages window | · | not a phone thing |
| A library of pictures for your own lanes | · | the phone's lanes wear its own icons |

### Threads

| What | Android | Why |
|---|---|---|
| Threads: where replies come from, growing by itself, only the followed, by branch, "Around this post" | ◐ | no ] [ − keys on a phone; the rest as everywhere |

### Read marks and place

| What | Android | Why |
|---|---|---|
| Esc draws a curtain instead of closing the window | · | a phone has no Esc |

### The post card

| What | Android | Why |
|---|---|---|
| No emoji at all | ◐ | the setting is there; the phone's own emoji are drawn by its font |
| The post under the mouse lit | · | a phone has no mouse |
| Tools over the post instead of a long menu | · | a phone has no mouse: all of it in the ⋯ menu |

### Pictures and video

| What | Android | Why |
|---|---|---|
| Video without a hardware decoder (the default) | · | the phone decodes by itself |
| Memory for pictures | · | the Coil loader looks after pictures' memory |

### Writing

| What | Android | Why |
|---|---|---|
| The editor by one idea: what is in the post by the text, how it goes at the bottom | · | the phone has an editor screen of its own |
| Spell checking in the compose panel | ◐ | the phone's keyboard checks; no checking of fedtail's own |

### Several accounts

| What | Android | Why |
|---|---|---|
| A Friendica server | ◐ | the core and the post's JSON are ready; the phone's screens come later |
| Nostr: read and follow without a key | ◐ | logging in with an npub as everywhere; the phone has no Nostr screens of its own |
| Nostr: writing — with a key from the system's keyring, or a remote signer | ◐ | through a remote signer (bunker://) only: fedtail has no use of Android's Keystore yet |
| Nostr: articles — long posts with a title and Markdown | ◐ | read as everywhere; written through a remote signer (bunker://) only |
| Nostr: calendar events — read, answer, make | ◐ | read as everywhere; answered through a remote signer (bunker://) only |
| Nostr: reports — public ones | ◐ | through a remote signer (bunker://) only |
| Nostr: direct messages — sealed and gift-wrapped | ◐ | through a remote signer (bunker://) only: without the key no message opens |
| Nostr: mutes, filters, bookmarks and folders, pins, hashtags, lists — on the relays | ◐ | the private part through a remote signer (bunker://) only |
| Nostr: communities, groups, public chats, relays' lanes — read and write | ◐ | the same lanes and posts into places; the phone has no Nostr screens of its own |
| Nostr: zaps — shown on each post, sent to a post or a person | ◐ | zaps shown as everywhere; sent with a remote signer (bunker://) and a wallet given at login |

### The application

| What | Android | Why |
|---|---|---|
| Square corners and a relief for buttons and fields | ◐ | the corners everywhere; the relief as a frame of light and shade on buttons and fields, but a pressed button doesn't sink (Material's own feedback) |
| Line spacing in posts | — | not yet: the phone takes the theme font's own spacing |
| Window, tray, keys | · | a phone has no window, tray or keys |
| The windows' status bar and tabs can go | · | a phone has neither a status bar nor a tab bar: screens stack |
| Keys of your own | · | a phone has no keyboard |
| Back up your lists: follows, mutes, bookmarks, lists… from the server into a folder | — | not yet: the app's folder on a phone isn't reachable by the user |
| A bug report straight into your private repository | — | the phone hands the report's archive on through Share: git is beyond it |
| Leak hunting: trends, an object census, memory snapshots | ◐ | the stats, trends and memory breakdown in the phone's logs; snapshots and the census on the desktop |
| “What's this?”: a longer hint about any button | · | nothing to hover with |
| A sound scheme | · | no sound on the phone |
| A proxy, Ctrl+1…9, pinned tabs, the stream on Wi-Fi only, statistics, LibreTranslate and translating by itself | ◐ | The proxy, the proxy field at login, the stream on Wi-Fi only, statistics and translation — yes; the phone has no keys and no tabs. |
| `fedtail --check`: what the system lacks — and one apt line | · | the app has it all inside |
| A hung copy doesn't stop a start | · | on a phone the system keeps the one copy |
| Ctrl+C ends a hung program too | · | a phone has no terminal |

### Interfaces

| What | Android | Why |
|---|---|---|
| A Qt window | · | not a phone thing |
| Commands in a terminal | · | not a phone thing |
| A terminal interface (Textual) | · | not a phone thing |
| The mouse in the terminal: all of it, clicks only, or none | · | not a phone thing |
| The terminal in Turbo Vision's clothes | · | not a phone thing |
| The terminal's line of key hints can be hidden | · | not a phone thing |
| tv's shadows, desk pattern and window frames, each apart | · | not a phone thing |
| Web on localhost | · | not a phone thing |
| The terminal — everything the windows have | · | not a phone thing |
| The web — everything the windows have | · | not a phone thing |
| GTK4 + libadwaita | · | not a phone thing |

### Builds and installing

| What | Android | Why |
|---|---|---|
| From the source: `python3 -m fedtail` | · | not a phone thing |
| Linux: one file | · | not a phone thing |
| Deb packages, one per interface | · | not a phone thing |
| Windows: one .exe | · | not a phone thing |
| A menu entry with the icon | · | not a phone thing |
| An apt repository of its own | · | not a phone thing |
| An installer for Windows (and a signature) | · | not a phone thing |
| AppImage | · | not a phone thing |
| Flatpak | · | not a phone thing |
| An Arch Linux package | · | not a phone thing |
| An RPM for Fedora | · | not a phone thing |
| PyPI: `pipx install fedtail` | · | not a phone thing |
| A Docker image with the web interface | · | not a phone thing |
| Nix: `nix run github:eugene-vereshchagin/fedtail` | · | not a phone thing |

---

## ActivityPub directly

Everything here is a request to other servers without your token: they see only your IP. Servers that require signed requests (secure mode) simply give nothing, and fedtail quietly makes do with what your own server knows.

| What | Status | Config |
|---|---|---|
| A whole thread: replies from the author's server | has | `threads.complete_threads` |
| A thread grows when Mastodon has gathered the replies | has | `threads.complete_threads` |
| Long texts and events | has | `card.long_form` |
| Honest counters | has | `card.honest_counters` (off), `card.counters_via_accounts` |
| A little-known person's profile — from their server | has | `people.remote_profiles`, `people.remote_posts` |
| Posts older than my server knows | has | `people.remote_profiles` |
| Followers and follows from the person's server | has | `people.remote_people` |
| The person has moved | has | `card.show_moved` |
| The author's server software | has | `people.server_info` |

---

## Plans

Each feature comes switchable, one at a time, with its entry here and a line in the CHANGELOG. The order is rough: the cheap first, the big later.

| What | Chapter | Config | Size |
|---|---|---|---|
| Toga (BeeWare) | Interfaces | — | large |

## Won't do

| What | Why |
|---|---|
| Subscribing to old threads in a batch | Taken off the queue. |
| Boost carousel | Sideways is awkward to read, and it fits badly with “nothing jumps” and read marks. Boosts are hidden with the filter, per person or with a list. |
| Card templates (like tut's `toot.tmpl`) | A theme already sets the look of the whole app; a second layer of templates over themes adds nothing. |
| AI helpers in the compose panel (as in Ice Cubes) | Writing is the author's job. |
| A node admin panel in the client | Sitting in a client logged in as an admin is irresponsible. If a node ever needs setting up, there'll be a separate tool for it. |
| Mastodon's annual report | It's about neither reading nor conversation. |
| An XMPP gateway | Taken off the queue. |

## Not there and not decided

| What | Others | Note |
|---|---|---|
| The token from an external command (`pass`, `gopass`) | tut | It's unclear what this would add over a file readable by its owner only. |
