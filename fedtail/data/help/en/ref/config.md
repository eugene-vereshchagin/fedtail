# fedtail settings

[По-русски](/docs/ru/config.md)

Every key of the config, in tables by chapter. **This file is built** from
`fedtail/data/config.example.en.toml` by `python3 tools/docs_build.py` — edit the
explanations there, not here (a test checks this file keeps up).

Which feature stands behind a key and how other clients do it —
[the feature list](/docs/en/features.md).

## How the config works

Every setting is here, with its default value and an explanation. Change what you need and restart fedtail. Or open ≡ → Settings: the window edits this very file — just the line you changed, the comments and the rest stay as they are (the old file is config.toml.bak). The program never rewrites it on its own.

A value written here stays yours even if a new version changes the default. Want the program's default always — comment the line out (# at the start) or delete it.

A new version brought new settings — ≡ → Settings → "Add the new options" (on the phone too), or `python3 -m fedtail --update-config`, adds them to the right chapters with explanations, your values untouched (the old file is kept as config.toml.bak). To rebuild the file anew, in chapters, with your values — `python3 -m fedtail --rebuild-config`. The full reference of the current version always lies next to it: config.example.en.toml (and config.example.ru.toml — the same in Russian).

Where it lives: ~/.config/fedtail/<profile>/config.toml  (without --profile — the main profile, ★)

## Launch keys

| Key | What it does |
|---|---|
| `-p, --profile NAME` | a profile = an account with its own config and data (without it — the main one) |
| `-c, --config FILE` | another config instead of the profile's |
| `-d, --data FOLDER` | another data folder instead of the profile's |
| `--ui qt\|tui\|web` | a window, a terminal or a browser (for one run; for good — window.frontend) |
| `--layout single\|split` | the window's layout for one run (for good — window.layout); columns — single with its lanes side by side (window.open_columns) |
| `--theme NAME` | the theme for one run (for good — appearance.theme) |
| `--theme-export NAME FILE.zip` | a theme into an archive, with a manual on changing it — and exit |
| `--theme-import FILE.zip` | a theme from an archive into the themes folder (--replace: over one of the same name) — and exit |
| `--keys` | which key does what, and the terminal's keys by name — and exit |
| `--profiles` | which profiles there are — and exit |
| `--update-config` | add this version's new settings to this file with explanations — and exit |
| `--rebuild-config` | rebuild this file by chapters, with your values — and exit |
| `--lanes-to-config` | write the set's lanes (lanes.preset) here as [[lanes.custom]] — and exit |
| `--look [NAME]` | write a look (full, standard, minimal: which controls are drawn) here — and exit; alone: which one is now |
| `--backup [DIR]` | back up your lists from the server into a dated folder (follows, mutes, bookmarks, lists…) — and exit |
| `--explain-lane NAME` | a lane of rules: what it takes of what is stored, by which condition — and exit |
| `--install-desktop` | add fedtail (this profile) to the menu with its icon — and exit |
| `--debug` | a detailed log for this run, into the terminal too |
| `--bug-report` | pack the logs and system details into an archive for a bug report — and exit |
| `--check` | what the system lacks and how to install it — and exit |
| `-V, --version` | the version — and exit |
| `COMMAND` | work in the terminal without a window: lanes, show, tail, read, post (fedtail COMMAND -h — about each one in detail) |

## Chapters

- [1. Lanes](#1-lanes) — `[lanes]`, `[lists]`
- [2. Appearance](#2-appearance) — `[appearance]`
- [3. Window and layout](#3-window-and-layout) — `[window]`, `[keys]`
- [4. Reading](#4-reading) — `[reading]`
- [5. The post card](#5-the-post-card) — `[card]`
- [6. Threads and following them](#6-threads-and-following-them) — `[threads]`
- [7. People and profiles](#7-people-and-profiles) — `[people]`
- [8. Pictures and video](#8-pictures-and-video) — `[media]`
- [9. Writing posts](#9-writing-posts) — `[post]`
- [10. Notifications and sounds](#10-notifications-and-sounds) — `[notify]`, `[sound]`
- [11. Activity](#11-activity) — `[activity]`
- [12. Several accounts](#12-several-accounts) — `[accounts]`
- [13. Sync](#13-sync) — `[sync]`
- [14. The server](#14-the-server) — `[server]`, `[updates]`, `[backup]`
- [15. Server software](#15-server-software) — `[servers]`, `[nostr]`
- [16. Database and logs](#16-database-and-logs) — `[storage]`, `[debug]`
- [17. In a terminal](#17-in-a-terminal) — `[cli]`, `[tui]`, `[tv]`
- [18. In a browser](#18-in-a-browser) — `[web]`
- [19. On a phone and a tablet](#19-on-a-phone-and-a-tablet) — `[phone]`

## 1. Lanes

### `[lanes]`

| Key | Default | What it does |
|---|---|---|
| `lanes.preset` | `"fedtail"` | The set of lanes, as in another client. Every lane is a rule (docs/en/dev/feeds.md); a set of them comes with fedtail — pick one:<br>"fedtail" — Point-style: To me (replies and mentions, quick filters for each), followed threads, Important people, bots apart;<br>"mastodon" — as Mastodon's web page: Home with everything, Mentions + Activity (follow requests on top), Direct, Local, Federated, Bookmarks, Favourites;<br>"tusky" — as Tusky's tabs: Home, Mentions (private ones too) + Activity, Local, Federated, Direct;<br>"phanpy" — as Phanpy: Home, Mentions (private ones too), Direct, Activity, Bookmarks, Likes, Local;<br>"fedilab" — as Fedilab's tabs: Home, Local, Federated, Mentions (private ones too) + Activity, Direct, Bookmarks, Favourites. Every set is written out at the end of this chapter ("The sets of lanes"), a table a lane: read them, change them — or write a set of your own there and name it here. A [[lanes.custom]] of the same name takes a set's lane's place; a new name adds a lane. |
| `lanes.enabled` | `[]` | Which lanes to show, in this order (within a section on the left: Timelines, Personal); [] — all of the set's, in its order. A lane's word is in its tooltip on the left too:<br>federated — "Federated": everything your server knows from all servers<br>home — "Home": the people and tags you follow (fedtail's: without bots)<br>local — "Local": your whole server<br>bots — "Bots": the people you follow, bots only<br>my_posts — "My posts"<br>direct — "Direct": private messages (visible to the mentioned only)<br>to_me — "To me": replies and mentions in one lane, with quick filters for each<br>important — "Important people": posts of those you rang the bell on (a profile's 🔔); shown once there is any<br>subs — "Subscriptions": what's new in threads you follow (as on Point)<br>bookmarks — "Bookmarks" my_likes — "My likes"<br>activity — "Activity": who liked, boosted, followed you; follow requests on top<br>mentions, replies, requests — the lanes before To me, and follow requests as a lane: in no set, any list here may name them<br>"lists", "tags" — where the server's lists and the saved tag lanes stand (else at the end);<br>a lane of your own — by its name ("posts"). The old names are understood too: people = home, comments = replies, global = federated, mine = my_posts, favourites = my_likes, "custom:posts" = posts. federated and local are fetched only while open, and without counts: they are browsed. |
| `lanes.hidden` | `[]` | Your own lanes that are written here but not shown ("Hide" on the lanes' page): without this a lane of your own is shown even if enabled doesn't name it. |
| `lanes.extra_bots` | `[]` | Accounts to count as bots even if they have no "bot" tick. Your server — just "nick", another one — "nick@server". |
| `lanes.posts_only` | `[]` | In which lanes "posts only" (without comments/replies) is on at start. The tick over a lane switches it too — the choice is remembered. |
| `lanes.unsorted` | `true` | "Unsorted": what came from the lanes read through (Home, Mentions, lists…) and no lane took, so a rule never loses a post. Shown only while something is in it. false — hidden for good and not collected. |
| `lanes.browse_keep` | `200` | Lanes you browse rather than read through (Federated, Local while lazy): the newest this many of the whole stream, taken while the lane is open — something to scroll through however fast a relay pours in. "Older" goes further back; what's beyond it goes at the next update. |
| `lanes.browse_hole` | `"drop"` | A browse lane opened again after a while: today's posts with a hole between them and what it kept from last time. "drop" — what lies past the hole goes (and the lane says "loading…" till today's come, rather than show posts days old); "keep" — kept, the old ones right above today's with nothing between to tell. |
| `lanes.browse_fill_pages` | `5` | A browse lane (Federated, Local) the languages filter left with less than a page asks this many pages older by itself while it is open; what they bring is kept beyond browse_keep. 0 — no. |
| `lanes.funnel_fill_pages` | `5` | The funnel over a lane ("only video", "no boosts") leaves few posts of a page: "Older" (and the lane's end in sight) asks up to this many pages at once, till it has some ten that pass it; a browse lane fills itself so too. 1 — a page each time, as without the funnel. |
| `lanes.browse_start` | `"last"` | Where a browse lane (Federated, Local) opens: "last" — where you stood in it last time; that place gone (relays bring thousands of posts a day, and the old ones go) — as "hours"; "hours" — at the first post of the last browse_start_hours hours; "newest" — at the freshest, the older ones a scroll back. |
| `lanes.browse_start_hours` | `2` | browse_start = "hours" (and "last" when its place is gone): from how many hours back. |
| `lanes.section_order` | `[]` | The sidebar's sections in your order, by their names: "standard" (Timelines), "personal", "lists", "tags" and any of your own (a lane's group = "…" makes one). Those not named here follow in the sets' order, your own after them. [] — the sets' order. |
| `lanes.custom` | `[]` | Your own lanes ("free lanes", docs/en/dev/feeds.md): each is a table [[lanes.custom]] — name (a word, stays), title (what the sidebar shows; per language — { ru = "…", en = "…" }), tip (what the lane is, in a line: its row's tooltip; per language as the title), icon (its picture: home, local, federated, bots, my_posts, direct, replies, mentions, subs, bookmarks, my_likes, activity, requests, list, tags, star_full and the library: important, commented, people, heart, fire, news, rss, mountain, fish, car… — the lane editor lists them), any (conditions: a post goes in if it matches any of them; inside a condition every key must match), none (conditions that keep a post out). Keys of a condition: source (home, local, federated, mentions, mine, bookmarks, favourites, subs, "list:<id>"; none — guessed from the rest), author (me, followed, local, remote, bot, stranger, "@nick@server", "domain:server"…), kind (post, reply, self_reply, boost, self_boost, quote, poll), me (reply, reply_to_post, reply_to_comment, mention, direct), visibility, has (media, image, video, cw, link, "tag:x"), lang, state (unread, bookmarked…), target (for boosts: my_post, my_comment, post, comment, seen, read), age ("<1d", ">2d"; age_of = "original" — of a boosted post), likes / boosts / replies (">10"), text ([["word", "and word"], ["or this"]]), event (favourite, reblog, follow, poll, update, status: those rows of Activity, a line each among the posts), buttons (the buttons under its posts, in this order: reply, like, boost, thread, bookmark, read, open; none — by what the item is: an RSS item offers no reply, like or boost), marks (what the options' word "marked" picks the lane for: notify, sound, icon_count, languages, hide_listed). A lane stands in "Personal" (group = "standard" — in "Timelines", any other word — in a section of that name): where lanes.enabled names it ("custom:feed"), else at the end. The free lanes fill from what is stored already. An example (then take away the custom = [] line below):<br>[[lanes.custom]]<br>name = "feed"<br>title = "Feed"<br>any = [{ author = "local", kind = "post" }, { me = "reply" }, { author = "me" }]<br>none = [{ kind = "boost", target = "seen" }] |
| `lanes.tag_groups` | `[]` | Lanes of several tags — in the sidebar, in the "Tags" group (fetched while open, like "Federated"). Each is a table [[lanes.tag_groups]]: name — what to call it, any — any of the tags, all — all at once, none — without. The same can be typed in the search ("#грузия #georgia -#politics") and kept with the "＋ to lanes" button — then there's no need to write it here. An example (then take away the tag_groups = [] line below — TOML won't allow both):<br>[[lanes.tag_groups]]<br>name = "Georgia"<br>any = ["грузия", "georgia", "tbilisi"]<br>none = ["politics"] |
| `lanes.languages` | `[]` | Languages you read: posts in others leave the lanes of languages_in. Empty — every language. Two or three small letters (ISO 639), like ["ru", "en"]. A post in a language that can't be told (no tag, too short to guess) always stays. |
| `lanes.languages_in` | `["marked", "tags"]` | Where the languages filter works: lane words, "lists" — every list, "tags" — every tag lane. "marked" — the lanes whose rules mark themselves for it (marks = ["languages"]; the sets mark Federated and Local). Home isn't there by default: whom you follow, you read whole. |
| `lanes.detect_language` | `"untagged"` | Telling a post's language when its author didn't — or tagged it wrong:<br>"untagged" — guess when there is no tag, or when the letters say the tag can't be right (an "en" post in Cyrillic or in Chinese characters);<br>"always" — the guess beats the author's tag whenever there is one;<br>"off" — the author's tag only. Scripts that give the language away (Chinese, Japanese, Korean, Arabic, Georgian, Cyrillic…) are told for free; Latin text — by python3-langdetect, if it is installed. |
| `lanes.detect_min_words` | `12` | The shortest post (in words) the guess by words is tried on: shorter ones it gets wrong. |
| `lanes.detect_among` | `"auto"` | Which languages python3-langdetect guesses among: "auto" — Latin and Cyrillic ones (only their texts reach the guess by words, the others are told by their script) — some 11 MB of memory; "all" — all of its 55, some 60 MB, the same answers. |
| `lanes.federated_extra` | `[]` | Wider than your server knows. Servers whose public lane (their own people's posts) also comes into Federated while it's open, and servers whose tag lanes come into your lanes of tags (a lane of #linux takes #linux from them too): read without an account, each new post fetched into your server by its address — so it is answered and liked as any other, and your server knows it from then on. A server at most every extra_minutes, up to 20 posts a time. Many keep these lanes closed to strangers (GoToSocial always): then it's left for a few hours. Like ["mastodon.social", "fosstodon.org"]. |
| `lanes.tags_extra` | `[]` |  |
| `lanes.bubble` | `[]` | The servers of your "bubble": a lane of rules with source = "bubble" reads Federated, only their people's posts (like Akkoma's bubble timeline). Like ["fosstodon.org", "mas.to"]. |
| `lanes.extra_minutes` | `10` |  |
| `lanes.extra_posts` | `20` | How many posts at a time are fetched into your server from another server's lane (federated_extra, tags_extra, bubble). |
| `lanes.rss_items` | `60` | How many entries are taken from an RSS feed, and how many characters of each summary (rss_summary_chars). |
| `lanes.rss_summary_chars` | `1200` | An RSS entry's summary: this many characters. |
| `lanes.tags_one_request` | `false` | Ask a lane of tags (several tags in one) in one request, not one per tag — where the server can (Mastodon: any[], all[], none[]). false — a tag at a time. |

### `[lists]`

| Key | Default | What it does |
|---|---|---|
| `lists.enabled` | `true` | The server's lists (Mastodon, GoToSocial) — as lanes of their own under the main ones. Make a list and put a person in it — with a right click on a post. |
| `lists.hide_members` | `"all"` | You put a person or a bot in a list — their posts, their boosts and others' boosts of their posts are read in the list's lane and leave the general lanes, so they don't clutter them:<br>"all" — so with any list (but Friendica's circles: it puts everyone you follow into one by itself);<br>"exclusive" — only with lists ticked "exclusive" (the server itself takes such people out of Home);<br>"off" — don't take them out of anywhere. |
| `lists.hide_posts` | `true` | …and whatever a list's timeline brought, whoever wrote it: a post of someone who moved to another account (the list still names the old one), a boost of a list member's post. By the lists hide_members names; "off" there — nothing. false — only by who is in a list. |
| `lists.hide_in` | `["marked"]` | Which lanes to take them out of (names — as in [lanes]); "marked" — the lanes whose rules mark themselves for it (marks = ["hide_listed"]; the sets mark Home, Bots, Federated, Local). |
| `lists.refresh_minutes` | `10` | How often to reread the lists themselves and who is in them (and your mutes and blocks), minutes. |

## 2. Appearance

### `[appearance]`

| Key | Default | What it does |
|---|---|---|
| `appearance.language` | `"auto"` | The interface language: "auto" (from LANG), "ru", "en". |
| `appearance.theme` | `"system"` | The theme — a file in ~/.config/fedtail/themes/<name>.toml or a built-in one:<br>"system" — light/dark, as in KDE;<br>"terminal" — green on black, everything monospace;<br>"juick" — juick.com around 2013: a light grey page, white posts, blue links;<br>"juick-classic" — juick.com around 2011: an olive background, beige posts;<br>"bnw" — bnw.im: a black frame, grey posts, everything monospace, green buttons;<br>"point" — point.im today: a white page, posts split by a thin line, square avatars, the name over the date, #id \| replies under the post, buttons on the right;<br>"night" — dark, in colours of its own, on any desktop;<br>"contrast" — for weak eyes: large, black on white, sharp lines;<br>"pink" — pink: powder and berries, soft corners, little flowers;<br>"nord" — arctic dark: cold blue-grey, frosty links;<br>"solarized" — Solarized light: warm paper, blue links;<br>"qip-retro", "qip-modern", "mra", "mra-blue", "mra-green", "mra-violet", "psi" — in the spirit of QIP under Windows XP and QIP Infium, the Mail.ru Agent (orange, blue, green, violet) and Psi+: "Name (time)" over each post, mine in a colour of its own; with layout = "split" they set its look too;<br>"paper" — warm paper and a book typeface, for long threads;<br>"debug" — for hunting what's unfinished: unread, the j/k cursor, found, "seen not whole", the keyboard focus — each in a loud frame of its own. Your own themes: see ~/.config/fedtail/themes/README.txt |
| `appearance.font_size` | `0` | The font size of posts in points, 0 = the system's. |
| `appearance.line_spacing` | `100` | The space between the lines of a post's text, in percent of the font's own: 100 — as the font has it, 130 — roomier, 150 — one and a half. Not in the terminal (its own lines). |
| `appearance.corners` | `"theme"` | Corners of buttons, fields and cards: "theme" — rounded as the theme has them; "square" — none, in any theme. Not in the terminal. |
| `appearance.relief` | `false` | Relief: buttons raised and fields sunk (a frame of light and shade, as in the desktops of old); false — flat, as the theme draws them. Not in the terminal. |
| `appearance.fonts` | `"theme"` | Whose fonts:<br>"theme" — the theme's: the built-in ones bring their own with fedtail (PT Serif in paper, IBM Plex in terminal and nord, Source Sans in night and solarized…), nothing to install; system's are the system's;<br>"system" — the system's, whatever the theme says (as in KDE);<br>"custom" — your own, from font and mono_font below. |
| `appearance.font` | `""` | With fonts = "custom", the font of the whole window. A list works, the first one there is taken: "Inter, Noto Sans". The system's fonts do, the ones that come with fedtail (by name: "PT Sans", "IBM Plex Sans", "Open Sans"…), and .ttf / .otf files in ~/.config/fedtail/fonts/ — no need to install those. "" — the system's. |
| `appearance.mono_font` | `""` | With fonts = "custom", the fixed-width one, for #ids and /N; "" — the system's. |
| `appearance.max_width` | `760` | The width of the posts column in pixels, 0 = the full width. The ↔ button at the top left switches it for now (remembered until the next start), the config isn't touched. |
| `appearance.faces` | `true` | With layout = "split": faces, as in QIP — over a lane's posts the author of the one under the cursor, with what to do (follow, lists, a private message, the profile); by the input line, whom I write to. |
| `appearance.icons` | `"theme"` | The pictures on the buttons and by the lanes: "theme" — as the theme decides (system and debug — the desktop's icons, terminal and bnw — none, the rest — its own set from the theme's folder); "desktop" — the desktop's icons (Breeze…); "own" — the theme's set, the messengers' pictures (the input line, the roster, a person's flower) only in the split layout; "additional" — the theme's set, and the messengers' pictures wherever their buttons are (the post window, a profile); "words" — no pictures, words and the glyphs ≡ ↔ ❯. |
| `appearance.app_icon` | `"possum"` | The icon of the window, the tray and notifications: "possum" — an opossum holding its own tail (also in the desktop menu and in About); "bubble" — the drawn thread bubble. |
| `appearance.themed_icon` | `true` | The bubble ("bubble" above) — in the colours of the chosen theme. false — always the plain one. (The desktop menu has the opossum: --install-desktop puts it there.) |
| `appearance.adwaita` | `"auto"` | libadwaita in the GTK interface: "auto" (when installed), "on" (don't start without it), "off" (plain GTK: looks more at home in XFCE, MATE, Cinnamon). |
| `appearance.gtk_headerbar` | `"auto"` | The GTK interface's title bar: its own, with the buttons (as in GNOME) — "on"; the desktop's frame — "off"; "auto" — its own with libadwaita and in GNOME and its kin, the desktop's frame in KDE, XFCE, MATE, Cinnamon. |
| `appearance.accessibility` | `"auto"` | Screen reader support in the GTK interface: talking to Orca over the accessibility bus. "auto" — only while a screen reader is on: KDE runs the bus always, and with no reader GTK went to it for every widget — a menu took two seconds to open. "on" — always, "off" — never. |
| `appearance.emoji` | `true` | Emoji in the feed at all. false — turn off every last one: servers' pictures (:blobcat:), ordinary Unicode ones (🔥 😂 🇬🇪), and the reactions line under a post. A name made only of emoji shows the login. fedtail's own glyphs (⚠ ↔ ❯) aren't touched. |
| `appearance.custom_emoji` | `true` | Servers' own emoji (:blobcat: and the rest) — as pictures in posts and names. false — leave them as text :blobcat: (and don't fetch their pictures). |
| `appearance.emoji_from_origin` | `true` | An emoji your server passed on without its picture (`:acceptable:` left as text): the picture from the author's server — its list of emoji, asked once a week, without your token (it sees only the IP). false — such an emoji stays text. |
| `appearance.media_from_origin` | `true` | A video your server wouldn't take (too big, or a type it doesn't know: it shows only a file link): its picture, its length and size from the author's server, drawn as a video with a ▶, played from there on a click. Asked once per post, in the background, the answer kept; no token of yours goes there, the author's server sees only your IP. false — such a video stays a file link. |
| `appearance.frame_from_video` | `true` | A video with no picture anywhere (the author's server makes none either): a frame taken from the video itself, on the author's server — ffmpeg on a computer (install it; the phone uses the system's own decoder), kept in the picture cache; the file's size is asked of its server (a HEAD, no token). Only public https addresses, never your own server. false — the stand-in: "video · 12 MB, click to play". |
| `appearance.text_markup` | `true` | Markdown typed in a post drawn as the author meant: their client or server (Mastodon) knows none, and it came as typed — **bold**, *italic*, `code`, ~~struck~~, lists of two lines and more ("- ", "1. "), quotes ("> "), ```code```. Not in links and not in code; a post its server marked up itself stays as it came. The terminal shows the text as typed. false — the marks as they came. |

## 3. Window and layout

### `[window]`

| Key | Default | What it does |
|---|---|---|
| `window.frontend` | `"auto"` | Which interface to start: "auto" — the window that is installed: Qt, else GTK, else the terminal (when started in one), else the browser; "qt" — a Qt window; "tui" — in a terminal (needs Textual: python3-textual or pip install textual), the same as `fedtail --ui tui`; "web" — in a browser (`--ui web`); "gtk" — a GTK 4 window for GNOME and other GTK desktops (python3-gi gir1.2-gtk-4.0; `--ui gtk`); "tv" — the terminal dressed as Turbo Vision: menus, windows in frames (`--ui tv`, see [tv]). |
| `window.hung_copy_seconds` | `20` | The program is started while it runs already, but that copy's window hasn't answered for this many seconds (hung): the running copy is ended (asked to quit, then made to) and this one starts in its place. 0 — never: the hung one stays, nothing opens. |
| `window.ctrl_c_force` | `true` | Ctrl+C in the terminal and the program still there 3 seconds later (hung): it says so, and one more Ctrl+C ends it by force (the threads' stacks into stacks.log first). A hung window doesn't hear Ctrl+C itself — a tiny process beside it does. false — none. |
| `window.layout` | `"single"` | How the window opens:<br>"single" — one window: the lanes on the left, one lane on the right (or several side by side, in columns — open_columns below, and the ❯ button at the top left);<br>"split" — as in QIP, Psi or the Mail.ru Agent: the lanes in a narrow roster window (what's new in each, a line of the newest post and its author's face), and the messages window, without the sidebar, an input line at its bottom; a double click on a roster item opens it, closing its last tab closes it. Closing the roster closes fedtail (to the tray with close_to_tray). |
| `window.open_columns` | `false` | With layout = "single": open with the lanes side by side, in columns, as in TweetDeck (the ❯ button at the top left switches it any time). |
| `window.columns` | `[]` | Which lanes stand as columns, left to right, until you change them in the window (a click on a lane on the left adds a column, ✕ on a column takes it away, ‹ › move them; that is remembered). Names — as in lanes.enabled; "list:Friends" — a list by its title. [] — Home, Replies to me and Activity. |
| `window.column_width` | `460` | The width of one column in pixels (at least 280). They don't fit the window — sideways scrolling. |
| `window.default_columns` | `4` | Columns when columns is empty (the set the lanes' rules make): at most this many. |
| `window.message_percent` | `100` | How long passing messages (the status line, pop-ups) stay, in per cent of the usual: 200 — twice as long, 50 — half. In every interface. |
| `window.themes_by_layout` | `"auto"` | Themes for this window layout: "Try a theme" offers only those made for it (a theme says layouts = ["split"]: the messengers' qip, mra, psi are for split; the rest for both). "auto" — so in releases, every theme in development versions; "on"; "off". |
| `window.roster_on_top` | `false` | With layout = "split": the roster stays above other windows. |
| `window.roster_threads` | `15` | With layout = "split": how many followed threads and private talks stand in the roster as items of their own ("Threads", "Talks"), the freshest; 0 — none, the lanes only. |
| `window.split_tabs` | `"keep"` | With layout = "split": closing the messages window "keep"s its tabs for when it opens again, or "close"s them all — it opens with only what you open from the roster. |
| `window.dock_commands` | `true` | With layout = "split": the input line at the bottom takes the command line's commands too ("#a3f text", "! #a3f", "S #a3f", "?" — Enter runs them), and the command line itself is hidden (Ctrl+L brings it). false — the input line only writes. |
| `window.sidebar_groups` | `true` | Lanes on the left in groups with headings: "Timelines", "Personal", "Lists". false — one list. |
| `window.sidebar_width` | `272` | The width of the left column (the account, the lanes) in pixels, at least 180. Its edge can be dragged with the mouse too — that's remembered until the next start, and this number stays. |
| `window.sidebar_footer` | `true` | Small at the bottom left: the version, the build and who wrote it. false — take it away. |
| `window.sidebar_parts` | `["account", "write", "search", "wide", "columns", "counts"]` | The window's own tools beside the lanes. A word left out is gone (the ≡ menu button is never one of them); [] — only the lanes, nothing else.<br>"account" — your picture, name and handle at the top of the column<br>"write" — every "Write" / ✎ button outside the editor (the sidebar's, the page's,<br>the phone's ✎)<br>"search" — the search box in the column<br>"wide" — the ↔ full width button<br>"columns" — the ❯ columns button<br>"counts" — the unread numbers by the lanes (the window title's count has `icon_count`) |
| `window.lane_tools` | `["info", "filters", "conversations", "media", "to_new", "read_all", "clear", "refresh", "older", "follow_tag"]` | The tools over a lane and at its end. A word left out is gone; the lane's title stays; a header left with nothing is not drawn at all. [] — the lane and its posts only.<br>"info" — the lane's note and the "N new" pill by the title (the terminal: that line)<br>"filters" — the filter segments (All / Posts only / Unread, Home's quick filters)<br>"conversations" — the Feed / Conversations toggle<br>"media" — the media filter (the funnel)<br>"to_new" — "↓ To new" (on the phone the floating "↓ N": `to_new` of [phone] places it,<br>both must allow)<br>"read_all" — "Mark all read" (the page: the ✓ in the top bar)<br>"clear" — "Clear" in the event lanes<br>"refresh" — the refresh button (pulling a lane down on the phone still refreshes)<br>"older" — "Older…" / "Earlier" at the lane's end (with `older_ahead` the lane still<br>loads by itself)<br>"follow_tag" — "Follow" in a hashtag lane's header and in the list of tags |
| `window.thread_tools` | `["subscribe", "cw_all", "next_new", "refresh"]` | The buttons in a thread's header (the windows and the web page): a word left out is gone. [] — none. "subscribe" — Follow the thread, "cw_all" — open or close every warning of the thread at once (with arts mode on there is nothing to open; the terminal's `c` key stays), "next_new" — "↓ N new", "refresh" — reload the thread. |
| `window.profile_tools` | `["follow", "mention", "message", "mute", "block", "relations", "lists", "counts", "note", "translate", "copy_handle", "open_browser", "collections", "details"]` | The buttons under a profile's header (all interfaces): a word left out is gone, and what it did stays in a post's ⋯ menu where that menu has it. [] — no buttons but "Edit profile" on your own. "follow" (Follow with its bell, boosts, languages, home switches), "mention", "message" (a private message), "mute", "block", "relations" (remove a follower, recommend), "lists" (add to a list or collection), "counts" (following and followers), "note" (a private note, a name of your own, a colour), "translate", "copy_handle", "open_browser", "collections", "details". |
| `window.poll_state` | `true` | How fresh the lanes are, in the status line (the windows), the header (the terminal) and the lane's bar (the page, the phone): "⟳ updating the lanes…", "updated at 14:32", "⚠ no answer from the server since 14:20". false — none of these words. |
| `window.fresh_counts` | `true` | "Of them new" beside a lane's unread count: how many of them the last update that brought anything brought. false — the count alone. |
| `window.dm_newcomer` | `true` | "New in this private talk: @who" under a private message that brings someone in, and the same warning under the editor before such an answer goes out. false — neither. |
| `window.explain_empty` | `true` | An empty Federated or Local lane says that the server gives it empty (its public timelines are off) instead of standing blank. false — blank. |
| `window.start_lane` | `"none"` | What is open at start:<br>"none" — nothing: every lane behind the curtain, the counts on the left (Enter opens the last one);<br>"last" — the lane open last time;<br>a lane's name — always that one: "home", "replies", "subs"… (as in [lanes]). The phone does the same: "none" — the overview of lanes, else that lane at once. |
| `window.tiles` | `"none"` | Tiles on the curtain (every lane closed: at start, or Esc), under the opossum, as the phone's overview: "lanes" — the set's own lanes ("Timelines", "Personal") as tiles, lists and tags as small buttons under their titles; "all" — every section as tiles; "none" — no tiles, the curtain as it was. With tiles the lanes' list on the left steps aside while the curtain is up; a tile opens its lane and the list comes back. (The phone's home is phone.overview.) |
| `window.tray` | `true` | The tray icon (qt, gtk). false — no icon at all: notifications then go through the desktop only (notify-send), the cross closes the program, Esc with window.esc = "tray" minimizes. |
| `window.close_to_tray` | `true` | The cross hides the window to the tray instead of closing it. |
| `window.esc` | `"curtain"` | Esc closes what's on top (a picture, the search), and the last Esc:<br>"curtain" — draws a curtain over all lanes: the window stays, the counts on the left, nothing on the right; nothing is marked read — open it in the morning and the new has piled up;<br>"tray" — takes the window to the tray at once (without a tray — minimizes it);<br>"off" — does nothing. |
| `window.post_keys` | `true` | Keys in a lane and a thread, as in web clients: j / k — the next / previous post, r — reply, f — like, b — boost, m — bookmark, o or Enter — open the thread. false — these letters do nothing. |
| `window.number_keys` | `"alt"` | A lane by its number in the sidebar: "alt" — Alt+1…9, "ctrl" — Ctrl+1…9, "both" — either (the windows; a browser and a terminal keep these keys for themselves). |
| `window.pin_tabs` | `false` | Pin tabs (a thread, a profile): right-click a tab — "Pin the tab". A pinned one has no ×, and Ctrl+W / Esc pass it by (the windows). |
| `window.tab_bar` | `"auto"` | The windows' tab bar (the Qt and GTK windows; the terminal, the page and the phone have no tabs of this kind):<br>"auto" — as always: shown with a second tab (in the messenger layouts the<br>conversations' tabs are always there);<br>"off" — never. A tab still closes by Ctrl+W and Esc, a lane opens by its number<br>(`number_keys`), a thread by its link; with no bar there is nothing to click. |
| `window.tab_close` | `true` | The × on a tab (the windows). false — no ×: the middle button and Ctrl+W still close. `pin_tabs` still works as it did. |
| `window.status_bar` | `"on"` | The status bar at the foot of the windows (Qt and GTK): the profile's name, the news ("Sent", "Link copied"), slow mode, sync, the debugging corner.<br>"on" — always there;<br>"messages" — hidden, comes only while a message is shown, then goes away again;<br>"off" — never. The messages are not shown anywhere then — except an error ("Error: …"):<br>there is no other place for it, so it is shown for its time all the same. The sync<br>mark, slow mode and the debugging corner go with the bar. |
| `window.command_line` | `false` | A command line as on Point at the bottom of the window, always there. Off, Ctrl+L brings it when it's needed (":" in the terminal and tv), and it goes away after Enter or Esc. |
| `window.whats_this` | `false` | "What's this?" from the start: point the mouse at a button — a longer hint on what it does, which config key changes it and where the help says more. For now it's turned on and off in the ≡ menu → "What's this?". No shortcut on purpose (F1 is next to Esc). |
| `window.settings_edit` | `"double_click"` | The settings window: "double_click" — an option is changed only after a double click on it, and written by its Save (Cancel — as it was): scrolling past or a stray click changes nothing; "direct" — every control works at once and writes at once. |
| `window.settings_advanced` | `false` | The level the settings window (and the settings place in the terminal and on the page) opens at: false — "Main" (the ready sets of lanes and looks and the settings most people want); true — "Advanced" (your own sets of lanes, the detailed choice of what is shown, the rare settings). The switch at the top of the window changes it for now; the search looks through both. |
| `window.icon_count` | `["marked"]` | The unread number on the icon — in the tray and on the task bar button (KDE: needs the menu entry from --install-desktop and the python3-pyside6.qtdbus package). It counts the lanes from here, except those in icon_count_except; [] — no number. Lane names — the same as on the left (a lane's word is in its tooltip too):<br>federated — Federated home — Home local — Local<br>bots — Bots my_posts — My posts direct — Direct<br>mentions — Mentions replies — Replies to me subs — Subscriptions<br>bookmarks — Bookmarks my_likes — My likes activity — Activity<br>requests — Follow requests to_me — To me important — Important people<br>unsorted — Unsorted (shown while not empty)<br>"lists" — all lists at once; one list — by its title (or id): "list:Friends".<br>"all" — every lane at once (only in the first of the pair; take the rest away in except).<br>"marked" — the lanes whose rules mark themselves for it (marks = ["icon_count"] in a<br>lane's table; the sets mark To me, Replies, Mentions, Subscriptions, Comments, Important<br>people and Follow requests).<br>"custom:<name>" — a lane of your own ([[lanes.custom]]). federated and local are never counted (they are browsed, there's no unread in them). For example: ["replies", "mentions", "lists"] or ["all"] + except = ["home", "bots"]. |
| `window.icon_count_except` | `[]` | Which lanes not to count on the icon, even if they are in icon_count (say, with icon_count = ["all"]): the same names — "home", "bots", "lists", "list:News"… |
| `window.desktop_entry` | `true` | The menu entry and the icon (~/.local/share/applications, icons): at every start of a window (qt, gtk) check they're there and point to this fedtail (a moved checkout, a new one-file build) and mend them; old entries of the former name (fedtail.desktop) go. With the deb package its menu entry is the one: none of ours beside it. |

### `[keys]`

| Key | Default | What it does |
|---|---|---|
| `keys.new_post` | `"Ctrl+N"` | Which key does what — yours to say; these are the author's. A key is written as people write it: "Ctrl+N", "Shift+F3", "Alt+Left", "j", "]"; several keys for one action are separated by spaces ("o Enter"); "" — no key for it. Names: Enter, Esc, Space, Tab, Up, Down, Left, Right, Home, End, PgUp, PgDn, Del, Ins, Backspace, F2…F12. Never F1 or Shift+F1: they sit next to Esc — such a key is dropped and the start says so; the same for a key given to two actions (the first in this order keeps it). The Qt and GTK windows take all of them; the terminal and the web page — the posts' keys (from next_post down): a terminal and a browser keep Ctrl+N, Ctrl+W, F5 for themselves, their own letters are in the help (Keys). A new post. |
| `keys.send` | `"Ctrl+Enter"` | Send what the editor holds. |
| `keys.search` | `"Ctrl+K"` | Find people, tags, posts: into the sidebar's search. |
| `keys.find` | `"Ctrl+F"` | Find in the lane, thread or profile open now; the next and the previous match. |
| `keys.find_next` | `"F3"` |  |
| `keys.find_previous` | `"Shift+F3"` |  |
| `keys.command_line` | `"Ctrl+L"` | The command line. |
| `keys.refresh` | `"F5"` | Refresh: a round now. |
| `keys.close_tab` | `"Ctrl+W"` | Close the tab. |
| `keys.quit` | `"Ctrl+Q"` | Quit (the cross only hides to the tray). |
| `keys.next_post` | `"j"` | The keys of a lane's and a thread's posts (window.post_keys = false turns all of these off at once): the next and the previous post. |
| `keys.previous_post` | `"k"` |  |
| `keys.reply` | `"r"` | Reply to the post under the cursor, like it, boost it, bookmark it. |
| `keys.like` | `"f"` |  |
| `keys.boost` | `"b"` |  |
| `keys.bookmark` | `"m"` |  |
| `keys.open_thread` | `"o Enter"` | Open its thread. |
| `keys.next_comment` | `"]"` | The neighbouring top comment in a thread: the next and the previous one. |
| `keys.previous_comment` | `"["` |  |
| `keys.fold_branch` | `"-"` | Fold a thread's branch (from a deep reply — its top comment's whole branch), again — unfold. |

## 4. Reading

### `[reading]`

| Key | Default | What it does |
|---|---|---|
| `reading.order` | `"oldest_first"` | The order of posts in a lane: "oldest_first" — oldest on top, you read downwards (as in RSS/Point); "newest_first" — newest on top (as everyone does). |
| `reading.start_at` | `"first_unread"` | Where to stand when a lane opens: "first_unread" — where you stood in it last, in any interface (the window, the terminal, the web page, the phone), else at its first unread; "newest" — at the freshest. |
| `reading.on_new` | `"keep_position"` | What to do when new posts come: "keep_position" — stay where you are; "jump_to_newest" — jump to the new (as everyone does); "hold" — keep the new out of the lane, "N new" in its header, Refresh (⟳, F5) shows them (as Elk does). |
| `reading.count_filtered` | `true` | New posts the lane's quick filters ("Posts only", a tag, "New"…) or its content filter ("only gifs") keep out of sight: true — still counted in the lane's number and notified, and the lane's line says "N more new ones hidden by the filters" (a filter forgotten doesn't make the lane look dead; "Mark all read" takes them too); false — only what shows counts. |
| `reading.page_size` | `40` | How many posts a request to the server. |
| `reading.catch_up_limit` | `400` | How many new posts to catch up a poll (the rest — with the next one). |
| `reading.late_hours` | `12` | Posts that come late. A server numbers a post by the time it was written, not when it arrived: one delivered an hour late stands an hour back, behind what was fetched already, and "newer than the newest I have" never brings it — a device that asks often lost such posts, one that asks seldom had them (31.10: the phone counted 3–5 more than the desktop). So every late_minutes a lane read through (Home, lists, tags) is looked through late_hours back for posts it lacks. late_minutes = 0 — never. |
| `reading.late_minutes` | `10` |  |
| `reading.late_at_end` | `true` | Where a late post goes: true — at the lane's end as it was when it came, marked "came late" (seen where you read); false — back by when it was written, among what was read (the lane strictly in order, but it is easy to miss). |
| `reading.render_limit` | `300` | How many latest posts to keep on screen in a lane (older ones — with the "older" button); where you stopped reading stays in, with a page above it, however many came since. |
| `reading.older_ahead` | `false` | Read to the end of what a lane shows — fedtail fetches another page of older posts by itself (as the "older" button does), and the lane goes on without a seam. None left — it asks no more until a restart. Every interface and the phone. false — by the button only. |
| `reading.remember_choices` | `false` | The quick filters, remembered between runs: over a lane — "All / Posts only / New", a lane's own quick filters, "Feed / Conversations", the media funnel — and Activity's. false — every run starts afresh ("All", "Feed", or what [lanes] posts_only and a lane's rule say); a choice holds until the program closes. |
| `reading.first_run_mark_read` | `true` | At the very first run, count everything fetched as read (don't start with a pile). |
| `reading.stats` | `false` | "Statistics" in the ≡ menu: how many posts came into Home, how many you wrote and how much activity there was — over the week, day by day, and who fills Home the most. |
| `reading.mark_read` | `"on_scroll"` | When a post counts as read:<br>"on_scroll" — when you've scrolled past the whole of it;<br>"on_open" — the whole lane, as soon as you open it;<br>"manual" — by hand only: "All read", and in a post's ⋯ menu "Mark read" and "Read up to here" (this one and everything older). So a lane always waits for you exactly where you stopped, even reading one post at a time. The "Mark read" and "Read up to here" items are in a post's menu in any mode. |
| `reading.read_button` | `false` | A ✓ "Read" button right under each unread post (handy with "manual"). |
| `reading.dwell_ms` | `350` | With mark_read "on_scroll": how many milliseconds the feed must stand still for what is on it to count as read. A slow reader — more. One number for the windows and the web page. |
| `reading.unfocused_seconds` | `5` | A window without focus (behind another, a browser tab not in front) counts as read only while it is scrolled by hand and this many seconds after. 0 — never, the focused one only. |
| `reading.replied_is_read` | `true` | A post you answered — from fedtail or any other client — counts as read: you saw it. false — it stays unread until read like any other. |
| `reading.own_posts` | `true` | A post you wrote — from fedtail or any other client — is read as it comes in. false — your own posts come in unread like any other. |

## 5. The post card

### `[card]`

| Key | Default | What it does |
|---|---|---|
| `card.show_reply_context` | `true` | The "↪ in reply to…" strip over replies. |
| `card.parents_first` | `true` | A reply comes into a lane whole: the post it answers is fetched first, and the round's posts show after it — a slow server makes them a few seconds later, but no strip grows over a reply afterwards and nothing moves under the reader. Also for "Older". false — at once, the strips filling in later and the lane moving as they do. |
| `card.thread_indent_max` | `8` | How deep a thread indents: deeper, a branch goes on without more indent. A narrow screen — fewer. |
| `card.reply_context_chars` | `160` | How many characters of the post answered stand over a reply ("↑ Bob: …"). |
| `card.mute_tags_shown` | `3` | How many of a post's hashtags the ⋯ menu offers to mute in one click. |
| `card.link_chars` | `40` | A bare link in a post longer than this many characters is shown shortened (as Mastodon does); the link itself stays whole. 0 — always whole: you see where it goes. |
| `card.thread_news` | `true` | A post whose thread you follow and that has new replies there: "🔔 3 new in the thread" under it, the line opening the thread. |
| `card.repeat_boosts` | `false` | A boost of a post that was in this lane already (itself or with someone's boost) or was read, — a repeat: false — don't show it, the post stays where it first came; true — every boost brings the post up again (as everyone does). A post that came as a post is always seen. |
| `card.repeat_across_lanes` | `false` | …and a boost of a post that came into fedtail before in another lane: as itself (its author followed — home has it) or with someone's boost (a second bot boosting what the first did): false — a repeat too, not shown; true — a repeat only within one lane. The very same boost in two lanes (home and a list) is no repeat; a boost of yours always shows. Works with repeat_boosts = false. |
| `card.quotes` | `"card"` | Quotes (a post inside a post: Mastodon 4.5+, Akkoma, Misskey and others):<br>"card" — the quoted post framed inside; "link" — one line with a link; "off" — as<br>the server sent it (usually a line "RE: link"). |
| `card.link_cards` | `"full"` | A link card under a post — the title, description and picture of the page it links to (the server collects them):<br>"full" — with the picture; "text" — without the picture, in a line or two; "off" — not shown. A post with pictures of its own has no card. |
| `card.old_days` | `30` | A post older than this many days — marked "old, N days" next to the date: such posts come from someone's outbox or an old thread, and they aren't taken for news. 0 — no mark. |
| `card.collapse_tags` | `true` | A paragraph of nothing but hashtags (more than three) — padding for search: in a lane it folds into the first three and "… +N" in small type, in an open thread it's whole, but small too. Hashtags inside the text aren't touched. false — as the server sent it. |
| `card.fold_chars` | `2000` | A post longer than this many characters is folded in a lane: its beginning (about half as much), and "Show all · N chars" opens the rest; an open thread shows it whole. 0 — never. |
| `card.long_form` | `true` | "📄 Read it whole" in the ⋯ menu of a post from another server: the post as the author's server keeps it. An article (Article, Page) — whole, not a title with a link; an event (Event) — with its time and place. Without your token. false — no such item. |
| `card.sensitive_media` | `"hide"` | Sensitive pictures and videos — the ones the author marked so, without a content warning (CW):<br>"hide" — under a cover, a click shows them; "show" — seen at once. Under a CW they are hidden together with the text anyway. |
| `card.around_post` | `false` | In a post's menu — "Around this post": what came to Home just before and right after it (if Home never had it — on the author's wall). |
| `card.why_home` | `false` | Under a post in Home by someone you don't follow — "via #tag": which of your followed tags brought it. |
| `card.arts_mode` | `true` | Arts mode (after @arts, the founder of Point.im): everything as the author posted it, no nannying. Turns on at once: CWs open (expand_cw), "sensitive" pictures without a cover (card.sensitive_media = "show"), server filters neither hide nor fold posts, there is no "Report" item. Your own mutes and blocks work as usual, and what the server itself cuts off (domain blocks on it) never reaches the client at all — that can't be got round. Recommended. false — everything as everyone has it, each setting on its own. |
| `card.expand_cw` | `true` | Text and pictures under a content warning (CW) open at once. false — folded, opened with the "show" button. |
| `card.actions` | `"both"` | The buttons under a post: "both" — an icon and a label, "icons" — icons only (the labels pop up on hover), "text" — labels only. |
| `card.post_buttons` | `["reply", "boost", "like", "thread", "more"]` | Which buttons stand under a post, besides the bookmark and read ones (those have `bookmark_button` and `read_button`) — and in a lane with `buttons` of its own, only what both name. "reply", "boost", "like", "thread", and "more" — the ⋯ button that opens the post's menu. A button left out is not lost: what the post can still do goes into that menu; without "more" the menu opens on a right click (a long press on the phone, on the web page too) — the terminal has no buttons: its line of counters follows the same list. [] — no row under the post at all.<br>"reply" — Reply<br>"boost" — Boost<br>"like" — Favourite<br>"thread" — Thread<br>"more" — the ⋯ button, the post's menu |
| `card.post_counts` | `true` | The numbers by the buttons (likes, boosts, the thread's comments), in every interface; the terminal's line of counters under a post too — there stay only your own marks (★ liked, ♻ boosted). Who liked and who boosted — from the post's menu, as before. |
| `card.post_parts` | `["avatar", "handle", "time", "unread", "alias", "via", "reactions", "replied", "edited", "bot"]` | Which parts a post's card shows (the buttons under it have `post_buttons`). A part left out is simply not drawn, whatever the theme says; the theme's own look decides the rest (its unread mark's shape, where its #abc stands) for the parts left in. [] — only the name, the text and what belongs to them.<br>"avatar" — the author's picture<br>"handle" — @user@host by the name (the name stays)<br>"time" — the post's time (the thread opens from the button or Enter all the same)<br>"unread" — the mark of an unread post (a dot, a star)<br>"alias" — the short #abc id (point.im's)<br>"via" — "→ @account": which of your accounts got the post, when accounts are merged<br>"reactions" — the emoji reactions line<br>"replied" — "you replied" and the conversation line under a post (a followed<br>thread's news have `thread_news`)<br>"edited" — the "edited" mark and its history link<br>"bot" — the "[bot]" mark by the name |
| `card.visibility_mark` | `"always"` | The mark of who sees a post (the picture or the word by the time): "always", "private" — only on a post that is not public (unlisted, followers only, direct), "off" — never. The "DM" plate and the frame of a private message have `direct_highlight`.<br>"always" — on every post<br>"private" — only where not public<br>"off" — never |
| `card.origin_mark` | `true` | A mark on a post of which software its server runs (Friendica, GoToSocial, Mastodon, Hubzilla…): from what Friendica says of its posts, else from the author's server (its nodeinfo, asked without your token, a few servers at a time, kept for a week; the server_info switch of [feed] turns that asking off). false — no mark, and no asking. |
| `card.place_mark` | `true` | Where a post was written, when its author said (Friendica, Hubzilla and Streams send the place): "📍 Berlin" in the post's head, a link to the map (OpenStreetMap). false — not shown. |
| `card.bookmark_button` | `true` | The "Bookmark" button in the row under a post (otherwise — only in the ⋯ menu and with the m key). |
| `card.char_count` | `false` | How many characters the post's text has — on the left of the row under it, before "Reply" (the warning not counted). |
| `card.additional_highlight` | `true` | The post under the mouse lit (as on point.im): its buttons brighter. In every theme and interface (the terminal: the post under the cursor). false — the posts stay as they are. |
| `card.direct_highlight` | `"theme"` | A private message among the posts stands out, as in Fedilab: "frame" — a rounded frame in colors.direct with a light glow inwards; "fill" — the whole card lightly tinted; "badge" — a plate "DM" by the name (the terminal, black-and-white themes); "none" — like any post. "theme" — what the theme says ([shape] direct: mostly a frame, a plate in terminal, bnw and contrast; the terminal interface: a plate). In a lane of private messages only (its rule takes nothing else, as "Private") none stands out. |
| `card.hover_tools` | `["open", "copy_link", "translate", "quote", "reply_quote", "sub_thread", "mute_thread", "read_upto", "edit", "delete"]` | The tools over a post, at its top right while the mouse is on it (the windows): each is an item of its ⋯ menu, and goes out of the menu there. Each only where the post has it: "open" (in the browser), "copy_link", "translate" (a post in another language), "quote" (where the author allows), "reply_quote" (reply quoting the post's text), "sub_thread", "mute_thread" (lit when on), "read_upto" (an unread post: read up to here), "edit" and "delete" (your own post). [] — none: the whole menu in ⋯, as before. |
| `card.menu_groups` | `true` | A post's ⋯ menu in submenus: what's about its author ("Author @…" — the address, a list, mute, block, the server, report, its tags), the thread ("Thread" — call someone in, follow, mute, read up to here) and the rest ("More" — who liked and boosted, the link's posts, quotes, hide, why it's here…); the frequent ones stay on top. In the windows and on the web page; the terminal and the phone keep it flat. false — one list. |
| `card.code_click` | `"auto"` | A click on a post's short number (#abc): "auto" — with point.im's command line on (window.command_line) into it, to type a command for it, without it — the post's thread; "thread" — always its thread, at the post; "line" — always into the command line. |
| `card.links_in_app` | `true` | Open links to people and posts inside fedtail: @mentions, #hashtags and links to fediverse posts and profiles open in it (a profile, a tag's lane, a thread), not in the browser. Not found — the browser. |
| `card.show_moved` | `true` | An account moved to another server: its profile has a "moved to @new" banner with the buttons "open" and (if you follow it) "follow there". false — no banner. |
| `card.honest_counters` | `false` | Honest counters: opening a thread, ask the author's server for the real numbers of likes, boosts and replies of public posts (your server knows only those that reached it). That's a request to another server — without your token, but with your IP. |
| `card.counts_minutes` | `5` | The numbers under the posts on screen (replies, boosts, likes) asked of your server again every so many minutes, in one request — a lane keeps each post as it came, with the numbers of that moment; with honest_counters, of the authors' servers too. 0 — never. |
| `card.thread_size_minutes` | `60` | The number on a post's Thread button: the whole thread's comments, not only the post's direct replies (all Mastodon says — a boosted comment in a busy thread showed none). For a post on screen in a thread, its context is asked of your server once (one or two requests), and asked again after so many minutes. 0 — never: the direct replies. |
| `card.tag_click` | `"menu"` | A click on a tag in a post: "menu" — the tag's menu (that author's posts with it, everywhere, follow, into the lanes, mute — each as it stands now); "author" — that author's posts with the tag at once (as on Point, where each blog has its own tags; "#tag everywhere" on top of them); "everywhere" — every post with the tag your server knows. A right click (a long press) on a tag always gives the menu. |
| `card.counters_via_accounts` | `true` | If the author's server won't give the numbers without a login: ask them as another account of yours (a fedtail profile) — on the author's server, if you have one there, or on a server that already has the post. Each account's token goes only to its own server. Works together with honest_counters. |
| `card.translate` | `true` | "Translate" in the ⋯ menu of a post in another language — if your server can translate (Mastodon with DeepL or LibreTranslate). The translation — right in the card, with an "original" button. |
| `card.translate_all` | `false` | "Translate" on every post, not only those in another language: in your own language too, and on posts with no language given (the server works it out). As in Fedilab. |
| `card.translate_auto` | `false` | Translate posts in languages you neither read nor write (not the interface's, not post.language / post.languages) by themselves: the translation in place of the text, marked "translated from …". The original — in the browser or "Post JSON". Your server translates (if it can) or LibreTranslate below; a few posts at a time, in the background. LibreTranslate is given by itself only public posts: a private one is translated on a click. |
| `card.translate_backend` | `"server"` | Who translates: "server" — your server (its /translate; not every one has it, and it translates posts only); "libretranslate" — your own or a public LibreTranslate at translate_url; "device" — on the phone, the Offline Translator app (F-Droid: dev.davidv.translator) on the phone itself, no network: posts, profiles, by itself too. A profile is translated only by "libretranslate" or "device". |
| `card.translate_url` | `""` | LibreTranslate's address: "https://translate.example" (http:// — on your own network). |
| `card.translate_key` | `""` | LibreTranslate's API key, if it asks for one. |
| `card.fact_check` | `["Google Fact Check|https://toolbox.google.com/factcheck/explorer/search/{query};hl={lang}"]` | A post's menu (a right click on it, a long press on the phone): "Fact-check — <name>", opened in the browser. "Name\|address"; {query} — what the post says, short (its link's title, else its first sentence), {link} — the link it shares, {lang} — the interface's language. [] — no such item. |
| `card.fact_check_private` | `false` | Offer it on followers-only and direct posts too: their words then go to that service. |

## 6. Threads and following them

### `[threads]`

| Key | Default | What it does |
|---|---|---|
| `threads.complete_threads` | `true` | Whole threads. Your server knows only the replies that reached it (from people followed on your server, or addressed to you), — that's why other people's threads have holes. Open a thread — fedtail asks the author's server for the list of replies and asks your server to fetch what's missing; the thread grows by itself a couple of seconds later. These are requests to other servers without your token (they see only the IP). false — make do with your own server. Mastodon 4.5+ gathers replies itself too — then the thread grows when the server says it's done. |
| `threads.thread_from` | `"mixed"` | Where a thread's replies come from: "local" — only what your server knows; "mixed" — yours at once, and your server fetches the missing ones from the author's, the thread growing by itself; "remote" — ask the author's server first, the thread opens whole (slower). |
| `threads.thread_recheck_minutes` | `0` | An open thread (opened within thread_recheck_for_minutes) asks the server about new replies every so many minutes and grows when there are some. 0 — no, only when it opens. |
| `threads.thread_recheck_for_minutes` | `30` | For how many minutes after it opens a thread is still asked again (thread_recheck_minutes): a live discussion can be followed longer. |
| `threads.thread_followed_only` | `false` | In a thread — only the replies of people you follow and yours (and what they answer, so the tree holds together). false — every reply. |
| `threads.thread_layout` | `"tree"` | How a thread's comments stand: "tree" — each under the one it answers, branch by branch; "flat" — all in the order they came here, by their numbers (/1, /2, /3…), the newest at the bottom, no indent (who answers whom — "in reply to /12", reply_to_number). Every interface and the phone. |
| `threads.reply_to_number` | `"flat"` | Which comment a comment answers, by its number: "/34 in reply to /12" — a click on it goes to /12. "flat" — in a flat thread (thread_layout, where no branch shows it); "always" — in a tree too; "off" — never. An answer to the post itself says nothing. Every interface and the phone. |
| `threads.thread_progress` | `false` | While replies come from the author's server — "⇣ fetching replies: 3 of 12" in the thread's head, then "replies fetched: N" (for a few seconds). Every interface and the phone. |
| `threads.remember_folded` | `false` | A branch folded in a thread ("-" in the windows and the terminal, "− N" on the page and the phone) is folded the next time the thread is opened too — after a restart, and in every interface of this profile. false — a thread opens whole each time. |
| `threads.highlight_new` | `true` | Highlight of new comments in an open thread: the ones that were new when it opened stay lit — a tinted background — until the thread is closed: read on screen at once, their mark of the new would go before you looked. New is unread, or come since the thread was last open here — read meanwhile in Home or "To me" too. Those that come while it is open are lit too. false — only the mark of the new. |
| `threads.reopen_anew` | `true` | A thread opened again while its tab is still open (the windows: a card's comments, a notification, a link) is opened anew: read again from the server, lit what is new now — not what was new the first time —, standing on the post it was opened from (or its first unread, as open_at says), "you came from here" over it. false — its tab is only brought forward, as it was left. The terminal, the page and the phone open a thread anew every time. |
| `threads.open_at` | `"post"` | Where a thread opened from a card opens: "post" — at that post, "first_unread" — at the first unread comment (none — at the post). A lane of rules may decide for itself: open_at = "…" in its table ("Commented posts" — "first_unread"); the line "🔔 N new in the thread" always goes to the first new one. Every interface and the phone. |
| `threads.next_new` | `true` | "↓ To the next new one (N)" in an open thread's head: the new comment after the one on top of the screen (none after it — the first new one above). In the terminal — the N key. false — no button. Every interface and the phone. |
| `threads.comment_ids` | `"post"` | A comment's #id, as on Point: "post" — its post's and its number in the thread, #a3f/2 (the number given once, the order the comments were first seen in — it never moves; the command line takes it: `#a3f/2 text`); "own" — a #id of its own, as a post's. |
| `threads.auto` | `["posts", "comments"]` | Thread subscriptions, as on Point. The server tells you only of replies that mention you; if two people answer each other under your post, you won't know. fedtail itself rereads the threads you're subscribed to and puts what's new into "Subscriptions". Subscribe/unsubscribe — in a post's ⋯ menu or with the button in the thread's header. What to subscribe to by itself: "posts" — your own posts, "comments" — threads you comment in; and the threads of posts you "boosts", "likes", "bookmarks", "quotes", "votes" (in a poll) — news in them from then on. Each thread is asked again every interval_minutes while it lives, up to max_threads a round: likes are many, keep them off unless you mean it. |
| `threads.interval_minutes` | `5` | How often to reread a live thread, minutes; a quiet one is reread less often (an hour quiet — 3 times, a day — 12, three days — 36), and threads take at most a quarter of what the server still allows. |
| `threads.active_days` | `14` | A thread where nothing happened for this many days is not checked any more. |
| `threads.max_threads` | `30` | How many threads to check in one round (the rest — in the next). |
| `threads.leave_mutes` | `true` | Unsubscribing from a thread mutes its mentions too: replies there tag everyone in it by themselves, and the server (GoToSocial) can't mute a thread. false — leave "Subscriptions" only. |

## 7. People and profiles

### `[people]`

| Key | Default | What it does |
|---|---|---|
| `people.remote_profiles` | `true` | Profiles of people from other servers: for a person your server knows almost nothing about, fedtail reads their latest public posts straight from their server (the ActivityPub outbox) and asks your server to fetch them — how many — remote_posts. These are requests to other servers without your token (they see only the IP); servers that require signed requests simply give nothing. |
| `people.remote_people` | `true` | The follows and followers of a person from another server: your server knows only part of them. At the bottom of such a list there'll be a "more from their server" button — fedtail reads the lists straight from there (ActivityPub, without your token) and finds these people through your server. false — no button. |
| `people.remote_posts` | `20` | How many latest posts to fetch this way into a profile (at most 40). |
| `people.server_info` | `true` | What the person's server runs — in the profile, "🖥 GoToSocial 0.17" (from its nodeinfo, without your token; remembered for a week). false — don't ask. |
| `people.profile_show` | `"posts"` | What a profile shows under its header first: "posts" — posts without replies to others (as other clients do), "all" — posts and replies, "media" — only those with pictures and video. Switched right there, above the posts. |
| `people.profile_pinned` | `true` | Pinned posts — at the top of a profile, marked 📌. false — the profile simply in time order. |
| `people.profile_featured` | `true` | Featured tags and recommendations in a profile — the person's featured tags ("Often writes about: #tags") and whom they recommend (Mastodon 4.4+). false — don't ask. |
| `people.profile_pronouns` | `true` | Pronouns in a profile — where the person's server says them, as the first line of the profile's table, in your language if they wrote them in it. false — not shown. |
| `people.per_person_follow` | `true` | Boosts and languages of someone you follow — two buttons on their profile: "♻ without their boosts" (their boosts don't come to Home) and "🌐 languages" (only their posts in these languages). The server keeps it, so it works in every client. false — no buttons. |
| `people.follow_date_note` | `true` | Servers don't keep the day you followed someone. When you follow through fedtail, I write the date as the last line of your private note on the person — "[fedtail followed 2026-10-18]": it's seen from any device and in other clients (in fedtail this line is hidden and kept when the note is edited). false — I remember it here only. |
| `people.forget_unfollowed` | `true` | Someone you stop following: their posts and boosts leave Home, as they leave your server's Home — at once when you unfollow here, and within a few hours when you do it elsewhere (another client, the server's web page). false — what came stays. |
| `people.following_max` | `1000` | How many of whom you follow fedtail reads (for the mutuals and the rules' "followed"). Follow more — raise it. |
| `people.search_limit` | `20` | Search: this many results of each kind (people, posts, tags). |
| `people.home_hide` | `false` | Out of Home without unfollowing — "Not in Home" on the profile of someone you follow: their posts stay out of Home while the follow, lists and the bell stay. In this program only. |
| `people.watch_replies` | `false` | A rare one, for watching who answers an account (a bot of yours): on a profile, "Follow replies to all their posts" — their latest 10 posts' threads followed at once, and each new post's as it comes (their posts asked every round: a request each); the replies come into the lanes of followed threads (Comments, Subscriptions). Off — not even the button. |
| `people.aliases` | `false` | Your own name for a person — "My name for them…" on a profile: a name you see instead of theirs (yours only; with sync.people — on your other devices too). |
| `people.nick_colors` | `false` | Your own colour for a person's name — "Name colour…" on a profile: their name on cards in your colour (a name from the list or #rrggbb; yours only; with sync.people — on your other devices too). |

## 8. Pictures and video

### `[media]`

| Key | Default | What it does |
|---|---|---|
| `media.image_height` | `360` | The height of a single picture in a lane, pixels (several pictures — smaller tiles). |
| `media.media_grid` | `"natural"` | Several pictures in a post: "natural" — each whole, its own shape; "square" — an even grid of squares cut around the focus point the author set (if they did; otherwise — around the centre). A single picture is never cut. |
| `media.alt_text` | `"tooltip"` | A picture's description (alt text, the author writes it for those who can't see): "tooltip" — on mouse hover; "caption" — also as a caption under the pictures. |
| `media.image_viewer` | `"internal"` | A click on a picture: "internal" — its own viewer (← → to flip, Esc to close), "browser" — open in the browser. |
| `media.video_player` | `"internal"` | Video and audio: "internal" — right in the window (a video — over the window: Space — pause, ← → — seek, M — sound, O — to the browser, Esc — close; audio — a player in the card), "browser" — open in the browser. Needs QtMultimedia (Debian: python3-pyside6.qtmultimedia python3-pyside6.qtmultimediawidgets); without it — the browser. |
| `media.links_in_player` | `true` | A link in a post's text to a video or sound file (…/clip.mp4, …/song.mp3 — a server that didn't take a big attachment leaves its link so): true — into the same player as an attachment (the terminal: mpv); false — the browser. |
| `media.far_mark` | `true` | A mark under an attachment that your server did not fetch (GoToSocial leaves a note "not downloaded" when a file is too big): "it plays from the author's server". |
| `media.video_decode` | `"software"` | What decodes video: "software" — the processor (videos in the fediverse are small, it copes easily), "hardware" — the graphics card, as Qt decides. On some cards (NVIDIA: "CUDA_ERROR_INVALID_VALUE", "more than 32 decode surfaces" in the log) hardware decoding won't start, and the video stutters, stalls or stays black. The QT_FFMPEG_DECODING_HW_DEVICE_TYPES variable set by hand beats this flag. |
| `media.gifv` | `"play"` | Mastodon's gifs (short silent videos): "play" — loop right in the card while it's on screen (at most three at once), "click" — a still frame, a click plays it over the window. |
| `media.gifv_max` | `3` | Gifvs playing at once (the Qt window): how many loop in cards at once, the rest show a still. A slow machine — 1. |
| `media.gifv_fps` | `12` | A gifv's frames a second (the Qt window): a gifv in a card draws at most this many (smoother — more, the load too). |
| `media.image_upscale` | `2` | How many times the viewer may enlarge a small picture so that it fills the window (1 — never enlarge). |
| `media.save_dir` | `""` | Where to save pictures (S in the viewer, a right click on a picture in a lane). "" — the desktop's Downloads folder (~/Downloads, or as set in KDE). |
| `media.image_search` | `["Google Lens|https://lens.google.com/uploadbyurl?url={image}", "Yandex|https://yandex.ru/images/search?rpt=imageview&url={image}", "TinEye|https://tineye.com/search?url={image}", "Bing|https://www.bing.com/images/search?view=detailv2&iss=sbi&q=imgurl:{image}"]` | A right click on a picture (a long press on the phone; f on the terminal's picture screen): "Search for it — <name>" for each, opened in the browser. "Name\|address"; {image} — the picture's address (a video's still frame). [] — no such items. |
| `media.prefetch` | `"previews"` | Fetch the pictures of new posts ahead, as soon as the posts have come — open a lane and they're on disk already. "previews" — previews (of videos too), avatars and link pictures; "all" — also the original pictures, the videos themselves and gifs (videos — one at a time, by a worker of their own, at most 300 MB each; much more traffic and disk space); "off" — only when the post is on screen. It stops while the server has little left to give out (GoToSocial: 300 files in 5 minutes). |
| `media.inline_images` | `["friendica", "hubzilla", "akkoma"]` | Pictures where the author put them: Friendica, Hubzilla and Akkoma let an author place pictures between paragraphs, but a Mastodon-like server (Mastodon, GoToSocial) gives the post with its pictures taken out of the text, in a grid at the end. For a post with pictures from a server named here (the software as its nodeinfo says it, lower case) the post's object is asked from the author's server, without your token, once, and the pictures are shown in the text as the author wrote it. Only posts with pictures from those servers are asked. [] — never (no request goes to anyone). |
| `media.image_cache_mb` | `64` | How much memory, MB, to keep for pictures already fetched and decoded (the oldest are thrown out first; the cache stays on disk, rereading from there is instant). |
| `media.image_decode` | `"box"` | Pictures in a lane are decoded in memory to the size of their frame (minding the screen's density): "box" — several times less memory and work for the processor; "full" — as before, up to 1200 pixels on the longer side (sharper if you stretch the window later). |
| `media.image_disk_mb` | `1000` | How much disk space, MB, to keep for fetched pictures: over that, out go the ones not opened the longest (at start and along the way). 0 — don't clean. |
| `media.video_disk_mb` | `10000` | The same for videos, gifs and sound — they have their own folder and their own limit, MB (a clip or two is a gigabyte already). A video opened once stays on disk and plays at once the next time. 0 — don't keep videos on disk. |
| `media.video_via` | `"auto"` | Where a video, a gif or a sound plays from: "auto" — straight from the server, but through a proxy (net.proxy, or the system's) its copy is fetched to disk first and played from there: the player (FFmpeg) can't go through a SOCKS proxy and waited for the server directly; "server" — always straight from it; "disk" — always the copy on disk first. |
| `media.video_max_mb` | `300` | The most one video or sound file may be, in megabytes, to be fetched and played here; a bigger one is refused (open it in the browser). |
| `media.unload_hidden_minutes` | `10` | A lane not opened for this many minutes lets its cards go from memory: a client open for days otherwise holds hundreds of cards with all their pictures (over a gigabyte). Open it again — it's drawn anew, from the first unread (that's quick). The lane open right now is never unloaded. 0 — keep everything. |
| `media.keep_hidden_lanes` | `3` | How many lanes out of sight keep their cards for coming back at once, besides the one in front: the ones opened last. One opened before them lets its cards go the moment another lane comes to the front (a lane drawn is some 15–20 MB with its pictures; reading through a dozen held half a gigabyte). Opened again — drawn anew, at the first unread. 0 — only unload_hidden_minutes decides. |

## 9. Writing posts

### `[post]`

| Key | Default | What it does |
|---|---|---|
| `post.default_visibility` | `"private"` | A new post's visibility: "public", "unlisted", "private" (followers), "direct"; "server" — as set in the settings on the server (in its web interface). |
| `post.send_timeout` | `90` | How many seconds to wait for the server's answer when sending a post. A slow server may take longer than the usual 30 seconds to make a post; no answer in time — fedtail looks itself whether the post appeared before saying "not sent" (so that a retry doesn't make a double). |
| `post.reply_never_wider` | `true` | A reply is never more public than the original post. |
| `post.drafts_autosave` | `true` | Drafts are saved as you type and survive closing the window. |
| `post.autosave_ms` | `700` | How many milliseconds after the last key the draft is kept (drafts_autosave). |
| `post.cw_field` | `false` | The "content warning / title under the cut" (CW) field is open at once. false — it hides behind the "⚠ Warning" button. |
| `post.reply_warning` | `"copy"` | A reply starts with the warning (CW) of the post it answers, as Mastodon's own page does: "copy". "none" — a reply starts with no warning (a whole talk under one, the first post's topic, kept going whether it fits or not). |
| `post.reply_mentions` | `"cc"` | Whom a reply mentions. Say you answer Bob's post, which also mentions Ann and Cy:<br>"author" — only the one you answer: "@bob \|"<br>"all" — all of them in front, as Mastodon's own page does: "@bob @ann @cy \|"<br>"cc" — (the default) Bob in front, the rest as a copy on a line of its own after your words, the cursor stays after "@bob ": "@bob \|" + blank line + "@ann @cy". The same people as "all" are mentioned, so the thread stays compatible with Mastodon and the other clients; only their place differs.<br>"none" — nobody: "\|" (the reply still goes in reply to that post) Never yourself, no one twice. A private message ("direct": the post or your reply) never drops anyone out: "author" and "none" act as "all" there, since its mentions are the people who can read it ("cc" keeps its layout; everyone is still mentioned). |
| `post.camelcase_hint` | `true` | A hint under the text if a hashtag is written in one case (#georgianews): screen readers read #GeorgiaNews word by word. false — no hint. |
| `post.plain_posts` | `true` | The command line at the bottom (Ctrl+L), as on Point: #a3f — open, #a3f text — reply, S/U #a3f — subscribe to a thread, S/U @nick — follow a person, ! — boost, ~ — bookmark, D — delete your own, @nick — profile, ? — help. Plain text without a command — a new post (false — commands only, no accidental posts). |
| `post.language` | `""` | The language of new posts (an ISO 639 code: "ru", "en", "ka"…), servers and clients filter and translate by it. "" — don't say, the server takes the language from the account's settings. The post window can change it for one post. |
| `post.languages` | `["ru", "en", "ka", "uk"]` | The languages in the post window's list (on top — "as in the settings"). Any other — write it here as an ISO 639 code ("eo", "es", "cv", "jbo", "tok"…) or pick "Another language…" in the post window: one added there stays on the list from then on. |
| `post.spellcheck` | `true` | Spell checking in the post window: words with mistakes underlined, a right click — the suggestions and "Add to dictionary" (your own one — spelling.txt in the config folder). The dictionaries are the system's, through Enchant (Hunspell, Aspell…); none — no checking, the rest as it was. |
| `post.spell_languages` | `[]` | Which languages to check in: [] — the post's language, the interface's and English (a word is fine if any of the dictionaries knows it). Or your own: ["ru", "en", "uk"]. |
| `post.complete_mentions` | `true` | Typing @ar — suggest people: first those seen most in the lanes, then those the server finds. false — no suggestions. |
| `post.complete_tags` | `true` | Typing #ge — suggest tags: first those you follow, then the most frequent in the lanes. |
| `post.complete_emoji` | `true` | Emoji suggestions as you type: typing :co suggests the server's emoji (:cookie: and the like), Tab or Enter puts it in. false — no suggestions. |
| `post.emoji_standard` | `true` | Standard Unicode emoji beside the server's: the "Standard" tab of the editor's emoji picker, and :smile, :heart, :+1 suggest 😄 ❤️ 👍 as you type (the short names of GitHub and Slack, and Unicode's English names: :winking). false — the server's only. |
| `post.report_forward` | `true` | A report to the moderators about a person from another server: the "forward to their server too" tick is on at once (they won't learn who reported). false — off by default. |
| `post.quote_policy` | `""` | Who may quote your new posts (Mastodon 4.5+): "public" — everyone, "followers" — followers, "nobody" — nobody; "" — as in the account's settings on the server. |
| `post.quote_action` | `true` | "Quote" in the ⋯ menu of a post its author allowed to quote (Mastodon 4.5+). |
| `post.quote_link` | `true` | "Quote as a link" in the ⋯ menu of a public post that can't be quoted — the author didn't allow it, or a server without quotes (GoToSocial, Mastodon before 4.5): a new post with the post's address and your words under it (readers open it by the link). |
| `post.quote_prefix` | `"> "` | "Reply with quote" in a post's ⋯ menu and "Quote in reply" on selected text: the reply gets a quote, every line starting with this (a Markdown quote). With the reply already open, the quote goes where the cursor is: select a sentence, quote, answer, select the next one… "" — no such items. |
| `post.invite` | `true` | "Call into the thread…" in a post's ⋯ menu: a reply to it with only "@" in it so far and the people list open — the one named gets a notification and sees the thread at home. The thread's other participants aren't mentioned (they aren't bothered). The same on the command line: #a3f @whom text. |
| `post.who_can_reply` | `""` | Who may reply to your new posts — GoToSocial only (interaction policy):<br>"" — as in the account's settings; "everyone" — everyone; "followers" — followers and<br>the mentioned; "following" — those you follow, and the mentioned; "mentioned" — only<br>the mentioned; "me" — only you. This isn't sent to other servers. |
| `post.who_can_boost` | `""` | Who may boost your new posts (GoToSocial) — the choices are the same as for who_can_reply. |
| `post.who_can_like` | `""` | Who may like your new posts (GoToSocial) — the choices are the same as for who_can_reply. |
| `post.schedule` | `true` | The "⏰ Later" button in the post window: send at a set time (the post waits on the server, even if fedtail is closed). The list of waiting ones — the ≡ menu → "Scheduled". false — no button. |
| `post.alt_reminder` | `true` | A picture without a description — before sending, ask: "Describe" or "Send as is". false — don't ask. |
| `post.redraft` | `true` | "Delete and redraft" in the ⋯ menu of your own post: the post is deleted, and its text (as you typed it), CW, visibility, language and what it answered open as a new draft. Pictures don't come back — the server deletes them with the post. false — no item. |
| `post.bookmark_folders` | `true` | "Into a bookmark folder…" in a post's ⋯ menu, where the server has folders (Pleroma, Akkoma): the folders to choose from, or a new one. A lane of one folder: a lane whose source is "bookmarks:<the folder's id>". false — no item. |
| `post.resize_images` | `true` | A picture bigger than the server takes (it says itself how big) — before the upload shrink a copy instead of being refused: under its pixel limit, as JPEG (with transparency — PNG) — under its byte limit. Your file isn't touched. false — send as is. |
| `post.photo_format` | `"webp"` | Pictures made lighter before the upload — a photo off a phone or a camera weighs megabytes the server stores and every reader downloads. Each kind of picture by its own settings: photo_* — JPEG, HEIC, AVIF, TIFF; png_* — PNG and BMP (screenshots, drawings).<br>*_format: what the copy is made as —<br>"webp" — WebP (the lightest; the slowest, smallest encoding where the library has one); where the server doesn't say it takes WebP, or this interface can't write it (GTK without webp-pixbuf-loader) — JPEG<br>"jpeg" — JPEG (a picture with transparency — PNG: JPEG would make it black)<br>"png" — PNG, without loss (quality not used)<br>"" — not made anew: goes as it is, unless it's longer than *_max_side or bigger than the server takes (resize_images)<br>*_quality: 1–100 (80 — hard to tell from the original by eye, several times lighter)<br>*_max_side: the longest side at most this, pixels (2560 — sharp on a big screen when opened); 0 — any The copy is made anew from the pixels: the photo's metadata (EXIF — where and when it was taken, the camera) doesn't go, and it stands as it was held. Your file isn't touched. GIF and WebP go as they are (they may move: an animation is never flattened), video and sound too (no converter for them here). |
| `post.photo_quality` | `80` |  |
| `post.photo_max_side` | `2560` |  |
| `post.png_format` | `"webp"` |  |
| `post.png_quality` | `80` |  |
| `post.png_max_side` | `2560` |  |
| `post.picture_choice` | `true` | One post's pictures otherwise — the editor's "Pictures:": not as said above (the presets below, or one's own). false — no chooser: every post's pictures as the settings say. |
| `post.picture_presets` | `["full = png 100 0", "light = jpeg 40 1024", "small = jpeg 70 480", "original = original"]` | Presets of the editor's "Pictures:" — one post's pictures otherwise than the above, the settings untouched: a preset, or one's own typed there ("jpeg 70 480"). A line: "name = format quality side" — format "webp", "jpeg", "png" or "original" (the file as it is, its EXIF kept: made smaller only if the server won't take it), quality 1–100, the longest side in pixels (0 — any). fedtail's own names are said in the interface's language: full (whole, without loss: a long screenshot readable), light (crushed: traffic saved), small (480), original (as it is: the EXIF as proof); any other name is shown as written. [] — no presets, one's own only. |
| `post.picture_editor` | `true` | "Edit the picture…" next to an attached picture's description: crop, turn, lighter or more contrast, a rectangle, an oval, a line, an arrow, a pencil, words over it — a copy goes, your file isn't touched (the windows, the page, the phone; needs Pillow). false — no editor. |
| `post.picture_edit_button` | `true` | Where "Edit the picture…" stands: true — a button by the attached picture (in the Qt and GTK windows also in the menu of a right click on it); false — no button: in the Qt and GTK windows it stays inside the description's window, opened by a double click on the picture; on the page and the phone, which have no such window, the picture is then not editable. |
| `post.check_media_types` | `true` | A file the server won't take (it says itself which types it takes: usually pictures, video, sound) — said at once, before the upload: "the server doesn't take book.pdf (it takes: pictures, video, sound)", not a "422" after the wait. false — send as is, the server decides. |
| `post.focus_point` | `true` | A double click on a picture in a post — its description and the focus point: click the picture where the main thing is, and the preview (where it's cut) shows exactly that. false — the description only. |
| `post.chain` | `true` | A thread as a chain: a line of nothing but "---" splits the text into posts — they go at once, each a reply to the one before (pictures and the poll go with the first). The character counter counts each part on its own. false — "---" stays plain text (a horizontal rule in Markdown). |
| `post.preview` | `true` | The "👁 Preview" button in the post panel: how it will look — the Markdown already rendered (if the server understands it), the CW, visibility, each part of a chain; and from there "Send". false — no button. |
| `post.editor_parts` | `["attach", "emoji", "poll", "cw", "visibility", "language", "title", "more", "hints"]` | The editor's own controls. A word left out is gone from the editor (the keys, Esc, a file dropped or pasted into the text and ":name:" completion still work); [] — the text and Send alone. The main menu is not here: it never goes.<br>"attach" — 📎, attach a file<br>"emoji" — ☺, the emoji picker<br>"poll" — 📊, a poll<br>"cw" — ⚠, the content warning (its field from the start: `cw_field`)<br>"visibility" — who sees the post (gone: it goes as `default_visibility`; a reply is<br>never more public than the post it answers)<br>"language" — the post's language (gone: `language`, or the server's guess)<br>"title" — the strip over the inline editor (⤡ size, the title, ✕); Esc still closes<br>"more" — the ⋯ button: a new draft, the drafts, discard, close<br>"hints" — the general tips under the text (not the warnings: a text over the limit,<br>a private answer bringing someone new in, the chain's parts) |
| `post.char_counter` | `"always"` | The count of characters by the text. Over the server's limit it is told anyway (a line of its own when the number is off), and the server refuses such a post as before.<br>"always" — always: 120 / 500<br>"near" — from 80 % of the limit, and when the text splits into a chain's parts<br>"off" — never |
| `post.format_bar` | `"left"` | The formatting buttons by the text (B, I, S, code, link, quote, list): they put the Markdown marks around the selection, pressed again — take them off; Ctrl+B, Ctrl+I, Ctrl+K. Where they stand: "left", "right" (a column beside the text; when the column doesn't fit the text's height, what is put into the post — a file, an emoji, a poll, a warning — moves to a column on the other side of the text), "top", "bottom" (a row over or under the text), or "off" — no formatting buttons (the ones that put things in stay, as a row over the text). Shown only when the server understands Markdown (post.markdown): elsewhere the marks would come out as they are. |
| `post.lang_check` | `false` | Check the post's language: when the text is plainly in another language than the one the post is marked with, ask before sending — mark it that one, send as is, or go back to the text. Readers who filter the post's language out won't see it. langdetect is needed for Latin and Cyrillic; short texts aren't checked. |
| `post.link_quote` | `false` | A post's link at the end of the text becomes a quote of that post (when its author lets it be quoted), and the link leaves the text. |
| `post.send_in_background` | `false` | The editor closes as soon as you press Send, and the post (pictures and videos too) goes in the background. If it fails, you're told; the draft stays. |
| `post.scheduled_to_draft` | `false` | In "Scheduled", each post gets "To the editor": taken off the schedule and opened in the editor, to fix and send again. |
| `post.drafts_place` | `true` | "Drafts" in the ≡ menu: every kept draft — new posts (the editor's "New draft" sets one aside and starts a clean one), replies, quotes — to open or delete. false: only while something is set aside there (it could be reached nowhere else). |
| `post.markdown` | `"auto"` | Whether the server understands Markdown: "auto" (ask the server), "on", "off". GoToSocial / Akkoma do, vanilla Mastodon doesn't. |
| `post.compose` | `"inline"` | Where to write a post: "inline" — a panel inside the main window (the keyboard layout isn't reset: KDE keeps it per window, and a new window may open with another one); "window" — a window of its own, as before. |
| `post.compose_size` | `0` | The size of the post panel — in percent of the main window (and following it when the window changes size): 50, 80, 100… 0 — as before, at most 820 × 540. The ⤡ button in the panel switches between normal and big (90 %) and remembers the choice. |

## 10. Notifications and sounds

### `[notify]`

| Key | Default | What it does |
|---|---|---|
| `notify.enabled` | `true` | Desktop pop-up notifications. |
| `notify.lanes` | `["marked"]` | What to notify about. home is quiet by default (everything comes there), lists too. Lane names — the same as on the left (a lane's word is in its tooltip too):<br>federated — Federated home — Home local — Local<br>bots — Bots my_posts — My posts direct — Direct<br>mentions — Mentions replies — Replies to me subs — Subscriptions<br>bookmarks — Bookmarks my_likes — My likes activity — Activity<br>requests — Follow requests to_me — To me important — Important people<br>unsorted — Unsorted (shown while not empty)<br>"lists" — all lists at once; one list — by its title (or id): "list:Friends".<br>"all" — every lane at once (only in the first of the pair; take the rest away in except).<br>"marked" — the lanes whose rules mark themselves for it (marks = ["notify"] in a<br>lane's table; the sets mark Direct, To me, Replies, Mentions, Subscriptions, Comments,<br>Important people, Activity, Follow requests).<br>"custom:<name>" — a lane of your own ([[lanes.custom]]). For example: ["replies", "mentions", "list:Friends"] or ["all"] + except = ["home", "bots"]. |
| `notify.except` | `[]` | What never to notify about, even if it's in lanes (say, with lanes = ["all"]): the same names — "bots", "federated", "lists", "list:News"… |
| `notify.privacy` | `"full"` | What to show in a notification:<br>"full" — who wrote what;<br>"sender" — only who, without the text (fine to read with others around);<br>"count" — only how many, without names and text. |
| `notify.max_lines` | `3` | How many posts one notification lists; the rest — "and N more". |
| `notify.seconds` | `0` | How many seconds a notification stays on screen. 0 — as long as the desktop keeps it (in the tray — 8 s). The GTK window and the browser decide themselves. |
| `notify.when_focused` | `false` | Notify about the lane open in front of your eyes too (by default it keeps quiet about it; about the other lanes notifications come even when the fedtail window is active). |
| `notify.backend` | `"auto"` | How to show them: "auto" (KDE notifications if there's notify-send, otherwise through the tray), "desktop" — notify-send only, "tray" — through the tray only. |
| `notify.filtered` | `"remind"` | Filtered notifications (Mastodon 4.3+: the server holds back mentions from strangers, new accounts and the like until you allow them): ≡ → "For the tender and sensitive" → "Filtered notifications…" — who waits, "Let in" / "Dismiss", and what exactly to filter. "remind" — so, and at start a line at the bottom if someone waits; "menu" — in the menu only; "off" — neither. |
| `notify.announcements` | `"banner"` | Server announcements (from its admins: updates, rules, maintenance): "banner" — a strip over the lane until you press "Got it" (the server remembers that for other clients too); "off" — don't show. |

### `[sound]`

| Key | Default | What it does |
|---|---|---|
| `sound.enabled` | `"auto"` | Sounds. The sound scheme is a part of the theme, like the pictures: the messenger themes (qip-*, mra-*, psi) bring their own set, system plays the desktop's sounds (the KDE/GNOME sound theme), terminal and bnw the terminal's beep, the rest what they inherit. One program plays them all: pw-play, paplay or aplay (Linux), afplay (macOS), Windows itself; none of them — silence. "auto" — sounds in development versions (X.Y.Z.devN — git between releases), none in releases and the builds made from them; "on" — always; "off" — never. |
| `sound.lanes` | `["marked"]` | Chime about news in these lanes (names as in notify.lanes; "marked" — the lanes whose rules mark themselves for it: marks = ["sound"]). Each lane has its sound:<br>direct → "private", replies → "reply", mentions → "mention", subs → "in a thread",<br>requests → "request", activity → "activity", every other lane → "message". |
| `sound.except` | `[]` | Never chime about these, even if lanes names them. |
| `sound.online` | `true` | The "online" sound — when fedtail has connected to the server. |
| `sound.sent` | `true` | The "sent" sound — when a post has gone out. |
| `sound.when_focused` | `true` | Chime while the fedtail window is active too (notifications keep quiet then — sounds don't). |
| `sound.scheme` | `"theme"` | The sound scheme: "theme" — the theme's; a theme's name ("qip-retro", "mra", "psi") — its sounds whatever the look; "none" — no sounds (the same as enabled = "off"). |
| `sound.volume` | `80` | Volume, 0 to 100 — where the player can (pw-play, paplay, afplay, the browser). |
| `sound.player` | `"auto"` | What plays them: "auto" — the first found of those above; or a command of yours, {file} being the file's path: "mpv --no-video {file}". |
| `sound.min_gap_seconds` | `3` | No more than one sound in this many seconds (a batch of news chimes once — the weightiest). |

## 11. Activity

### `[activity]`

| Key | Default | What it does |
|---|---|---|
| `activity.types` | `["favourite", "reblog", "follow"]` | What to show in "Activity" (and in notifications about it):<br>"favourite" — liked, "reblog" — boosted, "follow" — followed,<br>"poll" — a poll ended, "update" — a post you boosted was edited,<br>"status" — a new post of a person whose posts you turned the bell on for. ["all"] — everything listed (and whatever new versions add). |
| `activity.approvals` | `true` | Replies, likes and boosts waiting for your approval (GoToSocial: who may reply, like and boost is set in the post settings). They come here too, with the buttons "Approve" and "Reject". false — don't show (approve on the server's site then). |
| `activity.requests` | `true` | Follow requests here too, on top, with "Approve" / "Reject" — so the "Follow requests" lane isn't needed (it stays for whoever wants it, in lanes.enabled: then they're there, not here). false — only in that lane. |
| `activity.my_follows` | `true` | Whom you followed — here or in another client (seen in whom you follow) — as a row of its own: what you did, beside what others did. Not news: no number for it. A lane of rules takes it as event = "i_followed". |
| `activity.names_shown` | `3` | How many names an Activity row says ("A, B, C and 12 more liked"); the rest — a number. |
| `activity.unfollows` | `true` | Who stopped following you: no server says it, so fedtail compares the whole list of your followers every unfollows_minutes; one gone from two lists in a row, and still not following when asked — a row "stopped following you" (an account its server no longer has — "gone"). Not a word unless the list came whole; the ones you removed or blocked yourself aren't news; more than unfollows_mass of one server at once — one row: that server is lost, not them. Over unfollows_max followers it doesn't look (a page is 80 of them). A lane of rules takes them as event = "unfollow" ("unfollowed_back": one you follow too), "gone", "lost". The same list answers a lane's author = "follower", "not_follower", "mutual", "new_follower": for such a lane it's taken with unfollows = false too (without the rows); till it has come once — over unfollows_max it never does — nobody is either. |
| `activity.unfollows_minutes` | `60` |  |
| `activity.unfollows_max` | `5000` |  |
| `activity.unfollows_mass` | `10` |  |
| `activity.unlikes` | `false` | Likes taken back: who liked your posts of the last unlikes_days days (unlikes_posts of them at most) asked again every unfollows_minutes — someone gone from it is a row "took the like back". A request a post each time: off by default. |
| `activity.unlikes_days` | `3` |  |
| `activity.unlikes_posts` | `20` |  |
| `activity.server_notices` | `true` | The server's own notices (Mastodon 4.3+): your server (or another) blocked another one — and your follows and followers from there were cut, how many and why; a warning from the moderators. They come here too. false — don't show. |
| `activity.admin` | `true` | For a moderator: someone signed up on the server, someone sent a report — the server gives these only to those it lets moderate; to everyone else nothing comes. They stand under "Other" in Activity. false — don't ask for them. |
| `activity.server_groups` | `true` | The server's own groups of notifications (Mastodon 4.3+): 300 likes of one post come as one group with its count — one request instead of eight pages, one row "and 297 more"; × dismisses the whole group on the server. Where the server can't (GoToSocial, older Mastodon), fedtail groups them itself. false — always itself. |

## 12. Several accounts

### `[accounts]`

| Key | Default | What it does |
|---|---|---|
| `accounts.merge` | `[]` | All accounts in one window: lanes of the same name merge (both accounts' "Home" is one), posts of other accounts are marked "→ @nick" — a reply, a like and a boost go from the account that received the post. The other accounts' lists are lanes of their own. ["all"] — every account, ["work"] — only these profiles, [] — as chosen in the accounts menu ("All accounts in one window"). |
| `accounts.switch_closes` | `true` | Accounts are profiles (--profile name): each with its own config, theme and window. A right click on the avatar (or ≡ → "Account and server") — the list, pick one and it opens. true — this window closes then; false — both stay. |
| `accounts.account_colors` | `true` | The colour of the "→ @nick" mark in the shared window: on posts of other accounts it is coloured: each account has its own colour, always the same. false — no colour. |
| `accounts.act_as` | `true` | In the shared window a post's ⋯ menu has "From another account": a like, a boost or a reply not as the account that received the post. fedtail finds the post by its address through that account's server and does it from there. false — no such item. |

## 13. Sync

### `[sync]`

| Key | Default | What it does |
|---|---|---|
| `sync.url` | `""` | Read marks, thread subscriptions and the order of your own lanes the same on all your devices (a desktop, a laptop, a phone). Sync is a service of its own, apart from your fediverse server: without an address below there is simply no sync (the status bar and About say so). What travels is sealed with a key only your devices have: whatever stores it sees no posts and no read marks. How to set it up: docs/en/sync.md; in short — the address here (and, with a server, `fedtail sync invite CODE` on the first device), then `fedtail sync first` on the first device, `fedtail sync key` there and `fedtail sync join` on the others. url — the fedtail-sync server's address, as its admin gave it (say, "https://sync.example.org"). Empty — no sync server. No login: the journal is the key's; the first device makes it with the invite code the admin gave (kept in the data folder, not here). |
| `sync.folder` | `""` | Or, instead of a server, a folder every device sees: a NAS share, a Syncthing folder (~ is your home folder). One of the three: url, folder or webdav. |
| `sync.webdav` | `""` | Or a WebDAV folder, spoken to directly — nothing to mount: Nextcloud, ownCloud, a NAS (say, "https://cloud.example.org/remote.php/dav/files/me/fedtail"; made if it isn't there). The user here; the password is asked once (≡ → Sync → Login, or `fedtail sync login`) and kept in the profile's data folder, readable by you only — never in this file. With Nextcloud, better an app password. |
| `sync.webdav_user` | `""` |  |
| `sync.interval_seconds` | `60` | How often to send and fetch, seconds (at least 15). A mark goes out a few seconds after it was made anyway. |
| `sync.net_quiet_minutes` | `15` | No network for sync (a phone in a lift, a tunnel): said only once it lasts this many minutes in a row — the sync place shows it at once; 0 — said at once, each time. |
| `sync.device_name` | `""` | This device's name for the others ("Linux · desk", "Android · Pixel 7"). Empty — the system and the machine's name (a phone: its model); two of one name get a bit of their ids after it. It travels sealed, as everything else. |
| `sync.read` | `true` | What travels — a switch for each; off keeps it on this device only. Read marks you made (not the first run's "everything read", not older history). |
| `sync.threads` | `true` | Threads you followed, left or muted by hand. |
| `sync.lanes` | `true` | Your lanes as you arranged them: the order of lists (servers keep none) and the tag lanes you saved. |
| `sync.drafts` | `true` | Drafts: begun on one device, finished on another; sent or emptied — gone everywhere. Text, content warning, poll, who sees it; pictures are files of each computer and stay where they were added. |
| `sync.activity` | `true` | Notifications you dismissed from Activity: gone on every device. |
| `sync.tiles` | `true` | Which lanes the phone pins as tiles. |
| `sync.lane_rules` | `true` | The lanes themselves: the set (lanes.preset), which lanes in what order (lanes.enabled), your own lanes ([[lanes.custom]]), lanes.posts_only, lanes.section_order. A device that gets them writes them into its config.toml. They go out when they change here (by hand or in the lane editor); a device that has just started sends nothing of its own. |
| `sync.people` | `true` | Your own names and colours for people (people.aliases, people.nick_colors) and those taken out of Home (people.home_hide). |
| `sync.nostr_key` | `true` | A Nostr account's key under a password of its own (NIP-49, "ncryptsec"), once you put it there (the sync page, or `fedtail sync nostr-keep`): another device takes it back with that password. Neither the store nor the sync key can open it. |
| `sync.sync_markers` | `true` | The reading place shared with other clients (Mastodon markers): read Home or mentions to the end on the phone — here it's read too, and the other way round. Works with Mastodon, GoToSocial, Akkoma. false — read marks live here only. |
| `sync.mentions_by_marker` | `false` | The notifications' place another client (Tusky, the server's web) moved marks mentions and replies read here too. false — only Home's place is taken from others: a glance at the notifications there isn't reading the answers, and they stayed unread nowhere (31.10). fedtail's own place still goes to the server either way. |

## 14. The server

### `[server]`

| Key | Default | What it does |
|---|---|---|
| `server.interval_seconds` | `90` | How often to ask the server for what's new, seconds (at least 30). |
| `server.stream` | `"auto"` | The server's live stream: something new came — poll at once, not after interval_seconds. "auto" — if the server offers it (GoToSocial, Mastodon, Akkoma); "off" — polling only. The stream only wakes the poll, so if it drops (a laptop asleep, a proxy) nothing is lost. |
| `server.stream_gap_seconds` | `10` | The live stream wakes a poll as soon as something comes — but not more often than every this many seconds: on a busy server events come many times a minute, and every poll is a dozen requests and a bit of processor. Whatever comes in these seconds comes with one poll. "Refresh" isn't made to wait. 0 — at once on every event. |
| `server.slow_minutes` | `0` | Slow mode: the news piles up and comes once every this many minutes — in one batch, with its counts, notifications and sound; between batches nothing stirs to get in the way of work. The live stream wakes no poll meanwhile; Refresh asks at once. 0 — off (news comes as it arrives). Also on the go: ≡ → "Slow mode…" (with "notify at most every…" for each lane there). |
| `server.announcements_minutes` | `30` | How often fedtail asks the server about its announcements again (for every interface at once). 0 — only at the start. |
| `server.proxy` | `""` | A proxy for the whole of fedtail — the API, pictures, the live stream, sync, the login: "http://host:port", "socks5h://host:port" (also socks5, socks4, socks4a: SOCKS needs the PySocks package; the live stream doesn't go through SOCKS, polling does). A user and password — "http://user:pass@host:port". "" — as the system says (HTTPS_PROXY and the like). |
| `server.proxy_at_login` | `false` | A "Proxy" field in the login window: set it before the first request to the server (when the server can't be reached without it). What you type is written here, in proxy. |
| `server.signup_url` | `"https://joinmastodon.org/servers"` | "No account?" under the login window's server field, with a link to this page of servers to sign up at (an account is made on a server, not in fedtail). "" — not said. |
| `server.retry_seconds` | `20` | A connect that failed — the server slow to answer, no network — is said and tried again after so many seconds (5 at least). |
| `server.idle_seconds` | `30` | A connection to a server that sat idle longer than this many seconds isn't used again: a new one is made (and keepalive probes go on the open ones from that age). A router or a proxy may drop an idle connection silently, and a request sent on it waits to its timeout ("Sending…" for a minute and a half). 0 — reused as long as it lasts. |
| `server.error_repeat_minutes` | `10` | The same error (a server down, a bad answer) is shown and logged once, and again only when it changes or after this many minutes of it. 0 — every time, as it happens. |

### `[updates]`

| Key | Default | What it does |
|---|---|---|
| `updates.check` | `true` | Check for a new version: at start and then once a day fedtail asks the project's website whether a newer version is out; if so, Activity says it ("FedTail 0.22.4 — a new version is out"), its name leading to the release's page, and About too. What goes there: this version, the interface and the system, nothing else — no account, no token, no id. false — never asks by itself (About's "Check now" still works). |
| `updates.url` | `"https://fedtail.dmesg.online/update"` | Where to ask (the answer: {"version": "X.Y.Z"}). |
| `updates.every_hours` | `24` | How often, hours. |

### `[backup]`

| Key | Default | What it does |
|---|---|---|
| `backup.dir` | `""` | Back up the account's lists into a folder of this machine — from the server: whom you follow, your followers, mutes, blocks, blocked servers, bookmarks, lists with their people (CSV in Mastodon's own export formats — Settings → Import and export on any Mastodon server takes them back) and the followed hashtags and filters (JSON). By hand: ≡ → "Back up my lists…" or `fedtail --backup [FOLDER]`. Each run makes one dated folder. Where the dated folders go; "" — the profile's data folder, backups/. |
| `backup.days` | `0` | By itself once in so many days (0 — by hand only). |
| `backup.keep` | `10` | How many of its own dated folders stay (older ones of this account are removed after a new one is made; folders of anything else never); 0 — keep all. |
| `backup.pause_ms` | `500` | A pause between the server's pages and files, milliseconds: a big list is read gently. |

## 15. Server software

### `[servers]`

| Key | Default | What it does |
|---|---|---|
| `servers.dislike_button` | `true` | What one kind of server has and Mastodon hasn't. Each is offered only where your server has it (it says so, or the first "no such thing here" tells); here each can be switched off. The 👎 button by the 👍 (Friendica; Nostr: a reaction "-"): on posts that can take a dislike — from Friendica, Hubzilla, Nostr — and "Dislike" in the ⋯ menu. false — none. |
| `servers.dislike_count` | `true` | The number of dislikes (Friendica, Nostr): by a post's 👎 and in "Who disliked it (N)" of the ⋯ menu. false — the number is not shown. |
| `servers.post_title` | `true` | The editor's "Title" field (Friendica; on Nostr a post with a title is an article): a post's own heading, shown above the text. false — no field. |
| `servers.circles` | `true` | Circles in "who sees it" (Friendica): a post only for the people of one of your circles, in the editor (Friendica's circles are its lists). Nostr's are the places you belong to: a post into a community, a group or a public chat. false — none. |
| `servers.antennas` | `true` | Antennas among the lists: a lane gathering people, servers, tags and words, as Fedibird's, a lane each; people go in and out of one as of a list. Their people are not taken out of other lanes (lists.hide_members). false — no antennas. |
| `servers.thread_follow` | `true` | Follow threads on the server too: a thread you follow here is followed there, and its new posts come as notifications, in any app you read in. Leaving it here leaves it there. false — only here. |
| `servers.event_answers` | `true` | Answers to events: "Going / Maybe / Not going" in the ⋯ menu of an event (a post from Mobilizon, Friendica, Hubzilla…, a Nostr calendar event). false — no items. |
| `servers.delivery_report` | `true` | Where your post went: "Where it went" in the ⋯ menu of your own post — how many servers got it, which are still waiting and which refused. false — no item. |
| `servers.own_notifications` | `true` | The server's own notifications, where it has them on (it says which): who disliked your post, who asks to be your friend (answered with the buttons of its row: yes — you follow them back), what came of your request of a custom emoji. false — don't ask. |
| `servers.server_inline_images` | `true` | Pictures in the text as your server put them: it marks the attachments it shows there, the post is laid out from that text, nothing is asked of anyone, and the pictures stand where they are, not again in a grid. false — the grid at the end, as anywhere. |

### `[nostr]`

| Key | Default | What it does |
|---|---|---|
| `nostr.relays` | `[]` | A Nostr account (log in with your npub, an nprofile, nostr:name@domain, or just the word nostr for no account at all, and the relays' wss:// addresses after it). There is no server: fedtail asks the relays itself and builds the lanes. With the npub only it reads (follows are kept here, not published); with your key (nsec, or a bunker://) it writes. Relays always asked, wss://… — a login adds the ones it names, your account's own relays (NIP-65) are asked as well. |
| `nostr.gone_relays` | `[]` | Relays of yours that are gone for good (wss://…). Your follows, lists and profile are changed only when the relays that keep them have answered: published from "nothing found", they would replace the real ones. A relay that is no more never answers, and nothing can be changed: named here, it is no longer waited for. Mind that what only it kept is then lost. |
| `nostr.verify` | `true` | Every event's signature checked (BIP-340): a relay can't pass off someone else's post. false — only the event's id is checked (faster on a slow computer). |
| `nostr.web_checks` | `true` | What only a site can confirm, asked by fedtail itself in the background, each answer kept a day (the site sees your address): a person's name@domain (NIP-05) is shown only once the domain's nostr.json names their key — anyone can write any name into a profile; a zap (NIP-57) is counted only when its receipt is signed by the key the person's Lightning address names — anyone can publish a receipt. false — no site asked: npubs instead of names, no zaps counted. |
| `nostr.outbox` | `true` | Ask the people you follow where they write themselves (their NIP-65 relays, "outbox"), not only the relays above. false — only those. |
| `nostr.max_relays` | `12` | A question goes to at most so many relays. |
| `nostr.timeout_seconds` | `8` | How long the relays' answers are waited for, seconds. |
| `nostr.mentions_from` | `"followed"` | Mentions from: followed — only from the people you follow (Nostr has no server to stop spam); all — from anyone. |
| `nostr.search_relays` | `[]` | Relays asked for words — people and posts found by what they say (NIP-50), and the search:<words> lanes. [] — those of your relays that say they can (most can't: then only names, npubs and name@domain are found). |
| `nostr.counts` | `true` | Each post's replies, reposts and likes counted: one more question to the relays per page. false — no numbers (faster, less traffic). |
| `nostr.keyring` | `"auto"` | Where your secret key (nsec) is kept — never in this file. auto — the Secret Service first (GNOME Keyring, KeePassXC: unlocked when you log in, so nothing asks), then the keyring module (macOS, Windows), KWallet last (it asks for its own password); secret-service — only that; keyring — only the keyring module; kwallet — only KWallet; file — a file of the profile's own (nostr_key.json beside auth.json, readable by you only, as the servers' tokens are): nothing asks, the key is as safe as your disk. |
| `nostr.media_servers` | `[]` | Where your pictures (videos, sounds) go: media servers, https://… — Blossom ones, or NIP-96 ones for those that can't. Your own list (kind 10063, as other clients publish it) is tried first, then these. [] and no list of your own — no file can be attached. |
| `nostr.private_lists` | `true` | Your mutes, bookmarks and lists are kept on the relays (NIP-51), so your other Nostr clients have them. true — what fedtail adds goes into their private part, encrypted to you (as Mastodon keeps them to you alone); false — as public tags, which most clients write and anyone can read. Either is read. |
| `nostr.relay_auth` | `true` | A relay may ask you to sign in before it lets you read or write there (NIP-42: relays for direct messages, paid and private ones do). true — fedtail signs in with your key when a relay refuses for want of it (it then knows who asks); false — never. |
| `nostr.community_unapproved` | `false` | A community's lane (the source channel:community:<address>, NIP-72) shows the posts its moderators approved. true — the others too, as they come. |
| `nostr.zaps` | `false` | Zaps (NIP-57): bitcoin over Lightning to a post's author. Each post's zaps are shown anyway (a "⚡<sats>" reaction). true — reacting ⚡ to a post sends one: it needs a wallet (Nostr Wallet Connect, NIP-47 — its nostr+walletconnect://… address typed after your key when you log in; kept in a file of the profile's, never here) and the author's Lightning address. false — none is sent. |
| `nostr.zap_sats` | `21` | How many sats a zap sends. |
| `nostr.zap_amounts` | `[21, 100, 1000]` | The sums offered among a post's reactions (⚡21, ⚡100…) and for zapping a person. |
| `nostr.dm_legacy` | `false` | A direct message to someone whose client has no NIP-17 inbox (no kind 10050): true — sent the old way (NIP-04: the text sealed, but who writes to whom and when open to all); false — NIP-17 anyway (sealed whole; an old client of theirs may not show it). |
| `nostr.pow` | `0` | Proof of work (NIP-13) on what you publish: so many leading zero bits in each event's id (some relays take only such; 16 is a moment, 24 some seconds). 0 — none, unless a relay refuses for it: then the work it asks is done and the event sent again (up to 28). |
| `nostr.publish_relays` | `true` | Before your first post, what you haven't published is published from the relays above: where your messages go (NIP-17, kind 10050), when you have none, and where you write and read (NIP-65, kind 10002), when the account is new (no profile, no follow list): else replies to you and messages miss you. A list that exists is never written over, and an older account's 10002 may sit on relays not asked here, so it is never made for one. false — never published here. |

## 16. Database and logs

### `[storage]`

| Key | Default | What it does |
|---|---|---|
| `storage.max_mb` | `1024` | The size limit of the profile's database (state.db), MB: it takes no more. Posts nothing points at any more — no lane, followed thread, activity entry or reply draft — are forgotten by themselves (every gc_hours); when needed, they are fetched from the server again. If the database is still bigger than this, lanes get shorter until it fits (never below 300 posts) and grow back once there is room. Short ids (#a3f) are never forgotten. |
| `storage.keep_per_lane` | `3000` | How many entries each lane keeps (the newest). "More" below them comes from the server. |
| `storage.keep_activity` | `3000` | How many of the latest entries "Activity" keeps (favourites, boosts, new followers). |
| `storage.gc_hours` | `6` | How often to clean the database, hours. The time is kept between starts. |
| `storage.grace_hours` | `48` | A post stored recently (an open thread, somebody's profile) stays this many hours even if no lane points at it. |

### `[debug]`

| Key | Default | What it does |
|---|---|---|
| `debug.level` | `"debug"` | How detailed the log is in the debugging mode: "debug", "info", "warning". |
| `debug.mode` | `"auto"` | Logs and diagnostics. In the debugging mode everything is detailed: the client is kept open for days, and if it crashes, freezes or bloats — there must be traces. The files are in the logs/ folder of the profile's data folder (the ≡ menu → "Debugging" → "Open the log folder"):<br>2026-10-16_15-04-12.log — the log: requests with timings, polls, actions (clicks, lanes, tabs — without the posts' texts), errors with tracebacks, stats. A new file at every start and every hour;<br>latest.log — a link to the one being written now: that's the one to send;<br>crash.log — the stacks of all threads if the process crashed (a segfault in Qt and the like);<br>stacks.log — the stacks on demand: `kill -USR1 <pid>`, the menu, or by itself when the window freezes. To pack it all into an archive for a bug report: python3 -m fedtail --bug-report (the last two days, without the token and the database). The debugging mode: "auto" — on in development versions (from git, a number with .dev), off in releases and the one-file builds made from them; "on" / "off" — always. On: the start of fedtail.log holds all --bug-report would add (versions, the system, the options changed, config.toml itself), so the log alone is enough to send. Off: warnings and errors only, a few MB in the profile's data folder, logs/, no stats and no watchdog; crash.log stays. The --debug launch key turns it on for one run, whatever is set here. |
| `debug.log_dir` | `""` | Where to write. "" — into the profile's data folder, logs/ (~/.local/share/fedtail/<profile>/logs; the ≡ menu → "Debugging" → "Open the log folder"). A folder of your own — here, the profile is added by itself. A new version deletes the old version's logs at its first start — but for the last day of them: the report sent right after an update is about what went wrong before it. |
| `debug.log_mb` | `10` | A log file over this many MB — start the next one without waiting for a new hour. |
| `debug.keep_mb` | `500` | How many MB of logs to keep in the folder: over that, the oldest are deleted. |
| `debug.stats_minutes` | `5` | Every how many minutes to write memory, CPU, threads, cache sizes (0 — don't write). |
| `debug.trim_memory` | `true` | Together with the stats, give back to the system the memory fedtail has already freed (on Linux with glibc it stays with the process otherwise: after a night of lanes and pictures it keeps its peak). The log says how much was given back. |
| `debug.watchdog_seconds` | `8` | The window doesn't answer for this many seconds — write the stacks of all threads (0 — don't watch). |
| `debug.stall_ms` | `250` | A window freeze shorter than the watchdog's: if the window didn't answer for longer than this many milliseconds, the log gets a line "GUI froze N ms" — and what it was busy with at that moment: the job's label (an event, drawing a lane, a picture) and the stack. "Qt itself" — Qt itself was laying out and painting. Only in the debugging mode; 0 — don't watch. |
| `debug.slow_request_seconds` | `5` | A request to the server longer than this many seconds — a warning in the log. |
| `debug.rss_warn_mb` | `1500` | Memory over this many MB — a warning in the log. |
| `debug.leak_samples` | `12` | Leak hunting. With every stats line the log gets a "trend" line: memory, objects, widgets, cards, pictures, threads, files — how many there were at start, how many now and by how much an hour it grows. If any of these grew on each of the last this many checks (12 × stats_minutes = an hour) and by more than crumbs — a "possible leak" warning with the numbers. The first half hour doesn't count: lanes are filling up. Less than 3 isn't allowed. |
| `debug.object_census` | `true` | In the debugging mode, with every stats line: which Python objects and which Qt widgets were added since the last time and since the start, the fastest growing first ("census" lines). The answer to "memory grows — of what exactly?". Walking all the objects takes a fraction of a second every stats_minutes. false — don't count. |
| `debug.tracemalloc` | `false` | Memory tracing from the start (tracemalloc): every memory allocation remembers which line of code it came from. Slower and about twice the memory — only for hunting a leak, say overnight. A snapshot — the ≡ menu → "Debugging" → "Memory snapshot": a memory-<time>.txt file in the log folder, who holds the most and what grew since the first snapshot. It can be turned on without a restart there too. |
| `debug.memory_map` | `true` | Where the memory lies, with every stats line: the process's own pages by kind (the main heap, the rest of the anonymous memory, stacks, libraries, files, the graphics driver; on the phone also the Java heap and the native heap), the libraries holding the most, what the C allocator hands out and holds freed, Python's own blocks — so a night's growth says which part grew. Reads /proc/self/smaps once in stats_minutes. |
| `debug.report_repo` | `""` | Where bug reports go (≡ → "Debugging" → "Collect a report", `--bug-report`, the nightly tools/selfcheck.py): a private git repository, over ssh, with your own keys. "user/repo" — on GitHub, or a full address: "git@host:user/repo.git", "ssh://…". A report goes into reports/YYYY-MM/ as a commit of its own; the older ones aren't downloaded. Nothing is asked (no key or no access — it says so). "" — a file on disk only. This is for the developer and those he gave access: the repository must be private. |
| `debug.issue_repo` | `""` | Where "Report a bug on GitHub…" leads: the public tracker. Before it opens you see the text — the version, the system and the latest errors, with addresses, nicknames and paths already replaced by placeholders; you may edit it, and you send it yourself in the browser. "" — fedtail's own tracker; "user/repo" — another (your own build, a fork). |
| `debug.raw_json` | `false` | In a post's menu — "Raw JSON": the post as the server gave it (for bug reports). |

## 17. In a terminal

fedtail without a window: `fedtail lanes`, `fedtail show replies -n 20`, `fedtail tail`, `fedtail post "text"`, `fedtail post --reply a3f "text"`, `fedtail read replies`. The same profile, the same database and the same read marks as the window has.

### `[cli]`

| Key | Default | What it does |
|---|---|---|
| `cli.enabled` | `true` | Commands in a terminal at all. false — fedtail always opens a window, and words after the keys are an error. |
| `cli.color` | `"auto"` | Colour: "auto" — only in a terminal (not in a pipe and not in a file) and if NO_COLOR isn't set; "always" / "never". |
| `cli.max_lines` | `0` | Cut a long post to this many lines (0 — show it whole). |
| `cli.tail_lanes` | `[]` | Which lanes `fedtail tail` shows without names. [] — those in notify.lanes. |

### `[tui]`

The interface in a terminal — `fedtail --ui tui` (or window.frontend = "tui"): lanes on the left, posts on the right, the command line at the bottom as in the window. j / k — through posts, Enter — the thread, r — reply, f — like, b — boost, m — bookmark, n — a new post, x — the lane is read, Tab — lanes/posts, : — the command line, Esc — back, q — quit. Read marks — by reading.mark_read.

| Key | Default | What it does |
|---|---|---|
| `tui.theme` | `""` | The Textual theme: "" — its usual one; or a name: "textual-light", "nord", "gruvbox", "dracula", "tokyo-night", "monokai", "solarized-light" and others (Ctrl+P → Change theme — to look); fedtail's own: "turbo" (Turbo Vision's blue and cyan) and "amiga" (AmigaOS / AROS grey). |
| `tui.sound` | `"bell"` | Sounds (sound.*) in the terminal: "bell" — the terminal's beep (reaches you over ssh too); "scheme" — the sounds of the appearance.theme theme, played by this computer; "off" — silence. |
| `tui.lanes_width` | `26` | The width of the lanes column, in characters. |
| `tui.cursor` | `"bar"` | The post under the cursor: "bar" — a bar down its left side and a faint tint, its words in their own colours; "fill" — the whole post in the theme's cursor colour, its words bold. |
| `tui.mouse` | `"all"` | The mouse in the terminal (and in tv): "all" — clicks, the wheel and its moves (a post lit under it); "clicks" — clicks and the wheel only, its moves not asked of the terminal (where moving the mouse scrolls or does things of its own: some urxvt and xterm setups); "off" — the mouse is the terminal's own: its selection of text, no clicks in fedtail. |
| `tui.pictures` | `"auto"` | Pictures in the terminal (need Pillow, python3-pil). "auto" — real pictures where the terminal can show them: sixel (Konsole, WezTerm, foot, xterm in vt340 mode) or the kitty protocol (kitty), through textual-image (fedtail carries it; a copy installed by pip wins); elsewhere drawn by chafa when it is there, else with half blocks (any true colour terminal). A post's first picture small right in the lane, v — all of them big. "blocks" — half blocks always; "key" — on v only; "off" — none (o — open the post in the browser). |
| `tui.picture_rows` | `8` | How high a picture in the lane is, in lines. |
| `tui.viewer` | `"auto"` | v on a post with pictures: "auto" — shown by chafa, timg or kitty's icat when one of them is installed (the interface steps aside, Enter brings it back): real size and colours in Konsole, kitty, WezTerm and the rest; without them — in the interface itself. "app" — always in the interface. |
| `tui.video` | `"auto"` | Video and gifs (v on a post with a video, Enter on it among the pictures) play in mpv: "auto" — right in the terminal, a console player (space, arrows, q back), when the terminal shows real pictures (sixel in Konsole, kitty), else in a window of its own on a desktop, else as coloured text; "window" — always a window; "terminal" — always in the terminal; "browser" — open in the browser. No mpv — the browser, and it says so. |
| `tui.key_hints` | `true` | The line of key hints at the foot of every screen (Textual's footer: the keys of what is in front, and the command palette's hint). In tv it is the status line. false — none, on every screen; the keys work as before, and the ≡ menu key stays (it is the way to the menu and the settings). |
| `tui.keys` | `[]` | The terminal's own keys by their names — any of them, beside what [keys] gives the posts' keys (j, k, r, f, b, m, ], [, - follow [keys] here too): a name is what the key does, as `fedtail --keys` lists them (quit, new, command, refresh, post_menu, lane_step(1)…), then "=" and the keys as in [keys]. For example:<br>keys = ["quit = Ctrl+Q", "new = n Ctrl+N"] |

### `[tv]`

`fedtail --ui tv` (or window.frontend = "tv"): the same terminal interface dressed as Turbo Vision — a menu bar on top (F10, Alt+letter, the mouse), windows side by side in double frames with their shadows on a grey desk, a status line with the keys. Every key and switch of [tui] above holds there too. F6 — the next window, Alt+1…9 — window N, F5 — the active window over the whole desk and back.

| Key | Default | What it does |
|---|---|---|
| `tv.theme` | `"turbo"` | The colours of tv: "turbo" — Borland's blue windows on a grey desk; "amiga" — AmigaOS / AROS, grey windows on a blue desk; or any Textual theme (tui.theme lists them) with the frames of "turbo". Window → turbo / amiga tries one for this run. tui.theme takes "turbo" and "amiga" too. |
| `tv.beside` | `55` | A thread or a profile opens as a window beside the lane's, taking this many per cent of the lane's room (the lanes' window stays as it is); 0 — over the whole desk instead. A click on the lane, Alt+1 or Alt+2 — back to the lanes and the lane, the thread closed. |
| `tv.shadows` | `true` | The shadows of the windows and dialogs (at the right and under them). false — none, and the room they took is the window's. |
| `tv.desk` | `true` | The ░ pattern of the desk between and around the windows. false — a plain background in the desk's colour. |
| `tv.frames` | `true` | The windows' frames: the double and single lines with the title bar (the number, [■] and the title). false — no frame: a window is its content; its title is then in the lane's own title line instead. A dialog ("sure?", a line to type, a choice, the ≡ / ⋯ menus) keeps its frame: without one it is unreadable over the lane. The menu bar is never hidden. |

## 18. In a browser

`fedtail --ui web` (or window.frontend = "web"): fedtail in a browser tab. At start it prints a link with a key (and opens it); the key lies in the profile's data folder, web.key — delete the file and there'll be a new one (old links stop working).

### `[web]`

| Key | Default | What it does |
|---|---|---|
| `web.host` | `"127.0.0.1"` | The address to listen on. "127.0.0.1" — from this computer only; "0.0.0.0" — from the home network too (from the phone: the one-time link fedtail prints at start, with the computer's address instead of 127.0.0.1; good for 15 minutes). Everything goes unencrypted there, so for your own network only; from outside — through a VPN or a proxy with TLS. |
| `web.port` | `8765` | The port to listen on. |
| `web.open_browser` | `true` | Open the browser at start. |
| `web.login_days` | `400` | How many days a browser stays logged in to the page (its cookie's age); after that the link with the key is needed again. |
| `web.lan_login_days` | `1` | The same when the page listens beyond this computer (web.host is not 127.0.0.1): the cookie lives no longer than this, whatever login_days says. Plain HTTP on a network is open to anyone who sees the traffic, so the browser is asked for the link again soon. |
| `web.keys` | `[]` | The page's own keys by their names, beside the posts' keys of [keys]: new (a new post, n), profile (the author's, p), all_read (x), refresh (Shift+R), quote (q), search (/), command (the command line, :). A name, "=", the keys as in [keys]. For example:<br>keys = ["new = c", "refresh = g"] |

## 19. On a phone and a tablet

The Android app (the android/ folder of the repository). Its config is this same file: in the app ⋮ → "Settings" (each option with its explanation) or "Config" (the file itself). On a computer these settings do nothing.

### `[phone]`

| Key | Default | What it does |
|---|---|---|
| `phone.overview` | `"lanes"` | The overview of lanes — the home screen, by the sidebar's sections as the windows have them: "lanes" — the set's own lanes ("Timelines", "Personal": what the set or you made) as tiles four in a row (the count and the name), lists and tags as rows under their titles; "all" — every section as tiles; "list" — a list, a row per lane, with its first unread post. Tiles you chose by hand ("change") go first whatever this says. |
| `phone.layout` | `"auto"` | How many columns on a phone and a tablet: "auto" — by the screen's width (a phone — one, a phone on its side and a narrow tablet — the lanes and a lane, a wide tablet — the lanes, a lane and a thread side by side); "one", "two", "three" — always that many, if they fit. |
| `phone.to_new` | `"bottom"` | The lane's "↓ N" button (to the new posts, how many): "bottom" — over the "write" button, by the thumb; "top" — "To the new N" in the ⋮ menu of the lane's bar. |
| `phone.hold_text` | `"select"` | A long press on a post's words: "select" — selects them (drag the handles, then copy or share as anywhere on the phone; the post's menu is ⋮ or a long press beside the words); "menu" — opens the post's menu, as a long press anywhere on the card. |
| `phone.free_memory` | `"background"` | Memory given back when the phone asks (Android's onTrimMemory): "background" — as soon as the app goes out of sight, the lanes' made lists and counts let go (made again when you come back; the posts stay stored) and the freed memory back to the system; "low" — only when the phone runs short; "off" — never. |
| `phone.lane_strip` | `"icons"` | The strip of lanes over a lane: first the main ones — your tiles, or (none chosen) the set's lanes with a picture of their own (Home, mentions, replies, threads…), then, after a line, every other lane with news. "icons" — the main ones as their picture and count (the lane open: picture, name and count), the rest by name; "names" — all by name; "off" — no strip, the lane's name alone over it (the overview, the swipes and the switcher still change lanes). |
| `phone.thread_reply_bar` | `true` | At a thread's foot, a bar "Reply in thread to @x" (the answer to the whole thread). false — none (the ↩ by each comment stays). |
| `phone.push` | `"auto"` | Notifications at once, with the app closed: "auto" — through UnifiedPush when the phone has a distributor for it (ntfy, Sunup, NextPush…): your server pushes to it, the app wakes and asks; without one, or "off" — a round every 15 minutes (Android's least). |
| `phone.stream` | `"always"` | The live stream on the phone: "always", "wifi" — on Wi-Fi only (on a mobile network, polling every server.interval_seconds), "off" — polling only. |
