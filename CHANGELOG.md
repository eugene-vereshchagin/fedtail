# Changelog

<!-- For the site's builder (an agent): "## What's next" is what is done since the last
     release and not out yet. Its number is not known before it comes out (a fix release
     or a bigger one): call that page "What's next" / "Что будет дальше", never by a
     version number. -->

## What's next

- **Fixed: someone's post written a moment before yours came up to ten minutes late** — it
  stands behind yours in the server's order, and only the look for late posts brought it.
  The live stream names it now, and it comes at once.
- **Fixed: a post you deleted could come back into the lanes** — an update under way still
  had it.
- **Fixed: fedtail didn't start with a damaged database** (`state.db`: a full disk, a copy
  cut short). It begins a new one, carries over drafts, read marks and followed threads as
  far as they can be read, keeps the old file beside it and says so. Your names for people,
  tiles and lanes' order come along too, and what was unread stays unread.
- **Fixed: on Akkoma a login the server no longer takes was never told** — it answers in
  words of its own. Its filters, which fedtail can't use, are no longer offered.
- **Fixed: on Akkoma a post's line breaks were lost** — "one", "two" on two lines came out
  as "one two".
- **Fixed: on Friendica following, muting and blocking were refused**: a login now asks for
  that right too — log in anew there. A poll, which Friendica has none of, is no longer
  offered: the post went out without it and nothing was said.
- **Fixed: "Hide" didn't hide a lane of your own** or one of the set's you had changed; its
  rules stay in the config (`lanes.hidden`).
- **Fixed: a post's title was lost with its draft** and in Qt could go with the next post
  (Friendica, GtS++; every interface). On the web page the title's field didn't work at all.
- **Fixed: the web page kept silent about a post of pictures alone** and didn't send it.
- **Fixed: after logging in anew the web page went on saying the login was refused.**
- **Fixed: "My server" showed `{who}` and its rules in brackets** in place of words.
- **Fixed: in Qt's picture viewer a double click at 100 % closed it**; in Qt's settings "Save"
  wrote a value you had already changed back.
- **Fixed: on Nostr a relay named in someone's post could lead fedtail anywhere** — to this
  computer or the home network too, and to any number of addresses. A stranger's relay or
  Lightning address is asked only if it is public; your own relays may be at home.
- **Fixed: on Nostr posts were lost after a long break** (more than 500 between two looks);
  the same for mentions.
- **Fixed: a zap the wallet didn't answer could be paid twice.** fedtail says the payment may
  have gone, and another try within an hour is for the same invoice.
- **Fixed, the GTK window:** an answer in a thread open behind no longer throws you out of the
  lane into it; ★, ♻ and a deleted post show in profiles, search and threads too; Esc and
  Ctrl+W close every kind of tab; Ctrl+Q and a change of account quit instead of hiding in
  the tray, while the roster's ✕ does go there; it connects again by itself while hidden; it
  starts when the input line's draft has a language of its own.
- **Fixed, the terminal closed by itself:** at r, n, : over a place or a picture; when an
  answer came after Esc; with no connection for older posts; at [1] or [/b] in a post, a
  name, a description. A file attached while correcting a post was shown and never sent: an
  edit says now that it keeps the pictures.
- **Fixed on the phone:** with "live updates on Wi-Fi only" the stream no longer starts on
  mobile data for the first seconds; the next video in the viewer plays instead of the one
  before; a vote shows at once wherever the post is drawn; checking in the background works on
  Android 11 and older.
- **GtS++: circles, antennas and events are made here** — ≡ → "Circles and antennas": new,
  renamed, the people in them, an antenna's words, deleted; "Add to list" on a person has the
  circles too. ≡ → "New event" works on GtS++ as on Nostr (the place goes into the text: the
  server has no field for it). An event's post says when it is, over its text.
- **Fixed: the same words sent to another circle, under another title or as another event** a
  moment later gave back the first post instead of a new one.
- **Nostr: a zap is never paid twice** — whatever the wallet's silence, a lost connection, a
  second press or a restart: until the first invoice's fate is known no other is asked. A long
  gap is filled from relays with a small limit of their own too.
- **"Drop my changes" in the lanes' editor** shows the set's lanes hidden before again.
- Through a proxy strangers' links to local addresses in unusual forms (`127.1`) are refused.
- **Fixed in the terminal: the editor sometimes stayed after the post had gone**, its text not
  to be typed in — when the answer came while a question still stood over it.
- **Fixed: on Friendica Home stood empty** — the server puts everyone you follow into a circle,
  and a list's people leave Home (`lists.hide_members`). Its circles take nobody out now.
- **Fixed: on Friendica putting someone into a list, or out, said it failed** while it was done.
- **Fixed: logging out, or deleting a list, during an update showed an error** that was none.
- **Safer login on the phone**: an answer to another login, or one brought by another app,
  is refused (`state`), and a code caught on the way is useless without its other half (PKCE).
- **Fixed: a number too big for any count in a server's answer stopped a lane from loading.**
- **Fixed: on Nostr anyone could put words in another's mouth** — a post's signature was
  remembered by the id it claimed: a repost carrying made-up words under the id of a real
  post seen before was shown as its author's. What a post holds is now checked every time;
  a relay's fake no longer hides the real post either, and one with broken text doesn't
  stop the lane from loading.
- **Fixed: a draft to a circle came back as a post to all followers** (Friendica, GtS++;
  every interface). It stays with its circle; when the circle is gone, only those
  mentioned will see the post, and the editor says so.
- **Fixed: the input line of the split layout could answer a private message in public** —
  words typed first, "Reply" pressed after: the line kept the wider visibility. Now it is
  no wider than the post answered (`post.reply_never_wider`).
- **Fixed: on the phone a file still being attached could land in another post** — the
  editor closed meanwhile and a new one opened: it goes to its own editor or nowhere.
- **Fixed: words typed could be lost to other words** — "Delete and redraft", "Write
  privately", "Mention" and a link's quote began over an unfinished post, and in the split
  layout's input line. What was there is now set aside in Drafts, and the editor says so;
  a redraft is kept as a draft at once.
- **Fixed: a post on its way could take the next one's draft with it** — begun and left
  while the first was still being sent. A draft now goes along with its post under a name of
  its own; if the send fails it comes back to its editor, or waits in Drafts when that is
  gone — an answer still opens under the post it answers.
- **Fixed: a chain cut short lost the parts not sent** — they are kept as a draft, a reply
  to the last part that went out.
- **Fixed: a post taken off the schedule came back as bare text** — its warning, who sees
  it, language, poll and the post it answers come too, and it leaves the schedule only once
  the draft is kept. One with pictures stays scheduled: they can't be had back.
- **Fixed: a picture sent without words could pass for sent when it wasn't** — with no
  answer from the server, the post before it was taken for it, and the draft was dropped.
- **Fixed: the editor closed while a post was on its way** — if it fails, Qt shows it
  again with the text, GTK keeps the text as a draft. With `post.drafts_autosave` off GTK
  asks before closing over words typed.
- **Fixed: a command in GTK's input line was wiped before it was done** — a failed one
  stays there to mend.
- **Fixed: on the phone a post sent and left at once could drop another post's draft.**
- **Fixed: a post that failed and one begun meanwhile could write over each other** — each
  keeps a draft of its own now. While a post is being sent its text can't be changed: words
  added then were lost.
- **Fixed: with no answer from the server a short post could be taken for sent** when an
  older one merely held its words ("yes" in "Yesterday…"); its draft was dropped.
- **Fixed: on the web page a text the core could not be given was lost on closing the
  editor** — closing asks now, and what could not be kept is tried again. "Send" did nothing
  while the lanes were being updated; who sees a post, once picked, is no more changed by a
  draft that comes late (the phone too).
- **Fixed: with debugging on, a command's arguments went into the log** — a sync key, a
  password, a post's text (`fedtail sync join …`, `fedtail post …`): only the command's name
  is written now. Logs made before may hold them: if one was sent to anybody, change them.
  A bug report's config hides an API key and a password however they are written, and an
  address's query (a feed's token); its comments, where an old key may stay, are left out.
- **Fixed: a post with thousands of spaces, line breaks or open tags stopped every interface
  for seconds.** Someone's words are never a command to the terminal (`fedtail show`, the
  terminal interface), nor HTML in Qt's tooltips (the roster, the tabs).
- **Fixed: `web.lan_login_days` ended nothing** — the web page's cookie held the profile's
  key itself, good for ever for anybody who heard it on the network. It is a pass now that
  ends on its day. With the page open to a network (`web.host`) browsers log in anew by the
  link printed at start; an old link with the key in it (`?k=`) works on this computer only.
- **Fixed: "Delete and redraft" lost the poll** — its options and length come into the
  editor; a redraft the server refused leaves no copy in Drafts.
- **Fixed: with several accounts a circle of one could be used to post from another** —
  the same number is another circle there; the editor says to pick again.
- **Fixed: on Nostr one absurd post (a date past any calendar, endless nesting) could stop a
  lane from loading, and one relay's flood of fakes could crowd out real posts.**
- **Fixed: in the split layout's input line, words beginning with a hashtag went out with
  the default visibility** — "#cats …" with no such post is sent as the line says now:
  who sees it, the post it answers, its warning.
- **Fixed: opening the full editor from the input line changed who sees a draft kept
  there**, and closing it at once lost the words brought from the line (Qt).
- **Fixed: two "New post" windows wrote over each other's draft** (`ui.compose = "window"`):
  each has its own.
- **Fixed: `post.default_visibility = "server"` was "public" until the server answered** —
  the setting is remembered between starts; never heard yet, it is "followers".
- **Fixed: an answer to a post of a visibility fedtail doesn't know (Akkoma's "list")
  could be public.**
- **Fixed: on Nostr a relay could pass someone else's list off as mine** — whom I follow,
  my mutes, my relays for messages; "Follow" then published it as my own. Only what was
  asked for is taken from a relay now.
- **Fixed: on Nostr one stranger's message could shut all private talks for good**, and a
  forged zap or a poll with an odd date stop a lane, a thread or the notifications.
- **Fixed: with `post.drafts_autosave` off "New draft" threw the text away** (every
  interface but the terminal) — it goes to Drafts. The terminal, the web page and the
  phone now ask before closing over words typed, as the windows do.
- **Fixed: on the web page and the phone a draft of a quote or a reply could be written
  over** — a quote's was never shown again, a reply typed before its draft arrived
  replaced it, "Call into the thread…" took the reply's draft for its own.
- **Fixed: a correction of a post left halfway was lost on the web page, and on the phone
  written over at the next "Edit"** — it is kept and comes back, as in the windows.
- **Nostr: follows, lists and the profile are changed only on what your own relays said.**
  "None" from one relay while the one that keeps them was silent could replace the whole
  follow list, and your list of relays, with nearly empty ones. The message names the
  relays that didn't answer; one gone for good is named in the new `nostr.gone_relays`.
  When none of them has a follow list of yours, fedtail asks before it begins a new one.
- **Fixed, Nostr: a private message come while another was being sent was lost;** a
  thousand of a stranger's hid everyone else's.
- **Fixed, the web page and the phone: a slow save could bring a sent or discarded text
  back as a draft, or write over another draft;** a correction the server refused after
  its editor was closed is kept.
- **Fixed: a draft of nothing but a poll was thrown away.**
- **Fixed: a draft's words erased and typed again (or undone) were not kept at closing.**
- **Fixed: with drafts not kept (`post.drafts_autosave = false`) the web page and the phone
  closed the editor without a question when only the warning, the title or a picture was
  new; on a tablet "Reply" beside an open editor threw its words away.**
- **Fixed: a draft opened from Drafts while the split layout's input line held a new post**
  left the line's words in both places: they go to Drafts now, the line starts clean.
- **Fixed: on Nostr following someone could replace the whole follow list with that one
  person** — when the question where my relays are had failed (no network at a start). Now
  nothing is published until my own relays have answered.
- **Fixed: on Nostr two quick changes of one list** (two bookmarks, two follows) **kept only
  the second.**
- **Fixed: on Nostr a dead or slow relay could hold the live lane, a remote signer's or a
  wallet's answer, and closing** — nobody waits for it now. An event from the far future
  is not taken (a lane stopped at it), one stranger's thousands of messages push nobody
  else's out, and what a relay adds to a post beside what is signed is dropped.
- **Fixed: a lane changed in the lane editor could take tables out of config.toml** —
  `[lanes.words."друзья"]` or `[lanes.words.my-lane]` right after it. Any change that would
  touch other settings is now refused, the file left as it was; `--rebuild-config` and
  `--lanes-to-config` check the same.
- **Fixed: the lane editor cut words with `+`, `,` or `;` to pieces** — "C++" became "C",
  which is in nearly every post. Such a word is shown and typed in quotes: `text: "C++"`.
- "Delete and redraft" of another account's post (several accounts in one window) says to
  switch to that account; it failed with an unclear error before.
- **Drafts are in the menu while something is set aside there**, even with
  `post.drafts_place` off: it could be reached nowhere else.
- **Fixed, sync: two devices with an order of lists, saved tags or names for people from
  before sync was turned on took each other's and stayed apart** — they come together now,
  those set apart already too; and what was set before sync no longer goes missing for a
  new device once the journal is packed.
- **Fixed, sync through a folder or WebDAV: the "password for new devices" stopped working
  after the journal was packed** — the key under it went with the old files. If a new device
  says there is no key in the journal, set the password once more. Set on two devices,
  either one opens it.
- **Fixed, sync through a folder: a file that came out of order (Syncthing) was never
  read** — read marks or a draft in it did not arrive.
- **Fixed, sync: a picture taken out of a draft stayed in it on the other devices** and
  could be posted from there (between devices with this version; an older one says nothing
  of it, and the picture stays). One that is too big to travel, or didn't come, is no more
  lost from the draft by a change made elsewhere.
- **Fixed, sync: "New draft" on a device that got the draft from another lost its
  pictures.**
- **Fixed, sync: a thread followed on another device was not followed here** when the
  account's server didn't answer at that moment: it is tried again.
- **Fixed, sync: a full journal packed as the network went down could leave new devices
  without what was in it** — the snapshot goes in at the next round.
- **Fixed, sync: a draft of a post just sent could stay on the other devices** when the
  program was killed before the next round: what is to be sent is remembered now.
- **Fixed, sync through a folder or WebDAV: two sendings at one moment could take one
  number, and one was lost** (the password set during a round, `fedtail sync now` beside
  the window).
- **Fixed, sync: a folder emptied or a server's database made anew was not read** until it
  outgrew the old one. A device notices it now at its next change, reads it from the start
  and sends again what it knows. The same when a network folder was away for a while and
  the marks went into its empty mount point.
- **Fixed, sync: what the other devices had sent of a kind turned off in `[sync]` here did
  not come when it was turned on**: the journal is read again then.
- **Fixed, sync: pictures of drafts did not go to a new place** when sync was moved to
  another folder or server, nor back to one that had dropped them.
- **Fixed, sync through a folder: a full disk or a folder with no right to write was said
  only in the log**; the sync line and `fedtail sync now` say it.
- **Fixed, sync: making room in a full journal could drop a silent device's data this
  device doesn't keep** (its switch in `[sync]` is off), a copy of a Nostr key among it.
- **Fixed: `fedtail sync keep` with a password of 8 or 9 characters** answered about a wrong
  key; it says how long a password must be.
- **Fixed: videos and gifs "couldn't be played" after a start with many new posts** — the
  previews fetched ahead took every file the server gives out in some minutes (GoToSocial:
  300 in 5). Fetching ahead stops while a third is left, and a video its server refuses
  for now waits and plays by itself, the player saying till when.
- **Fixed: lanes of rules never matched some of the words offered** — `author`: follower,
  mutual, new_follower, in_list, bell, boosts_off; `state`: replied, in_list, muted_thread,
  filtered_warn; `via = "list"`; `target = "seen"` — and `not_follower` took everybody:
  "Strangers' mentions" held my followers' too. Such lanes are filled anew once.
- **Fixed: "Hide this post" was forgotten at a restart**; a post hidden or shown again in
  another client is known here too.
- **Fixed: posts and events fetched before a round failed on its next page were told of by
  no notification** and missed the lanes of rules.
- **Fixed: accepting several follow requests at once could hang likes, threads and
  profiles** till a restart; dismissing several rows of events too.
- **Fixed, several accounts in one window: a person of one account could be put into
  another's list under a number that is somebody else there** — only the lists of their own
  account are offered. A list made for them, renamed, moved, deleted or looked into there is
  that account's too (all of it went to the main one), and a quote of another account's post
  is sent with that post's id on the sending server.
- **Fixed: a proxy cleared in the settings went on working after a restart from the
  program**, and the system's own proxy was lost when ours was taken back.
- **Fixed: a backup of the lists that failed (a folder with no right to write) was made
  again every round**, asking the server for all the lists: it waits an hour now, then
  longer, and looks at the folder first.
- **Fixed: new posts could stop coming after tidying up an old store** whose conversion had
  been put off, and a disk full for a moment stopped the saving of the window's state till
  a restart.
- **Fixed: the terminal interface (`--ui tui`, `--ui tv`) could end with an error** when it
  was closed while a post was on its way or a lane being redrawn.

## 0.26.3 — 2026-12-25

- **Fixed: on the phone a thread could open one comment too far** — opened at a comment
  (from its card, a notification), it now and then stood on the next one, the one asked
  for just above the screen's top.
- **Fixed: the phone's app could close by itself** as the core was made anew under it
  (another language, another account): the screen took the core's error for its lanes.
- **A post changed makes anew only the lanes it can change** — a page of the federated
  lane, a like counted anywhere made every lane again (seconds each time on a phone);
  now those the post is in, and those whose rules look at the thread it stands over.
- **Lanes on the phone scroll and refresh smoother** — the app tells Android which of its
  code draws the lanes, and Android compiles it at night, on the charger (a fresh install
  interprets it); a round redraws only the cards that changed, and a
  lane's posts and their words are made off the screen's thread.
- **Home is made anew about twice as fast** — its rules ask of every reply whose thread it
  is in; each step up to the top read a whole post for that, now two ids.
- **"Updating the lanes…" is over several times sooner at a start** — the lanes were asked
  of the server one after another; now side by side, whom I muted among them. The
  lists and the database's tidying up no longer stand before the new posts: the start
  goes by the lists of the last run and asks after. The tidying up keeps to `gc_hours`
  over restarts (a phone did it at every start and in every background round, 2–15 s
  each). And the lanes of a start no longer show, for a moment, the people I muted.
- **A mute made while the lanes were updating stays** — the server's answer on its way was
  older than the mute and took it back till the next check (an unmute, a block, a muted
  hashtag as well). On the phone so does a like tapped while its lane was being made anew.
- **A start shows what is new sooner** — the look back for posts that came late (twelve
  hours of Home, page by page) went before the new posts were shown; it goes after them
  now, and a start within `late_minutes` of the last look doesn't repeat it: a phone's app,
  started many times a day, fetched the same hours over and over.

## 0.26.2 — 2026-12-23

- **Fixed: the lanes were made several times over in one round** — most felt on a phone,
  where making them all takes seconds: the round, the read marks and the background work
  each made the same lanes side by side (now one does, the others take what it made);
  lists moved into an order of one's own were taken for changed at every refresh; and
  with the app out of sight, events made every lane anew for nobody.
- **The phone opens on its lanes sooner** — the lanes for the first screen are made before
  the first round starts, not beside it (the round undid them as they were made), and
  connecting no longer waits for lanes made before it is known whose they are.
- **Fixed: through a proxy, media on a server only the proxy knows was refused** — a
  video or picture on a host the computer itself cannot resolve (a lab, a name behind
  Tor) was "Refused: does not resolve" before the proxy was even asked, and the player
  said "the server didn't stream the video". Through a proxy (net.proxy or the
  environment's) a name is now the proxy's to resolve; written-out private addresses
  and local names are still refused.
- **Fixed: the live stream ignored a CA bundle the requests were given** —
  `REQUESTS_CA_BUNDLE` / `SSL_CERT_FILE` (a private CA) worked for every request but the
  streaming connection, which kept to certifi's roots and failed its handshake.
- **Fixed: a send answered with 502 or 504 could go out twice** — a proxy in front of a
  slow server gives up waiting and says 502 (or 504), while the server may well make the
  post meanwhile; fedtail said "failed", and sending again made a double. Now it is the
  same as no answer in time: fedtail looks among my posts first, and if the post isn't
  there it says "maybe sent" with the code.
- **Fixed: the count next to a folded sidebar section was cut at the bottom** (Qt, #4,
  #5) — the row's height was taken before the count's plate had its style on some
  desktops; the section's title now grows its row to what the plate needs.

## 0.26.1 — 2026-12-20

- **Fixed: sync stopped for good once the server's quota was full** — a snapshot of
  some 40 000 read marks sealed into one 640 KB blob, past the server's 512 KB: the server
  said 413, fedtail took it for "no room", no device packed its journal again, and the
  journal did fill the quota; from then on a round stopped at the first refused blob —
  nothing sent, nothing got, read posts unread on the other devices. Blobs are at most
  256 KB now (a 413 halves one); a full journal is packed at once (the devices silent
  for 30 days lose their blobs, this one's go into a snapshot) while the others' changes
  still come in; marks made while scrolling go out at most every 30 seconds, not one
  blob every few seconds.
- **Fixed: a post read in one lane kept its unread mark as a boost in another** — the
  count was right, the boost's card not, until that lane was made anew; marks from
  another device the same.
- **The version on the phone** — ⋮ → "About fedtail" (it was deep in "Places" only).
- **The phone's ✎ only where a post is written from** — not over a lane of events only
  (Activity, Requests), and no "New post" in ⋮ besides the ✎ itself; replies stay
  everywhere.

## 0.26.0 — 2026-12-20

- **Fixed: a folded section's count cut at the bottom (Qt)** — the sidebar took the
  section title's height while its count was hidden; folded, the count's round bottom
  fell outside. Its room is kept now.
- **Fixed: the lane jumped as custom emoji came in** — an emoji not downloaded yet stood
  as its `:code:` in words, a line or two of them in a post full of emoji, and the text
  grew shorter when the pictures came: everything below moved up. Now it holds its place
  as a transparent picture of its size (the web page keeps a square for it), and one that
  won't come is its `:code:` again. A long `:code:` was also cut by the wrap places put
  into long words and never became a picture at all.
- **Fixed: with accounts merged in one window, a profile's buttons on someone another
  account follows went to the main account** — "without their boosts", the bell,
  languages, the note, "out of Home", "watch replies", pins, featured, collections and
  whom they follow were asked of the main account's server with the other account's id:
  a 404, or nothing. They go through the account that follows them now.
- Russian: unmuting someone is «Снова показывать», no more «Вернуть звук» (a mute hides
  posts, there was no sound).
- **A flat thread says which comment each one answers** — "/34 in reply to /12" by the
  number, a click (the `^` key in the terminal) goes to /12 in the open thread. In a flat
  thread the branches are gone, so who answered whom was to be guessed by the @name. In
  every interface and on the phone; `threads.reply_to_number` — `"flat"` (the default),
  `"always"` (in a tree too) or `"off"`.
- **A comment's number in a thread is its #id too** — "/13 … #h4xp0/13" said the number
  twice: inside a thread a numbered comment's #id is no longer drawn apart, the number
  stands for it (a click on it does what one on the #id did).
- **The phone's "to the next new one" floats over the thread** — it sat in the thread's
  head and scrolled away with the post, so deep in a talk there was none. Now a small
  button "↓ N" stays at hand at the bottom of the screen; its arrow turns up when the
  next new comment is above the one you read (no new ones after it: the first above).
- **Home brings the whole of a thread you talk in** (report 111) — in the `fedtail` set a
  reply in a thread of yours or one you follow came to Home only from the people you
  follow: the server's home timeline gives no others, so a talk under your comment came
  in scraps. What Home's rule takes of the checks of followed threads and of the
  mentions is now carried into its stream (a lane's new key `carry`; one card a post when
  the server brings it too, a late one at the lane's end); a stranger's post mentioning
  you outside a thread stays in To me. A Home rule as an older
  version wrote it into config.toml (and nobody changed) reads as the new one, and
  `--update-config` rewrites it in the file; one changed by hand is left as it is.
- **A branch whose server lost its parent stays in its thread** — a comment answering a
  post its server never got came again with no parent, and its branch (seven comments
  of 74, three of them yours) left the thread and opened as a thread apart. What a
  thread once numbered stays in it, under the top post; opened from such a branch, the
  whole thread opens.
- **A thread lights what came since you last opened it** (`threads.highlight_new`,
  report 111) — not only the unread: answers already read in Home or To me came to the
  thread unlit, and which were new one couldn't tell. Every interface, the phone too.
- **Nostr, reading (stage N1)** — a Nostr account in the login window: your `npub1…`
  (or an `nprofile1…`, `nostr:name@domain`, or the word `nostr` for none) and relays'
  `wss://…` addresses after it; no server, no browser, no code. fedtail asks the relays
  itself (`nostr.relays`, and each followed person's own: `nostr.outbox`), checks every
  event's signature (`nostr.verify`, BIP-340 in pure Python) and builds Home, threads,
  mentions, reposts, quotes, CW and pictures as for any other account. Following someone
  works without a key (kept in the profile, not published); writing comes in stage N2.
  New posts come at once (subscriptions kept open on the relays, like a server's live
  stream); each post shows its replies, reposts and likes (`nostr.counts`); "Whom to
  follow" suggests the people your follows follow most (or, with no follows yet, whom the
  relays' people follow most); words find people and posts, and make search lanes, on
  relays that can search (NIP-50; `nostr.search_relays`).
- **Nostr, writing (stage N2)** — log in with your `nsec1…` (the key goes into the
  system's keyring and nowhere else: the Secret Service first — GNOME Keyring, KeePassXC,
  unlocked at login —, KWallet last, or as `nostr.keyring` says; `file` keeps it in a
  file of the profile's, readable by you only, as the servers' tokens) or a remote
  signer's `bunker://…` (NIP-46: nsec.app, Amber; the key stays there). Then posts,
  replies, quotes, CW, likes, emoji reactions, reposts, deleting, your profile's name and
  "about", and following — published to your follow list without losing anyone in it.
  A "followers only" post is refused, not sent: Nostr has no such thing.
- **Nostr, pictures and polls (stage N3)** — up to four pictures, videos or sounds with
  descriptions, put on a Blossom media server (or a NIP-96 one): your own server list
  (kind 10063) first, then `nostr.media_servers` (empty by default: no server is chosen
  for you); the post names each file with its size and hash (NIP-92). Polls (NIP-88) are
  read, made and voted in through the usual poll window; each person's latest vote counts.
- **Nostr, articles (stage N3)** — long posts (NIP-23) in lanes, profiles and threads:
  the title over the text, the Markdown drawn (headings, emphasis, links, lists, quotes,
  code), pictures as attachments, the newest version only; `nostr:naddr1…` links open
  them; plain answers and NIP-22 comments under one make one thread. A post with a title
  goes out as an article; deleting it takes every version away.
- **Nostr, calendar events (stage N3)** — NIP-52 events for a day or a time come as
  posts: the name, when (by your clock) and where over the description. "Going / Maybe /
  Not going" in their ⋯ menu publishes your answer (one per event); taking it back
  deletes it.
- **Nostr, reports (stage N3)** — reporting a Nostr post publishes a NIP-56 report under
  your name; every report window says it is public first, and offers no server rules or
  forwarding there.
- **Nostr, direct messages (stage N4)** — private talks as NIP-17 has them: each message
  sealed with your key and gift-wrapped by a throwaway one, so the relays see neither
  who wrote, nor when, nor what; sent to each person's relays for messages (kind 10050)
  and a copy to yours. They come into the direct messages lane as conversations, a talk
  opens as a thread, read marks are kept in the profile; old NIP-04 messages are read
  too. A remote signer does the encryption, so the key stays there.
- **Nostr, mutes, bookmarks and lists on the relays (stage N5)** — NIP-51: muting,
  bookmarking and lists (follow sets, with their own lanes) are kept on the relays, so
  your other Nostr clients see them; what fedtail adds is private, encrypted to you
  (`nostr.private_lists`), and public entries are read too.
- **Nostr, signing in to relays (stage N5)** — a relay that refuses for want of it
  (NIP-42: relays for messages, paid, private ones) is signed in to with your key and
  asked again; `nostr.relay_auth = false` never signs in.
- **Nostr, communities, groups and public chats (stage N5)** — the ones you belong to come
  as lists, each with its lane; join by making a list named with the place's address, leave
  by deleting it. The editor's "who sees it" posts into one (a community, a group — with a
  title, a thread —, a public chat), and answers there stay there. Also lanes of one relay
  and of your relay set (`channel:relay:…`, `channel:relays:…`).
- **Nostr, answers under articles and other posts are comments (NIP-22)** — not plain
  notes, as other clients expect.
- **Nostr, calendar events of your own** — ≡ → "New event" (a day's or a timed one, where,
  a description); and a day's event's end read as NIP-52 says (exclusive), no longer a day
  too long.
- **Nostr, articles and events can be edited** — a new version under the same address. A
  plain note can't be (Nostr has no edits): its menu no longer offers Edit.
- **Nostr, more of NIP-51** — the mute list's words and hashtags as a filter that hides,
  muted threads in it (their mentions quiet), bookmark folders (bookmark sets), pinned notes
  on your profile, followed hashtags (their posts in Home).
- **Nostr, more kinds read** — pictures, videos, voice messages (answers in a thread),
  highlights, wiki pages, ads, live streams, web bookmarks, threads (NIP-7D), files, code
  snippets; old `#[n]` mentions; a note's subject as its title; an unknown kind by its `alt`.
- **Nostr, log in with a seed phrase** (NIP-06) — its checksum checked; the words kept
  nowhere.
- **Nostr, more on a profile** — the person's status, accounts elsewhere, badges (the
  really awarded only); a bridged post opens its original.
- **Nostr, nothing of yours wiped by a slow relay** — the profile, the follow list, the
  mutes, bookmarks, pins and lists were built anew on whatever the relays said in time: a
  relay that answered late, or with an older version, could leave one entry where there
  were hundreds. Now every relay of yours is waited for, the newest version seen is kept
  here and wins over an older answer, and when no relay answers nothing is published.
- **Nostr, a name@domain only when the domain says so** (NIP-05) — anyone could appear as
  `jack@…`; the npub is shown till the domain confirms the key. **Zaps counted only when
  genuine** (NIP-57's checks: the request inside, the sum, the recipient's wallet key) —
  and a zap to your post comes among the notifications. `nostr.web_checks`.
- **Nostr, the profile edited whole** — the picture and the banner, the Website, ⚡ and
  NIP-05 fields besides the name and "about". With no inbox for messages, one is published
  before your first post, and a new account's relay list too (`nostr.publish_relays`).
- **Nostr, fixes** — a message that came while a remote signer didn't answer is opened
  later, not lost; taking a like back took your emoji reactions and dislike of that post
  with it — now only the like goes; a vote goes to the relays its poll counts on.
- **Nostr, zaps of a sum you choose** — ⚡21 / ⚡100 / ⚡1000 among a post's reactions
  (`nostr.zap_amounts`), and "⚡ Zap" on a profile, to a person.
- **Nostr, messages the old way when asked** — `nostr.dm_legacy`: to one with no NIP-17
  inbox, NIP-04.
- **Nostr, proof of work** (`nostr.pow`, NIP-13) — and the work a relay asks for done and
  the event sent again; a protected post (NIP-70) isn't copied into a repost; articles and
  other non-notes reposted as kind 16.
- **Nostr, dislikes, your likes and a post's quotes** — 👎 is a reaction "-" (NIP-25), with
  its count; the Likes lane; who quoted a post.
- **Nostr, zaps (stage N6)** — each post's zaps (NIP-57 receipts) show as a "⚡<sats>"
  reaction counting them. With `nostr.zaps = true` and a wallet (`nostr+walletconnect://…`
  typed after your key at login, kept in a file of the profile's), reacting ⚡ sends
  `nostr.zap_sats` sats through the author's Lightning address and your wallet (NIP-47).
- **Nostr, the key to another device (stage N7)** — ≡ → Sync → "Nostr key" (or
  `fedtail sync nostr-keep` / `nostr-take`): the key goes through the sync journal sealed
  by a password of its own (NIP-49 ncryptsec); another device logged in by npub takes it
  back with that password and can write. `sync.nostr_key`.
- **The live stream's handshake checked right** — the WebSocket key's constant had two
  digits swapped, so every server's answer was logged as "not what was expected".
- **The settings window says what its switches are** — "Show settings:" before "Main ·
  Advanced"; "Look of the whole interface: Full · Standard · Minimal" is a card of the
  "Presets" page with words on what it changes, not a row of bare buttons under the search;
  both levels list the chapters numbered without a gap (Main lacked Sync and the new Server
  software: 12 was followed by 14, 14 by 16; Advanced lacked 1: "Own lane sets", chapter 1's
  advanced part, is "1. Own lane sets" now, after "What is on the screen"); and the cards of
  Server software are named by what each switches, not by the servers; nor do two
  cards of any other chapter share a title any more ("In a profile" ×4, "In a thread",
  "The GTK interface", "The Qt window", "The editor's "Pictures:"" — each its own now).
- **Fewer freezes** — the sidebar's count of a lane of events (Activity) is made in the
  background: the window read up to 3000 stored events itself after a list changed (1.3 s
  frozen); a lane drawn again takes the short ids of its posts from memory (a lane of bots:
  0.3 s); the settings window reads its file once, not once per option (0.65 s → 0.13 s
  to open).
- **Settings: a chapter of what servers have beyond Mastodon** — "Server software"
  (`[servers]`): Friendica's own things and the like, each switched off on its own. New:
  👎 by the 👍 (`servers.dislike_button`), the number of dislikes (`servers.dislike_count`),
  the editor's title field (`servers.post_title`) and circles in "who sees it"
  (`servers.circles`) — they were always on where the server had them. Friendica's
  channels (foryou, discover…) are a lane's source: `channel:<name>`.
- **Where a post was written** — a post with a place (Friendica, Hubzilla, Streams send it)
  shows "📍 Berlin" in its head, a link to the map (`card.place_mark`).
- **Bookmark folders and the server's bubble** — "Into a bookmark folder…" in a post's ⋯
  menu where the server has folders (Pleroma, Akkoma; `post.bookmark_folders`),
  a lane of one folder from the source `bookmarks:<id>`; the source `server_bubble` is the
  server's own bubble timeline (Akkoma). Server info's check asks for both.

## 0.25.6 — 2026-12-14

- **A thread opened while fedtail still connects opens once it has** — asked in the first
  moments (a link, a key pressed early), it failed at once with no connection yet, and
  the terminal's thread screen stayed on "loading"; now it waits for the connection
  (up to 20 s, then "connecting…").
- **A lane's number follows `feed.count_filtered` at once** — switched off (or on) after
  the lane was counted, its number still counted the posts the quick filter hides until
  the next post or read mark came.
- **The web page on a network says so, and keeps a login for a day** — when `web.host` is not
  loopback, start prints (and logs as a warning) that the page controls the account and
  listens on the network, and that its link is one-time, 15 minutes; the browser's cookie
  lives `web.lan_login_days` (1) at most instead of `web.login_days`. The Docker image
  (0.0.0.0 inside, the port published by `-p`) says a calm note instead and keeps
  `login_days` — `FEDTAIL_BEHIND_PORT_MAP`.
- **A feed with a DTD is not a feed** — RSS/Atom and WebDAV listings are parsed by one small
  module (`core/xmlsafe`) that refuses any DTD or entity before expat expands it.
- **Help: a refused link is drawn as its text** — GTK's help/preview no longer shows a link
  whose address `safe_href` refused (a `javascript:` one) as a link.
- **Image prefetch forgets the older half** — at the cap of remembered addresses, not all of them.
- **Security: a video's frame never goes through ffmpeg's network** — the frame of a video
  (`feed.frame_from_video`) was taken by `ffmpeg -i https://…`, which resolves and follows
  redirects and playlists on its own, past the address checks. Now the video's first 64 MB
  are downloaded through the same checked path as pictures (every redirect checked and
  pinned, a 0600 temp file) and `ffmpeg` gets only that local file (`-protocol_whitelist
  file`, the container forced by its first bytes, so a playlist is never read as one); the
  phone's grabber takes a file path too. A video whose index sits at its end gets no frame
  from the first 64 MB (tried again next day).
- **Security: an unresolvable name is refused** — `remote.check` / the pinned connection
  let a name through when its lookup failed and let the system resolver connect on its own;
  now a failed lookup is a refusal everywhere.
- **Security: your own server is an exception per request, on its own port** — the
  public-address exemption for your server was kept forever on the shared session, for any
  port, and not pinned. Now it is passed per request (a thread-local, the session pool stays
  shared), `Core.own_hosts()` gives `(host, port)`, a redirect to the same host on another
  port is refused, and your own (private) address is resolved and pinned like any other.

- **Several accounts in one window: one redraw for the lists** — every account's Core said
  `lists_changed` on its own and the window rebuilt the sidebar and redrew every lane per
  account; `MergedCore` now gives one event per burst, with the lists of all accounts.
- **Friendica, in the core** — a server whose version says "Friendica" is recognised
  (`protocols/friendica/`, a thin protocol on top of Mastodon's): no stream, no filters, edit
  history or trends offered, and its own: dislikes (`Core.dislike`/`undislike`, who
  disliked, `View.can_dislike` — one rule for every interface: my account on Friendica, the
  post from Friendica or Hubzilla), a post's title and posting to a circle (`Core.post(…,
  title=…, circle=…)`). A post now knows its `origin` — the software of its server (Friendica
  says it; for the rest the author's server's nodeinfo, in the background) — and the new
  `card.origin_mark` (on) turns the asking and the mark off. The page's post JSON has `title`,
  `dislikes`, `disliked`, `origin`, `can_dislike`; `/api/act` takes `dislike`/`undislike`.
  Every interface draws it: a 👎 with its count next to the like where the core allows it
  (a right click or ⋯ — who disliked; `z` in the terminal), a quiet word in the card's head
  naming the post's software (`card.origin_mark`), a post's title as a bold line, the editor's
  Title field and "Circle: name" among the visibilities (not in the quick input line).
- **Pictures in a post's text, where the author put them** — in every interface. Friendica,
  Hubzilla and Akkoma let an author put pictures between paragraphs; Mastodon and GoToSocial
  give such a post with the pictures taken out and in a grid at the end. For a post with
  pictures from a server in the new `media.inline_images` (default `friendica`, `hubzilla`,
  `akkoma`; `[]` — never) the core asks the author's server for the post's object once,
  without a token, cuts its text at the pictures into blocks, matches them to your server's
  copies and keeps them with the post. The card then shows the text and the pictures in
  turn; a picture opens the viewer among all of the post's pictures, the grid under the text
  keeps only those not placed. The terminal draws a picture in its place in half blocks or
  chafa's symbols (`tui.pictures`), or a `[picture N: description]` line.

## 0.25.4 — 2026-12-13

- **The phone starts much faster.** It no longer waits for a whole round over every lane
  before the first screen: with posts kept from before, the lanes open on them at once and
  the round fills them in place, as the windows do (on a slow network the start took half a
  minute). Every interface's connect no longer asks the server for the lists and who is in
  each one, then counts every lane again: the lists as last heard come at once, and the first
  round asks the server.
- **The phone's start says what it waits for.** Under the opossum: "Starting fedtail…",
  "Connecting to social.example…", then — the first start after logging in — "Getting the
  lanes: Home (3 of 12)…", not one "Loading the lanes…" over all of it. A start's times are
  in the session log (debugging mode) and in logcat.
- **A reply's cursor stands right after the author's name** (Qt, GTK): the editor moved it
  to the end once shown, past the copy of the others (`post.reply_mentions = "cc"`).
- **A start no longer fails on the database's one-time clean-up.** Converting an older
  `state.db` to give freed space back could meet a statement still open for a moment and
  stop the start (on the phone: its error screen); it now waits for the next start.
- **The phone no longer closes now and then as a lane opens.** While the pictures came in, the
  lane held its place by scrolling from inside the list's own layout, and Android threw
  (seen once in 15 test runs on Android 11); it now scrolls at the next frame.
- **The phone starts its core once.** A background round the system woke together with the
  app could see no core yet while the screen was making one, and made a second one over
  it — the first thrown away, its requests made twice; the round now waits for that start.
- **The web page and the phone open a lane of events on its first unread event.** Activity (likes, follows, boosts and no posts) opened at the newest end; the core's start now names the event row, and the page and the phone stand on it, as on a post.
- **A field's frame stands out at the foot of a gradient bar too.** In the themes with
  glossy bars (MRA blue and the like) the input line under a lane sat on the bar's darker
  end, and its frame there was 2.4:1 — it read as switched off; the automatic frame now
  keeps 3:1 against both ends of every gradient, in every interface.
- **Switching a kind of posts off in a lane (the funnel) keeps the reading place.** With
  the cards around the place gone, the card that took it stood a screen or more below, and
  the lane showed the old read posts before it; now it stands where the one going stood.
  The log says what the funnel was and which card held the place before and after.
- **A lane with events (Activity, To me, Requests) no longer throws the screen dozens of
  posts down when it is drawn again.** The event rows made anew were measured before their
  card was shown (4 px), so every place of the lane shrank for a moment and the screen
  went with it; the log's "the screen moved … by itself" also says now when the card it
  names is not yet put at its new place.
- **Every automatic behaviour and every always-shown element has its switch** (checked
  against the feature list). New keys, all at today's behaviour: `window.thread_tools` (the
  buttons of a thread's header: follow, open every warning, "↓ N new", refresh),
  `window.profile_tools` (the buttons under a profile's header, in every interface),
  `window.poll_state` (the "updated at 14:32" words), `window.fresh_counts` ("of them new"),
  `window.dm_newcomer` ("New in this private talk"), `window.explain_empty` (an empty
  Federated or Local says the server turned it off), `reading.own_posts` (your own posts
  come in read), `server.error_repeat_minutes` (the same error shown again after so long;
  0 — every time); `window.lane_tools` has "follow_tag" (the Follow button of a hashtag lane), the phone obeys `window.thread_tools` and `window.profile_tools` too; `card.post_parts` has two words more, `"edited"` and `"bot"` (a config
  written before gets them added at the first start). The feature list names the real key
  of each entry that said none.
- **The settings, rewritten: two levels, "Main" and "Advanced", and a third look.** The
  settings window (Qt, GTK), the settings place in the terminal, tv and on the page, and the
  phone's page have a switch at the top (`window.settings_advanced`: which level opens first).
  "Main" is the ready sets only: "Lanes as in:" (fedtail, Mastodon, Tusky, Phanpy, Fedilab or a
  set of your own, each with its words), "Look of the whole interface:" and, chapter by chapter, the settings most
  people want. "Advanced" has your own sets of lanes (with a button to the lane editor), "What
  is on the screen" (the detailed choice, which used to hang at the end of Appearance) and
  every rare setting in its chapter. The search looks through both and marks the advanced
  ones. The new look "Standard" (`fedtail --look standard`) is what Mastodon's web page and
  Tusky show: reply, boost, like and ⋯ under a post, no thread button, no hover tools, a plain
  editor. Several explanations that read badly as a title (the GTK screen-reader option, "The
  order", "Whose scheme", the web page's address and port, the backup folder…) were reworded
  in both languages; `feed.older_ahead` joined "What is on the screen".
- **A lane shown again opens on what is new, not where it was scrolled last.** A lane the
  Qt or GTK window keeps drawn and that changed while another was in front came back
  where you had scrolled it — Activity, among the old events where you answered a follow
  request, with the new like far below, out of sight ("the third time"). Now with news
  in it (a request waiting is none) it is drawn as opened: the divider over the first new,
  the screen there; without news the place stays. One rule for both, in `LaneModel`.
- **A reply puts the author you answer first and the others after your words**
  (`post.reply_mentions`, the author's wish). The reply box used to fill with a whole
  bunch of addresses before the cursor, to be cut down by hand. Now (`"cc"`, the default; a
  config written before is moved to it) it starts with the post's author and the cursor
  right after, and everyone else the post mentions stands as a copy on a line of its own
  after your text: the same people as before, so the thread stays compatible with Mastodon
  and other clients. `"all"` — all of them in front as before; `"author"` — the author only;
  `"none"` — nobody (the reply still goes in reply to the post). Never yourself, no one
  twice; a private message always keeps everyone. In every interface and on the phone.
- **All accounts in one window: "My posts", "To me" and the rest merge whatever lane set
  the other profiles have.** A profile of its own preset had no lane of that name, and the
  window showed the main account's posts only; now the other accounts' lanes follow the
  window's (the main profile's), their config files untouched.
- **`net.proxy` takes `socks4a://host:port` too** (beside socks5, socks5h and socks4; PySocks).
- **A post's author name and time can be selected and copied; the "+N" of folded tags opens
  the rest.** The display name, handle and time of a card's head are selected with the mouse in
  the Qt and GTK windows and on the page (a click on the link still acts), and the ⋯ menu has
  "Copy the name" and "Copy the time" (every interface). In a paragraph of hashtags folded
  to "… +3" the "+3" is a link: it lists the other tags, each with its usual menu; the ⋯
  menu has "The other tags (+N)…" for the tags past `feed.mute_tags_shown` (the terminal too).
- **Back up your lists from the server into a folder** (a tester's wish). ≡ → "Back up my
  lists…" in every interface but the phone, or `fedtail --backup [DIR]`, reads whom you
  follow, your followers, mutes, blocks, blocked servers, bookmarks, lists with their
  people, followed hashtags and filters, page by page and gently, and writes a dated folder
  (`name@server_date_time`, finished whole or not there at all): the people, servers and
  bookmarks as CSV in Mastodon's own export formats (Settings → Import and export on any
  Mastodon server takes them back), the tags and filters as JSON, `backup.json` with the
  totals. `backup.dir` (default: `backups/` in the profile's data folder), `backup.days`
  (by itself once in so many days, 0 — by hand only), `backup.keep` (how many of its own
  folders stay, default 10), `backup.pause_ms`.

## 0.25.3 — 2026-12-08

- **A video with no picture anywhere gets a frame taken from the video itself.** Akkoma and
  Pleroma make no picture for a video, and when your server wouldn't fetch it either (and
  the author's server gave none), the card was a grey tile. Now a frame from the first
  second is taken in the background from the video on the author's server — `ffmpeg` on a
  computer (a recommended package; without it the tile stays), the system's own decoder on
  the phone — and drawn as the video's picture; only public https addresses, never your
  own server, no token. The tile says the file's size too ("▶ video · 12 MB", from a
  `HEAD`). `feed.frame_from_video = false` — the tile only.
- **A look — "Full" or "Minimal" — in one press, in every interface.** The settings
  (the Qt and GTK windows, the terminal, tv, the page and the phone) start with "Look:
  Full · Minimal", and `fedtail --look full|minimal` does the same from a terminal
  (`fedtail --look` alone says which look the config makes now). A look
  is no key of its own: it writes the ordinary ones into `config.toml`, the comments kept,
  and each can be changed after. "Minimal" sets `ui.post_buttons = []`,
  `ui.post_counts = false`, `ui.post_parts = ["time"]`, `ui.visibility_mark =
  "private"`, `ui.hover_tools = []`, `ui.bookmark_button = false`,
  `ui.lane_tools = ["filters"]`, `ui.sidebar_parts = ["counts"]`,
  `ui.status_bar = "messages"`, `ui.tab_close = false`, `post.editor_parts =
  ["visibility"]`, `post.char_counter = "near"`, `post.format_bar = "off"`,
  `tui.key_hints = false`, `tv.shadows = false`, `tv.desk = false` and `feed.older_ahead = true` (the "Older…" button goes from the lane's tools, so the older posts come by themselves); "Full" puts them
  back to the defaults. The label says "Look: custom" once the keys match neither. The
  settings are read at the start, so the words after a press say "takes effect after a
  restart".
- **"What is on the screen": every switch of what is drawn on one page of the settings**
  (every interface), at the end of "Appearance": the buttons and parts of a post, the
  lane's and the window's tools, the status bar and tabs, the editor's buttons and
  counter, the terminal's hints, tv's shadows and desk, the phone's strip — in groups
  "What is on the screen · <the chapter it comes from>". The chapters keep the file's
  numbers; the file keeps the keys where they were.
- **A settings form no longer undoes what was changed elsewhere meanwhile** (the web
  page, the terminal, tv: their forms send a whole chapter). A field left alone put back
  the value it was drawn with — over a look pressed since, another chapter or another
  window. Now only what was changed in the form is written; a field changed both here
  and elsewhere takes the value from here, and the message says so.
- **A video with no still frame says where a click takes it** (the windows): "click to
  play" when it plays here (`media.video_player = "internal"`), not "click to open in the
  browser".
- **`tui.show_context` is gone: `card.show_reply_context` says it for the terminal too.**
  Two switches did the same in the terminal; a config that still has the old one gets a
  warning naming the new one.
- **The terminal's line of key hints, tv's shadows, desk pattern and frames, the phone's
  strip of lanes and thread reply bar can be hidden.** `tui.key_hints = false` — no line
  of keys at the foot of any screen of the terminal and tv (tv's status line; Textual's
  command-palette hint with it); the keys work as before and the ≡ menu key stays.
  `tv.shadows`, `tv.desk` (a plain desk instead of the ░) and `tv.frames` (no frame or
  title bar: the window is its content, the lane's title is then in its own title line;
  with frames that line no longer repeats the window's title) — dialogs keep their frame
  and the menu bar never goes. On the phone `phone.lane_strip = "off"` takes away the strip
  of lanes over a lane (the overview, swipes and the switcher still change lanes) and
  `phone.thread_reply_bar = false` the "Reply in thread" bar (the ↩ by each comment stays).
  The settings window has a tick or a choice for each.
- **The post editor's buttons and strips can be hidden, each apart, and the character
  counter set to "near" or off** (every interface). `post.editor_parts` lists what the
  editor draws (`attach` 📎, `emoji` ☺, `poll` 📊, `cw` ⚠, `visibility`, `language`,
  `title` — the strip of the inline editor: ⤡, the title, ✕ — `more` — the ⋯, and
  `hints` — the general tips under the text); a word left out is gone, while Esc, a file
  dropped into the text and ":name:" completion work as before; without `visibility` the
  post goes with `default_visibility` (a reply never wider than the post answered).
  The warnings (a text over the limit, a private answer bringing in someone new, a chain's
  parts) stay without `hints`. `post.char_counter`: `"always"` (the default), `"near"`
  (from 80 % of the limit, over it, and for a chain) or `"off"` — a text over the limit
  is still told, in a line of its own. The settings window has a tick for each word and
  a choice for the counter. The terminal has no 📎 📊 ⚠ buttons (Ctrl+O), the phone no
  title strip; the split layout's input line is not touched.
- **The windows' status bar and tab bar can be hidden** (the Qt and GTK windows; the other
  interfaces have neither). `ui.status_bar`: `on` (as always), `messages` (the bar comes
  while a message is shown, then goes) or `off` (never — an error still shows for its
  time, it has no other place; the sync mark and slow mode go with the bar).
  `ui.tab_bar = "off"` — the tab bar is never shown (`auto` is as before); `ui.tab_close =
  false` — no × on a tab (the middle button and Ctrl+W still close; `pin_tabs` as before).
  The settings window offers all three.
- **The tools over a lane and the window's own tools beside the lanes can be hidden, each
  apart** (every interface). `ui.lane_tools` lists what stands over a lane and at its end
  (`info` — the note and "N new" by the title, `filters`, `conversations`, `media`,
  `to_new` — on the phone the floating "↓ N" too, `read_all`, `clear`, `refresh`,
  `older` — with `older_ahead` the lane still loads by itself); the title stays, a header
  left with nothing is not drawn; the terminal knows only `info` (the line over the lane).
  `ui.sidebar_parts` lists `account`, `write` (every "Write" / ✎ outside the editor),
  `search`, `wide` (↔), `columns` (❯) and `counts` (the unread numbers by the lanes); the
  ≡ menu button never goes. The settings window has a tick for each word. The page's ↔
  button is wired in a normal start too (it was only in the login-only one).
- **Every part of a post's card can be hidden, and the mark of who sees it** (every
  interface). `ui.post_parts` lists the parts (`avatar`, `handle`, `time`, `unread`,
  `alias`, `via`, `reactions`, `replied`); a word left out is gone — the name stays when
  the handle goes, the thread still opens from its button or Enter when the time goes;
  the terminal has no pictures. Where a theme shapes a part (the unread mark, where `#abc`
  stands, the pictures) both must allow. `ui.visibility_mark` — `"always"` (the default),
  `"private"` (only on a post that is not public) or `"off"`; the "DM" plate is still
  `ui.direct_highlight`'s. The settings window has a tick for each part and a choice for
  the mark.
- **Every button under a post can be hidden, the ⋯ too, and the numbers by them**
  (every interface). `ui.post_buttons` lists the buttons (`reply`, `boost`, `like`,
  `thread`, `more` — the ⋯, ⋮ on the phone); a word left out is gone everywhere, from a
  lane's own `buttons` rule too, and what it did goes into the post's menu; `[]` — no
  row under the post at all (no strip, no padding). Without `more` the menu opens on a
  right click on the card (Qt, GTK, and now the page), on the phone a long press.
  `ui.post_counts = false` — no numbers by the buttons; in the terminal the line of
  counters keeps only my own marks (★ liked, ♻ boosted) and goes if there are none. The
  settings window has a tick for each button.
- **The terminal and tv honour `ui.command_line`** as the windows do. Off (the default)
  the command line isn't drawn: `:` shows it, Enter runs the command and hides it, Esc
  hides it — so the line at the bottom of the terminal and tv is gone unless asked for;
  `ui.command_line = true` brings the always-there line back.
- **A lane's `buttons` rule rules the page too.** The web page drew a "↗" link under
  every post besides the buttons, so a lane whose rule left "open" out still had it; the
  page now draws only the buttons, as the windows and the phone do.
- **"Edit the picture…" where it can be seen** (the Qt and GTK windows). It was only inside the description, opened by a double click on the thumbnail that nothing pointed at; now a button by the attached picture, and both it and "Description…" in the thumbnail's right-click menu. `post.picture_edit_button = false` — no button, the double click as before.
- **Pillow is required now** (every package and build). The picture editor, fitting a
  photo to the server's limits, WebP and AVIF in the GTK window and pictures in the
  terminal all use it, but it came only with the terminal's extras, so the Qt and GTK
  packages and the one-file builds lacked it and the editor silently vanished. Now the
  deb `fedtail-common` depends on `python3-pil`, `pip install fedtail` installs Pillow,
  the Arch and RPM packages require it, and the one-file builds and the Flatpak carry it.
- **A video your server wouldn't take shows its picture** (every interface, the phone
  too). A video too big for your server, or of a type it doesn't take, came as a file
  line. Now fedtail asks the author's server, once per post and without your token (it
  sees only the IP): the post's ActivityPub object (a PeerTube video's own thumbnail and
  length, an attachment's cover), then Mastodon's public API for the still frame. The
  attachment is drawn as a video with that picture and ▶ and plays from the author's
  server on a click; with no picture found, a video tile all the same.
  `appearance.media_from_origin` (on by default); `false` — a file line as before.
- **The editor laid out by one idea** (the Qt and GTK windows, the page). Its buttons had
  piled up in three rows as features came. Now: by the text — what goes into the post,
  the formatting and, after a line, what is put in (a file, an emoji, a poll, a warning),
  equal squares with tooltips; when the column doesn't fit, these four move to a column on
  the other side. Under the text, once something is attached — the attachments with what
  is theirs alone ("Pictures: …", "Sensitive", "Remove"). At the bottom — how the post
  goes: who sees it, its language, "Later", and at the right "⋯" (a new draft, the
  drafts, discard, close), the preview and "Send". The split layout is as it was.
- **An answered follow request no longer makes the lane jump.** Accepting a request in
  Activity (or any lane of events) drew the lane seven times in two seconds, the rows
  jumping and the window freezing for a moment: the answer, the server's notification and
  the next round each drew it whole. A burst of events now draws a lane at most twice (at
  once, and once after), in the windows, the terminal and on the page; the core no longer repeats the
  round's events for a request already answered.
- **A simple picture editor before sending.** "Edit the picture…" next to a picture's
  description: crop, turn, brightness, contrast, a rectangle, an oval, a line, an arrow,
  a pencil, words — in the windows, on the page and on the phone. A copy goes; your file
  isn't touched. `post.picture_editor = false` — no editor.
- **Markdown in others' posts drawn as meant.** Mastodon knows none, so **bold**,
  *italic*, `code`, lists, quotes ("> ") and ```code``` came as typed; only ~~struck~~
  was drawn. Now all of them are (`appearance.text_markup`), in the windows, on the page
  and the phone; a post its server marked up itself is left as it came.
- **One post's pictures otherwise, the settings untouched.** "Pictures:" in the editor
  (every interface): whole without loss (a long screenshot readable), crushed, 480 px, the
  original with its EXIF, or one's own — "jpeg 70 480". The presets are
  `post.picture_presets`; the choice is kept in the draft. `post.picture_choice = false` —
  no chooser.
- **The phone: the relief frames the editor's field, not its count.** With
  `appearance.relief` the frame of light and shade went round the field and the
  "0 / 5000" under it as one box; now along the field alone.
- **The phone: back from a profile, the list is where it was left.** Someone's
  followers (or any list of a place, a profile's posts), a person opened, Back — the
  list stood at its top again, and going through them one by one meant scrolling down
  each time.
- **The terminal's mouse can be told off its moves** (the terminal and tv:
  `tui.mouse`). In a tester's urxvt and xterm moving the mouse over fedtail scrolled the
  text and did things of its own. `"clicks"` asks the terminal for clicks and the wheel
  only, `"off"` leaves the mouse to the terminal (its own selection of text); `"all"`,
  as before, is the default.
- **A thread opened again is opened anew** (the windows). Opened a fifth time while its
  tab was still open, a thread showed the lights and the "you came from here" of the
  first opening and nothing that came since: its tab was only brought forward. Now it is
  read again from the server, lights what is new now and stands on the post it is opened
  from (`threads.reopen_anew`, on; off — as before). In GTK a thread opened from another
  of its comments no longer gets a second tab. The web page, which has no tabs, kept the
  lights of the first opening as well when the same thread was opened again; now it
  opens it anew too.
- **"Who liked" and "who boosted" show the people again** (the windows). The tab said
  "shown: 6" over an empty page: the rows went into a part of the page that was empty
  when first laid out and was never laid out again. The same for suggestions and the
  directory.
- **No more "ℹ️ Note from …: 1 attachment in this status was not downloaded" in the
  text.** A GoToSocial server that won't fetch a big attachment drops it from the post
  and writes a note with its link at the end of the text. The note is taken out and the
  link becomes the post's attachment again: a clip plays in the player like any other,
  a picture is shown.
  Posts kept from before are read the same way, in every interface. Under such an attachment a
  muted line says it is too big for your server and plays from the author's
  (`media.far_mark`, on by default).

## 0.25.2 — 2026-12-03

- **The phone: square corners and the relief too.** `appearance.corners = "square"` and
  `appearance.relief` were the windows' and the web page's only; the phone drew
  Material's rounded controls whatever was set. Now its buttons, fields, chips, cards and
  sheets lose their rounded corners, and with the relief buttons stand raised and fields
  sunk in a frame of light and shade (a pressed button doesn't sink: Material's own
  feedback stays).
- **The window doesn't wait for the database to draw a card or keep a draft.** Drawing
  cards noted each new post's short name (`#a3f2k`) in the database, and the editor
  saved its draft there as one typed, both on the window's own thread and both waiting
  while a clean-up held the database (6.6 s frozen in a tester's log). Now the names are
  worked out from what is read and the draft is written at once when the database is
  free; otherwise both wait in memory for the store's background thread, and are found
  there meanwhile.
- **The first video opens without a second's freeze.** Qt's FFmpeg looked for hardware
  video encoders as the first player was made (1.4 s on a tester's NVIDIA card, 0.3 s
  elsewhere); fedtail never encodes video, so none are looked for now (the windows; a
  `QT_FFMPEG_ENCODING_HW_DEVICE_TYPES` set by hand still wins).
- **Where to write a post is set in "Writing", not in "Window".** `compose` (a panel
  or a window of its own) and `compose_size` were looked for among the writing options
  and stood among the window's (a tester). They are `post.compose` and
  `post.compose_size` now. A file that has them under `[window]` reads as before;
  `--update-config` and the settings' "Add the new options" move the lines with their
  explanations (the person's own notes stay where they are), and a change made in the
  settings is written to the new place, the older line taken out.

## 0.25.1 — 2026-12-02

- **"Sending…" no longer hangs for a minute and a half until a second click sends at
  once.** By a tester's log the post was never stuck behind anything: it went out on a
  connection to the server kept open from before, which a router or a proxy on the way
  had dropped without a word. The request was written into it and the answer waited for
  until the timeout (90 s; threads and pictures waited 30 s and 12 s the same way, a
  few times an hour), while the same request on a new connection took 0.1 s. Now a
  connection that sat idle longer than `server.idle_seconds` (30) isn't used again: a new
  one is made, and TCP keepalive probes keep the open ones alive or find them gone — for
  the API, the pictures, other servers and sync, in every interface and on the phone.
- **The terminal: End goes to the last post, not only to the lane's end.** Home, End,
  PgUp and PgDn scrolled the list of posts and left the cursor where it was: End showed
  the last post, and the next `j` went on from the old one. Now they move the cursor —
  to the first post, the last, a screenful on or back — in a lane, a thread, a profile
  and a place, in `--ui tui` and `--ui tv`.
- **The terminal: the post under the cursor is a bar at its side, not a block of
  colour.** The whole post in the theme's cursor colour, its words bold, was too bright in
  monokai and most themes, and a "you replied" line in its link colour on it could not
  be read. Now a bar down its left side and a faint tint mark it, the words in their own
  colours (`tui.cursor = "bar"`; `"fill"` — as before).
- **The window no longer freezes for seconds behind the database or the log.** By the
  log of a real profile the worst freezes (27 s, 10 s, 7 s) were the window waiting:
  for the database's lock while the poll's clean-up worked out what to keep (22 s,
  holding it all the while), counting the badges, and for the log file while another
  thread wrote. The clean-up works that out on a connection of its own now, the read
  marks are answered from memory when the database is busy, and the log is written by
  a thread of its own — no thread waits for the disk.
- **A post goes out at once on a slow server too.** It waited in one queue with what the
  window asks for — a thread, a profile, counters — and on a slow server, with four of
  those timing out at 30 s each, the editor stood "sending" for a minute while the same
  post sent again went at once. Posts and edits have workers of their own now, in every
  interface.
- **No network for a moment no longer pops up "Sync failed".** A phone losing it again
  and again (a lift, a tunnel, another cell) said "Sync failed: cannot find the server"
  each time, everything else working. The Sync page shows it at once as before; a message
  comes only once it lasts `sync.net_quiet_minutes` (15) in a row.
- **A restart from a terminal stays on it.** "Restart" started a detached copy: run from
  a terminal, the new fedtail went on like a daemon, its output nowhere, the terminal
  given back to the shell. Started from a terminal (Linux, macOS), the process now
  becomes the new fedtail as it ends — the same terminal, the shell still waiting for
  it; from a desktop's menu, the detached copy as before. In the Qt and GTK windows.
- **The new options of a version are written into the config without a terminal.**
  `--update-config` was the only way to them: started from a menu, the file never got
  what a new version brought, and on the phone there was no way at all — its config
  stayed as its first version wrote it. The settings now show "Add the new options (N)"
  while the file lacks some — in the Qt and GTK windows, on the web page, in the
  terminal and on the phone; a press writes them into their chapters with their
  explanations, your values untouched, the old file in config.toml.bak. The notice at
  the start points to it.
- **The config edited by hand is put to work from the menu.** Most options are read at
  the start, and after editing the file the only way to apply it was the terminal. ≡ now
  has "Restart — apply the config", and the settings window offers Restart as soon as it
  sees the file changed outside, in the Qt and GTK windows.
- **Square corners and a relief, over any theme.** `appearance.corners = "square"` leaves
  not a rounded corner — buttons, fields, cards, tabs (`"theme"` — as the theme has
  them); `appearance.relief = true` raises the buttons and sinks the fields with a frame
  of light and shade in their own colours, a pressed button sinking, as on the desktops
  of old. In the Qt and GTK windows and on the web page.
- **The post window's buttons wrap in a narrow window.** On a screen turned upright the
  row under the text squeezed its buttons side by side, their words cut and running into
  each other; now the row wraps, each button as wide as its words (Qt; GTK wrapped
  already). The "Emoji" button no longer shows its ☺ twice.
- **The post panel moves.** Pinned in the middle of the window it hid the lane one
  wanted to read while writing. Dragged by its title it stands anywhere in the window,
  and the next one opens there too; a double click on the title brings it back to the
  middle. Its tooltip names `window.compose = "window"` for a window of its own. In the
  Qt and GTK windows.
- **Video through a proxy plays.** The windows' player (FFmpeg in Qt, GStreamer in
  GTK) doesn't go through a SOCKS proxy: with one set it went for the server directly
  and waited — where the server is blocked, until it gave up, and only then fetched the
  file. With a proxy in use (`net.proxy`, or the system's) a video, a gif or a sound is
  now fetched to disk through it first and played from there (`media.video_via`:
  `auto`; `server` — always straight from the server, `disk` — always from disk).
- **A picture your server doesn't give comes from its author's server.** That copy was
  asked only when your server said the picture was gone (404); a server that didn't
  answer at all — unreachable, a proxy that answers every other time, a timeout — left
  the original unopened though the author's server had it. Now an original goes there
  at once, a small picture after its second, patient try. In the Qt and GTK windows.
- **A setting changes only when you mean it.** The wheel over a list or a number turned
  it as the settings window scrolled past — a setting changed unnoticed. Now an option's
  control is locked till its card is double-clicked, and what it's set to is written by
  its Save (Cancel — as it was); the wheel scrolls the page (`window.settings_edit =
  "double_click"`; `"direct"` — at once, as before). In the Qt and GTK settings windows.
- **"Later" in the post window stands in its row.** Its ⏰ came from an emoji font,
  taller than the others, and the button stood above and below the row; it is the
  theme's clock now (only the word when the theme goes without pictures), in the Qt and
  GTK windows.

## 0.25.0 — 2026-11-30

- **The terminal in Turbo Vision's clothes: `fedtail --ui tv`.** The same terminal
  interface dressed as Borland's programs of the nineties: a menu bar on top (F10,
  Alt+letter, the mouse), a grey desk, the lanes and the lane side by side in double
  frames with their shadows, a thread or a profile as a third window beside them
  (`tv.beside`), a place or the editor as a window over them with [■] to close it, the
  questions and menus as grey dialogs with buttons, the status line with the keys. Windows are tiled: F6 — the
  next one, Alt+1…9 — window N, F5 — over the whole desk. Every key, switch and place is
  `--ui tui`'s. Two themes of fedtail's own, `turbo` and `amiga` (AmigaOS / AROS grey),
  for it (`tv.theme`) and for the plain terminal too (`tui.theme`).
- **A post comes once for all the lanes, not once in each.** A boost was a repeat only
  within its own lane: a post of someone followed came into home and then again into a
  list of bots with their boosts, and what one bot boosted came again with the second's
  and the third's in the next lane — a feed of recommendations repeated two, three, four
  times over. Now a boost of a post that came into fedtail before, in any lane, as itself
  or boosted, is not shown and makes no news (`feed.repeat_across_lanes = false`, the
  default; `true` — as before). The very same boost in home and a list at once is no
  repeat; a boost of yours always shows.
- **The terminal no longer falls over when a screen is closed as it opens.** Esc right
  as the editor came up (or a dialog answered at once) took the screen down while it was
  still being built; its own start then looked for what was gone, and the whole terminal
  fell. Now the screen leaves at once and is taken down once it is built.

## 0.24.4 — 2026-11-29

- **Fields to type in no longer look switched off.** In Point on KDE every field of the
  settings was white on a white card with a frame of 2.75:1 — 2:1 at a 125 % screen
  scale, where a one-pixel line falls between two pixels — and the spin boxes kept
  Breeze's own 1.35:1. Now, in every theme, a field's frame stands at least 3:1 apart
  from the field and from what it is on (WCAG 1.4.11), two pixels wide at a fractional
  scale; spin boxes, date fields and the other editors take the theme's frame too; the
  focused field's frame is no paler than the rest; a field switched off has a colour of
  its own (Contrast and Terminal drew it as on). New theme colours: `field_focus`,
  `field_off` ("auto" works them out); `field_border`'s "auto" is now chosen by
  contrast. The windows (Qt, GTK), the web page and the phone alike; tools/qt_tour.py
  checks every field of every window it opens.
- **Python 3.11: the window no longer falls over after a while with PySide6 6.12.** That
  PySide loses a reference to None at every base event handler called from Python, and
  on Python 3.11 the program died with "Fatal Python error: deallocating None" (3.12 and
  newer don't mind; PySide6 6.11 and older don't do it). `pip install fedtail[qt]` takes
  a PySide6 below 6.12 on Python 3.11, and `fedtail --check` and the start say so, with
  the command, when that pair is installed. The ready-made builds carry their own Qt and
  were never touched.
- **GTK: buttons and tabs in the theme's colours.** They were the desktop's: on a dark
  desktop a light theme's chosen tab (Silence → "Filters" in Point) came out white on
  white. Now a button is the theme's, a chosen tab or switch its accent, as in Qt.
- **Federated and Local no longer open on posts days old.** Opened again after a while, such a
  lane showed what it kept from last time — a post of the 19th right above the 29th's, as if
  the stream went on. Now, when today's posts leave a hole after the old ones, what lies past
  it goes (`lanes.browse_hole`; "keep" — as before), and till the server answers a lane
  holding only old posts says "loading…".
- **"✉ Private message" on a profile, in every interface.** It opens a new message with
  their `@handle` and the visibility "direct". Before, a profile had no way to it: a
  private talk could be started only from the talks' column of the split layout.
- **Android: the text field no longer jumps while you type.** Completions of #tags,
  @names and :emoji: now have their own strip above the field while it is focused. The
  strip came and went there at every letter and pushed the field down and back.
- **Android: the "↓ N" button stays put.** It is shown while the lane has new posts, as
  the windows' lane button is, and with none new while the newest end is away. Before,
  it showed only while the first new post was off the screen, so reading made it blink
  on and off.

## 0.24.3 — 2026-11-28

- **The AppImage on Cinnamon, GNOME and other non-KDE desktops came up in a font that
  wasn't one** — letters far apart, the settings and login windows wider than the
  screen (a tester's report). Qt without the desktop's integration names its font a
  bare "Sans", which no font is called; the colour emoji fonts fedtail puts after it
  won the match. The window now takes the desktop's own font from its settings
  (gsettings: Cinnamon, MATE, GNOME), else the face fontconfig makes of "Sans".
- **Video and sound in the AppImage and the one-file builds** (Linux, Windows): they
  were built without QtMultimedia (it lives in PySide6-Addons), so videos opened in
  the browser. CI now fails a Linux build that lacks it.
- **Line spacing in posts** — `appearance.line_spacing`, percent of the font's own
  (130 — roomier, 150 — one and a half): the Qt and GTK windows and the web page.
  Asked for by a tester.
- **The window hung for good on seeking a video by clicks** (Qt): every click and move
  of the time slider was a seek, and Qt's FFmpeg backend took one while its audio
  thread still tore down the one before — that thread waited for Python's lock, the
  window for that thread's. Seeks are spaced now: the first at once, those within
  0.3 s after it as one, to the last place (the slider, ← and →, the audio bar). That
  makes the hang much rarer; the lock itself is Qt's and PySide's (6.8).
- **The mouse onto a post crashed the window on Windows** (a stack overflow, twice in a
  morning; on Linux a freeze of a second and a half): the post made its tools anew and
  showed them under the cursor, Qt said again that the mouse came in — the tools it
  was over just gone — and the post made them anew, without end. They are made once a
  visit now.
- **A post that came late goes to the lane's end** (`feed.late_at_end`, on): a server
  numbers a post by when it was written, so one delivered hours late (two boosts held
  five hours by their server, 27.11) stood back among what was read, above the end one
  read on, and went unseen. Now it goes after what was last in the lane when it came,
  and what comes after it (that server's next held-up boosts too) goes below it; its
  card says "came late, at 15:12" (every interface); false — back by its time, as before.
- **The booster's name was black on a dark theme** (Qt): its link asked for the line's
  colour as "inherit", which Qt's rich text doesn't know; it is the line's grey now.
- **Ctrl+C ends a hung program too** (`window.ctrl_c_force`, on): a window stuck that
  way didn't hear Ctrl+C at all, only `kill -9` ended it. A tiny process beside it
  hears it: the program still there 3 s after Ctrl+C, it says so, and one more Ctrl+C
  dumps the threads' stacks into `stacks.log` and ends it. Only in a terminal.

## 0.24.2 — 2026-11-26

- **The Sync page spun for minutes on the phone** (a WebDAV folder or a folder): each
  time it opened it read the whole journal from its start, twice, looking for the key
  under a password — when none was ever put there, to the very end. The page now says
  what the sync rounds have seen (they keep that key as they meet it) and asks the
  store nothing; it opens at once in every interface.
- **The phone showed no "who sees it" in a profile**, nor in a tag, a search or a
  thread: those cards came without the card's words (who sees it, edited, bot, how old),
  which only a lane's cards had. Every card has them now, wherever it is.
- **The middle button closes a tab** in the plain layout too, in Qt (Windows included)
  and GTK — only the messenger layout's tabs knew it. A pinned tab stays.
- **Each WebDAV exchange in the log** (with debugging on): the method, the file, the
  server's answer, how long it took and how much went each way — the password never.
  A sync that stalls without an error can now be followed request by request.
- **A thread's new comments unseen in the Point theme**: the windows and the web page tint
  them with the theme's colour of the unread, and Point's is the grey of its plain border
  — a sixth of it on white could not be told from the rest. A theme whose colour of the
  unread is no colour of its own now tints them with its accent (a theme may name its own
  `card_fresh`); the same rule in Qt, GTK and the web page.

## 0.24.1 — 2026-11-25

- **Sync lost read marks of a device that was away**: a device packing its journal put
  into the snapshot only the read marks of the newest 5000 posts it kept — about a week of
  reading. A device away longer, or one that joined after the packing, never learnt what
  had been read before: hundreds of posts unread on the phone that the desktops had read,
  the counts apart for good. Now the snapshot carries all the user's read marks (up to the
  latest 50 000, posts no longer kept too), and every device sends its own once more after
  the update — the marks lost before come back.
- The phone back in sight syncs at once, as it polls: the other devices' reading showed
  there only at the next sync round, up to a minute later. And put away, it sends what was
  just read right then: a phone put in the pocket straight after reading could be frozen
  before its marks went, and the office's desktop showed the same posts unread again.
- **Like, boost and bookmark work on old posts from other servers again.** GoToSocial
  drops old posts of other servers; fedtail still showed them, and every button on them
  got "not found" — a bot's posts of a week ago looked as if their buttons didn't press.
  Now such a post is fetched again by its address and the action goes to it there. And a
  like, a boost or a bookmark the server answers "not found" is in the log with its path
  (it was left out as a feature the server lacks).
- **A server's emoji passed on without its picture**: GoToSocial lists some emoji of a
  remote post with an empty address, and every interface left `:acceptable:` as text, in
  the post and its warning. Now the picture comes from the author's server's own list of
  emoji (asked once a week, without your token; `appearance.emoji_from_origin`).
- **A thread as a flat list** (`threads.thread_layout = "flat"`): every comment in the
  order written, the newest at the bottom, no branches — a late answer to the first
  comment no longer stands above the ones written before it. `"tree"` stays the default.
  Every interface and the phone.
- The terminal's thread (and a profile's posts) could show every post twice: loaded again
  while its first load was still being drawn — a post liked, a reply come — the two drawings
  went in turns, each clearing the list and adding its rows. Now one draws at a time, the
  newest last.
- The phone's thread: the post's first words aren't said twice over the post — the count
  and Follow moved up into the bar, by "Thread #id".
- **Pictures made lighter before the upload** (an idea from a reader): a photo straight off a
  phone or a camera weighed megabytes the server stored and every reader downloaded. Now
  each kind of picture has its own settings — `post.photo_*` (JPEG, HEIC, AVIF, TIFF) and
  `post.png_*` (PNG, BMP: screenshots, drawings): `_format` — `"webp"` (by default; JPEG
  where the server doesn't say it takes WebP), `"jpeg"`, `"png"` or `""` (as it is),
  `_quality` (80), `_max_side` (2560 px, 0 — any). The copy is made anew from the pixels:
  the EXIF (where and when, the camera) doesn't go, a phone's photo stands as it was held,
  its colours are kept. Your file isn't touched; GIF, WebP, video and sound go as they are.
  Every editor: the windows', their input lines, the terminal's, the page's, the phone's.
- The windows' shrinking of a picture too big for the server turned a phone's photo on its
  side: Qt and GTK read its pixels without the EXIF's "how it was held" (Pillow did).

## 0.24.0 — 2026-11-24

- In config.toml the sets of lanes say what may be written: after every line that takes
  words of a list — `switches`, `read`, `sort`, `source`, `marks`, `buttons`… — the whole
  list stands ("⇠ posts_only, unread_only"), and before the first set a block lists every
  key of a lane and of a condition with all its words.
- A thread's new comments stay lit. Opened on a thread with new answers, they were read on
  screen at once and their mark of the new went before you looked — nothing said which
  were new. Now the comments new as the thread opened (and those that come while it is
  open) keep a tinted background until the thread is closed, in every interface and on
  the phone. `threads.highlight_new = false` — only the mark, as before.
- For a moderator: someone signed up on the server, someone sent a report — these come into
  Activity ("Other") now, said in words; `activity.admin = false` doesn't ask for them. The
  lanes' rules knew the word, but nothing asked the server and a row had nothing to say.
- The quick filters' words are data of the config too (`[lanes.switches.<key>]`: title,
  tip). The Phanpy set's filter of mentions from the people you follow had no words and
  showed its key. "My posts" has no "unread only" filter: your own posts are never unread.
  The event word `deleted` is gone from the rules (a post deleted is its `state`).
- The sets of lanes live in config.toml now, not in a file of the program: its first chapter
  is "Lanes", its first option `preset`, and every set fedtail comes with — fedtail,
  mastodon, tusky, phanpy, fedilab, the "extra" lanes — is written out there, a table a
  lane (`[[lanes.sets.<set>]]`), with the lanes' words (`[lanes.words.<lane>]`), the
  sidebar's sections and a line about each set. Read them, change them, or write a set of
  your own beside them and name it in `preset`. A config written before works as it did
  (the sets come from the reference config); `--update-config` writes them into it. A set
  written in your file is yours from then on: a later version's change to that set does
  not reach it. The chapters of the file are renumbered (Lanes first); `lanes.sections` of
  this unreleased series is `lanes.section_order`.
- The lane editor makes a set of your own: "Save as a set…" writes the lanes as they are
  now — their order, the hidden and the changed ones — under a name into config.toml and
  chooses it; "Delete" takes such a set away. With `sync.lane_rules` a set of your own
  travels to the other devices with its name, and so does the sections' order
  (`lanes.section_order`).
- Private messages count on the icon in every set, as they bring a note and a sound: the
  old default list of the icon's count left the Direct lane out.
- Unsorted stands where `lanes.enabled` names it (`"unsorted"`); it stood last whatever
  the order said. Not named — at the very end, as before.
- No default names a lane any more. The options that pick lanes — `notify.lanes`,
  `sound.lanes`, the count on the icon, `lanes.languages_in`, `lists.hide_in` — say
  `["marked"]` by default: the lanes whose rules mark themselves for it (a lane's new key
  `marks = ["notify", "sound", "icon_count", "languages", "hide_listed"]`, in the file or in
  the lane editor). The sets mark the very lanes those lists named, so nothing changes until
  you change it; a config still at the old lists is brought to the new word, and a list of
  your own stays as it is. A lane of yours can now ask for notes or the icon's count by
  its own rule, whatever it is called.
- The lane the events are read in ("N new" beside your name in the messengers' look, the
  count of Activity) is found by its rule, not by the name "activity": a lane of events
  called otherwise counted nothing there. The same for the lanes the followed threads feed.
- Sidebar sections of your own: a lane's `group` may be any word, and it makes a section
  called that (the docs said so; the code put every such lane into "Personal"). The lane
  editor has "…or a new section", and the new `lanes.section_order` puts the sections — the
  sets', the lists', the tags' and your own — in your order. The sets' sections, their
  order and their titles are data in config.toml now (`[lanes.sections.<name>]`).
- What a lane is called, what its row says and its picture are data now, not code:
  config.toml (`[lanes.words.<name>]`) holds the title, the tip and the icon of every
  lane the sets have, and the strings of the interface name no lane. A lane of your own
  says its own — `title`, `icon` and, new, `tip` (the tooltip of its row; a string or one
  per language) — and one named as a set's lane keeps the set's words until it does.
- The buttons under a post are one rule for every interface: the web page and the phone drew
  lists of their own (the phone in another order — reply, boost, like; the page with the
  bookmark before the thread), now they draw what the windows do. A lane of rules may name
  its own buttons and their order — `buttons = ["reply", "like", "thread"]` (reply, like,
  boost, thread, bookmark, read, open; `[]` — none), in the file or in the lane editor;
  what it takes off the row stays in the ⋯ menu. Without the key the buttons follow what the
  item is: an RSS feed's item offered reply, like and boost, which only answered "no server
  has it" — it has "open in the browser" and the bookmark now.

- **The Thread button counts the whole thread.** Mastodon says only a post's direct
  replies, so a boosted comment from a busy thread showed no number at all. Now, for a
  post on screen in a thread, fedtail asks your server for the thread once (one or two
  requests, again in an hour) and the Thread button says all its comments — Qt, GTK, the
  terminal (⤷ N), the web page (the number moved there from Reply, as in the windows) and
  the phone (on Reply: it has no Thread button). `card.thread_size_minutes` (60); 0 —
  the direct replies, no requests.
- **Quote as a link, where quoting isn't.** GoToSocial (and Mastodon before 4.5) has no
  quote posts, and an author may not allow them: such a public post now has "Quote as a
  link" in its ⋯ menu (the quote tool over it) — a new post with its address, the cursor
  a line below for your words. Every interface and the phone; `post.quote_link`.
- **The thread's size, more careful** (the first item above, not out yet): a thread the
  server didn't give is left alone for ten minutes instead of being asked again at every
  scroll; of what the server's limit still allows, at most a quarter goes there; two posts
  of one thread on screen cost one round of requests; the database is asked in the
  background, not in the window's own thread; what was learned is forgotten past 5000
  posts.
- **The terminal: every button of a profile.** The line showed nine, by their digits — a
  followed person has some twenty, and the note, the alias, the nick's colour, the
  collections had no key at all. `0` lists all of them.
- **The terminal: the post's menu in submenus** — "Author ▸", "Thread ▸", "More ▸" open
  as a menu over the menu (`card.menu_groups`), as in the windows, on the page and the
  phone; it was one long list.
- **The split layout's input line reaches the whole editor.** It checks the spelling now
  (in the post's language), and has a ⋯ menu: the emoji picker, "From" (all accounts in
  one window) and "Sensitive" for the files — in the line itself; a poll, "Later", the
  drafts, the preview and the files' descriptions — in the full editor, which opens with
  what the line already holds and that tool at once. Qt and GTK, one list. Before, the
  line had none of it, and no way to the editor either.
- **The terminal's profile says what the windows' does**: a bot, a locked account, here
  since, what their server runs, since when you follow them, who of yours follows them,
  the tags and people they put forward, a move — and their pinned posts on top, marked.
  `M` — more: older posts from your server, then (`people.remote_profiles`) from their own.
- The "details" place of a profile offered posts from the person's own server even with
  `people.remote_profiles` off.
- **The input line keeps its words** (`post.drafts_autosave`): what is typed in the split
  layout's line is saved a moment after the last key and is there again after a crash or
  a restart — as the same draft the full editor opens for that post. A draft written in
  the full editor is never shown in the line nor written over by it.
- **The web page no longer presses "Refresh" by itself.** For every change the core told
  it of, the page asked for a round of its own (since 0.22): a round of the server after
  every round, posts held by `feed.on_new = "hold"` let in unasked, a "nothing new" toast
  each time. It reads the lanes from the core now; a round is asked only by ⟳.
- The web page: a like or a boost pressed twice (a double click, a key held down) goes
  once; a find's late answer no longer lands in another lane or over newer words; a lane
  that failed to load leaves the page in the lane it shows; an error of a panel left
  doesn't write over the one open now.
- The web page: a thread open while someone answers in it is drawn again in place — the
  reader stays where they stood and the folded branches stay folded (it went back to
  "loading…", jumped to the post it was opened at and unfolded everything).
- The terminal: a profile's posts of the kind asked before `s` don't replace the new
  kind's; "deeper" answered after a lane change isn't run there; one page of older posts
  at a time; Send works again after a file to attach turned out unreadable.
- The editor (Qt and GTK): the Send key pressed again while the post is still on its way
  no longer sends it twice (the button was dead, the shortcut wasn't).
- Qt: a slow search no longer lands under the results of the words typed after it; a
  profile's "older from their server" doesn't mix into the list switched to meanwhile;
  after a failure "more" in people and quotes, the lane's "older" and the input line's
  Follow work again instead of staying grey or saying "nothing older".
- The places' windows (Qt and GTK): a tab's slow answer isn't drawn over the tab clicked
  after it; a button double-clicked ("Approve") asks once.
- The input line (Qt and GTK): what is typed while a post is still on its way to a slow
  server stays — the first post's answer cleared the line; Enter again meanwhile waits.
- GTK: a thread's tab closed before its answer came no longer marks the thread read;
  a closed profile stops asking its server again; a profile's "older from their server"
  doesn't write over the list switched to meanwhile; timers go with the window.
- Find (Qt and GTK): "deeper" answered after another lane came in front no longer jumps
  in that lane, and a failed search doesn't leave "searching…" standing.
- Qt, the debugging mode: the status bar's corner (theme · Qt · style · font…) was cut
  mid-word in a narrow window with a wide font — its last fields go until it fits, the
  whole of it is in the tooltip.
- The input line's draft goes with its words when they move on to another post (Reply
  pressed elsewhere) — none is left behind for the first one.
- **The input line listens to the editor's settings.** `post.alt_reminder` and
  `post.lang_check`: a file without a description, or a text in another language than
  marked, takes the post to the full editor, which asks (the line sent it as it was);
  `post.resize_images`: pictures are made to fit the server before they go;
  `post.cw_field`: the warning's field is there from the start.
- **A thread's branch folds on the web page and on the phone**: a "− N" button on a
  top-level comment hides the answers under it, again — shows them (the windows' and the
  terminal's `-`).
- Android: turning the phone on its side with the editor (or a thread, a profile)
  opened straight from the overview closed it — the wide screen brought a lane in and
  swept away what was open. The words were kept as a draft, but nothing said so.
- **Android 11 and 12: notifications come.** The permission check asked for a permission
  those versions don't have and took the answer for "no": no note ever reached the shade
  there, and the background rounds did nothing.
- **A thread's folded branches remembered** — `threads.remember_folded = true` (off by
  default): a branch folded in a thread is folded the next time the thread is opened,
  after a restart too, in every interface of the profile and on the phone. Kept for the
  last 300 threads; a thread opened at a post inside a folded branch shows that branch.
- A thread's folded branch ("-", the page's and the phone's "− N") stays folded when the
  thread is drawn anew, the replies that came meanwhile inside it: Qt left a new reply
  alone under the folded head, the terminal unfolded everything. "To the next new one"
  into a folded branch shows the branch again — in Qt, GTK, the terminal and on the page
  it went to a card out of sight (the phone did it already).
- Behind the scenes, the phone's tests on the emulator: a like tapped twice asks the
  server once; "all read" in two lanes in a row keeps both; a folded branch remembered.
- Android: the settings page no longer sends the reader to `~/.config/fedtail/themes`,
  the tray or `--lanes-to-config` — the theme, the number on the icon and the set of
  lanes are explained in the phone's own words.
- Android: the account switched to (Accounts → Open) stays after a setting is changed or
  the config saved — the core was made anew for the first account — and is the one the
  app opens on next time (one icon: there is no launcher per account); a link shared into
  fedtail no longer opens again when the phone is turned, nor is a login's code handed
  in twice; a button tapped twice (a vote, a like, "approve") asks once; a note being
  typed survives a turn; a doubled list of tiles no longer crashes their editor.
- Android, found by reading the code after those: "mark all read" in one lane and then in
  another within five seconds left the first one unread for the server; a thread's slow
  answer could fill the thread opened after it (and mark its posts read); a post sent
  after the editor was left closed whatever stood on top; a lane's reading place at its
  end went unsaved after another lane's; the overview turned into a lane after the phone
  was turned on its side and back; a draft's late answer could land in another reply.
- Android, big letters (the system's font size at 130 % and more): the overview puts a
  tile fewer in a row (four broke the lanes' names mid-word), the editor's buttons go
  two in a row, and "who sees it" wraps instead of running past the screen's edge.
- Android: inside a thread every comment's reply button showed the whole thread's size
  ("4" at each of four comments) — now its own answers.
- **The terminal's editor takes files pasted as paths.** A file dropped on a terminal
  (or copied in a file manager and pasted) comes as its path: the editor attaches it
  instead of typing the path into the post; several at once too. Any other paste is
  text, as before.
- **A theme as a file in GTK and on the web page.** "Add a theme from a file" and "Save
  the theme to a file" were Qt's and the phone's: GTK's "Try a theme" has them now (the
  desktop's file dialog), and the page's — a download and an upload. One rule for all.
- **The web page's ≡ → Debug** has the full snapshot (the server packs the archive, the
  browser saves it — no token, no database inside) and "Test the sound".
- **A press on the page's push notification goes to its lane** — the lane that kind of
  event is read in, by the lanes' rules; it only opened the page.
- **The terminal window's title says the unread number** — "(3) FedTail", for the lanes
  `window.icon_count` chose: what the windows put on the tray icon and the page into
  its tab.
- **The terminal: ★ ♻ ↩ from another account.** With all accounts in one window the ⋯
  menu has "From another account", as the windows, the page and the phone have.
- **The command line remembers** in the terminal and on the web page too: `↑` / `↓` walk
  the lines run before (Qt and GTK had it); on the phone — a ↑ button with the list.
- **The phone: `@name` in the command line opens the profile.** It opened nothing: the
  screen only looked for a thread in the command's answer.
- **A scheduled post goes with its key.** An answer lost and "Send" pressed again left two
  posts waiting on the server; now the second is the first (an Idempotency-Key, and the
  patience of `post.send_timeout`, as a post going out now).
- **A lane's tooltip in the sidebar is one for Qt, GTK and the page**: what the lane is,
  its key — `Ctrl+N` when `window.number_keys` says so (Qt always said Alt), and its word
  in the config (GTK said neither).
- **A notification's words follow the lane's rule, not its name**: a lane of your own with
  the replies' rule says "Reply from …" as the built-in one does.
- **Keys of your own.** Which key does what is the config's now — `[keys]`, twenty
  actions: a new post, send, search, find and its next/previous, the command line,
  refresh, close the tab, quit; the next/previous post, reply, like, boost, bookmark, open
  the thread, a thread's comments, fold a branch. A key is written `"Ctrl+N"`, `"j"`;
  several by spaces (`"o Enter"`); `""` — none. The Qt and GTK windows take all of them
  (tooltips say the key that is set); the terminal and the web page — the posts' keys. In
  the terminal any key of its own can be set by name besides: `tui.keys = ["quit =
  Ctrl+Q"]`, and the page's seven own ones (new, profile, all_read, refresh, quote,
  search, command): `web.keys = ["new = c"]`. `fedtail --keys` lists the actions, the
  names and the keys of now. F1 and
  Shift+F1 are never keys: such a one is dropped and the start says so.
- **Four things that were nailed in are settings**: `reading.replied_is_read` (a post you
  answered counts as read; false — it doesn't), `server.retry_seconds` (a failed connect
  tried again after so long, 20), `media.video_max_mb` (the biggest video or sound file
  fetched to play, 300), `web.login_days` (how long a browser stays logged in, 400). What
  stays a number in the code, and why, is listed in `docs/*/dev/design.md`.
- **The web page's tab says the unread number** — "(3) Home — FedTail", and the installed
  page's icon carries it: what the windows put on the tray and the taskbar icon, for the
  lanes `window.icon_count` chose.
- Behind the scenes: the linter now holds every broad `except Exception` to a stated
  reason (ruff's BLE; the last twenty got theirs).
- Behind the scenes: the core no longer names a field of Mastodon's (`protocols.md`, stage
  7): it reads the server's objects through the protocol's own functions
  (`protocols/mastodon/raw.py`) — about 250 places in 29 modules; a test allows none back.
  Nothing a reader sees changes.
- Behind the scenes: a profile's head is checked part by part in every interface, the ≡
  menu of the two windows item by item, and the lists every interface draws (a profile's
  buttons, a post's menu, the places) are checked to be the shared ones; the line about
  a person is written once (`common/profile.py`) — Qt kept a copy.
- Behind the scenes: every setting the full editor reads, the input line of the same
  toolkit reads too, or says why not (`tests/test_parity_flags.py`).
- Behind the scenes: what stands over a lane and over a thread is checked part by part in
  every interface too (`[[lane_head]]`, `[[thread_head]]` in `parity.toml`): the lanes'
  heads are the same in all five.
- Behind the scenes: the editor is checked part by part in each of its seven places (the
  Qt window, the GTK panel, the split layout's input line in each, the terminal, the page,
  the phone): what one lacks is said with its reason in `docs/src/parity.toml`
  (`[[editor]]`), a part added to one editor only fails a test. The check by words took a
  toolkit whole and never saw the split line lacking what the window had.
- Behind the scenes: logging out, sending a bug report on and acting as another account
  are written once (`frontends/common/window.py`) — the Qt window, the GTK window, the
  terminal, the page and the accounts place each had a copy.
- Behind the scenes: types are checked (mypy, lenient) over the model, the core and the
  protocol — clean; a CI job warns when that changes. On the way: a function defined
  twice in the merged window's code and a weak reference looked at twice are gone.
- Behind the scenes: the core's working state is declared in one place
  (`core/state.py`: what each part keeps, what it starts as, which lock guards it) instead
  of being made up where first needed; a test keeps it so.
- Behind the scenes: `docs/*/dev/protocols.md` says where "no protocol field outside
  `protocols/`" really stands (true for the interfaces; the core still reads Mastodon's
  names — stage 7) and a test keeps the core's count from growing; `gtk.md`, `roadmap.md`
  and `design.md` say today's state; `diag.py` asks the loaded Qt for its version without
  importing it; four unused strings, an unused API call and the page's unused
  `/api/delete` route are gone; the phone's ⋯ submenus are in the feature list (it said
  "flat").

## 0.23.9 — 2026-11-23

**In short: a slow server no longer breaks things.** The phone started to "The core
didn't start" on one late answer, and a video from a slow server played only on the
second try; both wait and go on now. Also: "no emoji" works in every interface, and
GTK's thread tab takes the keys.

- **The phone starts when the server is slow.** One answer late at the start (a read
  timeout of 30 s) showed "The core didn't start" and stayed there; now the phone says
  "Server is not answering… Retrying in 20 seconds" under the opossum and connects again,
  as the windows do. The terminal and the web page try again too (the terminal only said
  it; `fedtail --web` ended); a token the server refuses leads to the login everywhere.
  One rule for all: `frontends/common/connecting.py`.
- **"No emoji at all" works everywhere.** With `feed.emoji = false` the windows took
  emoji out of posts, but the web page, the phone and the terminal showed every one, and
  GTK kept them in names; with `feed.custom_emoji = false` the page and the phone still
  drew the pictures in names. One rule now (`common/cardtext.emoji_look`), in posts,
  names, the boost's and the reply's lines and Activity.
- **A video from a slow server plays the first time.** The Qt player gave up on the
  server's stream after some 5 s ("Can't play it: Could not open file") and played only
  on the second or third try, from the copy fetched to disk meanwhile. Now it says it's
  fetching the video whole and plays it from disk once it's there; the one being watched
  is fetched at once, not behind the videos fetched ahead, and a fetch that failed is
  tried again. The same in GTK's player and for gifs looping in the cards (they stood
  still for good).
- **A thread's keys in GTK and the terminal.** GTK's thread tab had no keys at all — now
  `j` / `k`, `r f b m o`, Enter, `]` / `[` (the next / previous top comment) and `-` (fold
  the branch) work there as in Qt; the terminal gets `-`. One rule (`common/postkeys`).

## 0.23.8 — 2026-11-22

**In short: every setting does the same in all five interfaces.** A sweep of each of
fedtail's ~340 settings through Qt, GTK, the terminal, the web page and the phone: what
one window honoured and another ignored is decided once now, and a test holds it so;
plus the fixes of a fresh look over the whole code.

<!-- For the site's builder (an agent): a release of the 0.23 branch, together with
     fedtail-sync 0.23.8 (the same server under the new number; protocol 2). The release
     files are named as in 0.23.6–0.23.7 — and there are many kinds of them now, worth
     the download page's attention: the Windows installer and portable .exe, the Linux
     binary, an AppImage (+ .zsync for updates), a Flatpak bundle, Debian packages
     (fedtail_X_all.deb, or fedtail-common + -qt / -gtk / -tui), a Fedora RPM (+ the
     .spec), an Arch package (+ PKGBUILD), a Python wheel, the source tarball, the
     Android APK, SHA256SUMS; besides the files: a Docker image of the web interface on
     ghcr.io and a Nix flake in the repository. -->

* Fixed, GTK: a picture dragged onto the editor's text went in as its `file:///…`
  address instead of being attached; a drop now attaches it wherever it lands.
* Fixed, GTK: completing #tags, @names and :emoji: — the editor and the split
  layout's input line never got ready what they complete from, and Tab in the
  editor put a tab character in instead of the tag offered.
* The terminal's editor completes #tags, @names and :emoji: too: what fits is
  offered under the text, Tab puts it in.
* Fixed: posts that came in a round the network broke off (Wi-Fi gone, the laptop
  asleep) never got into free lanes or Unsorted and made no notification; the next
  round sorts them now.
* Fixed: a post that came late, far down a busy lane, wasn't sorted into free lanes
  nor notified.
* Fixed: a chain (`---`) whose second or later part was lost to the network said
  "not sent" for the whole of it — sent again, the parts went out twice; the chain
  now ends where it broke and says so.
* Fixed: the later parts of a direct or followers-only chain named nobody, so only
  you could see them; each part now names whom the first did.
* Fixed: the same words sent again with another picture, or after a redraft within
  the hour, could be taken by the server for the post made before ("sent", and
  nothing new, or an error).
* Fixed: editing a post on Mastodon showed its sensitive pictures and took its poll
  away; they stay as they were.
* Fixed: removing every extra field of the profile did nothing.
* Fixed: after some thirty uploads in half an hour fedtail stopped asking the server
  anything, the lanes too, for up to half an hour; only uploads wait now.
* Fixed, GTK: Ctrl+Enter in the editor put a new line in instead of sending.
* Fixed, GTK: a picture dropped on the editor while editing a post closed the edit
  and opened a new post; an edit now stays and says it keeps its pictures. In Qt and
  GTK alike, a picture pasted or dropped into an edit showed as attached and went
  nowhere.
* Fixed, GTK: after Esc closed the editor, a picture or a video, the keys went to the
  sidebar's menu button; they go back where they were.
* Fixed, GTK: Esc didn't close About, Settings, the report form, the login and the
  other windows of their own.
* GTK has the keys of the posts: j / k between posts, r f b m o and Enter on the one
  under the cursor (`window.post_keys`), and F3 / Shift+F3 in Find.
* Fixed, Qt: Ctrl+K in the editor inside the window jumped to the search box instead
  of making a link.
* Fixed, Qt: a picture dropped or pasted onto the split layout's input line went in
  as its `file:///…` address; it is attached now.
* Fixed, Qt: a click on the video's timeline took the player's keys (← → and
  PgUp/PgDn did nothing after it).
* Fixed, web page: a file dropped on the page opened in the browser in place of
  fedtail; it is attached now (the editor opens for it). A picture attached showed
  no preview.
* Fixed, web page: Enter on a focused button and Esc in a dialog acted on the post
  behind; an input method's Enter could pick a completion.
* Fixed, Android: a `magnet:`, `gemini:` or `xmpp:` link with no app on the phone to
  open it closed fedtail.
* Fixed, the terminal and the web page: the report form said "{host}" and offered to
  forward the report for anyone, unticked; it names the server, follows
  `post.report_forward`, and isn't there for your own server's people.
* The web page and the phone say what went wrong as the windows do (a chain's part
  not sent, a lane that failed) — they said nothing.
* The picture cache on disk stays within `ui.image_disk_mb` whatever interface you
  use: the web page, the phone and the terminal filled it without end.
* The web page, the phone and the terminal make a photo too big for the server fit
  (`post.resize_images`), as the windows do — the server refused it after the upload.
  The phone app now carries Pillow for it.
* Settings the windows followed and the others didn't: the web page and the phone now
  follow `feed.link_cards`, `feed.custom_emoji`, `feed.text_markup`, `ui.alt_text`,
  `ui.media_grid`, `window.post_keys`, `post.cw_field` and `post.focus_point`; GTK
  `feed.collapse_tags`, `ui.media_grid`, `post.cw_field` and `post.focus_point`; the
  terminal shows link cards and folds a tail of #tags.
* The terminal's editor keeps its draft as you type (`post.drafts_autosave`), not only
  on Esc; a post deleted from the command line goes from the screen.
* Fixed: scrolling Bookmarks or Likes back stopped loading older pages after a poll
  round; at the end, "Older" asked for the first page again.
* Fixed: with several accounts in one window, a boost that came by another account
  stayed unread after its post was read.
* Fixed: deleting your post left the boosts of it, with its whole text, in the lanes.
* Fixed: on Pleroma and Akkoma only the first 40 muted or blocked people were known.
* Fixed: a video the server took longer than half a minute to process went into the
  post unready and the post was refused; fedtail waits up to five minutes and says so
  if it is still not ready.
* Fixed, web page: the browser didn't keep pictures and asked for every face again
  at every redraw; two profiles' pages on the same machine logged each other out.
* Fixed, GTK: a right click on a #tag left its menu behind each time; the editor
  inside the window kept the frame clock running all the while it was open.
* Fixed: a picture in the cache could be read half-written by another part of the
  program and thrown away as broken.
* Fixed: with `post.send_in_background` and `post.drafts_autosave = false`, a post
  that failed to go out from the terminal, the web page or the phone lost its text;
  it waits as a draft now.
* Fixed: `poll.announcements_minutes = 0` ("only at the start") never asked for the
  server's announcements at all.
* `lists.enabled = false` takes "Add to list" out of every interface's menus,
  `post.schedule = false` the "Scheduled" place and `notify.filtered = "off"` the
  filtered notifications' — only the Qt window did so. The reminder that someone's
  notifications are held back (`notify.filtered = "remind"`) comes from the core now,
  said by every interface at start (Qt alone said it).
* Notifications while you look (`notify.when_focused`): the web page and the phone
  keep quiet about the lane open on screen only, as the windows do — they kept quiet
  about every lane. The phone showed the core's errors as empty notifications in the
  shade; it says them on its screen now.
* The web page and the phone have a profile's "Not in Home", "Follow replies to all
  their posts", "My name for them" and "Name colour" buttons (`feed.home_hide`,
  `feed.watch_replies`, `feed.aliases`, `feed.nick_colors`).
* A profile's "Media": the pinned posts with pictures on top, in every interface —
  the windows showed every pinned post there, the web page and the phone none.
* `feed.on_new = "jump_to_newest"` goes to the new posts in GTK, the terminal, the web
  page and the phone too (only the Qt window went).
* `read.mark_read = "on_open"` reads a lane as it opens in the terminal and on the
  phone too; `read.read_button` puts ✓ under an unread post on the web page and the
  phone; `feed.show_reply_context = false` hides "in reply to" over replies on the web
  page, the phone and in the terminal — each worked in the windows only.
* The web page draws the buttons under a post as `card.actions` says: pictures,
  words or both (it drew glyphs whatever it said).
* The web page keeps the editor as a draft the way the windows and the phone do —
  the whole of it (warning, who sees it, language, poll), in Drafts and synced, after
  `post.autosave_ms`, not at all with `post.drafts_autosave = false`; it kept the text
  alone in the browser before. The phone waits `post.autosave_ms` too.
* `post.cw_field`, `post.preview` and `post.schedule` work in the terminal's and the
  phone's editors (and `post.schedule` on the web page): the warning's field behind
  Ctrl+O → "Warning" in the terminal, no Preview, no "Later" when switched off.
* `ui.gifv`: GTK and the phone loop a gif right in its card, as Qt does; the web page
  waits for a click with `"click"`; three at most loop at once everywhere.
* A grid of squares (`ui.media_grid = "square"`) is cut around the author's focus point
  in GTK, on the web page and on the phone, as in Qt. The phone draws pictures as
  `ui.media_grid`, `ui.alt_text` and `ui.image_viewer` say, and a fifth picture and
  on show as "+N" on the fourth tile (they had no tile at all).
* A link card shows beside neither pictures nor a quote, in every interface (Qt hid
  it beside a quote, the rest drew both); GTK draws its picture with
  `feed.link_cards = "full"`.
* GTK takes `ui.font_size` and `ui.mono_font`; the web page `ui.fonts`, `ui.font`,
  `ui.mono_font` and `ui.font_size` (it took the theme's family whatever they said).
* GTK takes the window's own switches as Qt does: `ui.whats_this` from the start,
  `ui.sidebar_footer`, `ui.sidebar_width` (and the width its edge is dragged to),
  `ui.app_icon` / `ui.themed_icon` for the tray and the notifications; its post menu
  has "From another account" with all accounts in one window (`ui.act_as`).
* GTK with `ui.adwaita = "on"` and no libadwaita says what to install instead of
  failing with a traceback.
* Web Push shows what `notify.privacy` lets: who without the text with `"sender"`,
  neither with `"count"` (it showed the server's whole text).
* A bot's post says "bot" on its card in GTK, the terminal, the web page and the
  phone too — its server's word or `lanes.extra_bots` (only the Qt window said it).
* The web page opens a picture in the browser with `ui.image_viewer = "browser"`; with
  `ui.merge` set in the config the terminal, the web page and the phone don't offer a
  merge switch that couldn't change anything; the phone asks for the server's
  announcements every `poll.announcements_minutes`, and its "To the new" in the lane's
  ⋮ (`phone.to_new = "top"`) says how many and shows only when there are any.

## 0.23.7 — 2026-11-20

**In short: the editor opens with several accounts again.** A fix release.

<!-- For the site's builder (an agent): a fix release of the 0.23 branch, together with
     fedtail-sync 0.23.7 (the same server under the new number; protocol 2). The release
     files are named as in 0.23.6. -->

* Fixed: with several accounts in one window, the Qt editor didn't open — New post
  and Reply did nothing ("'Compose' object has no attribute 'counter'", issue #3).
* The web interface's log names a server error's HTTP status ("web /api/thread:
  ApiError 404"), not only its kind: a report says which it was.

## 0.23.6 — 2026-11-20

**In short: fedtail on every Linux.** Besides the one file, the .deb and the apt
repository, every release now has an AppImage, a Flatpak, an Arch Linux package with its
PKGBUILD, an RPM for Fedora, a wheel for pipx, a Nix flake and a Docker image of the web
interface. The split layout's input line got the editor's formatting buttons.

<!-- For the site's builder (an agent): a release of the 0.23 branch, together with
     fedtail-sync 0.23.6 (the same server under the new number; protocol 2). The new
     release files: fedtail-X.Y.Z-x86_64.AppImage (+ .zsync), fedtail-X.Y.Z-x86_64.flatpak,
     fedtail-X.Y.Z-1-any.pkg.tar.zst (Arch), fedtail-X.Y.Z-1.fcNN.noarch.rpm (Fedora),
     fedtail-X.Y.Z-py3-none-any.whl, fedtail-X.Y.Z.tar.gz with PKGBUILD and fedtail.spec;
     the image is ghcr.io/eugene-vereshchagin/fedtail. -->

* New ways to install, each built and tried in CI and attached to every release: an
  AppImage (updates by delta through its `.zsync`), a Flatpak bundle (the Qt window on
  KDE's runtime), an Arch Linux package with the AUR's PKGBUILD, an RPM for Fedora, a
  wheel for `pipx install "fedtail[qt]"` (on PyPI once publishing is set up there), a Nix
  flake (`nix run github:eugene-vereshchagin/fedtail`) and a Docker image of the web
  interface on ghcr.io. The source archive comes with them.
* `fedtail --check` on Arch and Fedora names the packages to install with `pacman` and
  `dnf`, not pip.
* `pip install fedtail` brings every file it needs: the lanes' pictures were left out.
* From an AppImage, a restart (another account, a new layout) and `--install-desktop`
  name the `.AppImage` file, not its inside, which is gone once fedtail exits.
* The split layout's input line has the editor's formatting buttons (bold, italic,
  strikethrough, code, a link, a quote, a list — `post.format_bar`) and their keys
  Ctrl+B, Ctrl+I, Ctrl+K, in Qt and GTK: there were none. Ctrl+K there formats the text
  instead of jumping to the search.
* The input line's visibility button shows its picture from the start in Qt: for
  "followers only", the usual default, it stood empty until another visibility was picked.

## 0.23.5 — 2026-11-19

**In short: the emoji, found and whole.** The phone's editor shows "☺ Emoji" and "Poll"
again, the emoji picker no longer cuts the emoji at their sides in any interface, and it
leads to the emoji settings.

<!-- For the site's builder (an agent): a release of the 0.23 branch, together with
     fedtail-sync 0.23.5 (the same server under the new number; protocol 2). -->

* "☺ Emoji" and "Poll" are back in the phone's editor: the language chip beside them took
  the whole row and squeezed them to nothing, so the emoji were nowhere to be found.
* The editor's emoji picker no longer cuts the emoji at their sides. In the Qt window the
  theme's button padding left 8 px of a 34 px button for an emoji, in GTK a server's
  picture took its own size and the button clipped it, on the phone a bigger system font
  outgrew the cell. Square cells sized by the font now, in every interface.
* "⚙ Emoji settings" in the emoji picker: the settings open at every emoji option (emoji in
  the feed, the servers' pictures, the Standard tab, suggestions as you type). Nobody found
  them, on the phone above all. Two of them got clearer names too ("Emoji suggestions as
  you type", "Standard Unicode emoji beside the server's").

## 0.23.4 — 2026-11-18

**In short: threads at their news, drafts at hand, emoji in colour.** "Commented posts"
opens a thread at its first new comment in the Qt window again, and "↓ To the next new
one" walks a branched thread's news; the editor shows the drafts set aside; the Qt
window's emoji are in colour; a changed default reaches the configs written before.

<!-- For the site's builder (an agent): a release of the 0.23 branch, together with
     fedtail-sync 0.23.4 (the same server under the new number; protocol 2). -->

* "Commented posts" opens a thread at its first new comment again in the Qt window: its
  card's "N comments · M new" line and its time went to the thread's first post (the
  other interfaces followed the lane's `open_at` already); "🔔 N new in the thread" too.
* "↓ To the next new one (N)" in an open thread's head: the new comment after the one on
  top of the screen (none after it — the first new one above), so a branched thread's news
  isn't sought by eye. A button in the windows, on the web page and the phone, the N key in
  the terminal (`threads.next_new`).
* Emoji in colour in the Qt window, the editor's emoji picker first: most of them were boxes
  and the faces black and white — the theme's stylesheet left buttons and labels one font,
  the colour emoji font after it lost; it goes as a substitution of the window's fonts now.
* "🗂 Drafts (N)" in the editor, beside "New draft": the drafts set aside open right from
  there — they were in the ≡ menu only, and a draft set aside seemed gone. In every
  interface and on the phone.
* A default changed since your config was written now reaches it: an option still at its
  old default takes the new one at the next start, once (the line in config.toml, the old
  file kept as config.toml.bak). So Drafts come on for the configs written before 0.23.3,
  and the sync of lanes and people, the tag menu and the hidden command line of
  0.22.4–0.23.1 too. Set one back and it stays.
* Whatever a list's timeline brought leaves Home (and the other lanes of `lists.hide_in`),
  not only the posts of the people in the list: someone who moved to another account came
  into both the list and Home while the list still named the old one (`lists.hide_posts`).
* The terminal: a lane chosen while it was still connecting stays — the curtain drawn after
  it cleared it, and the lane stood empty until news came.

## 0.23.3 — 2026-11-17

**In short: the editor goes once the post is out, emoji and drafts at hand.** The window
of a new post no longer stands open seconds after the post is in the lanes; an emoji
picker in every interface; several new posts can wait as drafts; a boost or a like
shows at once on GoToSocial.

<!-- For the site's builder (an agent): a release of the 0.23 branch, together with
     fedtail-sync 0.23.3 (the same server under the new number; protocol 2). -->

* The editor closes as soon as the server has taken the post: it waited for the read marks
  and every lane counted anew (3 s and more, the post already in the lanes and boosted).
  In every interface.
* An emoji picker in every interface ("☺ Emoji" by the text): "Standard" — every Unicode emoji
  by group, "Server's" — the server's own; a search by English words. Typing `:smile`, `:+1`,
  `:tada` suggests the standard ones too, after the server's (`post.emoji_standard`).
* Several new posts can wait: "New draft" in the editor sets the text aside in Drafts and
  starts a clean one; Drafts → Open brings it back. "Drafts" in the ≡ menu is on by default
  now (`post.drafts_place`).
* A boost or a like shows at once even when the server answers with its stale copy
  (GoToSocial: the ♻ stayed grey, the count stood — on the phone it looked like nothing
  happened): the card takes my mark and the count moves by one. In every interface.
* The phone's editor: its buttons (Warning, Later, Pictures, Poll, Language, Emoji) stand in
  a grid of equal width.
* textual-image 0.14.4 inside: a sixel picture without half-transparent pixels isn't
  encoded anew when the background changes.

## 0.23.2 — 2026-11-13

**In short: lanes that hold still, and pictures that come.** Scrolling a lane of pictures no
longer jumps and shows the same posts twice; a lane opens on its first new post; big
threads keep only what's near the screen; pictures your server has lost come from their
authors' servers, without asking yours again and again (429).

<!-- For the site's builder (an agent): a release of the 0.23 branch, together with
     fedtail-sync 0.23.2 (the same server under the new number; protocol 2). -->

* A lane with new posts under the place read last opens on the first of them, on top of the
  screen — not on the post read last with the news below it (every interface).
* The phone's "to the new" works at once: the place the lane opened on was held there for ten
  seconds and pulled the list back until it was dragged a little.
* A follow request waiting no longer pulls Activity up to where it came, among the old events:
  the lane opens on the other new ones; on the request only if nothing else is new.
* Scrolling a lane after a post's text was clicked no longer jumps a card or two ahead at every
  card let go: the focus in it went to the next card's button, and the scroll area scrolled
  there (the Qt window) — the jumps of the lanes of pictures.
* A server that has lost three pictures in a row is asked after their authors' servers for ten
  minutes: a lane of day-old posts no longer asks it for 80 gone pictures a minute (429).
* A picture gone from your server (404, 410: its cache of other servers' pictures emptied) is
  asked once of its author's server, and never again of yours later — a lane of day-old posts
  stayed broken and earned the server's 429s. In every interface.
* A long lane's length no longer twitches by hundreds of pixels at every card built: the guess
  for the cards not built yet is taken anew only when the measured ones have doubled (Qt and
  GTK windows) — half as many moves the screen has to make good scrolling a lane of pictures.
* A lane no longer stops with KeyError when a card it lets go was let go already by the scroll
  that hiding it moved (the Qt window).
* A big thread (more than 40 posts) builds only the cards near the screen, as a lane does — in
  the Qt and GTK windows: one of hundreds of posts with pictures held them all while its tab was open
  (some 300 MB). "Open every warning" and the focus reach the cards not built yet.
* Scrolling up a lane of pictures (after a jump to its end) no longer brings the same posts by
  two and three times: the reading place holds by the first card that begins on the screen,
  so a card above it growing as its picture comes pushes nothing down (Qt and GTK windows).

## 0.23.1 — 2026-11-12

**In short: long posts fold, files attached are read, and the phone lets go of a
selection.** A post longer than 2000 characters shows its beginning in a lane and "Show
all"; a text file attached (txt, md, log…) opens in fedtail; with words selected on the
phone a tap or Back only takes the selection away. Point's command line is hidden by
default now — `Ctrl+L` in the windows, `:` on the web page and in the terminal.

<!-- For the site's builder (an agent): a release of the 0.23 branch, together with
     fedtail-sync 0.23.1 (the same server under the new number; protocol 2). -->

* The web page heeds `window.command_line` too: off (the default), Point's line is hidden and
  `:` brings it (the windows' `Ctrl+L` is the browser's address bar).
* textual-image 0.14.3 inside (the terminal's pictures).
* Files attached that are no picture, video or sound (servers that take any file) show as
  "📄 name"; a text one (txt, md, log, csv…) is read in fedtail, up to 1 MB — in every interface.
* A long post folds in a lane: its beginning and "Show all · N chars" (`card.fold_chars`,
  2000 by default; 0 — never); an open thread shows it whole. In every interface.
* The phone lets go of selected words: with a post's text selected, a tap anywhere and Back
  only take the selection away (a tap beside it opened the post, Back went back in the lane).
* A post's character count, on the left of the row under it before "Reply"
  (`card.char_count`, off by default) — in every interface.
* A post's menu copies its text ("Copy the text"): plain words, the warning first — in every
  interface.
* Sync carries the lanes themselves (`sync.lane_rules`) and your names and colours for people
  (`sync.people`) by default; `false` keeps them on this device.
* Point's command line is hidden by default: `Ctrl+L` brings it, `window.command_line = true`
  keeps it at the bottom of the window as before.

## 0.23.0 — 2026-11-12

**In short: sync through a folder on the phone.** Android 11 and newer let an app into a
shared folder only when it is picked in the system's picker — now the phone has a "Choose
a folder" button for it, so Syncthing's folder works for sync there too.

<!-- For the site's builder (an agent): the 0.23 branch begins, together with
     fedtail-sync 0.23.0 (the same server under the new number; protocol 2). -->

* Sync through a folder works on the phone: Android 11 and newer let an app into a shared
  folder (Syncthing's) only through the system's folder picker, so a typed path had no
  permission. A "Choose a folder" button beside the field asks for it, and the permission
  stays after a restart.

## 0.22.9 — 2026-11-11

**In short: Home without other people's conversations, and binaries that do what they
say.** Home keeps the replies that are yours, to you or in threads you are in — no more
bits of talk between the people you follow. The Linux and Windows binaries carry the
terminal interface and restart for real, the Windows one runs on old processors, the
cache moves to `~/.cache`, and a thread of private messages no longer frames every card.

<!-- For the site's builder (an agent): a release of the 0.22 branch, together
     with fedtail-sync 0.22.9 (the same server under the new number; protocol 2). -->

* The Linux and Windows binaries carry the terminal interface (`--ui tui` said "No module
  named 'rich'"); `--ui gtk` there says which interfaces the binary has and where the GTK
  window comes from (the .deb, the source) instead of a traceback.
* "Restart" in the settings starts the binary again — it only quit: the restart's helper
  asked the binary for `-c`, as if it were Python.
* Pictures and videos are cached in `$XDG_CACHE_HOME/fedtail/<profile>` (`~/.cache`), the
  user's only (0700), not in `~/.local/share`: whatever cleans caches finds them. The old
  cache folder moves there by itself. On the phone it is Android's cache of the app.
* A thread of private messages only no longer frames every card of it, as a lane of them
  doesn't (Qt, GTK, the terminal, the web page, the phone); the terminal's thread frames or
  tints a private message as its lanes do (`card.direct_highlight`), not only the plate.
* The Windows program runs on old processors too: it is built with Qt 6.9, as the Linux
  binary — Qt's wheels from 6.10 on need SSE4.2.
* Home no longer carries other people's conversations: Mastodon puts there what the people
  you follow reply to each other, bits of threads you have nothing to do with. A reply
  stays in Home when it is yours, to you, or in a thread you wrote in or follow; an author
  going on with their own thread stays in the thread too (a rule's new `kind =
  "self_thread"` — every post up to the top theirs — brings it back). The rest waits in
  Unsorted. The `mastodon`, `tusky`, `fedilab` and `phanpy` sets keep the server's Home, as
  those clients do.

## 0.22.8 — 2026-11-11

**In short: private messages stand out, and the lane keeps your place.** A private message
among the posts is framed, tinted or marked "DM", as in Fedilab — each theme its own way.
A lane opens where you read to on any device, pictures flipped through are read on the
phone and in GTK too, the lane editor's buttons keep the page, and the Linux binary runs
on old processors again.

<!-- For the site's builder (an agent): a release of the 0.22 branch, together
     with fedtail-sync 0.22.8 (the same server under the new number; protocol 2). -->

* Private messages stand out among the posts, as in Fedilab (`card.direct_highlight`): a
  rounded frame glowing faintly inwards by default, or the whole card tinted, or a "DM"
  plate by the name, or nothing. The theme decides by default (`[shape] direct`,
  `[colors] direct`): a red plate in terminal, bnw and contrast and in the terminal
  interface, a grey-blue frame in point. A lane of private messages only marks none.
* The Linux binary runs on processors without SSE4.2 again (an AMD Phenom II died with
  "illegal hardware instruction"): it is built with Qt 6.9 — Qt's wheels from 6.10 on need
  x86-64-v2 — and CI starts it on an emulated processor of that age.
* A lane opens where you read to, not where you stood on this device: read on further on
  another one (sync brings the read marks) and it opens at the first unread after them.
  The phone found its starting card by the wrong id at times and stood at the lane's end.
* Posts the screen went over whole while you scrolled by hand are read on the phone and in
  the GTK window too, as in Qt and on the web page: pictures flipped through quickly no
  longer stay unread.
* A button in the lane editor (↓, show, hide) no longer throws the page to its end (Qt), to
  its top (the web page, the terminal) or elsewhere (GTK): the page stays, the focus on the
  same button.
* All accounts in one window: "Tags you follow" lists every account's, not the main one's
  only; "Unfollow" takes the tag out of every account that follows it.

## 0.22.7 — 2026-11-10

**In short: the phone and the lane, from your reports.** On Android a post's words can be
selected and copied again, a lane has ⟳ in its bar, the status bar is readable in a light
theme on a dark phone, the editor has every emoji of your server, and posts and profiles
can be translated offline on the phone itself. A busy lane no longer jumps under your
eyes, the windows no longer freeze while you read, and a theme goes out and comes back
as one zip file.

<!-- For the site's builder (an agent): a release of the 0.22 branch, together
     with fedtail-sync 0.22.7 (the same server under the new number; protocol 2). -->

* Android: a post's words can be selected and copied again — a long press on them selects
  (drag the handles, then copy or share); the post's menu is ⋮ and a long press beside the
  words. `phone.hold_text` (`"select"`; `"menu"` — the long press opens the menu, as before).
* A busy lane (a list of hundreds of posts a day) no longer jumps while you read its older
  posts: the lane's window of the latest `render_limit` posts keeps where you stopped and a
  page above it, instead of letting the oldest go from under your eyes with every poll.
* The Qt and GTK windows no longer freeze for a third of a second to a second while you
  read: the sidebar's numbers are never worked out between two frames (a stale one stays a
  moment and the new one comes from the background), and what you scroll past is marked
  read without waiting for the database while a poll tidies it up.
* A reply comes into a lane with the post it answers already fetched — every reply of a
  poll and of an "Older" page, not only the first twenty: the "in reply to" strip no longer
  grows over it seconds later on a slow server, moving the lane. `card.parents_first`
  (on; `false` — at once, as before).
* Android: translating on the phone itself, offline — `card.translate_backend = "device"`
  hands posts, the translation by itself and profiles to the Offline Translator app
  (F-Droid: `dev.davidv.translator`), as Fedilab does. Private posts too: nothing leaves the
  phone. No app, or no model for the language — fedtail says so.
* A profile can be translated: "🌐 Translate" among its buttons puts the bio and the fields
  into your language, in every interface and on the phone. A server translates only posts,
  so this takes a translator of your own (LibreTranslate: `card.translate_backend`,
  `card.translate_url`); without one the place says what to set.
* Android: "☺ Emoji" in the editor — every emoji of your server as pictures, with a search;
  a tap puts `:name:` at the cursor. The suggestions as you type `:` show the picture too.
* A theme as one zip file, out and in: ≡ → "Try a theme" → "Save the theme to a file…" and
  "Add a theme from a file…" (on the phone — in ≡ itself, where the themes folder is out of
  a file manager's reach), or `fedtail --theme-export NAME FILE.zip` / `--theme-import`.
  The archive carries the theme's pictures, sounds and fonts and a manual on changing,
  renaming and bringing it back; a theme of the same name is replaced only when you say so.
* Android: in a light theme on a phone in dark mode the status bar's icons were white on a
  light bar, hardly seen; the bars' icons now follow fedtail's theme, not the phone's mode.
* Android: a lane has ⟳ in its bar, as every other screen does — refreshing it no longer
  takes the ⋮ menu or a pull that, in a lane read oldest first, goes up from the bottom.

## 0.22.6 — 2026-11-09

**In short: fixes from your reports.** On Android the Federated and Local lanes are no
longer always empty, and `window.start_lane` opens its lane at start. A file the server
won't take (a PDF, an EPUB…) is said before the upload, in plain words, not as "HTTP 422".
Sync shows its last time in your local time, and through WebDAV it no longer fills
nginx's error log.

<!-- For the site's builder (an agent): a bug-fix release of the 0.22 branch, together
     with fedtail-sync 0.22.6 (the same server under the new number; protocol 2). -->

* Android: the Federated and Local lanes stayed empty — the phone never told the core the
  lane was open, so their server was never asked. Now opening one fetches it ("loading…"
  until the answer comes), as in the windows and on the web page.
* A file the server won't take (a PDF, EPUB, FB2… where it takes only pictures, video and
  sound) is said at once, in words and in every interface, instead of a "HTTP 422" after
  the upload: the server's own list of types is asked first (`post.check_media_types`).
  And .md, .fb2, .epub go with their right type on Windows too, where Python didn't know
  them — for the servers that do take documents.
* Sync's "Last time" (≡ → Sync, `fedtail sync status`) is in the local time, not UTC.
* Android: `window.start_lane` ("last" or a lane's name) opens that lane at start in one
  column too; the phone always opened on the overview of lanes. "none" keeps the overview.
* Sync through WebDAV no longer sends MKCOL for folders that are there every round (nginx
  logged each one as an error, "File exists"): a folder is asked about first.

## 0.22.5 — 2026-11-09

**In short: a server down for a moment no longer logs fedtail out.** A single "not
allowed" answer from a server coming back up (or from a proxy before it) made fedtail
say the token was no longer accepted, and at start the Qt and GTK windows dropped the
login and revoked the token on the server — killing a token that was fine. Now the
server is asked again, seconds apart, and only a refusal every time counts. Update if
your server restarts now and then.

<!-- For the site's builder (an agent): a bug-fix release of the 0.22 branch, together
     with fedtail-sync 0.22.5 (the same server under the new number; protocol 2). -->

- **A server down for a moment no longer logs fedtail out.** One 401 or 403 was enough:
  in a round, "the token is no longer accepted"; at start (Qt, GTK), the login dropped
  and the token revoked on the server — so a server coming back up, or a proxy before it,
  killed a token that was fine. Now "who am I?" is asked again, seconds apart, and only a
  401 every time counts; a lane of its own refused (a list gone) is that lane's error,
  and the window's logout after it no longer revokes the token — in every interface.

## 0.22.4 — 2026-11-09

**In short: the phone runs on Android 11 and reads like the windows; a tag and a post say
more about themselves.** The Android app now installs on Android 11 (it needed 12), and a
long press on a card opens its menu — a sheet with the post's tools — as a right click does
on the desktop; one bar over a lane that folds while you read, the post's text the card's
whole width, a reply bar under a thread, "↓ N new" by the thumb, the app in the interface's
language. Everywhere: a picture can be looked up in Google Lens, Yandex, TinEye or Bing,
and a post checked in a fact-checker; a click on a #tag gives the tag's menu; the tools
over a post and a shorter menu in submenus; "Why is it here?" answers in plain words; news
behind a lane's filters still counts; the same lanes and numbers on every device; and
someone's profile no longer pages round in a circle.

<!-- For the site's builder (an agent): a release of the 0.22 branch, together with
     fedtail-sync 0.22.4 (the same server under the new number; protocol 2).
     Put a news item on the site for this release: the Android app now installs on
     Android 11 and newer (until now it needed Android 12). Everything works there; the
     one difference is that a sensitive picture is a plain tile under its "Sensitive —
     tap to show" plaque instead of a blurred one (Android 11 can't blur), until tapped.
     Wherever the site says which Android the app needs ("Android 12+" and the like),
     it is Android 11+ now. -->

- A right click on a picture (a long press on the phone, `f` on the terminal's picture
  screen): "Search for it" in Google Lens, Yandex, TinEye or Bing (`media.image_search`).
  A post's menu: "Fact-check" opens Google Fact Check Explorer with the title of the
  post's link, or its first sentence (`card.fact_check`); public posts only, unless
  `card.fact_check_private`.
- Android: the app installs on Android 11 too (was 12 and newer). There a sensitive
  picture, until tapped, is a plain tile under its plaque: Android 11 can't blur it.
- Android: a long press on a card (or a comment in a thread) opens its menu, as a right
  click does in the windows; the home screen shows your account's avatar (a tap: your
  profile, or the accounts when there are more), a lane says whose it is when accounts
  aren't merged, and a reply may go from another account too — the editor starts at the
  one that got the post (the core's `draft_start` says which). Rows with a switch, a radio
  button or a tick are one 48 dp target each, read by TalkBack as that control; tiles and
  lane rows are buttons and say which lane is open; no label under 12 sp.
- **Someone's posts no longer go round in a circle.** Paging back through a profile, the
  next page started after the last post *by time*, and posts fetched from the author's own
  server stood among them: old by date, but (on GoToSocial and other servers giving
  time-ordered ids at fetch) new by id — from there my server gave the pages already
  shown, again and again. The next page now starts where my server's last one ended, in
  the windows (Qt and GTK) as the web page and the phone did already; a tag's or a
  link's "More" goes by the post itself, not the boosted one.

- **A tag's menu on a click.** A click on a #tag in a post did one thing only (that
  author's posts with it, or the tag everywhere); now it opens the tag's menu, as
  Mastodon's own page does: that author's posts with it, the tag everywhere, follow it or
  stop, into the lanes…, mute it or show it again — each as it stands now. In the windows
  by the mouse, on the web page and the phone by the word, in the terminal as a list; a
  right click (a long press) gives the same menu always (`card.tag_click = "menu"`;
  `"author"`, `"everywhere"` — a click opens those at once, as before).

- **News behind a lane's filters still counts.** A lane's quick filters ("Posts only", a
  tag, "New"…) and its content filter ("only gifs") took the posts they hide out of the
  count too: a filter forgotten on a rare kind of post made the lane look dead — no number,
  no notification. Now the new posts behind them go into the lane's number and its
  notifications all the same, the lane's line says "N more new ones hidden by the
  filters", and "Mark all read" takes them too — in every interface
  (`reading.count_filtered`, on; off — only what shows counts, as before).

- **A post as long as the server lets, always.** The server's limits come with its
  instance document when fedtail connects; when that answer didn't come (a slow server's
  timeout), a post could be 500 characters the whole session, whatever the server allowed.
  The limits are now remembered from last time — before the connection too — and asked
  again with the next rounds until the server answers; `/api/v2/instance` speaks for them
  when v1 doesn't say.

- **Tools over the post, a shorter menu.** A post's ⋯ menu ran to thirty lines. Now the
  post under the mouse has the theme's icons at its top right — open in the browser, copy
  the link, translate, quote, follow the thread, mute it (lit when on), read up to here,
  and on your own post edit and delete — and they are out of the menu there. Which and
  in what order: `card.hover_tools` (`[]` — none, the menu whole). In the Qt and GTK
  windows and on the web page; the terminal and the phone keep the whole menu. Every
  built-in theme's set has the new pictures (open, copy, translate, quote, mute, delete
  — the last was a ✕ glyph till now).

- **A post's menu in submenus.** What's left in the ⋯ menu after the tools is grouped:
  the frequent items on top, then "Author @…" (the address, a list, mute, their tags,
  block, the server, report), "Thread" and "More" (who liked and boosted, the link's
  posts, quotes, hide, why it's here…) — `card.menu_groups`. "Bookmark" is no longer in
  the menu when it's a button under the post, "Copy #abc" is gone, and "Reply with
  quote" is a tool over the post of its own (a new picture in every theme's set). In the
  windows and on the web page; the terminal and the phone keep the menu flat.

- **On someone's profile their name is no dead link.** Their name (and face) on their own
  posts there looked like a link back to the profile and did nothing; it's plain now in
  the Qt and GTK windows, a link everywhere else as before.

- **A click on a post's #abc opens its thread — unless the command line is there.** With
  point.im's command line on (`window.command_line`) the #abc goes into it, as before, to
  type a command for it; without it the post's thread opens, where the hand reached for it
  (`card.code_click`: `"auto"`; `"thread"`, `"line"` — always that). The tools over the
  post no longer cover the #abc: they stand left of it where it shares their row, and keep
  the corner where it doesn't (point's #abc under the post: the tools went over the name
  and the face) — every built-in theme checked, in Qt and in GTK. And point's #abc is
  back where every theme has it, at the top right.

- **The same lanes on every device, the same numbers.** With `sync.lane_rules` the lanes
  travelled only when they changed: lanes set up before sync never reached the other
  devices, and what made their counts (their languages, the counting window, repeated
  boosts, news behind the filters) never travelled at all. Now ≡ → Sync has "Send my
  lanes to the other devices" (asked first: theirs are replaced), "Sync the lanes" where
  it's off, and, for each of the other devices, whether it takes the lanes; and the lanes
  carry `lanes.languages`, `languages_in`, `detect_language`, `reading.repeat_boosts`,
  `render_limit` and `count_filtered` with them — in every interface.

- **Where the memory lies, in the log.** A night's growth said only "rss_mb 337->938";
  every stats line now also says which part it is (`debug.memory_map`, on): the process's
  own pages by kind — the heap, the rest of the anonymous memory, stacks, libraries,
  files, the graphics driver; on the phone the Java heap and the native heap — the
  libraries holding the most, what the C allocator hands out and what it holds freed,
  Python's own blocks; the trend line says how each part grew.

- **Phone: memory given back.** The phone kept every byte it ever took: the freed memory
  went back to the system only with glibc's call, which Android hasn't. Now it goes back
  there too (bionic's purge), the stats and the trend are written in the phone's log as
  on the desktop, and when the phone asks to spare memory — the app out of sight, or the
  phone short of it — the lanes' made lists let go as well, made again when you come
  back (`phone.free_memory`: `"background"`, `"low"`, `"off"`).

- **All accounts in one window: a post counts to its own server's limit.** The editor
  counted every post against the main account's server, whichever account it went from
  ("From"): a post from an account on a server allowing more was cut short, one on a
  stricter server was let through to be refused. Now the count follows the account
  chosen — in every interface.

- **Qt: no more "dictionary changed size during iteration".** A lane refreshing while a
  card made anew moved the scroll bar let cards go mid-loop: an error in the log each
  time (seven in one night) and the refresh left half done. GTK's lane is guarded the same
  way.

- **The apt repository is in the README**: two lines add it (signed), and fedtail comes
  with the system's updates on Debian and Ubuntu. It has been there since 0.22, unsaid.

- **A quote no longer says "RE: <link>" twice.** The line servers add for clients that
  can't show quotes went only in Mastodon's shape; Misskey's and Sharkey's (a span after
  line breaks) and Mitra's (a plain last paragraph) stayed above the quote drawn under
  them — in every interface.

- **Phone: a post's text the card's whole width.** The words stood in a column beside the
  avatar, a strip of nothing down the post's left side. Now the avatar sits in the line
  with the name and the text goes under it, edge to edge — as the windows and the web page
  draw a card.

- **Phone: one bar over a lane, folding while you read.** The bar took a quarter of the
  screen in four rows (the lane's name and five buttons, the lanes with news, the quick
  filters, a line). Now it is one row: ⊞ — the overview of lanes; the strip of lanes —
  first the main ones (your tiles, or the set's lanes with a picture: Home, mentions,
  replies, threads…) as their picture and count, after a line the others with news by
  name, the open one as picture, name and count (it is the title; a tap on it — every
  lane); the filters as one button (lit when one is on, a sheet of them) and ⋮ (find,
  mark all read — undone within 5 s, refresh, every lane, the lane's rule). Reading on,
  it folds into a pill with the lane's name; a little scroll back, or a tap, brings it
  whole — laid over the posts, so nothing moves under the finger. "↓ N" shows only when
  the first new post is off the screen; "offline" is said in the bar's line and the
  pill (`phone.lane_strip`: `"icons"`, `"names"`).

- **Phone: a post's menu is a sheet.** ⋯ on a card opens a sheet from the bottom: a grid
  of its tools on top — reply, open in the browser, copy the link, translate, quote, reply
  quoting it, follow the thread, mute it (lit when on), read up to here, edit and delete
  your own, the phone's Share…, boost — then the author's profile and the rest of the
  windows' menu, "Author ▸" and "More ▸" opening in place. The phone's long drop-down
  list ran off the screen.

- **Phone: a reply bar under a thread.** "Reply to @author… · who sees it: as the post",
  by the thumb; a tap opens the editor with the post answered above the text. A comment is
  answered from its own ↩, as before.

- **"Why is it here?" in plain words.** It listed the lanes of rules and their
  conditions ("condition 2: …") and never said why. Now it starts with the answer: you
  follow its author, someone you follow boosted it, it mentions you, a reply to your post,
  a tag you follow, its author in your list "…", a thread you follow, your own — or, none
  of these, that a lane you read whole brought it — and which lanes show it now. The
  conditions come after, under "In detail — for setting the lanes up". Every interface.

- **One picture, one meaning.** "Follow the thread" has a flag of its own (it wore the
  eye of the Threads lane), in every theme's set; the editor's preview is a word, not the
  eye; "Read it whole" lost its 📄 among the menu's plain lines.

- **Phone: "↓ N new" by the thumb.** The button to the new posts was a small arrow at the
  top, hard to see and to reach; it now floats over the "write" button, and the lane's
  end leaves room enough under the last post to read it past both (`phone.to_new`,
  `"top"` — where it was).

- **Phone: what you type stays in sight.** Writing a post, the text field grew down under
  the keyboard and the screen stayed where it was: the line being typed went out of view.
  Now the field's last line and its count follow the typing above the keyboard.

- **Phone: the interface's language is the app's too.** `ui.language` switched only the
  core's words; the app's own (its buttons, menus, dialogs) stayed in the phone's
  language. On Android 13+ the app now takes the language set (and offers fedtail's two
  in the phone's per-app language settings); Android 11 and 12 say the rest follows a
  restart.

- **Phone: a token the server no longer takes is said**, as the windows, the terminal and
  the web page say it: "Access denied — the token is no longer accepted", and "Log in
  again…" opens Accounts, where logging in again is. The phone kept silent, and every
  answer (a follow request's "accept" among them) was 401.

## 0.22.3 — 2026-11-03

**In short: fedtail tells you when a new version is out, and sync is easier to set up.**
At start and once a day fedtail asks the project's website whether a newer version is out
(this version, the interface and the system — nothing else; `updates.check`), says so in
Activity and in About, where "Check now" asks at once. Sync no longer looks set up when it
isn't, the key's QR code brings the server's address with it (the phone scans it at step
1 and needs nothing typed), and a device joining sync is said in Activity on every device.
Answering a follow request keeps the lane's place in the terminal and on the web page too.

<!-- For the site's builder (an agent): a release of the 0.22 branch, together with
     fedtail-sync 0.22.3 (the same server under the new number; protocol 2). -->

- **Update check.** At start (the first run after an install too, before any login) and
  then once a day fedtail asks the project's website whether a newer version is out (`updates.check`, `updates.url`, `updates.every_hours`); all that goes
  there is this version, the interface and the system — no account, no token, no id. A
  newer one is a row in Activity, "FedTail 0.22.4 — a new version is out", its name
  leading to the release's page; a lane of rules takes it as `event = "release"`. About
  has an "Updates" row in every interface: what the website said last and when ("you have
  the latest version · checked 10:15", a newer one with its page, "couldn't check"),
  and "Check now", which asks at once even with `updates.check` off.
- **Answering a follow request keeps the lane's place in the terminal and on the web page
  too**, not only in the windows: the row went, and the terminal's cursor (the web page's
  screen) went to where reading starts. The cursor (the screen) goes to the row under it.
- **Sync no longer looks set up when it isn't.** After the server's address the page said
  "Sync is on" and showed "✓ 2. Login to the sync server — none needed", which read as
  logged in, with no key yet and nothing syncing. Now the address alone says "saved; sync
  starts once this device has the key", the page says "Sync doesn't work yet" until it
  does, and the login step is shown for a WebDAV folder only.
- **"A device joined sync" in Activity**, on it and on the other devices: "Android · Pixel 7
  — joined sync". Every batch a device sends carries its name (`sync.device_name`, empty —
  the system and the machine's name, a phone's model; two of one name get a bit of the id);
  the name leads to ≡ → Sync. No switch turns it off, on purpose: a device nobody expected
  is exactly what it must tell. A lane of rules takes it as `event = "device"`.
- **The key's QR code carries the sync server's address.** A new device scans it — right
  at step 1, too — and sets the server up by itself: nothing to type. A bare key (pasted)
  works as before; a folder's or WebDAV's place stays the device's own.

## 0.22.2 — 2026-11-02

**In short: bug fixes.** The phone no longer closes after an update (a config of an older
version), logs in in one go and keeps its token (a second login had left it asking with a
revoked one: "accept" and everything else answered 401), and writes down a crash for the
next start to send; answering a follow request keeps the lane's place; every login screen
says where to get an account.

<!-- For the site's builder (an agent): a bug-fix release of the 0.22 branch, together
     with fedtail-sync 0.22.2 (the same server under the new number; protocol 2). -->

- **An update no longer closes the phone's app.** Every config written before 0.22.2 has
  `phone.overview = "tiles"` (the example's own line), which 0.22.2's `lanes | all | list`
  refused: the phone closed at every start, the windows offered a run with the defaults.
  The old value is read as the new one (with `phone.tiles`: `lanes`/`all`/`none` →
  `lanes`/`all`/`list`), and a config with any error now starts the phone with the
  defaults, saying so (⋮ → Config fixes it), as the windows do.
- **Phone: a crash leaves its trace.** An exception that closes the app is written down;
  the next start puts it into the logs (`crash.log`) and offers to send a report.
- **Answering a follow request no longer throws the lane to its start** (the windows): the
  answered row was the card holding the place; the nearest card that stays holds it now.
- **"No account?" on every login screen**, with "Pick a server" — an account is made on a
  server, not in fedtail (`server.signup_url`, joinmastodon.org/servers by default; ""
  — not said).
- **Phone: logging in, in one go — really.** The login was done, but while the lanes'
  first round ran (seconds) the screen showed the empty form again; a second login
  followed, revoking the first's token — and the core kept asking with that one: 401
  "token not supplied" to everything, "accept" of a follow request among it. "Finishing…"
  now stays until the lanes are there, and a login anew while connected goes on with the
  new token (the requests and the live stream). A login begun before the phone closed the
  app comes back as begun (the server filled in, waiting for the code); its steps go to
  the log.
- **Phone: the arrow stays after "Mark all read".** With nothing new it goes to the newest
  end of the lane, as the windows' "To new" does — it vanished, and the end was a long
  scroll away.
- **Phone: everything the windows reach, reached.** "My profile" — ⋮ and a tap on your
  @handle over the overview (only your own post's avatar led there); a long press on a
  #tag — its menu, as a right click in the windows (as its author writes it, everywhere,
  muted; the web page has it on a right click too); ⋮ → Settings offers the switches the
  phone heeds that only Config had (`card.bookmark_button`, `accounts.act_as`,
  `accounts.account_colors`, `media.links_in_player`, `window.icon_count`). The table
  of the interfaces says what the phone lacks of debugging: a test notification, sound.
- Phone: the bookmark button is an icon in the card's grey (or the theme's own picture),
  as ↩ ♻ ♡ beside it — the 🔖 emoji took no colour and stood out.

## 0.22.1 — 2026-11-02

**In short: bug fixes.** The 0.22 branch goes on with fixes, not a 0.23: the phone's and
the desktop's unread counts agree (late posts are fetched), logging in on the phone works
in one go, a new sync device no longer marks the others' lanes read, another client
reading the notifications no longer reads your answers; the phone's boost, read marks and
reply editor mended; a post of pictures alone goes. Plus the lanes as tiles — the phone's
overview by the sidebar's sections, and (off by default) on the windows' curtain.

<!-- For the site's builder (an agent): a bug-fix release of the 0.22 branch, together
     with fedtail-sync 0.22.1 (the same server under the new number; protocol 2). -->

- **Logging in on the phone, in one go.** The code the browser brings back is no longer
  lost when the phone closed the app meanwhile (or when it comes before the app is up):
  the login begun waits on disk (`login.json`, an hour, never in a bug report). A wrong
  server is said under the button — not a snackbar hidden by the keyboard — and a site
  that isn't a fediverse server is said so, not "HTTP 404". The button says it opens the
  browser; the keyboard's "Go" logs in; "logging in…" while the token comes.
- **Sync: a new device no longer marks the others' lanes read.** Its first run marks
  everything it fetched read (as it should, there), but the snapshot it sent on joining
  — and every packed journal — carried those marks too, so the desktop's custom lanes
  went read when the phone came. Only the marks a person made (here or on another
  device) travel now; the store keeps them apart (`read_shared`).
- **Phone: the reply editor tidied.** The post answered stands in a box of its own, six
  lines of it in sight; a longer one says so ("Show it all · quote") and opens whole,
  where a piece is selected to quote. Who sees the reply is shown chosen (the core's
  pick, as the post answered) instead of no chip lit. The formatting buttons are a row
  under the text: a column beside it (post.format_bar "left"/"right", the desktop's)
  took a third of the screen.
- **Phone: ⋮ → "Send a report"** in every build: the logs, the config and the phone's
  facts (never the token or the database) to a messenger or mail. It was there only
  beside the dev builds' self-check, so a released app couldn't hand its logs over.
- **Phone: the boost button works** — on a card it was a bare count, the tap went
  through to the card and opened the thread; now a button like ↩ and ★, lit when boosted.
- **Phone: read marks by the windows' rule** (common/lane.seen, asked through the bridge):
  a card taller than the screen is read once its end shows, anything on screen at the
  list's end is read, a card glimpsed and scrolled past is read. The phone counted only
  cards whole on screen, so a long post or one with a picture never was — its thread
  stood unread on the phone, even opened, till the laptop read it.
- A new version keeps the last day of the old one's logs (it deleted them all): the
  report sent right after an update is about what went wrong before it.
- **A post of pictures alone goes** — the phone and the web page refused a photo without
  a caption as "empty"; the windows always took it.
- Phone: ★ ♻ 🔖 and a vote show at once on a profile and on a place's page too (only the
  lane and the thread took the new state: the heart stayed grey, a second tap undid it).
- Phone and web page: a boost is offered only where the server takes one (public posts:
  `common/actions.can_boost`, the core's word now, not each interface's own); the
  phone's card has the 🔖 button by `ui.bookmark_button`, as the windows.
- Phone: a post tapped inside the thread open now doesn't open that thread again on top;
  the `#alias` is plain text without the command line (its tap did nothing); ★ says "Undo like" when liked.
- **Another client's glance at the notifications no longer reads your answers.** The
  notifications' place on the server, moved by Tusky or the server's web when you open
  a notification there, marked mentions and replies read in fedtail — on every device,
  through sync — and nothing said they had come. Now only Home's place is taken from
  other clients; `sync.mentions_by_marker = true` brings the old way back. fedtail's own
  place still goes to the server.
- **The web page's and the phone's profile of anyone followed through fedtail opens
  again** — the date of following came as text, and the profile failed with
  "'str' object has no attribute 'astimezone'"; after Follow it didn't refresh.
- "Try a theme" names the config's chapter as the file does: `[appearance]`, not `[ui]`.
- **Quote in reply quotes every line.** A piece selected in the windows broke its lines
  with U+2028, and only the first line of each paragraph got its "> " — the rest went
  out as plain text, out of the quote.
- A bug report has `unread.txt`: which posts each lane counts unread (ids only, never
  words) — two devices whose counts differ are compared post by post.
- **Posts that come late are fetched; the phone's and the desktop's counts agree.** A
  server numbers a post by when it was written, so one delivered late stands back among
  what was fetched already, and "newer than the newest I have" never brought it: the
  desktop, asking every minute and a half, lost such posts; the phone, asking seldom, had
  them — and counted 3–5 more in a list (31.10, compared post by post: every one the
  phone had more, the desktop had never got). Every `reading.late_minutes` (10) a lane
  read through — Home, lists, tags — is looked `reading.late_hours` (12) back.
- **Web page, the editor on a phone:** the names offered as you type "@…" stand under the
  text, not beside it (they squeezed the text to a letter wide), and they close — hidden,
  they stood on screen all the same (display:flex beat the hidden attribute; now nothing
  marked hidden shows); a tap elsewhere closes them too; a column of formatting buttons
  is a row above the text at a phone's width. `tools/web_check.py` checks the editor at
  that width.
- **Phone: the overview by the windows' sidebar sections** — the set's own lanes as tiles
  under "Timelines" and "Personal", lists and tags as rows under theirs (`phone.overview`:
  `lanes`, `all` — every section as tiles, `list` — the list as before; one switch, its
  old `tiles` value is gone). Tiles chosen by hand ("change") still go first.
- **Tiles on the curtain, in the windows and the web page** (`window.tiles`, off by
  default): under the opossum the lanes as tiles by the sidebar's sections, as the phone's
  overview — the set's own lanes as tiles, lists and tags as buttons (`"lanes"`), or all
  as tiles (`"all"`); raised, the ones with news outlined, glossy as the theme's buttons
  where they are (the retro themes). While the curtain is up the lanes' list on the left
  steps aside; a tile opens its lane and the list is back. The terminal has none (lines
  of text: its sidebar is the list).
- A round's timing in the log is the round's own: a lane count made after a read mark
  (another thread) took the round's slow request for itself — "warm lanes 21.77 s" was
  a server answering in 20 s.
- Markers (where reading stopped, shared with other clients) wait 10 s, not 30: a server
  stuck on them once an hour held the whole round.
- A picture of a few dozen bytes is called a server's stub in the log, not a format a
  missing plugin would read.
- Phone: `read.dwell_ms` is heeded (it was a fixed 350 ms), as in the windows.
- Docs (sync): the lanes' counts may be off for the first minutes of a newly joined
  device, until the other devices' read marks have come in — and why.

## 0.22.0 — 2026-10-30

**In short.**

<!-- For the site's builder (an agent): this release goes out together with fedtail-sync
     0.22.0, the sync server — its first release of its own, in its own repository:
     https://github.com/eugene-vereshchagin/fedtail-syncserver/releases/tag/v0.22.0
     (assets: fedtail_sync.py, PROTOCOL.md, SHA256SUMS; its notes are its CHANGELOG.md's
     0.22.0). Say so on the release's page and wherever the site tells how to set up sync
     (docs/<lang>/sync.md): the server is downloaded from that repository now, not from
     fedtail's. One number for both; protocol 2 (an older client stops: update both). -->

- **The lane editor builds a condition from its parts** — no syntax, no service words to
  remember — in every interface, the phone's too.
- **"Writing lanes"**, a guide in the docs and in the help: every key and every word,
  with examples.
- **"In a thread I wrote in"** works for threads not followed too.
- **Federated and Local fill themselves** with older pages when the languages filter left
  them a few posts.
- **The funnel** ("only video") over something rare asks several pages at once.
- **"Comments"** (was "Commented posts"), as on Point: every thread you took part in, a
  card a thread, those with new comments together past the "new below" line.
- **A comment is `#post/N`**, as on Point: the number given once and kept; the command
  line takes `#post/N text`.
- **A thread's card**: "14 comments · 1 new · bob: “…”" — the whole thread counted, the
  theme's own thread picture before it.
- **Following a thread by an act**: a boost, a like, a bookmark, a quote, a vote.
- **My answer shows in the open thread** at once, in every interface.
- **Refresh says how it went**: "Updated: 3 new", "nothing new", "Not updated: …", "the
  server asks to wait".
- **A click on a tag** in a post shows that author's posts with the tag, as on Point.
- **The post under the mouse** lights its buttons, as on point.im.
- **Sync without logging in**: through a fedtail-sync server (an invite code) or a WebDAV
  folder (Nextcloud, ownCloud, a NAS).
- **The next device's key is a QR code.**
- **fedtail-sync in a repository of its own**, released with fedtail under one number:
  [fedtail-sync 0.22.0](https://github.com/eugene-vereshchagin/fedtail-syncserver/releases/tag/v0.22.0)
  — one file, `fedtail_sync.py` (the standard library only, Python 3.11+), protocol 2.
- **The Qt and GTK windows build only the cards near the screen**: the window's memory on
  a synthetic day 325 → 227 MB.
- **No more freezes** on marking read, on opening a lane, on writing to the database.
- **The web page**: columns, replies, pictures through fedtail itself, servers' emoji in
  names; checked in Chromium by a CI job of its own.
- **"Report a bug"** in every interface; the report's archive carries the night in short:
  the memory as smem says it before and after reading, the freezes, the errors.
- **Formatting buttons** in the editor: B, I, S, code, a link.
- **Debian packages one per interface**: GNOME pulls no Qt, KDE no GTK; from the apt
  repository as before, `sudo apt install fedtail`.

Everything:

- A bug report carries `summary.md`, the night in short — leave the client on, read in
  the morning, send the report: the memory as smem says it (USS / PSS / RSS) at the
  start, lowest, highest and last, and at "reading began" / "reading ended" (the core
  notes them by the read marks), the freezes, the rounds, warnings and errors.
- A dismissed announcement no longer comes back when a round asked the server before the
  dismissal reached it.
- A hung first copy no longer keeps fedtail from starting: its window silent for
  `window.hung_copy_seconds` (20), it answers the new start "hung", is ended (asked, then
  made to) and the new one takes its place.
- A lane's `me = "in_my_thread"` works — it never matched (its set was never filled) — and
  for threads not followed too: from the store, a post of mine above or a top I wrote
  under.
- A rare one, off by default (no button even): `people.watch_replies` — a profile's
  "Follow replies to all their posts": their latest posts' threads followed at once,
  each new post's as the round brings it — who answers a bot of yours.
- A link in a post to a video or sound file (…/clip.mp4 — what a server leaves when it
  didn't take a big attachment) plays in the own player, as an attachment: Qt, GTK, the
  terminal's mpv, the phone's player (`media.links_in_player`); it went to the browser.
- `threads.auto` takes my acts on someone's post too: `"boosts"`, `"likes"`, `"bookmarks"`,
  `"quotes"`, `"votes"` — its thread followed, news from then on. Off by default.
- A thread card's line is short and draws in any font: "14 comments · 1 new · bob: “…”"
  (it was "💬 14 messages in the conversation, new: 1 · the last — …", the 💬 a box where
  the font lacked it); it opens with the theme's own "thread" picture in Qt, GTK and on
  the web page.
- A comment is `#post/N`, as on Point: on every card (Home, To me, the thread) its post's
  #id and its number, given once and kept — not a #id of its own, as if it were a post.
  The thread's /N no longer move when a reply comes in between (they were the places in
  the tree). `threads.comment_ids = "own"` — as before.
- Refresh says how it went: "Updated: 3 new", "nothing new", "Not updated: …" or "the
  server asks to wait — updating at 14:20" — a press that brought nothing looked like a
  button doing nothing. The web page reads its lanes once the round is over (it read
  them before it began); the phone too.
- A clip its server called a picture is no longer downloaded whole (36 MB) to be told
  "can't show this format": the answer's type says video, nothing is read.
- Marking read no longer makes the window count every lane itself (330 ms): the core
  counts them in a thread of its own and says `counts_ready`; Qt, GTK and the terminal
  draw the sidebar's numbers on it. A module read at the first lane click (460 ms on a
  cold disk) is read at the start.
- The funnel ("only video") with something rare: "Older" and the lane's end in sight asked
  one page and the lane grew by a post or two; now pages on, up to
  `lanes.funnel_fill_pages` (5), till some ten pass it. A browse lane fills itself so too.
- A thread's card says how many comments the whole thread has, as fedtail's own check of
  it found — not only those that came after you followed it.
- "Commented posts" is "Comments" now. In fedtail's set it shows every thread you took
  part in (your post, your comment, one you follow), those with new comments together
  where reading starts, past the "new below" line — "read below" when the newest come
  first (`threads_shown = "all"`, a new key of a lane's rule; "new", as before, in the
  extra set). The lane editor has it as "Which threads".
<!-- For the site's builder (an agent): from this release the Debian tab must change.
     fedtail_<v>_all.deb is now a meta-package and does NOT install alone. The release
     carries fedtail-common_<v>_all.deb (the program), fedtail-qt_, fedtail-gtk_,
     fedtail-tui_<v>_all.deb (each a toolkit) and fedtail_<v>_all.deb (common + Qt or GTK).
     Download by hand: `sudo apt install ./fedtail_<v>_all.deb ./fedtail-common_<v>_all.deb
     ./fedtail-qt_<v>_all.deb` (KDE and the rest), or `./fedtail-common_<v>_all.deb
     ./fedtail-gtk_<v>_all.deb` (GNOME, no Qt); `./fedtail-tui_<v>_all.deb` adds the
     terminal. From the apt repository nothing changes: `sudo apt install fedtail`
     (or fedtail-gtk on GNOME). Link every .deb of the release, not only fedtail_. -->
- Debian packages one per interface: `fedtail-common` (the program, no toolkit),
  `fedtail-qt`, `fedtail-gtk`, `fedtail-tui`, and `fedtail` (common and a window, Qt or
  GTK) — GNOME no longer pulls Qt, KDE no GTK, a server only requests. An old `fedtail`
  is replaced cleanly. `ui.frontend = "auto"`, the new default: the window installed —
  Qt, else GTK, else the terminal (started in one) or the browser.
- The READMEs say fedtail in numbers: lines of each part, tests, coverage
  (`tools/stats.py`, written by the night's self-check).
- The network gone: a round stops at the first "no way to the server" instead of asking
  every source in turn, each failure said to the user; it is said once an outage, and the
  rounds wait longer each time (as for a server down) till it answers again. A dead RSS
  site or another server's lane stops nothing.
- "Writing lanes" (`docs/<lang>/lanes.md`, in the help too): how a lane's rule is built,
  every key of a lane and of a condition, every word each takes, examples — the words
  generated from the program's own, a test fails on one left unexplained.
- A lane says which quick filters stand over it: `switches = ["posts_only", "unread_only"]`
  in `[[lanes.custom]]` and the presets (the editor's "Switches"); none said — as
  before. The built-in sets name theirs.
- Federated and Local: a lane the languages filter left short of a page asks pages older
  by itself while open (`lanes.browse_fill_pages`, 5) and keeps them — it showed one post
  of two hundred. Where one opens: `lanes.browse_start` — "last" (where you stood; that
  place gone from the store — the first post of the last `browse_start_hours`), "hours",
  "newest". Decided once for every interface (common/lane.py).
- The languages filter: a post's links, @names, #tags and :emoji: no longer count when its
  language is told — a Japanese post with a link had more Latin letters than Japanese
  ones, its own "ja" was taken for a lie, the language came out unknown and it passed a
  "ru only" lane.
- A post changed anywhere else — edited, liked, boosted — is shown changed at once in
  the terminal (it heard of no change it hadn't made itself) and, its words, in the GTK
  window (an edit stayed old there; only the counters moved).
- Web page: a column counts a card read only once it stayed seen `reading.dwell_ms`, as
  the lane does — it marked it the moment it showed, however fast it went by. The phone:
  the booster's emoji in the "boosted by" line as pictures.
- A server's emoji (:blobcat:) as pictures in the GTK window — in posts, names, the boost's
  line, quotes and Activity: it showed them as text everywhere (Pango puts no picture in a
  line; the text block keeps a square for each and draws the picture there). Qt draws
  them in Activity's names too, the phone in Activity's names and a quote's author.
- Web page: the thread open beside grows by itself — someone's answer that a round
  brings, my own answer sent from another place; it stayed as it was opened (the page
  now follows the server's thread count, as the phone does).
- Terminal: a post read anywhere else (another window, the phone, another device
  through sync) loses its ● in the lane on screen at once; the terminal never heard of
  read marks it hadn't made itself till the lane was drawn anew.
- GTK and the web page: a quote is shown once — the server's "RE: <link>" line for clients
  without quotes stood in the text over the quote fedtail drew; Qt alone took it out.
  Decided once now (`cardtext.shown_text`). GTK has a test of quotes of its own.
- A quote that quotes too gets one line under it, "❝ quotes Bob's post", a link to that
  thread — as Mastodon's own page does, never a card in a card (Mastodon gives that level
  as an id only). Decided once (`cardtext.inner_quote_bit`), drawn by every interface;
  that level showed nothing before.
- `window.message_percent`: how long passing messages stay (the status line, pop-ups), in
  per cent of the usual — one setting for some forty of them in every interface (200 —
  twice as long).
- A profile's fields: as many as the server takes (GoToSocial and Akkoma say how many;
  Mastodon keeps 4), in every interface. The terminal's, the web page's and the phone's
  editor cut them at 4, and a fifth one was gone once the profile was saved.
- The server's announcements are asked again by the core, every
  `server.announcements_minutes` (30; 0 — only at the start), for every interface — the
  Qt and GTK windows each kept a timer of their own; `announcements_updated` tells them.
- More options out of the code: `post.autosave_ms` (one delay for the windows: Qt kept
  700 ms, GTK 1500), `card.link_chars` (where a bare link's text is cut; 0 — never),
  `media.gifv_max` and `media.gifv_fps` (gifvs looping at once in the Qt window, their
  frames a second).
- One reading rule in every interface: what is on screen counts once the feed has stood
  `reading.dwell_ms` (350; the windows and the web page had 350, 400 and 250 ms), and a
  window out of focus counts only while scrolled by hand and `reading.unfocused_seconds`
  after (5) — Qt did so, GTK never counted one, the web page always did (its columns even
  in a hidden tab).
- Numbers that were nailed into the code are options now, each read in one place for every
  interface: `threads.thread_recheck_for_minutes` (30), `lanes.extra_posts` (20),
  `lanes.rss_items` (60) and `rss_summary_chars` (1200), `people.following_max` (1000:
  the mutuals and the rules' "followed" — wrong for those following more),
  `people.search_limit` (20), `activity.names_shown` (3), `notify.max_lines` (3),
  `notify.seconds` (the desktop's), `card.thread_indent_max` (8),
  `card.reply_context_chars` (160), `card.mute_tags_shown` (3), `window.default_columns`
  (4).
- How deep a thread's posts indent is one number for every interface (the model's): the
  phone stopped at 6 levels, the others at 8; the reply's context line is as long in Qt
  as elsewhere (140 → 160 characters).
- Lighter core: python3-langdetect is loaded only when a guess is wanted — each Activity row
  guessed its post's language for rules that never asked, loading all of it (the core
  alone 110 → 52 MB; the Qt window on a synthetic day 325 → 227 MB, within the goal of
  150–250). When it is wanted, only its Latin and Cyrillic profiles, as 4-byte
  floats: 60 → 11 MB, the same answers (`lanes.detect_among = "all"` — every one).
  Telugu, Kannada, Malayalam, Gujarati and Punjabi are told by their script now.
- Web page: its own errors (a script's, an unhandled promise) go into fedtail's log as
  `web page error:` lines with their stack — they stayed in a browser's console nobody
  looks at. Addresses lose their query, at most 20 a load.
- Qt: notifications name fedtail's desktop entry (`online.dmesg.fedtail`, a profile's own
  for another profile): they said "fedtail", an entry that doesn't exist, so the desktop
  showed them without the app's icon and outside its group in the notification settings.
- Web page: a reply starts as the core says — who sees it (`post.reply_never_wider`) and
  its warning (`post.reply_warning`), as in the windows and on the phone. The page
  narrowed it and copied the warning by a rule of its own, whatever the config said.
- My answer shows in the open thread at once — in the Qt and GTK windows and the
  terminal (the web page did already); so does a round's new answer in GTK and the
  terminal (Qt alone had a rule of its own for it). The core decides which opened
  thread an answer belongs to — any post shown in it knows its root — and says
  `thread_grew`; the interfaces only reload the thread they show.
- Web page: the card a lane opens on stays where it stood while pictures come in — in
  one lane and in every column. A picture whose size the server didn't say, emoji,
  link cards pushed it off the screen; it is held till the reader moves (wheel, touch,
  a click, a key) or six seconds pass. `tools/web_check.py` checks it in Chromium.
- Web page: a server's emoji in a name show as pictures in Activity's rows too, as on a
  card — they stood as `:blob:`. Each event row carries its people's emoji
  (`EventParts.emojis`), for the windows to use as well.
- The terminal keeps a server's custom emoji and pictures stored on S3 in the picture
  cache: they come as `application/octet-stream`, and only `image/*` was kept, so they
  were downloaded again at every look. Whether a file is a whole picture is told by its
  bytes now, the same check for every interface (`core/imagesniff.py`).
- Qt: the ≡ menu's Debugging and People submenus, and a list's "whose replies" in its
  lane menu, could open empty or vanish: made by `addMenu(title)`, they were Python's
  and went with the code that built them before the menu showed (PySide6 6.8). Each is
  made with its parent menu now.
- GTK: the ≡ menu didn't open at all — it still looked for the memory-tracing toggle
  the one Debugging submenu took out.
- The terminal plays video and gifs right in itself, a console player, when it shows real
  pictures (sixel in Konsole, kitty) — `tui.video = "auto"` opened mpv's window over it on
  a desktop. mpv's status line (time, length, a bar) under the picture, its messages kept
  to errors; space, the arrows, q back to the lanes.
- A post read once is read everywhere: reading a boost marks its post read too, and a boost
  counts read when its post is — as itself in another lane, or as someone else's boost. Each
  was read by its own id: the same post stood unread in the next lane, interface or device
  (sync carries both ids now).
- One profile open in several processes at once (the window in the tray, the terminal, the
  web page): what one marks read the others see as read. Each kept the read marks in
  memory, the table read once a run, and posts read in the window and the browser stayed
  unread in the terminal; the store now notices another process's commit (SQLite's
  `data_version`) and reads the marks again (`Store.others_wrote`).
- The terminal shows real pictures (sixel in Konsole, WezTerm, foot; kitty's protocol) out
  of the box: fedtail carries textual-image (LGPL-3, not in Debian) in `fedtail/_vendor/`,
  the PyPI wheel as it is, its checksum checked (`_vendor/VENDORED.toml`); a copy
  installed in the system or by pip wins. `tools/vendor.py --check` says when PyPI has a
  newer one — every night in CI (`vendor.yml`, job `vendored`); `--update` brings it in.
- Qt: FFmpeg's errors are quiet too — "[h264] Failed setup for format vdpau…" at every
  video, though it plays; a video that won't play is Qt's error, in the log.
- Qt: FFmpeg (behind the video player and the looping gifs) says only its errors: a gif of an
  old pixel format flooded the terminal with "[swscaler] deprecated pixel format used",
  a line every frame. Every player is made by one function that quiets it (Qt resets the
  level as its plugin loads); `FEDTAIL_FFMPEG_LOG=1` lets FFmpeg say everything.
- Qt: a closed tab lets its cards go the lanes' way (hidden, deleted); its card dict swapped
  for an empty one left them standing, owned by no one, until the tab was deleted — what
  the lanes' sweep of unowned cards kept finding in the tests.
- The post under the mouse lit, as on point.im (`card.additional_highlight`, on): its buttons
  brighter, and on my own post ✎ and ✕ at the top right (the menu's Edit and Delete). Every
  theme; Qt, GTK and the web page, the terminal tints the post under the mouse.
- A click on a tag in a post opens that author's posts with the tag, as on Point where each
  blog has its own tags (`card.tag_click = "author"`; `"everywhere"` — the tag's lane as
  before): "#tag everywhere" and the author's profile on top; a right click on a tag offers
  both and muting it (Qt, GTK). The link names the post's author (`fedtail:tag/<tag>
  by:<id>`); the place is common (`places._author_tag`), so the terminal, the web page and
  the phone have it too.
- The numbers under the posts on screen are kept fresh (`card.counts_minutes`, 5): every
  interface and the phone say which posts they show, and the round asks my server again
  for them in one request (`GET /api/v1/statuses?id[]=`, one by one where it can't); with
  `honest_counters` the authors' servers too. Only a post's row of buttons is redrawn. A
  followed thread whose post shows more replies is checked at the next round, so
  "Commented posts" learns of new comments at once (`core/counts.py`). A lane kept each
  post as it came, its numbers of that moment, mostly none.
- Requests (to follow me, to answer, to boost) are a row each, with whose they are: 62 follow
  requests were glued into one row — three names "and 59 more" over 62 pairs of buttons
  that didn't say whose. Every interface and the phone (`common/activity.groups`).
- Qt: any empty stretch on screen (40 px and more, the gaps between cards aside) counts as a
  hole in a lane — one card's room left blank at the lane's end too, not only a screen
  mostly empty; said in the log with what stands where, and mended.
- The web page's lane counts are circles coloured as the windows' (it showed bare
  numbers). The colour is the lane's rule's, `badge = "hot" | "quiet"` (feeds.md §4) — the
  windows kept it by the lanes' names, twice; now one rule for every interface.
- Qt: a layout inside a layout left the cards at the old places. The body's new size
  moved the scroll, the scroll built cards and laid the lane out again inside the first
  call — which then put every card back at its own, older places: all of them drawn a
  card lower than they stood, a post's height of nothing above them and under the last
  post (the hole check's log: drawn at 90327, its place 88346). The outer layout stops
  when an inner one has done the work.
- GTK, the terminal, the phone: the card a lane opens on is held there too while the
  pictures come in, as on the web page — GTK by the card's bottom (an offset from its
  height then went stale when its own picture came), the terminal and the phone till the
  reader moves (10 s at most); where it stood is said only once it stands.
- Web: the card a lane opens on is held where it stands while the pictures above it come
  in — they pushed it down, and the page showed posts five back, older and read, at every
  opening and every switch of lanes; where it stood is said only once it stands (it
  crept up into the read ones too). Held till the reader moves; `tools/web_check.py`
  checks it with slow pictures.
- The ≡ menu, shorter, in every interface: debugging is in one submenu — "A full snapshot
  into an archive" (the threads' stacks, the stats, the census of objects and widgets, the
  memory snapshot when tracing is on, then the logs, the config and the system: one archive,
  `diag.full_snapshot`), the log, the federation status, testing a notification and the
  sound, "Report a bug on GitHub…". Gone from the menu: the stacks, the census, giving
  memory back, memory tracing (`debug.tracemalloc`) and its snapshot — the full snapshot
  does them — and opening the config, themes, data and logs folders (the config: from
  Settings).
- Qt: the hole check looks at what is drawn, not at the places as they should be — a card
  hidden or left where it stood is a blank; said in the log with each card's real place,
  and mended (shown again, put back). Cards waiting to be built with nothing building
  them are said and built. The blank under the last post after a new one came said
  nothing in the log.
- A follow request waiting stands among the events by when it came (when fedtail first
  saw it: the API gives no time of it) — it took the account's creation date ("asks to
  follow you · 9 Oct 2024") and stood on top of a lane read oldest first, its "followed
  you" at the bottom. Waiting, it stays new till answered, and a lane of posts keeps it
  though it is older than the posts shown.
- The window froze for 21 s, the disk busy: the commit that crossed SQLite's 1000 WAL
  pages checkpointed the database itself, fsync and all, and it was the window's (a
  lane's place saved). The WAL is checkpointed by the store's own thread now
  (`wal_autocheckpoint = 0`), and the interfaces' small states (`set_state`) are written
  by it a moment later, seen at once.
- Web: custom emoji in names are drawn (the page had the server's `name_html` and showed
  the plain name); a picture is taken by its bytes, not by the type its server names —
  emoji kept on S3 come as `application/octet-stream` and stood as `:code:`.
- Web: my answer shows in the thread open beside as it is sent (the thread is drawn
  again, the screen on it); before, only after opening the thread anew.
- Web: ✎ ✕ of my own post stand in the head's row, before the #code and the time — they
  covered both; the bar's columns and full-width buttons are drawn alike, one size.
- The place a lane opens at is the last card seen whole at the bottom of the screen —
  what was read last — and it opens there, at the bottom (on top when new posts came
  under it). It was the card on top: opened on top, the one above peeked in and was taken
  next time, and the place crept up into old read posts with every opening, in every
  interface.
- A lane read to its end opens as ever — at "new below" or its end: the place kept was the
  card on top of the screen there, 5–10 posts back, and the lane opened on it.
- Qt: a card on the lane that the lane doesn't own goes, said in the log; a card built
  twice keeps one; the same card twice in a lane takes one place (`LaneModel` shows each
  once) — two posts were drawn in one place, a post's height of nothing above them.
- A lane opens where you stood in it last, in whatever interface: the window, GTK, the
  terminal, the web page and the phone each say which card was read last once
  the scroll stands (`LaneModel.stood`, the state `stood.<lane>`), and every one opens the
  lane there (`reading.start_at = "first_unread"`; the first unread only when the place is
  gone). Each opened it at its first unread before: a post jumped over or folded away in
  the window, which kept its place in memory for days in the tray, sent the terminal and
  the web page days back.
- The terminal and the web page open on the curtain too (`window.start_lane = "none"`):
  the opossum, what piles up, Enter opens the last lane — the words the windows' own
  (`common/sidebar.curtain`). They opened the lane of last time instead.
- The terminal says in its log how many posts on screen have a picture, and aloud (once)
  when a picture came but this Pillow can't read it — "no pictures" was silent then.
- Qt: a lane whose screen stands empty with cards to show there builds them, not only
  says so in the log (the log line now tells the scroll's maximum, the hidden cards and
  the target too).
- "Report a bug on GitHub" opens the page again: the address held up to 7500 characters of
  the report, too long for KDE's opener, which then opened nothing. Now it holds the start,
  the whole text goes on the clipboard (the page says to paste it where it was cut), and
  if no browser comes the window says so and copies the address. A link Qt can't open is
  tried with the desktop's opener (`xdg-open`) and said when that fails too.
- Qt: a lane no longer smears on a refresh. A card made again kept its old body on screen
  till the event loop deleted it — two rows of buttons, an old picture over the next card;
  every widget that goes is now hidden at once (`qt/gone.py`). New counts of likes and
  boosts make only the row of buttons again, not the whole card: no pictures loading anew,
  no 0.5 s freeze on each refresh of a lane of pictures.
- The terminal says how its pictures are drawn (textual-image, chafa, half blocks or none, and
  why): in the log at start and in `tools/tui_check.py`'s notes, with a sample drawn; chafa
  failing is a warning once in the log, not a silent fall back to half blocks.
- The terminal: with chafa installed the pictures in the lane and in the app's picture
  view are chafa's (true colour, its many glyph shapes) — installing it changed nothing
  there before, only the v viewer used it; our half blocks without it.
- The web page counts a post read by the windows' rule (`common/lane.py` seen()): one
  taller than the screen once its end has been in view, and what the screen went past in
  a scroll — "90% of it in view" kept tall posts unread for good, and posts scrolled
  through stayed unread (16 of Home in the check): the next opening started days back.
  Pictures keep their place before they come (their size from the server). The same
  "went past in a scroll" in the terminal.
- A lane's line says what lanes.languages took out ("ru only: 39 posts in other languages
  hidden") and that a browse lane is still loading — a lane of one post of forty had
  explained nothing (every interface: the line is the common one).
- `post.reply_warning`: a reply starts with the post's warning ("copy", as Mastodon's own
  page, the default) or with none ("none").
- The terminal: a lane builds the rows near where reading stands, more as the cursor
  comes near an end — a lane of thousands of posts built every row at once; find and
  J look through the whole lane. What scrolled over the screen is read, as in the
  windows, not only the post under the cursor (posts read with the wheel stayed unread,
  and the next start offered a score of them). A post says what it holds ("video — v",
  "pictures — v"), and with no chafa / timg / kitty the pictures are coarse blocks: the
  terminal says once to install chafa; `--check` lists it.
- The web page shows every picture through fedtail itself (`/pic`: the windows' disk
  cache, fetched the checked way when missing): some servers give their pictures to no
  other site, and the browser asked them itself — avatars stayed grey; the browser no
  longer tells other servers who looks either (`img-src 'self'`).
- The web page: ↔, the posts across the whole width or in a column of `ui.max_width`,
  the same remembered state as the windows' (the column was 760 px, always); "▲ earlier"
  no longer stuck at "loading…" when the core didn't ask for a page — nothing older came.
- Fixed (Qt): a gap above the last post of a lane (or one card over another) for 15–30 s,
  till the lane's next refresh: a card whose height changed without saying so (a picture
  in, a warning opened) kept its old place, and a lane opened among tall pictures could
  stop laying its places out before they agreed. The cards on screen are measured again
  once the screen stands still, and the last round of places is never left undone.
- Fixed (Qt, GTK): a one-line field of a window's place (≡ → Sync's address and invite
  code, a filter's words, a list's name…) had its words only as grey text inside it, so
  an empty one looked switched off; its words are above it now, as every other field's
  (the terminal, the web page and the phone had them already). And a field to type in
  has a frame of its own in every theme (`field`, `field_border` — "auto": a good way
  from the view's colour towards the text's), not a card's pale one; one switched off
  looks so (greyed, a dashed frame).
- Much smoother, the GTK window: a lane is one strip of places with only the cards near
  the screen built (as Qt's, the same code: `common/strip.py`), a few at a time between
  frames — no more laying out every card at each scroll step nor waiting at the edge of
  what was built (in the bench, turns over 100 ms while scrolling 421 → 1).
- A card that fails to build says so in its place ("This post couldn't be drawn"), the
  log has why — the cards after it are built as ever (Qt and GTK; one broken card left
  holes in the lane).
- GTK asks again for who a profile is when the answer fails or doesn't come, and offers
  "Again" (it said "failed" once and stayed so) — one `common/patient.py` with Qt.
- Fixed: a #tag in a post from some servers (Pleroma, Akkoma, Misskey, Friendica, any
  that marks its tags its own way) opened that server's web page, which asked to log in;
  a tag is known now by the post's own list of tags, `rel="tag"`, its class, or its words
  being "#name" on a tag page's address — and opens the tag's lane in fedtail.
- Smoother, the Qt window: a lane opened or a jump far builds at once only the cards on
  screen, the ones a screen above and below a few at a time between the window's other
  work (built all at once they froze it for 300–430 ms; in the bench the stalls over
  100 ms opening the lanes went from 13 to 1); a lane's posts are looked up in one query,
  not one each (a 342 ms freeze when a lane was redrawn).
- Memory freed goes back to the system a few seconds after cards are let go (scrolled
  past, a lane unloaded), not only at the next stats tick: `smem` right after reading
  through lanes showed the freed memory as still used.
- Fixed: someone waiting to go into a list, followed by now and already in it, was asked
  for again every round (a 422 "already in list" each time, two of them in a log of an
  hour); followed and still refused — let go.
- Fixed (the phone): after ⟳ the thin bar under the title stayed for 8 s when the round
  brought nothing new, the lane pushed down by it; it goes as the round ends now.
- Fixed (Windows): a secret file written by two at once (the sync key: the round's and the
  window's) could fail with "Access is denied"; the second writer waits its turn.
- Fixed: a picture from another server can't be turned into a request to this computer or
  one at home by its name answering differently the second time (DNS rebinding): every
  outside fetch (pictures, link previews, other servers' pages) connects to the address
  that was checked, the name kept for TLS and `Host`.
- Every window draws the same places: silence (filters, muted, blocked, servers), a
  filter's own form, filtered notifications, trends and "Read it whole" are the common
  pages in Qt and GTK too (each had a dialog of its own with its own gaps); an event's
  start and end show in local time.
- Inside: the core reaches a protocol only through `core/proto.py` (it called the Mastodon
  module directly in places — counters, search addresses, the slow-server tune, the
  server's probe), a test keeps it so; `core/app.py` is split into parts by what they do
  (silence, lists, activity, sync, polling, people, threads, writing, …).

- More of the lanes by their rules: a lane waits out of the sidebar till it has something
  by its rule's `hide_empty` (the fedtail set's "Important people"), not its name; the
  columns with nothing chosen are the set's first lane, its replies and mentions and a lane
  of events; `fedtail tail` follows `notify.lanes` as the notifications do (`except`,
  lists by title) and `fedtail lanes` counts as the sidebar does; GTK's tray number heeds
  `ui.icon_count` as Qt's does. The Qt window takes events as the model (it read the
  server's JSON). Leftovers gone: the old profile handlers of the Qt window, unused names.

- Fixed: two keys could be made at once when sync was set up — the first device's key from
  ≡ → Sync and the one a round makes by itself for an empty journal — and the one kept
  wasn't always the one in use (seen as "No such file … sync.tmp" now and then). Every
  change of the key waits for the round; a secret file is written through a temporary
  file of its own.
- The same rules in every interface, decided once: "Read up to here" counts by time over
  what's shown, a boost where it was boosted (the web page and the phone counted by place,
  the terminal never matched a boost); where a lane opens follows `feed.start_at` on the
  phone too (it went to the first unread whatever the option said); a thread read as it
  opens (or not, with `read.mark_read = "manual"`) and what is seen marked read are one
  decision for Qt, GTK, the terminal, the web page and the phone. The phone's overview
  sorts lanes by their rules (it had a list of names).

- Lanes behave by their rules, not their names — a set of lanes of one's own (or another
  preset) gets everything the built-in names had:
  - the lane opened first (`ui.start_lane`) is decided once for every interface: the
    terminal, the web page and the phone ignored the option, and five places fell back to
    a lane called "home" — now each set marks its own (`start = true` in its rule);
  - leaving or muting a thread, a bookmark taken back, another device's thread state:
    the lanes those sources fill look again (they were told by source names — "subs",
    "mentions" — that the fedtail set has no lanes of, so "Commented posts" and "To me"
    stayed as they were);
  - a lane's sound comes from its rule: followed threads sound as threads ("Commented
    posts" was a plain "message", the thread sound never played), a lane of one's own
    with private posts as a private message;
  - private messages — the server's conversations kept read, my own messages in the
    dialogue, the chat window of the split layout — work with any lane that takes them,
    not only one named "direct";
  - the split layout's roster shows followed threads from the set's lane of them (with
    no lane called "subs" it showed none);
  - the sidebar's sections are the rules' `group`: a lane in two sections at once, or in
    the section its name had rather than its rule's, is gone;
  - "posts only", "as conversations", checking my replies, "via #tag" and
    `activity.requests` go by what a lane's rule takes, not a list of names.

- Safer with what others send and what the config holds:
  - the bug report and the debugging log keep the config with its secrets taken out
    (`feed.translate_key`, a password in `net.proxy` or any other address);
  - a post's `mailto:` link keeps only its subject and body (`attach=` went to the mail
    client);
  - the terminal shows a post's words in its dialogs as text (`[/b]` broke the "delete?"
    dialog, `[@click=…]` was an action);
  - someone's name, handle or "about" line in a Qt tooltip is never drawn as HTML;
  - `sync.url`, `sync.webdav` and `feed.translate_url` take `http://` only to this
    computer or one at home, by the host as parsed ("http://localhost.evil.example" passed
    before), from the config and from ≡ → Sync alike;
  - a login of long ago to a plain `http://` server on the internet no longer sends its
    token: log in anew with `https://`;
  - logs that can't go where they should go to a folder of the temporary one that is the
    owner's only (another user's folder of that name, or a link, is refused);
  - the phone's self-check fetches pictures the way the app does (public addresses only,
    the size capped).

- Automatic translation through LibreTranslate (`feed.translate_auto`) sends out only
  public posts: a direct or followers-only post went to the outside service as it arrived.
  Such a post is translated on a click now (the server's own translation refuses them
  anyway).

- Sync, the key under a password on a sync server: kept under an id of the password and
  the fediverse account, not of the password alone — a guess tested every person on the
  server at once, and a journal could put its key in another's place (now refused, 409).
  The id goes in a header, never in a URL a log keeps; scrypt is four times as hard
  (`FTK2`; the older blobs still open); a password is 10 characters at least. The sync
  client follows no redirect (the journal's id and the invite code went along), reads no
  answer bigger than any a store should give, and a server's code makes at most
  `journals_per_invite` journals (fedtail-syncserver).

- Lighter core: a new free lane (or one whose rule changed) fills from the stored posts by
  linking them, not writing every one back — the fill had held its posts three times over,
  a 25 MB peak the process kept. The core alone, 4000 posts: 89.5 → 72.5 MB; every lane's
  rule applied anew ~1.0 → 0.7 s.

- Much lighter and quicker, the Qt window: a lane builds only the cards near the screen —
  a screen above and below; the other posts are a place of their height, built as the
  scroll comes near and let go when it's gone far (what was done to a card — a warning
  opened, a translation shown — is kept for it). The cards themselves are as before.
  Every lane opened, 4000 posts in the bench: 405 → 263 MB, opening all 19 lanes
  11.3 → 2.7 s (the slowest 1.4 → 0.3 s), the window up 1.9 → 0.8 s. `reading.build_at_once`
  is gone (a config that still has it is told so).

- Lightness held by a test: `tests/test_budgets.py` runs the memory bench (2000 posts, 20
  lanes, an hour of polling) — the core alone and the Qt window — against ceilings of
  memory, time, widgets and the picture cache; CI's `budgets` job runs it and a release
  waits for it.

- Lighter: only the lanes opened last keep their cards out of sight (`ui.keep_hidden_lanes`,
  3) — one opened before lets them go the moment another lane comes to the front, besides
  `unload_hidden_minutes`. Every lane opened in the bench's window: 573 → 405 MB (a lane
  drawn is some 18 MB). The same rule in the GTK window, which now heeds
  `unload_hidden_minutes` too (it kept every lane drawn for ever).

- Sync without logging in to the fediverse server: on a fedtail-sync server (protocol 2,
  fedtail-syncserver 0.22) the journal is the key's — an id and a secret derived from it,
  the key never sent. The first device makes the journal with an invite code the server's
  admin gave (≡ → Sync → Where, `fedtail sync invite CODE`; kept in the data folder, not the
  config); the others need only the key. The steps are where and the key; a login is left
  for WebDAV alone. `fedtail sync first` makes the first key from a terminal (on a server
  the key is never made by itself: nothing there can be seen without one). The key under a
  password is kept on the server apart from the journal, under an id derived from the
  password. A server of protocol 1 is told, not talked to; after updating both, every
  device sends its state once more. When the server wants the invite code, ≡ → Sync goes
  back to step 1 by itself, says why on top, and the code typed there makes the journal at
  once (the error named a "Where" one couldn't find).

- Fixed: a lane's funnel ("only video…") and a free lane's switches filtered the newest
  posts after the lane's window was cut — a handful of videos out of the newest few
  hundred, none of the many further down, and "Older" asked the server while the store had
  them. Now they count before the window (the core does it — every interface the same), and
  "Older" first looks deeper into what is stored, then asks the server.

- Lighter: avatars are decoded at their box (twice it for HiDPI) in every window, not as
  feed pictures up to 1200 px — measured, 3–13 MB less in the bench's window.

- The phone quotes piece by piece, as the windows and the web page: a tap on the post
  answered shows it whole, select a piece, "❝ Quote in reply" puts it where the cursor is.

- Sync through a WebDAV folder spoken directly — Nextcloud, ownCloud, a NAS, nothing to
  mount: `sync.webdav` and `sync.webdav_user`, the password asked once (≡ → Sync → Login,
  `fedtail sync login`), checked there and kept in the profile's data folder (0600), never
  in the config. The same files as a shared folder; the folder is made if it isn't there.
- Sync packs the journal: once a device has sent more than a megabyte and several times
  what a snapshot of its state would be, it sends the snapshot (every setting with its own
  time and device, the newest read marks, how far events are seen, what was dismissed)
  and drops its older files — a folder, WebDAV — or blobs, on a fedtail-sync server that
  says `compact` (0.22). Before, journals only added up to the quota.

- Lighter: `media.image_cache_mb` is 64 MB by default (was 128). Measured: with pictures on
  its disk the bench window holds 378 MB at 128, 319 MB at 64 and no less at 32 (the pictures
  on screen are held by their cards anyway); a picture scrolled back to is reread from the
  disk cache. `tools/membench.py --ui qt` now has real pictures in its disk cache, and
  `--image-mb` to set the budget. The phone's settings test looked for `ui.command_line`,
  which the file keeps under `[window]` since 0.21.

- Fixed (the phone): writing crashed with the formatting buttons on a side (the default,
  left) — a scrolling column of them inside the scrolling editor. The UI tests waited for
  the overview's "Read in a row", gone since that button went: they wait for its title.

- The phone: "Mark all read" on a lane's bar, as the windows' button — the whole lane in
  the core, not only the posts loaded; "to the new" says how many there are ("↓ 12")
  instead of a bare arrow; the end of a lane is one row (✓ read · the next lane with news),
  not a card half the screen high.

- Windows (and any pip install): video opened in the browser because the player's part of
  Qt, QtMultimedia, is in PySide6-Addons, which the install line left out. The README says
  `pip install requests PySide6-Essentials PySide6-Addons` now (`pip install .[qt,media]`),
  `--check` asks for Addons at the version of the Essentials there (a mismatched pair
  doesn't load) with quotes cmd takes too, and the window says once, at the first video
  going to the browser that way, what would bring the player.

- Fixed: Activity froze the window for good (28.10): with its short rows, building cards
  near an edge and letting far ones go undid each other every few hundred ms. Far cards go
  by distance now (four screens either side), never within what building reaches. Seen
  events only lose their marks in place (Qt, GTK) — every event lane was rebuilt at each
  mark. And no "Older ↑" in a lane of events only: there is nothing older to fetch.
- A hashtag muted in one click (as in Fedilab): a post's ⋯ → "Mute #tag", or the tag's
  page → "Mute the tag" / "Show the tag again" — into one server filter of muted hashtags
  ("fedtail: hashtags"); its posts leave at once, those already here too.

- Fixed: a profile copied to another computer (state.db and all) synced with nothing — both
  carried one device id, and each took the other's journal for its own (28.10's report: a
  Linux profile moved onto a Windows VM). The id is bound to the computer and the folder it
  was made in now: a copy makes its own and reads the journal from the start. Ids from
  before are made anew once, the same way.

- Sync: the first time a device syncs under a key it sends once what it knew already —
  the order of lists, saved tag lanes, tiles, how far events are seen, the read marks of
  the posts it keeps. A device added later got only the changes made after it came: lists
  in another order, posts read elsewhere still unread (28.10's report). A real change
  anywhere still beats that first picture.
- Windows: the user's themes and fedtail's small cache live in `%APPDATA%\fedtail\themes`
  and `%LOCALAPPDATA%\fedtail\cache`, not in a `~/.config` / `~/.cache` of their own.

- Fixed: an event's row in the window (Activity, Requests, a lane taking events) cut its
  text's last line off, and its × shrank to a dot in a roomy theme (28.10's report): the
  words take the height they need, the button the width its padding needs.
- Sync carries how far the events are seen too: Activity read on one device is read on
  the others (`sync.activity`; the mark only goes forward). Before, every device kept its
  own, and a home computer showed the day's events as new after a day at the office.
- Lighter and quicker: the store parses a post once and every lane shares that one
  (read-only) object, instead of each lane parsing its own copy; a post nobody holds goes
  (docs/en/dev/memory.md, step 1). On the bench's day: the core 110 → 102 MB, opening every
  lane 656 → 362 ms, polling ~40 % quicker.

- The lane editor builds a condition from its parts, with no syntax to remember: a lane's
  conditions stand in words over its form ("The author: I follow · Kind: a reply"), each
  opens a page of its own — "Ask" at a key (the author, the kind, what the post has, the
  event, the language, words, counts…), tick its values, type what the list hasn't
  (`@nick@host`, `tag:x`, `>10`); the quick filter and the whole line are there too. Every
  key and value has its words in both languages. On the phone the editor has its own doors
  now: ⋮ → "Lanes…" in the overview and ⚙ on a lane's bar (it was only among the places).

- Any event in any lane: events are posts' equals in the lanes' rules. Activity and
  Follow requests are now lanes of events only, built by the same lane model as every other
  lane (one counter, one "seen", the same ×, the same "mark all read"); Activity's quick
  filters are its rule's switches (`switch`), editable like any lane's. A follow request
  is an event a lane's rule may take (`event = "follow_request"`) — beside posts too — and
  its row with "Approve" / "Reject" is the same in every lane and every interface (one
  description, `fedtail:` links). The special Activity and Requests places of every
  interface are gone; a lane of one's own written as `kind = "activity"` before 0.22 is
  read as the set's rule.

- Sync: a draft's pictures travel with it — the same picture, its description and focus
  point on the other device. Each is sealed with the account's key and named by a keyed
  hash, so it goes once however often the draft is saved; a sent or emptied draft takes
  its pictures off the store. Too big for the store, or dropped by it — that one stays
  where it was added. fedtail-sync 0.22 keeps them (`PUT/GET/DELETE /v1/media/…`, still
  protocol 1) under a quota of their own where the least used go first, so drafts made in
  a loop churn only their own pictures; a folder keeps them in `media/`.

- Sync: the key for the next device is a QR code now. ≡ → Sync → "Show the key" (after a
  "sure?") shows the code and its text with "Copy"; on the phone "Add to those set up" has
  "Scan the QR code" by the key's field (the camera is asked only then; the scanner is
  zxing-android-embedded, no Google services). The code is fedtail's own (common/qr.py,
  no library), drawn by every interface: a picture in the windows, SVG on the web page,
  half blocks in the terminal, a canvas on the phone.

- Fixed: a comment in a followed thread that came only as a mention (an unlisted reply into
  a public thread, say) went to "To me" and not to Commented posts. The thread is now found
  through the comment's chain of parents (up to 40 known posts), and its comments are
  counted as the thread's from then on.

- Fixed: "Translate" could vanish though the server translates (28.10's report). Whether
  it does is now also asked of the list of what it translates (a server whose instance
  document doesn't say so, or whose newer document came late), and a late or broken
  `/api/v2/instance` no longer costs the server's other facts (limits, Markdown) — they
  were all forgotten with it. The log says at every start what was found.

- The phone too: its start shows the swinging opossum, not a spinner, while Python, the
  core and the lanes come up.

- fedtail-sync, the sync server, lives in a repository of its own now:
  https://github.com/eugene-vereshchagin/fedtail-syncserver (with its history). Its version
  is fedtail's — one number, released together (both CIs check it).

- The window opens on the curtain with the opossum swinging from its very first frame;
  connecting, counting the lanes and fetching the news start only once it is on screen
  (before, the window thought first and showed the curtain after). The core counts
  "starting" as busy until the first round ends (all accounts in one window too); GTK
  asks the session bus for the tray without waiting, Qt loads QtMultimedia at the first
  video or audio, not at start (the windows, GTK).

- Fixed: "Why is it here?" fell over on a lane whose condition didn't match the post
  (its words had a field named like the lookup's own argument); a test keeps every word
  of the interface clear of it.

- The status line at the bottom ("⟳ updating the lanes…", "updated at 16:18", the sync
  mark, the account) is written in the text's colour, not the faint one — it couldn't be
  read on a light theme (the windows, GTK; its labels have a style of their own now,
  `statusText` / `ft-status`, not the cards' faint one).

- Fixed: the config reference (`docs/<lang>/config.md`, the help's "Settings") listed a few
  options twice or in one language only — an explanation that begins with "open_at = …"
  was taken for an option of its own. Now only live `key = value` lines are options, and a
  test keeps the Russian and English tables row for row.

- Fixed (Qt): a place closed within 8 s of a "done" (adding someone to a list) crashed —
  its timer reached for a label already gone. Every timer of the windows now names the
  object it belongs to and dies with it (a test keeps it so).

- Fixed: "Commented posts" (a card a thread) said "64 +64" over a handful of cards — the
  number counted every new comment. A lane of a card a thread now counts the threads with
  news, as many as its cards, "of them new" too; the core counts it, every interface and
  the phone show the same (all accounts in one window as well).

- Sync says why it can't reach its server, naming it: "cannot find the server
  "fedsync.example.org" — check the address (a typo?) and DNS", refused, no answer in
  time, a wrong certificate — instead of a bare "sync server: ConnectionError"
  (`core/neterr.py`, for whatever else reaches a server that isn't the account's own).

- **Formatting buttons by the text** (`post.format_bar`): B, I, S, code (several lines —
  a block), a link, a quote, a list — the Markdown marks put around the selection, pressed
  again taken off; Ctrl+B, Ctrl+I, Ctrl+K. Where they stand: "left" (the default) or
  "right" — a column beside the text, "top" or "bottom" — a row, "off" — none; only when
  the server understands Markdown. The windows, GTK, the web page, the phone; the terminal
  by the buttons (its Ctrl keys belong to the text field).
- Fixed: "Report a bug on GitHub…" said the interface the config wished, not the one
  running (`fedtail --ui web` — "qt"), and from the phone "Linux <kernel>" with no model
  and no Android; now the phone's model, Android and screen, and the interface that runs —
  in the issue, the bug report and the log's session line.
- Fixed (GTK): in the windows of rows with buttons (≡ → Lanes and every other place, the
  settings, the profile editor, the lists of filters, scheduled and filtered posts) the
  scrollbar was drawn over the buttons at the right edge ("Take", "Edit…"); now it has
  a strip of its own beside them, as in Qt.

## 0.21.0 — 2026-10-28

Sync set up in the window step by step, "Commented posts" as on Point, a library of lane
pictures, where a thread opens as one setting, lanes of rules brought to the end, and a
crash on a flaky connection fixed:

- Fixed (GTK, before it ever shipped): opening a thread or a lane failed on the "loading…"
  box — it asked the Qt notifier's question of GTK's; it reads `ui.app_icon` as the curtain
  does.

- Fixed: the spell check underlined every word of a Russian post written with an English
  interface — the English dictionary judged Cyrillic. A word now goes to the dictionaries
  of its own script: those asked for, else the installed ones of that script; none — it
  isn't judged.

- **A lane without a seam** (`reading.older_ahead`, off by default): read to within a
  screen of what a lane shows, and fedtail fetches a page of older posts itself, as the
  "older" button does — one at a time, and none any more once a page brought nothing (the
  button still may). The frontends only say "the end is in sight" (`core.older_ahead`
  decides): the windows, GTK, the terminal (a few posts from the end), the web page and
  the phone.

- **Where a thread opens, one setting for everything:** `threads.open_at` — "post" (the
  default) or "first_unread" (the first unread comment; none — the post); a lane of
  rules may say its own (`open_at`, "A thread opens" in the lane editor — "Commented
  posts" has "first_unread"); "🔔 N new in the thread" always goes to the first new one.
  The card's links carry it (`fedtail:thread/` / `fedtail:threadnew/`), the thread finds
  its place once loaded — the windows, GTK, the terminal, the web page and the phone
  alike. It replaces the one-off jump "Commented posts" had.

- fedtail's set of lanes: "Subscriptions" (every comment of the followed threads, one by
  one) is out of it, "Commented posts" (a card a thread with news) does that now; it
  stays in the extra set, and the notifications, sounds and the icon's number count
  "Commented posts" as they counted it.
- A server without markers (Sharkey, Misskey; 28.10's report): "markers: HTTP 404" in
  every round — now said once, in words, and not asked again until a restart.

- **Pictures for lanes, a library of 44** (`fedtail/data/icons/lanes`, drawn by
  `tools/lane_pictures.py`): people, heart, fire, news, RSS, search, link, camera, film,
  music, book, code, a gamepad, mountains, a fish, a car, a plane, a cup… — for one's own
  lanes (the lane editor's "Picture" shows each with its name; `icon = "…"` in the file),
  coloured by every theme's [pictures] style as its own pictures are; a theme's own file
  of that name wins. "Commented posts" wears speech bubbles, "Important people" a bell —
  it wore the star Point's theme draws for Bookmarks too.
- Fixed: the windows' sidebar dropped the picture a lane of rules asks for (`icon`) —
  the label's name hid it.

- Fixed: ≡ → Sync → "What to sync…" drew the settings as a heap of bare fields inside the
  sync window; it opens the settings window at its Sync chapter now (Qt, GTK, the phone).

- ≡ → Sync: the password for new devices is its own page now, saying plainly what it is
  (not the account's nor the server's — one you make up, so a new device needs it instead
  of the long key) and that it's optional; the done page only shows whether it's set.

- Fixed: a poll of several choices whose server's "how many voted" lags behind its
  counts showed 400 % — a share is now never over 100 % and "N people" never fewer than
  one option's votes (every interface and the phone).
- Federated and Local, just opened: "loading…" with the opossum till their server
  answers, instead of an empty lane (Qt, the web page and the phone).
- The exit no longer drags on a slow network: everything still running gets 4 s in all
  (it was 3–5 s for each part), so starting again doesn't find the old one "already
  running".

- **"Commented posts"** (`commented`, as on Point; shown by default in fedtail's set, the others may turn it on — the extra set): your posts, threads
  you commented in and those followed by hand — the ones with new comments, a card a
  thread with how many are new; a click opens the thread at the first new comment. Any
  lane of rules can be shown so: `view = "threads"` (the editor's "Show: threads"). The
  condition `state = "subscribed"` works now (it never matched before).

- **Fixed: the window crashed on a flaky connection (mobile internet).** A picture came
  cut short or wasn't what its name said, and Qt handed it to every image plugin installed
  to guess its format — KDE's kimageformats among them, some of which read far past the
  end and abort the process. Now fedtail names the format by its first bytes and only
  that decoder reads it; a file that ended early never reaches a decoder or the disk
  cache (it's asked for again later); the rarer formats (AVIF, HEIF, JXL, TIFF…) are
  decoded one at a time. GTK reads with the named loader the same way.
- "Loading…" comes with the swinging opossum: over a lane being drawn and a thread
  waiting for its replies (Qt, GTK, the web page), "fetching replies: 3 of 12" on it
  while a "remote" thread waits.

- **Sync set up in the window, step by step, no terminal:** ≡ → Sync (or a click on
  "⇅") — three steps marked ✓ / ▶ / ·: where the devices meet (written into config.toml
  and used at once, no restart), the login to the sync server, then the fork — **"this is
  my first device"** (the key made here) or **"I'm adding this device to those already
  syncing"** (the key pasted from another device, or **taken out of the journal with its
  password alone**, or started anew). Done — how it goes, "Copy the key" for the next
  device, the key put into the journal under a password, what to sync, turning it off. The same in Qt, GTK, the terminal, the web page
  and the phone; `fedtail sync keep` / `unlock` in the terminal.

- `fedtail --check`: what fedtail needs from the system — the must-haves, each
  interface's, the extras — what is there, what each gives, and one `sudo apt install …`
  (or pip) line for what is missing. At start, a missing must-have (or the interface's)
  is said with that line instead of a traceback; a missing extra in one line, once.
  packaging/deb.py takes its Depends / Recommends / Suggests from the same table.
  The README and the site's quick start: four steps from the source, and every package
  in one apt line.
- The login's server address forgives the usual slips — a comma for a dot (the other
  keyboard layout), spaces, @me@host, a link to a page there — and an address that
  can't be reached is said in words, not as a urllib3 trace.

- **From the competitors' report** (every one behind a key, off by default):
  - lanes of rules from someone's wall filtered by its server
    (`account:<id>/posts|media|noboosts|pinned|tag:<tag>`), from a search (`search:…`)
    and from RSS / Atom feeds (`rss:…` — read-only posts); a lane of tags in one request
    (`lanes.tags_one_request`, Mastodon); "Network" and "Strangers' mentions" in the extra
    set;
  - rules: a condition `until` a date, words in the author's name (`text_in = "name"`),
    at most N posts per author (`per_author`), each author's posts together (`bundle`);
    "Not in Home" on a profile (`people.home_hide`) — out of Home, still followed;
  - threads: where replies come from (`threads.thread_from` local / mixed / remote), an
    open thread asking again by itself (`threads.thread_recheck_minutes`), only the
    followed (`threads.thread_followed_only`), `]` / `[` between top comments and `-`
    folding a branch, "Around this post" in the post menu (`card.around_post`), how
    fetching replies from the author's server goes (`threads.thread_progress`); GTK and
    the terminal take a thread that grew, as the window and the web page do.
  - people: my own name for someone (`people.aliases`, "My name for them…" on a
    profile) and a colour for their name (`people.nick_colors`, "Name colour…"); `sync.people` carries those names and the people out of Home to the other
    devices; why a post is in Home — "# tag" when it came by a followed tag
    (`card.why_home`); the post's JSON in its menu (`debug.raw_json`).
  - writing: a question when the text reads as another language than the post's
    (`post.lang_check`), a post's link at the end becoming a quote (`post.link_quote`),
    the editor closing at once with the post going in the background
    (`post.send_in_background`), a scheduled post back to the editor
    (`post.scheduled_to_draft`), "Drafts" in the ≡ menu (`post.drafts_place`).
  - the application: a proxy for everything (`server.proxy`), also typed at login
    (`server.proxy_at_login`, every interface and the phone); a lane by Ctrl+1…9
    (`window.number_keys`), pinned tabs (`window.pin_tabs`); the phone's live stream on
    Wi-Fi only (`phone.stream`); "Statistics" in the ≡ menu (`reading.stats`);
    LibreTranslate for "Translate" (`card.translate_backend`, `translate_url`,
    `translate_key`) and posts in languages you don't read translated by themselves
    (`card.translate_auto`); new posts waiting for Refresh (`reading.on_new = "hold"`);
    the week's most shared links in Statistics.

- The opossum's swing no longer stops dead when a round ends: it runs to the end of its
  swing (where it stands still) and stops there — the windows, GTK, the web page and the
  phone.

- **config.toml and the settings window by what one sets up.** 18 chapters, the same in
  the file and in the window: Appearance `[appearance]`, Window and layout `[window]`,
  Lanes `[lanes]` `[lists]`, Reading `[reading]`, The post card `[card]`, Threads
  `[threads]`, People and profiles `[people]`, Pictures and video `[media]`, Writing posts
  `[post]`, Notifications and sounds `[notify]` `[sound]`, Activity `[activity]`, Several
  accounts `[accounts]`, **Sync `[sync]`** (a chapter of its own now, `sync_markers` with
  it), The server `[server]`, Database and logs, the terminal, the browser, the phone. The
  keys keep their names; `[ui]` (63 options), `[feed]`, `[read]`, `[subs]`, `[poll]` and
  `[account]` are spread over the new tables. A file of 0.20 still reads as it was (the
  start says once that there are options to move); a change in the settings window
  writes the option in its new place and takes the old line out; `--rebuild-config`
  moves the whole file, values kept. Errors name options the new way. A test holds the
  layout, both reference files and the window to one another.

- **Android caught up with the windows** (a read-through of the whole app against them):
  - the card's lines: "🔔 N new in the thread", "👤 new in this private talk" (and the
    warning in the reply box before sending), "↳ you replied…", the conversation line,
    "♻ boosted by … · time" opening the booster, "the post it answers is gone / fetching";
  - the marks under a name are links: "edited" opens the post's edits;
  - #tags and fediverse links inside a post open here (they did nothing);
  - a post a server filter says "warn" for is folded, with the filter's name; a quoted
    post's warning is shown instead of its words, a quote hidden for a block or mute has
    "show anyway", `feed.quotes = "off"` holds;
  - a lane of rules shows its events (likes, follows…) among its posts;
  - an open thread grows by itself when replies come from other servers;
  - "in every lane" finds reach back past what a lane shows;
  - "Quote in reply" uses `post.quote_prefix` and leaves the leading @mentions out;
  - the character count is the windows' (a chain part by part);
  - the server's announcements as a strip with reactions and "Got it";
  - launchers that show a number on the icon get `ui.icon_count`'s;
  - a browsed lane its server gives nothing for says so; a lane's info line shows while
    it has posts too; link cards show their description.
- Web and phone: a tail of nothing but #tags is folded to "… +N" (`feed.collapse_tags`),
  as in the windows.

- Android: the overview of tiles stays the home screen; the lanes under the tiles stand as
  the chosen set has them (`lanes.preset`), under its sections' titles, instead of a fixed
  order of fedtail's own. The big "Read in a row" button is gone (swipe left or "what's
  next" at a lane's end still go on to the next lane with news); how fresh the lanes are
  moved into the bar under the account.
- A fifth set of lanes: `lanes.preset = "fedilab"` — as Fedilab's tabs: Home, Local,
  Federated, Mentions (private ones too) and Activity, Direct, Bookmarks, Favourites.
- The lane editor: lanes of the set copied into config.toml as they are (Activity, lists,
  tags…) no longer stop saving ("unknown key 'kind'") nor show as changed.

- **Lanes of rules, the rest of the plan** (docs/en/dev/feeds.md):
  - `sort` by counts — `replies`, `likes`, `boosts`, `density` (all three per hour of age);
    `mode = "catch_up"` with `window` ("12h", "2d") — only what came within it;
    `filter_context` — the server's filters of that context over the lane's posts, whatever
    source they came by.
  - Nested conditions: a condition may hold an `any` of its own (an AND of ORs); in the
    editor's line `author: followed; any: [has: image] [kind: reply]`.
  - More sources for a lane: `trends`, `direct`, `bubble` (`lanes.bubble`), `account:<id>`,
    `link:<url>`, `quotes:<id>`, `remote:<host>`.
  - "Why is it here?" in a card's menu and `fedtail --explain-lane NAME`: which condition took
    the post, or which key kept it out of each. A lane no source can fill is marked ⚠ in the
    editor.
  - A post in several lanes rings once, by its most personal lane.
  - Replies whose rules ask about the parent or about me get their parents fetched before
    they are sorted: they no longer jump lanes after showing.
  - Derived: a follower who moved is "moved", not an unfollow; likes taken back
    (`activity.unlikes`, off by default); a post deleted on its server is marked on its card.

- The web page on a phone: the "in reply to…" line (a link since the cards' words became
  common) didn't wrap or cut and widened the lane past the screen, the cards slid aside.
- Every quick filter holds until the program closes and is kept between runs only with
  `feed.remember_choices`: Activity's and the media funnel now too (Activity's was kept
  always, the funnel never).
- `ui.layout` is two layouts now: "single" and "split". Columns side by side are the single
  window's option, `ui.open_columns` (`layout = "columns"` still reads, as single with it on;
  "qip", split's old name, as split); the settings window offered "columns" and "qip" as
  layouts of their own.
- **Wider than your server knows** (core/wider.py): `lanes.federated_extra` — other servers'
  public lanes into Federated while it's open; `lanes.tags_extra` — their tag lanes into your
  lanes of tags. Read without an account, each new post fetched into your server by its
  address (so liking and answering just work); a server at most every `extra_minutes`, lanes
  closed to strangers left alone for a while.
- **Activity's quick filters**: all · likes & boosts · followers · requests · mine · other, over
  the lane (the windows), its tabs (the web page), `s` (the terminal); the choice holds till
  the program closes. Only the filters that can show something: no "Requests" with follow
  requests in a lane of their own (and no approvals waiting), no "Mine" without
  `activity.my_follows`.
- **Threads with news on the cards** (`feed.thread_news`): a post whose followed thread has new
  replies says "🔔 3 new in the thread" under it, the line opening the thread.
- The lane editor starts with the set: fedtail (the default), Mastodon, Tusky, Phanpy —
  "Take" one, and "Take all of yours away" for the set as it is. A lane of tags saved from a
  search gets "In Home too" in its sidebar menu (and the tags place): off, its posts leave
  Home.
- A place's window (the lane editor among them) says what a button did in the window itself:
  it went to the main window's status line, behind the dialog — "Save" seemed to do nothing.
  The settings window marks each option saved ("✓ saved"), says it takes effect after a
  restart, and a field's tip says Enter saves it.
- **Who stopped following you** (`activity.unfollows`, core/derived.py): the whole list of
  followers compared hourly; one missing twice and not following when asked is a row in
  Activity. A list not whole is thrown away, the first is the start, your own removals and
  blocks aren't news, a server's followers gone at once are one row about the server.
- A profile could stay "@…" for good (who it is never came: the one request failed, or
  answered with no account, and nothing was said) until a restart. Now Qt's profile asks
  again by itself, says what didn't come, offers "Again", and after 20 s of silence writes
  what every thread is doing into the log.
- **Whom you followed, in Activity** (`activity.my_follows`): a row of your own for each follow
  — through fedtail, or seen in whom you follow when it was another client. Not counted as
  news; a lane of rules takes it as `event = "i_followed"`.
- **The lane editor.** ≡ → "Lanes…" (and a lane's right-click menu → "Edit the lane…"):
  the order, shown or hidden, new lanes of one's own, and each lane as a form — title,
  picture, section, sources, how it's read, its conditions one line each with their quick
  filters. Written into config.toml at once (`[[lanes.custom]]`, `lanes.enabled`) and shown
  at once; every interface (a place of common/places.py).
- `sync.lane_rules` (off by default): the lanes themselves travel between devices — the set,
  which lanes in what order, one's own lanes, `lanes.posts_only` — written into the other
  device's config.toml.
- Federated and Local keep the newest `lanes.browse_keep` (200) of the whole stream while
  open: pages back from the newest until they meet what is stored. One page a round lost
  most of what a relay brought.
- The bell on a profile shows on a follow still waiting for the other server's yes too
  (GoToSocial says "requested" until then, even for unlocked accounts): it wasn't there.
- A lane of rules picks its picture: `icon` (one of the built-in lanes' — `my_posts`, `direct`,
  `star_full`…); one's own lane without one shows a list's, not none. The settings window no
  longer shows `lanes.custom` / `lanes.tag_groups` as a line to type: saving it wrote the
  tables back as text; they live in the file.
- **Events in a lane.** A condition of a lane of rules with `event` (`favourite`, `reblog`,
  `follow`, `poll`, `update`, `status`…) shows those rows of Activity among the lane's posts, by
  time: one muted line for each run of one kind about one post, a click opens it. Never unread,
  not counted; quick filters part them as they part posts; Activity is polled for such a lane
  even without its own. Follow requests stay in Activity (they are answered there).
- **Someone new in a private talk.** A private answer that brings in someone the message it
  answers neither came from nor mentioned says so on its card ("👤 New in this private talk:
  @who"); the reply box says it before sending when a private answer adds `@someone` new.
  Every window: Qt, GTK, the web page, the terminal.
- Lanes of the set written into the config (`--lanes-to-config`) without a `title` showed
  their bare names ("home", "to_me"): they take the built-in words again; with every account
  in one window a lane's own title was lost too.
- Unsorted kept its number on the sidebar after a lane took its posts (shown empty, "12"):
  what leaves it redraws the lane and the number.
- "Unsorted" is collected with any set of lanes (not only with routed lanes of your own) and
  shown only while something is in it; `lanes.unsorted = false` hides it for good and stops
  collecting.
- Unsorted took the posts of people put in a list: Home leaves them to the list's lane
  (`lists.hide_in`), and Unsorted only asked lanes of the same source. Now a post another lane
  holds, or one of a list's member, isn't unsorted, and what got there by mistake leaves.
- **Every lane is a rule.** Home, Bots, To me, Direct, Subscriptions, Bookmarks and the rest are
  written in `fedtail/data/presets.toml` with the same keys as `[[lanes.custom]]`; the sets
  (`lanes.preset`: "fedtail", "mastodon", "tusky", "phanpy") are sets of such rules, and a
  `[[lanes.custom]]` of the same name takes a set's lane's place. `lanes.enabled` only orders and
  picks (`[]`, the default — the set's own order); a lane of one source is a view of its stream,
  of several — a stream of its own. `fedtail --lanes-to-config` writes the chosen set into
  config.toml. Gone (the rules say it now): `lanes.mentions_all`, `lanes.direct_apart`,
  `lanes.bots_in_home`, `subs.replies_to_me`; `lanes.preset = "own"` reads as "fedtail". A
  private message stays out of the other lanes only while Direct is shown (`apart = "direct"`).
- Free lanes can be named in `notify.lanes`, `sound.lanes`, `ui.icon_count` (and their except
  lists) and `ui.start_lane` as `"custom:<name>"`.
- A free lane's title can be given per language: `title = { ru = "Посты", en = "Posts" }` —
  the interface's language is shown, else English.
- Follow requests in Activity (`activity.requests`, on): on top, with "Approve" / "Reject", in
  every interface — so the "Follow requests" lane is no longer among the defaults (it stays; with
  it on, requests are there, not in Activity, and counted once).
- The Qt sidebar named a free lane by its raw key (`lane_custom:posts`), not its title.
- `--rebuild-config`: options a version no longer has are kept under a note in the file's own
  language (it was always Russian).
- "To me" (`to_me`): replies to me and mentions of me in one lane, with quick filters for each —
  by default instead of "Replies to me" and "Mentions" (they stay, for whoever wants them apart).
- Home's quick filters: tags (what followed tags brought), boosts, threads with news (posts whose
  followed threads have unread replies; the replies themselves are in the thread).
- "Important people" (`important`): posts of those you rang the bell on; shown once there is any.
- A lane of tags can keep its posts out of Home (`not_in_home` in `[[lanes.tag_groups]]`, and for
  the saved ones `core.set_tag_group_in_home` — the switch in the windows comes next).
- Free lanes: quick filters — a condition with `switch = "…"` is a choice in the lane's
  header, one with `shown = false` is hidden (from the counts and the news too) until its
  choice is on, and "Main" shows the rest; "Older" fetches a page from each of a free lane's
  sources and puts through its rule what fits; "Unsorted" (`lanes.unsorted`) gathers what came
  to the lanes read through and no lane took.
- `--update-config` and the settings page with `[[lanes.custom]]` or `[[lanes.tag_groups]]`
  in the file: new `[lanes]` options went after the last such table — TOML read them as that
  table's keys, and the lane or tag group broke. Now they stay in `[lanes]`, before its tables;
  `--rebuild-config` writes the tables as tables at the end, not as one long line.
- Free lanes, first version: `[[lanes.custom]]` — a lane of rules over where a post came from,
  who wrote it, what it is, whether it's to me, what's in it, what a boost is of (docs/en/dev/
  feeds.md). They stand in "Personal" (`group = "standard"`: in "Timelines") — where
  `lanes.enabled` names them (`"custom:posts"`), else at the end — count and notify like any lane,
  fill from what is stored and anew when their rule changes. Mistakes in a rule are warnings,
  the condition with one never matches.
- Sets of lanes as in other clients (`lanes.preset`, in the settings): "mastodon" (the web
  page), "tusky", "phanpy", fedtail's own "fedtail" — or "own", your `[lanes]` as it is.
  `lanes.bots_in_home`: bots in Home too (the presets switch it on: they have no Bots lane).
- Only the languages you read (`lanes.languages`, e.g. `["ru", "en"]`): posts in others
  leave Federated, Local and the tag lanes (`lanes.languages_in`). A post with no language
  tag — or a wrong one, Cyrillic or Chinese characters tagged "en" — gets a guess
  (`lanes.detect_language`): by its script for free, Latin text by python3-langdetect when it is
  installed (Recommends of the deb), on posts of `lanes.detect_min_words` words and more.
  What can't be told stays.
- The opossum swings while the lanes update: on the curtain (Esc, every lane closed) in
  the Qt and GTK windows, over an empty lane on the web page and the phone — and stands
  still once the round is over. The animated sticker is credited as the icon is.
- The name people see is "FedTail": under the phone's icon, in the Start menu and the
  installer, the Linux menu entry, the windows' titles, About, the notifications. The
  command, the packages, the folders and the release files stay "fedtail".
- Unfollowed, someone's posts and boosts leave Home, as they leave the server's Home
  (`feed.forget_unfollowed`, on): at once when you unfollow here, within a few hours when
  you do it elsewhere. Kept, they stayed — and showed up anew when the unfollow also took
  them out of a list that had kept them out of Home.
- The plan for 0.21 (docs/en/dev/roadmap.md): sync between devices brought to the end,
  and free lanes — lanes you assemble yourself.

## 0.20.1 — 2026-10-27

Fixes for 0.20.0, and the lanes' freshness in the status line:

- Qt: a profile's buttons (Follow, Unfollow, Mute…) work again — they called a method a
  second one of the same name had replaced; a test now finds any method defined twice.
- How fresh the lanes are, in every interface's status line: "⟳ updating the lanes…"
  while a round asks the server, "updated at 14:32" after, "⚠ no answer from the server
  since 14:20" when rounds fail — an empty lane no longer leaves you guessing.
- Android: the notifications' small icon is the possum, not a speech bubble.
- The settings window opens again after it was closed (a crash: the closed one was
  deleted, the window still held it).
- The tray's number is drawn again when the icon under it changed (a theme tried put the
  plain icon back, and the same number never redrew it).
- Pictures: at most four asked of one server at a time (a small server answered every one
  late with all the workers on it at once, the pool full); a preview's first timeout,
  asked again with patience, is info in the log.
- The apt repository: its job installs `apt-utils` where the runner lacks it (0.20.0's
  failed so), says what failed, and runs by hand too for a release already out (`apt.yml`).

## 0.20.0 — 2026-10-26

**In short.** Every interface catching up with the windows, and a phone of its own:

- **Android, a first whole version to try**: every place of the ≡ menu, a post's ⋯,
  profiles with their buttons, the editor with pictures, a poll and "later", notifications
  in the shade and push through UnifiedPush, columns on a tablet, a screen reader.
- **The terminal and the web page with what the windows have**: every place, the menus,
  profiles, the editor, Ctrl+F, accounts; the web page also columns, ≡ as a window with
  groups, push in the browser, the windows' themes, logging in from the page.
- **Reading at your own pace**: slow mode, "notify at most every…" per lane, "of them new"
  beside the counts, mute for a while, hide one post, a profile's posts / replies / media.
- **More of the fediverse**: another server's public lane, a link's lane and who shared
  it, collections (Mastodon 4.6), reactions of your own (Akkoma, Pleroma, Misskey), a
  list's replies, filters edited, reports by the server's rules, spell checking, a
  video's cover.
- **Installing**: a Windows installer, `SHA256SUMS` with every release, an apt repository
  (built once its key is set).
- **Sturdier**: odd networks (a captive portal, a huge answer, a server asking to wait)
  explained instead of failing, polls backing off and catching up after sleep, a broken
  config explained, leaks and freezes found by the self-check fixed, the tray icon gone
  with fedtail.

Next, 0.21 (docs/en/dev/roadmap.md): sync between devices brought to the end, and free
lanes — lanes you assemble yourself.

The whole list:

- From the evening's self-check: the split layout's roster goes with its window however
  that one goes (a window deleted without being closed left it, 129 widgets each); a
  server's "wait" (HTTP 429) and "notifications have nowhere to go", said already in the
  window, are info in the log, not warnings. The self-check tools: a real server's slow
  first tabs waited for, an account that keeps one column remembered.
- The web page's ≡ is a window over the page, as the windows' menu: the everyday buttons
  on top (write, my profile, refresh, all read, columns), the rest in groups — lanes and
  lists, for the tender, whom to read, the account and the server, the look, debugging,
  help — a group's items beside it (↑ ↓ → ← and Esc too). A place opened from it is a
  window over the page as well, moved by its title, instead of the column at the right;
  threads and profiles stay docked beside the lanes.
- The tray icon leaving with fedtail, on Windows and in KDE: destroyed at once on the way
  out instead of only hidden (it stayed in the panel until the mouse passed over it);
  the log says "quit" and "tray icon removed".
- Columns on the web page, as in the windows: ❯ on the lane's bar puts lanes side by side
  (as left last time — the same set as the windows', else `ui.columns`, else Home,
  Replies to me, Activity); a lane picked on the left joins them, ‹ › move one, ✕ takes it
  away; the lane in focus has its bar, keys and Ctrl+F, a click on a column beside brings
  it into focus, each column marks what's read in it. At a phone's width — one lane.
- The window no longer freezes for a third of a second after a thread or a post came in
  in the background: the lanes' counts are worked out there, before the window is told.
- From the self-check runs on Linux and Windows: a lane's header in a narrow window (or
  a big font) puts its switches on a second row instead of cutting the buttons; in the
  split layout the roster window goes with the window, and GTK's closed tabs let go of
  their profiles; collections are offered on Mastodon only (others answered 404); a
  server that says "too many requests" for pictures is left alone for the time it asks;
  missing pictures and features an absent API says no to are info in the log, not
  warnings, and "nowhere to show a notification" is warned once; the terminal no longer
  fails drawing a picture after it closed. The self-check tools: a real lane's word for
  Ctrl+F, pictures the server failed are notes, a test that relaunched a mock.
- Android: every place of the windows' ≡ menu (search, lists, filters, silence, trends,
  the server, help, editing your profile…), profiles with their buttons (follow, mute for a
  while, block, lists, a note), the windows' own ⋯ menu on every card (edit, delete,
  redraft, quote, translate, report, hide…), polls to vote on, quotes in the card; the
  editor with pictures and their descriptions, a warning, the language and a poll.
- Android: notifications in the shade — the windows' notes (`notify.*`), while the app is
  open and, closed, from a round every 15 minutes; a tap opens the thread. Video, gifs and
  sound play in the app. Accounts: add, switch, log in again and out (≡ → Accounts). The
  windows' themes paint the phone (`ui.theme` in Settings).
- Android: ⟳ over threads, places and profiles too; a refresh no longer moves the lane
  (the "new below" line is a row of its own, places' rows keep their place by key). Read
  "as a forum" (oldest first), a lane is refreshed by pulling up past its end — where its
  newest posts are.
- Android: push through UnifiedPush (`phone.push`): with a distributor on the phone (ntfy,
  Sunup…) the server pushes, the app wakes for a round — notes at once with the app
  closed. All accounts in one window (≡), whose post in the editor. The themes' fonts
  (the ones that come with fedtail) and their own pictures on the buttons.
- All accounts in one, on the web page and the phone: a post's ⋯ offers ★ ♻ ↩ from
  another of them (`ui.act_as`), as the windows' menu does; the web page no longer refuses
  the other account's posts and people (their ids, "work~123", were taken for bad ones).
  The phone tries a theme for the run (⋮ → Try a theme…).
- The phone's editor: #tags, @names and :emoji: offered as they are typed (the web page's
  too), drafts in the core as the windows keep them (synced, `post.drafts_autosave`),
  "Discard", the preview, "Later…" (scheduled). Servers' emoji as pictures in posts, names
  and profiles; "Save" in the viewer (Pictures/fedtail); a link or words shared from
  another app open here (a post, a profile — or a search).
- The phone's lanes: the windows' switches (all / posts only / unread only, a whole
  conversation a card, the media funnel) and why a lane is empty; finding in a lane,
  deeper and in every lane; the cards' marks (old, bot, edited, whose), reactions, a poll's
  fresh counts; ⚠ opens every warning of a thread; a #tag opens its place.
- Followers and follows of someone from another server: "more — from their server" at the
  list's end, on the web page and the phone (the windows had it).
- The window no longer waits for a poll's write to read a lane: reads have a connection
  of their own (SQLite's WAL lets them go on) — the short freezes on the store's lock.
- Collections (Mastodon 4.6) in every interface: yours made, named, described, shown on
  the profile or not, deleted; someone into one from their profile (if they allow it); other
  people's from their profile; the ones you're in — leave them. The windows show them, and
  any place without a widget of its own, in a place window (qt/place.py, gtk/place.py).
- Windows: an installer too, `fedtail-X.Y.Z-windows-setup.exe` — for you alone, no
  administrator, a Start menu entry and an uninstaller (signed once CI has a certificate).
- The apt repository: built and signed by CI after every release, once the repository's key
  is set (`APT_GPG_KEY`, GitHub Pages for the `apt` branch).
- Profiles, on the web page and the phone: pinned posts on top, "often writes about" and
  recommendations, whom of yours they follow, their server's software, a move — and
  "more" page after page, further back from their own server.
- The test run's end no longer crashes Python 3.12 in Qt's teardown (exit 139 after "OK").
- Spell checking in the post window: mistakes underlined, suggestions and "Add to
  dictionary" on a right click, any of the post's languages; the system's dictionaries
  through Enchant (`post.spellcheck`, `post.spell_languages`). The terminal: a list on F7;
  the web page: the browser's own.
- Another server's public lane (≡ → "Another server's lane…"): read without an account,
  the posts fetched through your server so they can be liked and answered.
- The terminal and the web page add accounts, log in, switch and log out, as the windows.
- GTK: a closed tab no longer stays in memory (every card of it did — 30 MB a round of
  tabs in the stress test); a picture still on its way no longer keeps its card alive (Qt
  too).
- Settings: `config.toml.bak` is the file as it was before this run's first change — the
  window saves at every tick, and the backup used to hold only the step before the last; a
  symlinked config is written through the link instead of being replaced by a file.
- fedtail for Android (`android/`; Kotlin and Jetpack Compose over the same Python core):
  the overview of lanes as home — tiles or a list (`phone.overview`), the tiles picked
  and ordered in the app and carried by sync (`sync.tiles`), "read in a row", "read —
  next" at a lane's end, "300+" where a lane holds as many unread as it shows,
  "Earlier"; two or three columns on a tablet (`phone.layout`); threads as trees,
  replies, likes, a card's ⋯ menu, pictures with a viewer, live links; the settings
  page — the desktop's settings window (`common/settings.py`), only what the phone
  heeds; read marks synced; Point's command line off on the phone; a self-check in dev
  builds. The APK is built with every release (`fedtail-X.Y.Z-android.apk`).
- "Direct" is a dialogue: your own direct messages are in it too (sent from here, from
  another client or met in a thread), by the posts' time, read at once — the count is
  only what came to you. They never show in "Replies to me" or "Mentions".
- The rest of the 0.19 plan: the full terminal interface and the full web page (the
  "Four interfaces" table shows what is left).
- A profile shows "Posts", "Posts and replies" or "Media", switched above the posts;
  which one first is `feed.profile_show` ("posts" by default, as in other clients).
- Mute for a while (an hour, a day, a week, a month) and "posts only" — their notifications
  still come; word filters get a term too.
- "Hide this post" in the ⋯ menu: one post out of sight everywhere, through a filter of the
  server's ("fedtail: hidden posts"), in other clients too.
- A list's replies: to anyone you follow, to its members, or none (the server's setting).
- The rest of the Mastodon client API, in all four interfaces: filters edited ("Edit…"),
  a cover for a video or a sound, an edited post's picture descriptions and focus, a report
  by the server's rules, the profile's newer switches (hide follows, search of my posts,
  article authorship) and tag suggestions, "Who else shared this link", and the server's
  terms, blocked servers and translator (Translate is offered only where it can).
- Web Push in the web page: ≡ → "Push notifications…" subscribes the browser at your
  server itself, so notifications come with the tab closed and fedtail off (over https or
  on localhost — the browser's rule; see the help, "Notifications").
- The web page takes the windows' themes: their colours and font, and ≡ → "Try a theme"
  for the run (`ui.theme` gives the one it starts with).
- The help in the web page and the terminal goes back and forward between its pages
  (← → on the page; Alt+← Alt+→ in the terminal), as in the windows.
- The web page's ≡ menu: "All accounts in one window" and a test notification; the
  settings in the web page and the terminal: "Find a setting…", "Open the file" and each
  option's default in its tip.
- Slow mode (`poll.slow_minutes`, ≡ → "Slow mode…" everywhere): the news piles up and
  comes in one batch every 5–240 minutes, with its counts, notifications and sound; the
  live stream wakes nothing meanwhile, Refresh asks at once; on the phone a push and the
  background round wait their turn too, and the overview says when the next batch comes.
  In the same place, for each lane that notifies or chimes: "notify at most every N
  minutes" — the lane updates as usual, its notifications and sound come in one batch.
  While slow mode is on, the status line (the title bar on the web page and in the
  terminal, the overview on the phone) says when the next batch comes.
- "Of them new": beside a lane's unread count, how many of them the last update brought —
  under the count on the phone's tiles ("300", "56 of them new"), "300 +56" in the
  sidebar of the windows, the web page and the terminal.
- Emoji reactions of your own (Akkoma, Pleroma, Misskey and kin): ⋯ → "React…" — the
  usual emoji and those already on the post as buttons (tapped again, yours comes off),
  any other or the server's own one typed (`:blobcat:`). Offered only where the server
  has reactions, in every interface.
- The web page starts for a profile not logged in yet too: it asks for the server and
  the code itself (the login place), then goes on as the whole page.
- Someone's older posts from their own server on the web page as in the windows: the
  addresses at once, the posts four at a time, "n of N" counting on the button.
- Debug → "The log" (≡ → "The log" on the web page, in the terminal and on the phone):
  the last lines of this run's log, to read or copy into a bug report.
- All accounts in one: "→ @account" in that account's colour on the web page and the
  phone too (ui.account_colors), as in the windows.
- Android: a poll's results as bars (✓ by my choice, the leader marked; how many people,
  until when, ⟳); the thread's head (how many answers, its #id, why it reaches me,
  Follow); "to the new" in a lane; "Another language…" in the editor, and its hints as
  you type (a chain's parts, #CamelCase for screen readers); help goes forward again;
  the pictures of the next posts fetched ahead (feed.prefetch); "arts mode" marked in
  ≡; older posts from someone's own server say how many came.
- Android: a screen reader names every button and picture — a picture without a
  description says what it is ("A video without a description"), the viewer's arrows
  say previous and next.
- A long picture description no longer covers the picture or runs off: in the viewer it
  takes a third of the height at most and scrolls (Qt, GTK, the web page, Android); under
  a card on the web page three lines, a click shows it whole; the terminal's picture
  screen shows it whole with d.
- What the network may throw: an answer that isn't JSON (a captive portal, a provider's
  page) is an error that says so; an answer over 32 MB is refused, not read; failing
  rounds wait longer each time (up to 15 minutes; Refresh still asks at once); waking
  from sleep brings a round at once; the logs go to the temporary folder when theirs
  can't be written; a broken config.toml started from a menu is said in a window, with
  a run on the defaults; logging out (SIGTERM) quits as the menu does; with debugging
  off nothing wakes the processor every second.
- Android: the activity lane read "as a forum" opens on its first unseen row (or at the
  end) and is refreshed by a pull from the bottom, as the GTK window does.

## 0.19.0 — 2026-10-24

- An intermediate release of the 0.19 plan (docs/en/dev/roadmap.md): the sound schemes,
  the Windows tests, the same behaviour checked across Qt, GTK, the web and the terminal
  are in; the full terminal interface and the full web page go on in 0.20 — what each
  interface lacks so far, and why, is the "Four interfaces" table of the feature list.
- Windows: a new avatar or header no longer goes to the server under the picture's whole
  local path (with the user's folder name in it) — only the file's own name.
- GTK matches Qt where it didn't: ⏸ in the video player and the gif's own key hint, the
  menu items' tooltips (where GTK shows them), the profile's tooltip in the status bar, a
  click on a post's face opens the profile (and a screen reader names it), the columns'
  tab is called so, `?` in the command line opens the commands' help in a window.
- The web page and the terminal get what only the windows had, as places of their own:
  "What the server can do", the server's notification policy, the server's announcements
  (dismiss, react), the federation's state with Copy / Refresh / Reset, a profile's details
  (counts, since, people you both follow, featured, pinned, moved) and their older posts
  from their own server, a tag on my profile, a new avatar and header, the lists moved up
  and down, About's Copy, the arts mode's note, and a search in the help.
- The web page matches the windows where it didn't: the sidebar's sections fold (one state
  for every interface), a thread has its head (first words, answers, #id, Follow, why it
  comes, every warning at once), Ctrl+F goes "Deeper" and "In every lane", a poll shows how
  many people voted and refreshes, the editor has Preview, Discard (after a question),
  "Another language…", a picture's focus point, the alt-text reminder before sending, the
  chain and #CamelCase line under the text and "an edit keeps the pictures"; the viewer
  saves the original (S), shows it at its own size (Z, double click), leafs with the wheel;
  the windows' tooltips, the ● of the new and "→ @account" (which of mine got it).
- The terminal matches the windows where it didn't: a poll to vote in (`u`: Space, Enter;
  `r` — the results, refresh; how many people, until when), Ctrl+F's `N` (back), `D`
  (deeper), `E` (every lane) and Esc, `J` — to the new, older posts past a lane's end, the
  sidebar's sections fold, a thread's head (answers, `c` — every warning, `s` — follow,
  why it comes), the editor's count, chain and #CamelCase line, Ctrl+R — preview, "Another
  language…", "Discard", the alt-text reminder, "an edit keeps the pictures"; the viewer
  saves the original (`s`); notifications through notify-send or the terminal's own code
  (kitty, Ghostty, WezTerm, foot, iTerm2); ≡ → Debugging (census, trim, tracing, snapshot,
  the config and data folders, every account in one window, "⇄ @account" on a card).
- Qt: a follow request's @name opens the person's profile in fedtail, as GTK's does — no
  more "profile ↗" link out to the browser.
- "Four interfaces" in the feature list (docs/{ru,en}/features.md, and so the site): a table
  of what isn't in all of Qt, GTK, the terminal and the web page, and why — kept honest by a
  test (tests/test_parity.py): a function added to or lost in one interface doesn't pass
  without its line in docs/src/parity.toml.
- Bug reports leave the machine by themselves if you like: `debug.report_repo = "user/repo"`
  (or any git address) — the report from the Debugging menu, `--bug-report` and the nightly
  selfcheck's text zip (`--send`, `--send-full` for the whole) are pushed into that private
  repository over ssh with your own keys, a commit each; the reports already there are never
  downloaded.
- "Report a bug on GitHub…" in the ≡ menu of every interface: a draft issue with the
  version, the system and the latest errors of the log, server addresses, nicknames, IPs,
  tokens and paths replaced by placeholders — shown to read and edit first; then GitHub opens
  with it filled in and you send it yourself.
- "Translate" on every post if you like (`feed.translate_all = true`, as in Fedilab): in your
  own language too, and on posts that give none.
- No tray icon if you don't want one (`ui.tray = false`): notifications then go through the
  desktop only and the cross closes fedtail. Windows: the tray icon no longer stays behind
  after fedtail quits — every restart used to leave one more until the mouse passed over.
- The terminal shows pictures for real and plays video. With the `textual-image` package
  (`pip install textual-image`) pictures go out as sixel (Konsole, WezTerm, foot) or the kitty
  protocol (kitty) — in the lane and full screen; without it, half blocks as before
  (`tui.pictures = "auto"`, `"blocks"`, `"key"`, `"off"`; the old `"inline"` is `"auto"`).
  `v` hands the pictures to `chafa`, `timg` or kitty's `icat` when one is installed, the
  interface stepping aside until Enter (`tui.viewer`). Video and gifs play in `mpv`: a
  window of their own on a desktop, right in the terminal over ssh (sixel, kitty or
  coloured text); no mpv — the browser, and it says so (`tui.video`).
- The terminal: `#abc` or `@name` typed in the command line no longer closes it on
  Textual 2 (Debian 13) — the thread or profile it opened wasn't drawn yet when the line
  gave the focus back; "Reply with a quote" quotes the post's words, not its HTML; a
  redraw or an answer from the server arriving as the terminal closes is dropped quietly
  instead of an error on the way out.
- fedtail-sync gets ready to leave for a repo of its own: its own version (1.0.0) and
  changelog, `--version`, README in both languages with the install guide (moved there from
  docs/*/sync.md), the protocol written down (`syncserver/PROTOCOL.md`), and its own tests
  in `syncserver/tests/` — the standard library only, every line of the server run
  (`syncserver/tools/coverage.py --fail-under 100`, in CI's security job).
- The language of a post: Georgian is named «ქართული (ka)» again, not in Mtavruli capitals
  («Ქართული»): Georgian text has no capital letters.
- fedtail-sync guards itself — it faces the internet and didn't: a silent or trickling
  connection is dropped (`timeout_seconds`; it held a thread for ever), at most
  `max_connections` at once, `requests_per_minute_per_ip`; random tokens can no longer make
  it hammer a fediverse server with checks (`verifications_per_minute_per_ip`,
  `verifications_per_minute`); a body is read only with an honest Content-Length (a
  negative one read to the end of the stream); `total_mb` caps the disk for everyone; the
  token check follows no redirect (one carried the token on) and with `"*"` talks only to
  public addresses, checked on the connected socket; an error inside says "internal error"
  only. Behind cloudflared or nginx, `client_ip_header` (`CF-Connecting-IP`, `X-Real-IP`)
  gives the limits the real address — believed from a loopback peer only. Tests for each
  (`syncserver/tests/test_security.py`) and bandit run in a CI job a release waits for.
- Sync: an action on one device always wins over what it has already seen from the
  others, however their clocks differ (a draft sent on the phone came back from the
  desktop when the desktop's clock was a little ahead).
- A settings window (≡ → Settings, in Qt, GTK, the web page and the terminal): the
  chapters of config.toml on the left, their options as cards on the right — a switch,
  a number, a choice (each choice with what it means), ticks for lists of lanes — with
  the reference's explanation under each, "Default" where it is set otherwise, and a
  search over all of them. The file stays the one place the settings live: a change
  goes into it at once, that one line (a commented-out option is switched on in place,
  a missing one goes into its section with its explanation), the comments and the rest
  stay as they are, the old file is kept as config.toml.bak, and a change that wouldn't
  read back or pass the checks is refused with the file untouched. Edited outside while
  the window is open, the file is read again. Most options are read at start: after a
  change the window offers Restart. What the window shows and does is
  `frontends/common/settings.py` (for the phone too), the line editing
  `core/config_edit.py`.
- Sync is a service of its own now, apart from the fediverse server: it is on when the
  config says where (`sync.url`, or `sync.folder`) and off otherwise. `sync.enabled` and
  `sync.backend` are gone (a config still having them gets a warning, nothing breaks), and
  so is the lookup through `/.well-known/fedtail-sync` on the account's server — in fedtail
  and in fedtail-sync (its `public_url` is ignored with a warning). The right of the status
  bar shows how it goes (Qt, GTK): "⇅ 21:40" — synced then, "⇅ …", "⇅ !" — a problem (the
  tooltip says which), "⇅ off"; About has a "Sync" row everywhere.
- What sync carries is a switch for each in `[sync]`, all on by default (`sync.what` is
  gone; a config still having it gets its list turned into the switches, with a warning):
  `read`, `threads`, and new — `lanes`: the order of lists (servers keep none, so every
  device showed them as they came) and the tag lanes saved from a search; `drafts`: begun
  on one device, finished on another, sent or emptied — gone everywhere (pictures stay on
  the device they were added on); `activity`: notifications dismissed from Activity go on
  every device; `tiles`: which lanes the phone pins as tiles (`Core.pinned_tiles` /
  `set_pinned_tiles`).
- Faster after reading: which posts are read is kept in memory (the sidebar counted every
  lane from the database after each read mark and froze the window for 0.4 s on a big
  profile). A followed thread the server times out on no longer stops the others nor
  shows an error: it waits its turn (it was asked again every poll).
- KDE: a theme's font now reaches labels, lists, buttons and the status bar too (KDE
  gives those classes fonts of its own, and they won: bnw's monospace came out sans
  everywhere but the inputs). A profile or a tag opened while still connecting says
  "connecting…" instead of an error in the window. The terminal: a thread or profile
  that loads after its screen was closed no longer brings the terminal down; j / k step
  over the "new below" line.
- GTK, closer to Qt (the KDE window is the reference): the messenger themes head a
  card "Name (time)" in their colours as Qt does; a theme's fonts that come with fedtail
  (PT Sans, Arimo, Fira Mono…) are loaded and its whole list of families is used — GTK
  took only the first and fontconfig chose for it; the lane header shows the theme's
  pictures for "all read", the funnel and refresh, as Qt.
- Pictures where the desktop has none: on Windows (and macOS) Qt drew no pictures on the
  lanes but one and an empty Refresh button (Windows' own icon engine knows a few names,
  and answers the rest with nothing); fedtail's own drawings stand in there, and in GTK
  wherever the icon theme lacks a picture. GTK's sidebar rows are as dense as Qt's, its
  lane title and "N new" pill the size of Qt's.
- The editor (Qt and GTK): what the post is and what to do with it in one row when there's room
  — the two halves keep to their sides and go into two rows only in a narrow window; the
  character count sits in the text field's own bottom right corner.
- Trying a theme (≡ → Try a theme) stops the videos and the gifs looping in cards first:
  with one decoding, the restyle brought the program down (a segfault in Qt). The Qt tour
  now tries every theme on its living window.
- Themes say which window layout they're made for (layouts = ["split"]: qip, mra, psi);
  ui.themes_by_layout offers in "Try a theme" only those of the layout on — "auto": so in
  releases, every theme in development versions.
- The sidebar's ≡ ↔ ❯: their pictures a third bigger (they looked lost in the buttons).
- Pictures are plain shapes by default ([pictures] style = "silhouette"); the messengers
  keep theirs (mra "agent", qip "qip"). In a development version a picture a theme's set
  lacks (and the desktop's icon theme has not) is drawn from the fallback set in bright
  red, so a theme's gaps are seen at once (FEDTAIL_MARK_MISSING=0: as usual).
- Themes' pictures: nord, contrast, juick, night, paper and solarized draw plain shapes
  (the "silhouette" style) instead of the messengers' glossy buttons; the sidebar's ≡ ↔ ❯
  are plain in every theme (qip's looked like a button on a button); psi's ≡ was Psi's
  "info" picture — now a menu; "whole width" in the system theme is the desktop's own
  "fit to width" (Breeze), not arrows drawn by fedtail.
- night, solarized, pink: their fonts as fixed weights (Source Sans 3, Source Code Pro,
  Nunito — the variable files start at ExtraLight, and Qt drew night's text thin and hard
  to read).
- point: its pictures as on point.im — plain warm grey silhouettes (no blue, no raised
  rim; a menu's lines, an envelope's flap cut out of the shape: [pictures] style =
  "silhouette"), and bigger by the lanes and on the sidebar's top buttons ([shape]
  icon_size, 22 here; 18 elsewhere).
- "＋ to lanes ▾" beside a tag's Follow — in a search's results and on the tag's tab: the
  tag as a lane of its own, or one more tag of a lane of tags already in the sidebar.
- One hashtag kept as a lane of its own: its tab has "＋ to lanes" too (only a group of
  several tags had it), and it lives in the sidebar's "Tags" — Qt, GTK, the web page, the
  terminal.
- Self-check: a step that runs out of time or is stopped takes everything it started
  with it (xvfb-run, the tool, its children): before, only xvfb-run went, and a tour
  went on for hours in a window nobody saw. A run says when tools of earlier runs are
  still alive; --clean stops them.
- About, as cards (Qt and GTK): the opossum and the name, tiles — version, platform,
  architecture, build, commit date, profile — and rows: Python, the toolkit, the commit,
  the accounts, the server and what it runs, the theme, the data folder; "Copy the
  information" for a bug report. The web page and the terminal say the same in rows
  (common/about.py).
- All accounts in one window: the editor has "From @name@server" — a new post from any of
  them (it was the main one only), a reply from another account than the one that got
  the post (found on its server first). The accounts are named whole everywhere — "→
  @name@server" on a card, the "As…" items — the same name on two servers no longer
  looks like one account. Qt, GTK, the web page, the terminal.
- All accounts in one window: switching it on or off no longer leaves nothing running
  (the restart waited 1.5 s, a window still closing was "already running", the new one
  left — now it waits for the old one to be gone). Liking, boosting or replying as
  another account looks the post up there by its id and then by its address, and says
  plainly when that server can't find it.
- A lane opening: the post buttons' widths measured once per kind of button, not on
  every card (0.4–0.5 s of a frozen window).
- A video whose server gives the video itself as its preview (no thumbnails: Akkoma and
  kin) is no longer fetched as a picture (which failed and threw in the picture
  thread); the card shows ▶ — Qt, GTK, the terminal. Empty lines at the start and end of
  a post are gone (a WordPress article came with a screenful of nothing first).
- fedtail's own sounds are 48 kHz (the sound server's rate: a 22 kHz chime could make it
  switch the card's clock, and a USB headset's microphone with it) and are played as
  notifications, not music (pw-play --media-role, paplay media.role=event).
- The tests and the self-check no longer play anything (FEDTAIL_SOUND=off, set by them;
  sound.enabled is "auto" — on — in development versions, and a run played hundreds of
  chimes and beeps through the desktop's sound server).
- Self-check: many tabs opened and closed round after round in Qt, GTK and the terminal
  (tools/tabs_stress.py — leaks, slowing down), each theme's Qt and GTK windows side by
  side with their colours compared (tools/theme_compare.py).
- Sounds, as a part of the theme like its pictures: the messenger themes bring sets of
  their own (qip-retro, mra, psi, point — synthesised by tools/make_sounds.py, ours),
  system plays the desktop's sound theme, terminal and bnw beep. A batch of news chimes
  once with its weightiest sound; `sound.*` says which lanes, the volume, the player,
  signing in and sending (`sound.enabled = "auto"`: on in development versions, off in
  releases; "on" / "off"); a theme's own set is a `sounds/` folder by it. Qt, GTK, the
  terminal (its bell, `tui.sound`) and the web page (in the browser) alike.
  ≡ → Debug → "Test the sound".
- The places beyond the lanes are decided once, without a toolkit (common/places.py):
  search, lists, tags, silence, held-back notifications, scheduled posts, follow
  requests, activity, trends, suggestions, the directory, the server, editing my
  profile, the help, what's new, about, the federation status; a tag, whom someone
  follows, who liked a post, its quotes and versions, a report, the whole text, a
  translation. The web page and the terminal draw them, so they behave alike.
- Web: every place in the ≡ menu; Activity and Follow requests with the windows'
  groups and buttons; ⋯ → Add to list, Read it whole, Translate; every profile button;
  find in the lane (Ctrl+F); the help right on the page; the browser's notifications
  (≡ → Notifications in the browser), in the windows' words.
- Terminal: a post's ⋯ menu (`.`), the ≡ menu (`g`) with every place, search (`/`), a
  profile's buttons under 1…9, the post editor (`w`, Ctrl+S sends, drafts as in the
  windows), find in the lane (Ctrl+F), "sure?" before the risky things; links, menu
  items and profile buttons do what they do in the windows (common/links.py,
  common/profile.py through the terminal's own host).
- The web page and the terminal draw a lane the windows' way (common/lane.py LaneModel):
  the "new below" divider where reading stood, All | Posts only | New, Feed |
  Conversations, the media funnel (the web: a bar over the lane; the terminal: `s`);
  and a card says what the windows' cards say (common/cardtext.py): who boosted it and
  when, edited (→ its versions), old, what it answers, a server filter's fold, the
  quote or why it isn't shown, reactions, "you replied", the conversation's line.
- Web editor: pictures and files (📎, or pasted) with a description each, "sensitive",
  a poll (choices, how long, several or one), later (a date and time), the languages
  of `post.languages`, the server's character limit counted.
- Terminal editor: Ctrl+O — attach a file (with its description), "sensitive", a poll,
  later.
- Qt: a profile's buttons come from common/profile.py too, as in GTK, the web and the
  terminal.
- One scenario, four interfaces (tests/scenario.py, tests/drivers.py,
  tools/behaviour.py): open a lane, the ⋯ menu, like, boost, bookmark, a thread, follow
  and mute a thread, reply, a profile, follow someone, delete, the command line, read up
  to here, all read — through each interface's own way in, held against
  frontends/common; and whether each window has every place a link may ask for. A step
  of `tools/selfcheck.py`, a table in its report.
- Windows: tests that hold Windows' ways on any machine (where the files go, the Start
  menu shortcut's PowerShell, the single-instance pipe's key, the sounds through
  winsound); `tools/windows_check.py` runs docs/en/dev/windows.md on Windows in a profile of
  its own (the self-check's `windows` step).
- Web: a page that left while waiting for news (a reload, a closed tab) no longer
  prints two BrokenPipeError tracebacks on the terminal.

## 0.18.0 — 2026-10-22

- The four interfaces offer the same things. The web page's ⋯ menu of a post is the
  windows' own (common/actions.py: the same items, the same order) and its links are
  done the way the windows do them — editing, delete and redraft, calling into a
  thread, who quoted, blocking a server, report, read up to here; a profile's buttons
  come from one place (common/profile.py) for GTK and the web — the bell, boosts and
  languages in Home, remove from followers, endorse, a private note. GTK caught up with
  Qt on: find in the lane (Ctrl+F), voting in polls, translating a post, reading the
  whole text from its server, an edit's history, reporting, who liked or boosted, the
  quotes of my post, read up to here, editing my profile, quotes that say why they
  can't be shown, "old" and "edited" marks, what each lane is (its tooltip).
  tools/parity.py says what is still missing where.
- Scrolling a long lane fast: the benches measure how often the reader hits the edge
  of what's built and waits (a hand's 6 and 15 screens a second, a fling, the thumb
  dragged); GTK builds ahead faster — while the reader keeps coming to an end, and
  while standing at it.
- Kinder to the server's rate limit. A followed thread that has gone quiet is reread
  less often (quiet an hour — 3× `subs.interval_minutes`, a day — 12×, three days —
  36×), and threads take at most a quarter of what the server still allows: a night
  with 97 followed threads spent 56% of its requests on them and waited 1.7 h of 10
  for the limit. A 429 no longer fails a whole round with "poll failed"; the pause
  after one counts what a full round costs, and waits a little past the server's reset.
- Smoother: the same posts fetched again keep the lanes' caches (the sidebar's counts
  stopped reading the store in the window's thread every round: 0.3–0.6 s stalls); a
  gifv in a Qt card draws at most 12 frames a second, made small first; the dock stops
  asking the X server for the pointer while the window is in the background.
- GTK caught up with Qt in nearly all: a thread's header (subscribe, why its replies
  come, "open every CW" — Qt has it too now), profiles paging back and then from the
  author's own server, pinned and featured posts and people, groups of tags, a tag's
  "feature on my profile", the curtain on Esc, the status line's words, the federation
  status's Copy and Count anew, a picture's focus point, the camelCase hint, text
  selected with "Quote in reply", a contact card on hover (split), the account a post
  came by (merged window), a video player over the window (Gtk.Video) and a tray icon
  (StatusNotifierItem over D-Bus, KDE's and the AppIndicator extension's).
- Qt: a suggestion (@name, #tag, :emoji:) goes in with Enter or Tab — it took a click.
- The server's own groups of notifications (Mastodon 4.3+, `/api/v2/notifications`,
  `activity.server_groups`): 300 likes of one post are one request and one row with its
  count ("and 297 more"), not 300 notifications in eight pages; × dismisses the whole
  group on the server. GoToSocial and older Mastodon: fedtail groups them itself, as
  before (the first 404 settles it).
- A new machine's first start keeps what you left unread elsewhere: posts newer than the
  server's home marker (another fedtail, the server's web) stay unread, and the marker
  isn't moved to "all read" by the new one — a fresh Windows install had moved the
  Linux one's place by fifty posts.
- GTK is quicker on KDE: it talks to the accessibility bus only while a screen reader
  is on (`ui.accessibility = "auto"`; "on" — always): with KDE's bus up and nobody
  reading, the ≡ menu took 2 s to open. The tray answers the panel without rebuilding
  the icon's pixels each time (0.1–0.3 s per new post).
- GTK: pictures in a lane at their full size again — a lane is a ListBox, which gives
  its rows their least height, and a picture's least height was a strip of it (cut, then
  shrunk to 96 px wide); its least height is now its shape's at the width it gets. A
  picture whose size the server didn't say is shown whole, not cut to a square.
- GTK on X11 follows the desktop's 125 % / 150 %: with no text DPI of its own (KDE gives
  GTK apps one only through its GTK settings daemon) it takes X's Xft.dpi, or Plasma's
  scale from kdeglobals — it sat at 100 % beside Qt's 125 %. The text grows; pictures
  and gaps keep their pixels, as in every GTK 4 app on X11. Wayland scales GTK itself.
- GTK: Esc closes the picture viewer (and the video player) wherever the keyboard is —
  the card clicked to open it kept the keys, and Esc closed the lane under it; the
  viewer takes the keys once on screen. ≡ → Quit quits (it ran inside the menu's own
  click and left the window up; the tray's Quit worked). Activity's × at the right end.
  GTK's own containers (pictures, headers, wrapping rows) let their children go when
  they go — they were kept ("Finalizing … still has children left"). The ≡ menu says
  in the log how long it took to make and to show.
- GTK's split layout starts with the roster only, as Qt's (both windows came up), and
  closing the last tab hides the messages window, the roster staying. The
  first menu GTK builds in a run took 1.5–2 s on KDE (later ones: milliseconds), and the
  click's release, handled after that freeze, closed the menu it had opened — ≡ took a
  double click. Every ≡ is now made after start, timed in the log; one click opens it.
- Debug → Federation status works again in GTK and the web: someone waiting to go into
  a list (a name and a link) was taken for a hashtag on the way to the window.
- A Qt window started in a terminal where the tests had set `QT_QPA_PLATFORM=offscreen`
  showed nowhere (Windows): fedtail now drops that setting for its window and says so.
  GoToSocial isn't asked for grouped notifications or a user's server blocks any more
  (it has neither: a 404 at every start).
- fedtail from the source says at start where its logs are (`fedtail: logs in …`);
  docs/en/dev/windows.md has every Windows path and the commands to open and follow the log.
- The debugging corner of the status bar says the same in Qt and GTK, in one order:
  theme · toolkit and version · style · font · display · scale · build (Qt's had an
  empty "· ·" where its style's name was).
- docs/en/dev/windows.md: fedtail on Windows from the source — Python and git by winget, the
  packages, running, the tests as CI runs them, the selfcheck; tests/test_windows_doc.py
  keeps it the same as CI and the code.
- GTK: pictures and files go into a post by dragging them onto the editor or pasting
  them (Ctrl+V — a file manager's copied files, a screenshot; Ctrl+Shift+V — always as
  text); dropped on the window, they start a new post (as in Qt). The deb package
  recommends GTK 4 (`python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`), and the GTK window
  is "fedtail (GTK)" on a right click on the menu entry. GTK is no longer "partly".
- The chosen lane shows in dark themes left at "auto" (Adwaita dark, Breeze dark): its
  row was nearly the sidebar's own colour.
- Qt opens a lane faster: a lane of 41–80 posts no longer builds every card at once
  (one first build, 40 by default, as for longer ones), and a post's ⋯ menu is made
  when it's first opened, not an empty one with every card.
- The gallery (`tools/gallery.py`) and the README's screenshots are made only when
  asked: `selfcheck.py --only gallery`, and CI's screenshots job by hand (Actions → CI
  → Run workflow) — not every night and every push.
- GTK 4.18: no "reported min height … natural height" warnings by the thousand — a
  card, a lane's header, a profile's top and a person's row are no longer horizontal
  boxes with wrapping text in them (4.18 takes such a box's least height at its least
  width); `gtk/measure.py` checks for it, on 4.14 too.
- GTK in a narrow window (or with big fonts): the lane never goes past the window's
  edge any more — a picture narrows with the window, its shape kept (it asked for its
  full width and held the lane wider); the words on a post's buttons end in "…"; the
  lane's header wraps its buttons to a second row instead of cutting the last ones;
  the sidebar's rows have no theme's pills under them (Breeze), the name in it is never
  cut to "М…"; Clear in Activity; a tag's tab
  with "Feature on my profile"; a picture's right-click menu (save, open, copy link);
  a poll's "refresh".
- selfcheck: `--night` runs every window on a display of its own (xvfb-run) — a locked
  screen made GTK draw a frame a second and the benches meaningless; the tests run
  there too, away from the desktop's focus. The window is tried at the sizes of real
  screens up to 4K, portrait too, at shares of the screen (half, quarter, three
  quarters, half the height), and with its bottom dragged as well as its side; at scale
  1.5 and 2 (Qt), twice the pixels and the text 1.5× (GTK) — `sizes.txt` says what each
  did. `gtk_bench --measure` names a widget that tells GTK a least height above its
  natural one.
- Sync between your devices: read marks you made and threads you followed, left or
  muted travel to your other devices (`sync.*`, off by default; docs/en/sync.md). Each
  device keeps a journal, sealed with AES-256-GCM under a key only your devices have, and
  exchanges it through a fedtail-sync server or a folder they all see (a NAS share, WebDAV
  mounted, Syncthing). Marks fedtail makes by itself (the first run, older history) stay
  home. The server finds itself through `/.well-known/fedtail-sync` on your server; it is
  given a separate token limited to `read:accounts`, never the main one. New terminal
  command `fedtail sync status|key|join|login|now`. Needs the `cryptography` package
  (Debian: python3-cryptography) — only for sync.
- fedtail-sync: the server for it, one file of the standard library
  (`syncserver/fedtail_sync.py`): who is who is asked of each account's own server, which
  servers' people are served is a list (or anyone's), a quota and a request limit per
  account; it can't read what it keeps.
- Short post names are derived from the post's id (`#kq3zt`, five characters, longer
  where two known posts begin alike): the same post has the same name on every device.
  Names given earlier by the counter (`#a3f`) stay with their posts and still work.
- tools/push_probe.py: does your server push? Subscribes your account to Web Push with
  an endpoint on an ntfy topic, decrypts what comes (RFC 8291) and shows it, then
  unsubscribes — the check before relying on UnifiedPush on a phone.

- Windows: `latest.log` exists there too — a hard link to the current log where symlinks
  aren't allowed (no developer mode), so the file the docs tell you to send is there.
  The tests pass on Windows with pip's user installs and its connection resets.

- tools/gallery.py: the pictures for the site's gallery and the docs — every interface
  on one made-up world (tools/showcase.py, now shared by Qt's and GTK's screenshots),
  with gallery.toml (titles and a line each, Russian and English); part of
  selfcheck --night. The walks also take your own themes (~/.config/fedtail/themes),
  never published.
- The split layout: the roster stands beside the conversation window, never over it —
  on its left or right where the screen has room, else at the screen's edge with the
  window narrowed beside it (a place saved over the window is corrected once).
- selfcheck: stopped by hand (Ctrl+C, the terminal closed, killed) it says so in its
  report and makes no zip; --clean removes such runs and the tools' leftover temporary
  folders (--clean all: every run); the temporary folders — with --real a copy of your
  login among them — are removed after every run.
- The web interface writes dates and times in fedtail's language, not the browser's.
- GTK: the lanes' counters are pills, not ovals as high as the row. A lane's column
  measured its cards narrower than they can be ("needs at least 814", some 20 000
  warnings in a night's log, and heights worked out for a width never given); the
  desktop theme's scroll bars no longer warn of negative sizes either.
- selfcheck --night: everything in one run, for the night — the tests (each by name,
  the slowest, and where a hung one stood), the walks of every interface, the window at
  six sizes with what each cut or pushed out, its edge and the sidebar's dragged and
  timed, widgets left alive after a window closed, the benches, the parity of the four
  interfaces (tools/parity.py), and then the same on your own account (read-only,
  screenshots blurred). docs/en/dev/testplan.md: what is checked, what is left to the eye.
- From the first night's report: Qt's own buttons (Close, Cancel) in the interface's
  language; nord's and night's outline pictures (a star, an @, refresh) were the
  background's colour — an outline too close to it is drawn light; check boxes and
  radio buttons in the theme's colours (bnw's empty box was as green as a ticked one);
  the sidebar's scroll bar in the theme's colours; the terminal theme's name in the
  sidebar cut to "mi" — now with "…"; a lane's title keeps a few letters; trying a
  theme no longer restyles the cards it is about to throw away (columns: 6–9 s); the
  help's sticky header after its page changed; events after the database closed.
  GTK: the Write button's words were the sidebar's colour (invisible in terminal and
  point) and now the theme's, as in Qt; the sidebar's name and avatar as the theme
  says; tab titles, the lane title and the chosen filter readable under a dark desktop.
  Terminal: a picture coming back while the app closed hung it (and the test suite);
  the first picture that fails to load is said in the log.
- tools/selfcheck.py: every check the dev tools have, on your own machine, in one go —
  the tests; a walk through the Qt window (every theme, the split layout, every menu
  with the list of what's in it, every dialog the ≡ menu opens; tools/qt_tour.py); how
  fast Qt and GTK are (tools/qt_bench.py, gtk_bench.py); GTK screenshots; the terminal
  interface (every lane, the thread, the profile, the pictures screen, every key, and
  whether pictures are drawn; tools/tui_check.py); the web page in a real browser
  (every lane, the ≡ and ⋯ menus, the editor, the picture viewer, a phone's width, the
  page's console; tools/web_check.py). What can't run there is skipped; at the end a
  report.md and one zip to send back. Linux, Windows, macOS. The Qt walk opens every
  menu the window has — each button's, each right click's (caught instead of waiting
  for a click), the roster's, the tray's — and says which are empty; --maximized,
  --pace for a slow machine. The tools take --real[=PROFILE]: your own account and
  database instead of the fake server, from a copy of the profile, the server only
  asked (every request but GET stopped before it goes out).
- GTK, faster: a post's text is one Pango layout now, not a wrapping label (that laid
  the text out several times to learn its size: nine tenths of what a card cost), so a
  lane lays out four times faster; cards come a batch a frame, as many as the last
  frame had room for (several batches between two frames made one long freeze); marking
  posts read while scrolling no longer rebuilds the whole lane each time (only the marks
  change, as in Qt); a long lane keeps 120 cards at most (every one is laid out again at
  each scroll step); the first card on screen is found by bisection, not row by row.
  On a fake lane of 2000 posts under Xvfb: opening a lane 1.4 s → 0.4 s, the longest
  freeze 390 → 80 ms; scrolling it no longer stops for a third of a second at a time.
- tools/gtk_bench.py: how fast the GTK window is — the start, opening lanes, scrolling,
  the menu, the editor, themes, the roster and tabs — on a fake server, in every layout,
  with --profile for where the time goes. Run it on your desktop: the accessibility bus,
  fonts and GPU are half of it.
- The point theme's pictures are point.im's look — plain grey-blue silhouettes, a
  megaphone for the feed, a house for my posts, a speech bubble for replies — drawn for
  fedtail; [pictures] color gives all of a theme's pictures one colour.
- The copies of the built-in themes (and their pictures) are made once a run and only
  when changed — every start and every theme tried read them all.
- The pictures on the buttons are the theme's. [shape] icons says where they come from:
  "desktop" — the desktop's icon theme (system, debug), "own" — a set of the theme's own,
  "words" — none (terminal, bnw); ui.icons may choose otherwise, "additional" putting the
  messengers' pictures outside the split layout too. A theme's set is a folder next to
  it, themes/<theme>/icons/, a file a picture; what it lacks comes from the themes it
  inherits, then from [pictures] from (mra-blue takes mra's), then from an emergency set
  — and the log says which pictures the theme lacked. Pictures are standard (the menu,
  the width, the columns, the lanes, the buttons under a post, who sees it — there
  whenever the theme has pictures) or the messengers' (the split layout's). Every
  built-in theme but those four has its whole set now, 21 new pictures among them (the
  lanes, ↔, ❯, ✕, ⋯, refresh, mark read…). ui.additional_icons is ui.icons now
  ("layout" → "theme", "all" → "additional", "none" → "words"; the config is updated
  by itself); a theme's old shape.icons = true / false, lane_icons and icon_set are
  read the new way.
- GTK draws the theme's pictures too, as Qt does: ≡ ↔ ❯, the lanes, a post's buttons and
  who sees it, ⋯, the input line, the author's bar, the roster, a silhouette for nobody
  (SVG through gdk-pixbuf's loader, librsvg; without it PNGs only).
- Qt: a status bar message no longer lies over the profile's name at the left.
- GTK: pictures in a post keep their shape, as in Qt — one alone ui.image_height tall
  (not a strip cut to 180 px), several as tiles three in a row; a gif or a video with ▶;
  "sensitive" ones covered until clicked. A click opens the picture viewer over the
  window (ui.image_viewer): ← → to flip, Z or a double click for 100 %, S to save, O to
  the browser, Esc or a click to close.
- GTK: the help is a panel over the lanes (as the editor and as in Qt), not a window:
  contents on the left, back and forward, a search over all pages, links to headings.
- GTK, split: the messages window's tabs in as many rows as they take (shape.tab_rows),
  over the author bar, as in Qt; another theme tried redraws the lanes' tabs too.
- GTK: ≡ → Quit quits (in the split layout it only hid the messages window); the
  command line sits under the lanes, beside the sidebar, not under the whole window.
- GTK: desktop notifications went nowhere — PyGObject knows Gio.Notification's
  set_default_action_and_target_value by another name; both are tried now.
- GTK on KDE: the ≡ menu is made when it first opens and again only when it changed (it
  held the start for 4.7 s and each opening for most of a second); the roster's rows
  no longer set their tooltips and texts anew on every count (a third of a second each).
- GTK: the status bar's corner says the theme tried, not the one started with.
- Help → "The look" tells where your own themes live and how fedtail reads them (from
  `~/.config/fedtail/themes/`, never copied; `builtin/` is only a sample), and how to keep
  them in a git repository of your own; the README in the themes folder says the same.

- GTK, the split layout in the Mail.ru Agent themes (mra…): the other side's face in a
  column beside the posts, the name under it, a click — the profile; in a talk whom I
  talk to, over a lane the author under the pointer.
- "You replied" shows under the post at once after replying from fedtail (it waited for
  something else to change in that lane — in "Replies to me", often for good).
- The split layout's input line completes #tags, @names and :emoji: as the Compose window
  does (one completer for both now).
- A development version writes into its log, at the start of every session, all that
  `--bug-report` would add — the versions (fedtail, Python, Qt or GTK, libadwaita), the
  system, the options changed from the defaults and `config.toml` itself — so the log
  alone is enough to send.
- The GTK window grows up (stage 2–3 of docs/en/dev/gtk.md): faces, pictures, the poll's
  results, the quoted post, the link's card, "you replied" under a post; the buttons
  and the ⋯ menu of a post — the same as in Qt (copy the link, the #id or the address,
  quote, call into the thread, bookmark, read up to here, mute or follow the thread,
  mute, block, report, edit, pin, delete, delete and redraft), each risky one asked
  first; writing — a new post, a reply, a quote, a call, my post corrected — with drafts
  kept, who sees it, the warning, #tags and @names completed by Tab, Ctrl+Enter to send;
  pictures with descriptions (a reminder when one has none; made to fit the server) or a
  poll; the Point command line (Ctrl+L) with ↑ ↓; a profile in a tab (face, bio, fields,
  Follow, Mention, posts); Activity (a row per kind and post, approve or reject, ×) and
  follow requests; desktop notifications whose click opens the thread or the lane; a
  fediverse link opens the post or the profile here.
- Inside: what a link does, which actions a post offers, the rules of writing and the
  command line now live once in `frontends/common/`, for both windows; Qt's theme
  colours come from `frontends/palette.py`. The Qt window behaves as before. The command
  line's "#abc text" for a post not known here goes out as a post, as before, only in the
  windows; the terminal and the web page still say there's no such post.
- The GTK window: a lane's header has what Qt's has — everything / posts only / what's
  new, as conversations, and the funnel (only posts with pictures, video…, boosts or
  not); sidebar sections fold away, showing what's unread in them; pictures come from
  the same disk cache as in Qt, read small, asked again when a server was only busy,
  fetched ahead for posts just come; "mark read on open" works there too.
- The GTK window, after the first real try: a ☰ menu (write, refresh, all read, the
  command line, my profile, the config, themes, data and log folders, about, quit); the
  lanes no longer go past the window's edge (ui.max_width was taken for the narrowest
  width); building cards no longer holds the window for a third of a second at a time
  on KDE (tooltips are given when asked for — setting them ahead went over the
  accessibility bus); the view is held still until new cards above are laid out (it
  scrolled by itself on a slow frame); the sidebar counts no "unread" in Local and
  Federated; the server's "slow down" is a sentence, not `{'until': …}`, and status
  lines go away after a while; WebP pictures (GoToSocial's) are read through Pillow when
  GTK can't (else the log says to install webp-pixbuf-loader).
- The GTK window, by the Qt one (screenshots of it as the reference): the sidebar's head
  — my face and name (a click: my profile; a right click: the other accounts), ≡ ↔ ❯,
  a big Write, "Find people, tags…", "+" by Lists, the version at the foot; ↔ posts
  across the window (remembered), ❯ lanes side by side (or `ui.layout = "columns"`),
  each column with ‹ › ✕; the lane's header as Qt's (All | Posts only | New, ↓ To new,
  Mark all read, ▾ Show, Refresh); the ≡ menu item for item — for the tender and
  sensitive (word filters, muted, blocked, blocked servers, filtered notifications),
  scheduled posts, find people (suggestions, the directory, trends), account and
  server (switch, all in one window, add, make main, log in again, log out, about the
  server and what it can do), config, themes, try a theme, data, the whole Debugging
  submenu, help, What's this?, about; the editor a panel over the window (⤡ bigger,
  the post's language, Later, Preview, Discard, Close — the draft stays; one at a
  time), or a window with `ui.compose = "window"`; a search tab, a tag's posts; the
  card's header with who boosted and when, the visibility, "edited"; a profile with
  its banner, Copy handle, Open in browser; the status bar with the account. A warning
  is open or closed as `ui.expand_cw` / `ui.arts_mode` say (the pictures were hidden
  under it), a post folded by a "warn" filter stays closed; `--layout split` says the
  GTK window has no such layout yet. Switching accounts from a `--ui gtk` window opens
  the other one in GTK too.
- The split layout in the GTK window (`--layout split`, `ui.layout = "split"`): the
  roster in a window of its own — groups that fold, rows with the face and the newest
  post, the search (Enter: the only one found, or a search of the server), a double
  click opens, "mark all read", the look (⚙), ≡ and the accounts at the bottom; the
  messages window — a tab per lane, thread, profile and private talk; over a lane the
  author of the post under the pointer (Follow, write privately, the profile); the
  input line at the bottom answering the thread in front, writing privately in a talk,
  taking Point commands on Enter. Closing the messages window keeps the roster; closing
  the roster closes fedtail.
- Qt, split layout: the author bar's Follow / Unfollow keeps one width — it no longer
  jumps as the post under the cursor changes.
- Both windows say "Getting the lanes from the server…" until the first round of
  polling is in — on a slow connection the empty lanes looked broken.
- Inside: the rest of the decisions moved out of the Qt window into `frontends/common/`
  — what a lane shows (the divider, the filters, conversations, where reading starts,
  what counts as read), the picture cache, the sidebar's numbers and folds, the split
  layout's input line and the roster's rows, Ctrl+F, the server's page and the probe's
  table, the profile editor's changes; the announcements bar and the Silence dialog get
  `fedtail.model` objects, not the server's JSON. The Qt window behaves as before.
- fedtail has an app id, `online.dmesg.fedtail` (from the project's website): the menu
  entry is now `online.dmesg.fedtail.desktop` (another profile's:
  `online.dmesg.fedtail.<profile>.desktop`), and both the Qt and the GTK window say they
  are it — on Wayland that is how the task bar finds the icon. Every start of a window
  checks the entry and the icon are there and point to this fedtail (a moved checkout, a
  new one-file build) and mends them; the old `fedtail.desktop` goes (only one fedtail
  made). With the deb package its own entry is the one. `ui.desktop_entry = false` —
  leave the menu alone.
- The GTK window (0.17's frame) no longer freezes at the start on a big lane (it
  built a card for every post stored — seconds per thousand, the desktop stuck under a
  frozen title bar): only a window of posts around where reading starts is built, in
  small batches between frames, more as the view nears an end, the far end let go past
  a few hundred; lanes not on screen catch up when shown. Outside GNOME it keeps the
  desktop's own frame (`ui.gtk_headerbar = auto | on | off`), and the freeze watchdog
  and stall meter of the debug log work for GTK too.

## 0.17.1 — 2026-10-21

- The split layout's input line says in words where a post goes and who will see it:
  "into the thread, a reply to andy · seen by: followers", "new post · seen by: all",
  "✉ privately to sn4il · seen by: only those mentioned". In a thread it answers the
  post you came for, else the thread's newest — not the last branch of the tree.
- A private message sent from a talk's tab shows in the talk at once (it opened a
  thread tab of its own and the talk waited for the next poll).
- A quick scroll reads what it went over: a post the screen passed whole while you
  scrolled by the wheel or the keys is read, without dwelling on each (a jump — the
  scroll bar dragged far, End — still counts nothing). The check looks at the cards on
  screen only, not at every card of the lane.
- Less CPU with the split layout open for long: the roster is worked out in the
  background (it read every lane on the window's thread, a third of a second each
  time), and the face over a lane finds the post under the pointer or the lowest whole
  one without measuring every card of the lane twice a second.

## 0.17.0 — 2026-10-21

- **A GTK 4 window, the frame of it** (`fedtail --ui gtk`, or `ui.frontend = "gtk"`;
  `ui.adwaita = auto | on | off` — libadwaita if installed, required, or never): login,
  the lanes in their groups with unread counts, posts as cards with what they answer,
  the content warning and attachments, seen posts marked read, "All read", "earlier",
  threads in tabs, ★ and ♻, every fedtail theme. The rest comes stage by stage
  (docs/en/dev/gtk.md); needs `python3-gi gir1.2-gtk-4.0`. Inside: the theme colours
  (`frontends/palette.py`) and post text for GTK labels (`frontends/pango.py`) are
  worked out without a toolkit, ready for Qt to share.
- The server's rate limit is kept to: fedtail reads its X-RateLimit headers, keeps
  quiet once fewer requests are left than two poll rounds and a reserve, until the
  server's window starts anew, and asks nothing while it is spent. One line in the
  status bar says until when — instead of a "429" for every lane, every round (as on
  GoToSocial with a few lists, the live stream waking the poller every few seconds).
- **The split layout** (`ui.layout = "split"`, for one run `fedtail --layout split`;
  `"qip"`, its first name, is still understood) — fedtail as a messenger of the 2000s,
  QIP, the Mail.ru Agent or Psi (docs/en/dev/layouts.md):
  - The **roster**, a narrow window of its own, and fedtail starts with it alone: who I
    am and what's new in Activity on top, a search line, then folding groups — the
    lanes, followed threads and private talks ("Threads", "Talks", the freshest
    `ui.roster_threads`), and "People": whom I follow who follows me back (asked once a
    day). A group says "(15)", or "(2/15)" when two of its items have something new.
    Each item has its count, a line of its newest post and a face. A double click (or
    Enter) opens it; hovering a person shows their card, as QIP did. At the bottom: the
    menu, the accounts, and ⚙ for how it looks — compact, without the header, the
    search or the buttons, only what's new, without groups, above other windows
    (`ui.roster_on_top`). Closing the roster closes fedtail (to the tray with
    `ui.close_to_tray`); the tray icon hides and brings back both windows.
  - The **messages window** is the main one, without the sidebar: every lane, thread,
    profile and talk opened is a tab of its own, in more rows when they don't fit; ×,
    the middle button or Esc close one, and with the last the window goes
    (`ui.split_tabs`: whether it keeps its tabs for next time). A person opens as a
    talk with only our private messages.
  - The **input line** is always under the posts, a bar that drags between them: in a
    thread it answers the thread (a private talk stays private), in a talk it writes to
    that person privately, in a lane it writes a new post; Reply on a card goes there
    too. Who sees it, a content warning, pictures, the language; it also runs the
    command line's commands (`ui.dock_commands`: "#a3f text", "! #a3f", "?" — Enter).
  - **Faces** (`ui.faces`): over a lane, in one line, the author of the post under the
    pointer (or the cursor, or the newest whole on screen) — name, address, whether we
    follow each other, Follow, Add to list, a private message, the profile; by the input
    line, whom I write to. The Agent's themes put them in a column on the right instead,
    theirs by the posts and mine by the input line. A grey silhouette stands in for a
    face not there yet.
  - **Pictures on buttons** of fedtail's own, drawn the theme's way
    (`ui.additional_icons = "layout" | "all" | "none"`, in the split layout by default):
    the input line's, the author's bar's, the roster's, a post's Reply, Favourite, Boost,
    Thread and Bookmark and who sees it. A flower for a person in the QIP themes, an "@"
    in the Agent's, a star in Psi's; the `psi` theme brings Psi+'s own pictures (the
    Crystal and Stellar iconsets, GPL).
- **The messenger themes**, made from the originals' screenshots, square or nearly
  square, glossy where they were: `qip-retro` (QIP under Windows XP: beige, white panes
  in grey-blue frames, XP tabs with an orange line), `qip-modern` (QIP Infium: pale blue,
  the posts on a white-to-blue diagonal), `mra`, `mra-blue`, `mra-green`, `mra-violet`
  (the Mail.ru Agent's skins), `psi` (Psi+ on KDE). They write a post as a message:
  "Name (15:25:43 23/06/2007)" over it, mine and the others' in colours of their own.
  New theme keys for any theme: `shape.card_header = "chat"`, `colors.chat_me` /
  `chat_them`, `words.chat` / `chat_date`; for the split layout `shape.faces`,
  `roster_rows`, `roster_face`, `tab_rows`, `icon_set`, `colors.view_end`, `window_end`,
  `button_end`, `header_end`, `tab_mark`, `words.roster_group` / `roster_group_quiet`.
  Their colours and pictures are fedtail's own, in the spirit, not anyone's skin.
- `fedtail --layout single|columns|split` and `--theme NAME`: the layout or the theme for
  one run, the config untouched; an account switched to from there gets them too.
- Less freezing: trying a theme no longer stops the window for seconds (the lanes out of
  sight let their cards go first), the split layout no longer lays the whole window out
  twice a second, and the roster fills in a batch of rows at a time.
- In the split layout Help (and the big Compose window) from the roster's menu brings
  the messages window up: they are panels of it, and stayed invisible while it was
  closed.
- `--update-config` moves an option that changed its name (`ui.button_icons` of the 0.17
  development builds is `ui.additional_icons`), and the start says what it is now
  instead of "unknown key".
- Less freezing after a poll: the lanes and their unread counts are worked out in the
  poll thread before the window hears of news, and unread counts are cached until a
  lane or a read mark changes — the sidebar asked every lane after every event, reading
  thousands of stored posts between two frames (250 ms to a second).
- `fedtail --layout single|columns|split` and `--theme NAME`: the layout or the theme for
  one run, the config untouched.
- Help gets a "Server and federation" part under its contents: About the server, What it
  can do (the probe) and Federation status open on its right side, as pages of the same
  panel — the settings-like window of Psi or QIP, only for what to read, not to set
  (settings stay a file).
- fedtail took GoToSocial 0.22 for Mastodon: its version says only "0.22.1+git-…".
  Now it reads the instance document's `source_url` and GoToSocial's own keys, and asks
  the server's nodeinfo when still unsure — so × in Activity hides here instead of
  asking the server, and the probe says right what GoToSocial can't. Translating is
  read from the newer instance document (Mastodon said "no" before when it could).
- Server info → What it can do: "Copy" (a Markdown table, for a bug report or a chat),
  "Save…" to a file, Ctrl+C copies the selected rows.
- ≡ → Server info has a "What it can do" tab: "Check" asks the server about two dozen
  features with harmless one-item GETs (a few seconds, in the background) and lists yes /
  no / closed to me / unclear, with the limits; the last check is kept. The answers also
  decide which buttons fedtail offers.
- Help: in the comparison tables the header row stays on top while the rows scroll under
  it, so a ✓ always says whose it is.
- Every built-in theme comes with its fonts (all SIL OFL 1.1, all with Cyrillic, nothing
  to install): PT Serif in `paper`, IBM Plex Mono in `terminal`, IBM Plex Sans in `nord`,
  Source Sans 3 and Source Code Pro in `night` and `solarized`, Open Sans in `point`,
  Arimo in `juick`, Comfortaa and Nunito in `pink`, PT Sans in `contrast`, Fira Mono in
  `bnw` where DejaVu is missing. `ui.fonts` chooses whose: the theme's (default), the
  system's, or your own (`ui.font`, `ui.mono_font` — any of these by name too).
- × on a row of Activity on GoToSocial: the server can't dismiss one notification (only
  clear them all), and fedtail used to ask it anyway — a 404 in the log, the row stayed,
  and "Clear" went missing until a restart. Now × hides the row here (and stays hidden
  after the next fetch); on Mastodon it goes from the server too. It never mutes
  anything: new ones of the kind come as before. The tooltip says which it is.
- Fonts of your own: `ui.fonts = "custom"` with `ui.font` (a list works: the first one
  there), `ui.mono_font` for #ids. Fonts needn't be installed: .ttf / .otf in
  `~/.config/fedtail/fonts/` are picked up at start, and a theme can bring its own
  (`[font] files`, next to its .toml).
- Muting a thread works on GoToSocial: the server can't, so fedtail mutes it itself — the
  thread's mentions are dropped as they come (replies there tag everyone in the thread by
  themselves), even replies under posts fedtail never saw, and what came before leaves
  the lanes. It used to say "Your server can't do that" and hide the item; now the item
  is always in the ⋯ menu, and on Mastodon it asks the server as well.
- Reply with quotes: ⋯ → "Reply with quote" puts the post (or what's selected in it) into
  the reply as a `> ` quote; a right click on selected text → "Quote in reply". With the
  reply already open the quote goes where the cursor is, so a long post can be answered
  sentence by sentence without copying. `post.quote_prefix`.
- Web: the ≡ menu (write, my profile, refresh, all read, help, keys, about) and a post's
  ⋯ menu (reply with quote, subscribe / leave / mute the thread, copy the link, delete my
  post); `q` replies with a quote. A reply shows the whole post it answers: select a piece,
  "❝ Quote in reply" puts it at the cursor. The picture viewer goes through the post's
  pictures with ← / → and the side buttons.
- Terminal interface: `p` shows the profile for real — the screen used to scroll its header
  away as the first post was highlighted, and what stayed looked like a lane. Lanes by
  keyboard: `[` / `]`, `1`…`9`, `h` into the lane list (`j` / `k` move there), `l` back;
  Tab now really goes between lanes and posts. "Activity" and "Follow requests" show
  their rows (they were empty: they aren't post lanes); `a` / `d` answer a request.
  Pictures drawn with half blocks: a post's first one small in the lane
  (`tui.pictures`, `tui.picture_rows`), `v` — all of them full screen, ← / →, `o` — the
  original in the browser. Needs Pillow (`python3-pil`).
- Unsubscribing from a thread mutes its mentions too (`subs.leave_mutes`, on): leaving
  used to stop "Subscriptions" only, while auto-tagged replies kept coming.

- The opossum holding its own tail is back: the app's icon (`ui.app_icon`) and the picture
  in About. It is a sticker from an official Telegram sticker pack.
- The config's reference comes in English too: `config.example.en.toml` lies next to
  `config.example.ru.toml` (the old `config.example.toml` goes). A new config is written in
  the desktop's language; `--update-config` and `--rebuild-config` keep the language your
  file is in.
- Help inside: ≡ → "Help" opens it as a panel over the lanes, like the compose panel —
  the contents on the left, search through it all, Back and Forward. Short pages, each
  ending in "In detail →" links into the full feature list and the settings reference,
  which come with it and work offline. In Russian and in English.
- ≡ → "What's this?": point the mouse at a button and get the longer story — what it
  does, which config key changes it, where the help says more. For the session from the
  menu, or from the start with `ui.whats_this`. Neither has a key: F1 is next to Esc.
  The hint is a window of its own, beside the cursor and never under it: a long Qt
  tooltip there was hidden and shown again round and round until the window froze.
- The docs come in Russian and English, `docs/ru/` and `docs/en/`: the feature list now says
  since which version each feature is there, and fedtail next to thirteen other clients is
  one matrix a chapter (`comparison.md`). All of it, the config reference and the shared
  pieces of the READMEs are built by `tools/docs_build.py`; a test keeps them in step.

- The database no longer grows for ever. Every `storage.gc_hours` (6) fedtail forgets posts
  nothing points at any more — no lane, followed thread, activity entry or reply draft;
  boosted and quoted posts and parents of kept ones up the thread stay, and so do your own
  posts and anything stored in the last `storage.grace_hours` (48). A forgotten post is
  fetched again when needed; short ids are kept for good. The file really shrinks
  (incremental vacuum; an older file is converted once, at the first start — it may take
  a moment). If it is still over `storage.max_mb` (1 GB), lanes get shorter until it fits
  and grow back later. New `[storage]` options; `storage gc:` lines in the log.
- Pictures that didn't come no longer stay blank until a restart. When the server answered
  with an error twice (busy, restarting, still fetching a remote post's media), fedtail
  asks again by itself in 1, 5 and 30 minutes for the cards still waiting, and a card
  that gave up gets the picture when it comes. The log now says the HTTP status
  ("HTTP 503") instead of just "HTTPError".
- The web interface, rebuilt: a "Write" button (and ✎ on a phone) opens a composer with a
  content warning, who sees it, the language and a character count; drafts are kept in
  the browser. Replies start with the right @names and never go wider than what they
  answer. Pictures in a grid with a viewer, video, gifs and audio; a picture that doesn't
  come says so, links to the original and is tried again later. Polls with bars and
  voting, link cards, quotes, custom emoji, a profile's header, fields with ✓ verified,
  follow / requested. "More" at the end of a lane loads older posts. The command line has
  a line of its own. Lanes slide in on a phone; light and dark follow the system.
- Inside: the terminal, the TUI and the web interface work on fedtail's own data model
  (`fedtail/model`, `fedtail/core/view.py`) instead of the server's JSON — stage 2 of
  docs/en/dev/protocols.md; so does the Qt window, all of it. The Mastodon API itself lives in
  `fedtail/protocols/mastodon/` behind a protocol interface (stage 3), and what the server
  can do is kept in one place (stage 4): a button the server refuses goes at once, and
  stays gone after a reconnect. Nothing changes in what they
  show, except that the web page and `fedtail post -v` say "followers" (`private` still
  works).

## 0.16.0 — 2026-10-19

- Faster reading deep into big lanes: stored posts are paged from where the last page
  ended instead of skipping the newer ones again each time, and text is pulled out of a
  post's HTML with patterns compiled once. Ctrl+F "in every lane" goes through lanes that
  share a source together, each post parsed and matched once — on 20 000 stored posts
  it takes 0.4 s instead of 0.9 s; "Deeper" and long lanes gain the same way.

- A click on the time slider of a video or an audio jumps right there; it used to move
  only one step towards the click, and only dragging the handle really seeked.

- Sending no longer gives up after 30 seconds on a slow server: it waits `post.send_timeout`
  (90 s). When the answer still doesn't come, fedtail looks among your latest posts first —
  the post was usually made, only the answer lost — and treats it as sent if it's there.
  If it can't tell, the message says "maybe sent: look before retrying" instead of a raw
  "Read timed out". Each post carries an Idempotency-Key: Mastodon gives back the post
  already made instead of a double when the same text is sent again.

- Ctrl+F "In every lane": a tick in the find bar searches everything stored in every lane
  at once; the counter says which lane the match is in, and the next match opens its lane
  and loads it down to the post. Ctrl+F pressed again in the find bar goes to the next
  match, as in a browser (Enter, ↓ and F3 still do too).

- The `point` theme closer to point.im: square avatars, the name bold in dark blue with
  @address · date under it, the post's #id under the text on the left with the number of
  replies (`#a3f | 4`), the buttons on the right, a hatched grey band behind the lane's
  and the new post's title, solid and clearer lines between posts, a dark "Create"
  button. New theme keys for any theme: `shape.avatar_shape` (circle,
  square, rounded), `shape.card_header = "stacked"`, `shape.short_id` (header, footer),
  `shape.actions_align` (left, right), `shape.rule` (solid, dashed), `shape.header_stripes`,
  `shape.header_bar` (a band above the title strip, point.im's dark top bar),
  `colors.primary` / `on_primary`, `colors.header`, `colors.header_bar`, `colors.name`.
- The lane's and the new post's title strip is tinted with the theme's accent in every
  theme (`colors.header` left at "auto"), with a 3 px band of the accent above it
  (`shape.header_bar`, 0 turns it off); bnw and contrast keep a white strip under the band.
  Lines between posts in "rule" style are solid by default (`terminal` keeps its dashes).
- "Add to list" for someone you don't follow: the lists are dead now, not just greyed —
  a click on them does nothing at all (it used to send a request the server refused and
  stall the window). While fedtail is still asking the server whether you follow them,
  the lists are dead too, with "Checking…" above them, instead of looking clickable.
- Video is decoded by the processor by default (`ui.video_decode = "software"`): on some
  cards Qt's hardware decoding fails ("CUDA_ERROR_INVALID_VALUE", "more than 32 decode
  surfaces") and the video stutters or stalls. `"hardware"` brings the old way back.

- The opossum is gone from the icon and About: it comes from an official Telegram sticker
  pack, and its artist says the rights are Telegram's, not theirs to give. The drawn
  thread bubble is the icon again (in the theme's colours with `ui.themed_icon`);
  `ui.app_icon` is gone with it.

- "Activity" counts as seen what came on screen, like the other lanes, checked when you
  scroll or come back to the window. It used to mark everything once, on opening — rows
  far off screen too — and a window in the background at that moment left the newest
  unread for good.
- The `debug` theme: for finding what's wrong, not for reading. Each state of a post in a
  loud frame of its own — unread, "on screen but not all of it yet" (not counted read
  yet), the j/k cursor, what Ctrl+F found, the post you came to — plus the keyboard focus
  and disabled buttons. `shape.debug = true` turns the same on in any theme of your own.

- "Copy handle": a button in a profile, "Copy handle @…" in a post's ⋯ menu (the author,
  and the booster of a boost) and on the "boosted by" line. Always the full `@user@server`
  — people of your own server come as a bare `user`, your server's name is added.

- ⋯ → "Call into the thread…": a reply to that post with only "@" in it and the people list
  open — pick who, add a word, send. They get a notification and open the thread at home;
  no links with service ids. The thread's others aren't mentioned; the call has its own
  draft. `post.invite = false` hides the item.

- ≡ → Debug → "Federation status": how your server is doing — what it runs, how many answers
  and how fast, polls and the live stream — and what keeps failing that isn't the client's
  doing: what the server can't do, who waits to go into a list, and every request that
  keeps getting 404/410/401/timeouts, on your server and on other servers, grouped (ids
  folded), counted, with when it last happened and what it most likely means. Live while
  open; "Copy" as text for an issue; "Count anew". Only what this run saw: nothing is asked
  of the network for it, no queries or tokens are kept.
- Federation status: who waits to go into a list is named (my server is asked who an id
  is when no post of theirs is here), linked to their profile in a tab, with why they
  wait — a follow request unanswered, not followed (refused or withdrawn), or followed and
  going in with the next refresh.

- A slow answer about direct conversations no longer fails the whole poll ("Read timed
  out" on screen, the lanes not fetched): it is only a nicety, skipped till next time.
- Someone waiting to go into a list is tried only once they're followed; while the follow
  request waits nothing is asked, and once it's refused or withdrawn they're let go. (A
  refused follow was retried with a 404 every ten minutes, for a month.)
- What the server hasn't got — blocked domains on GoToSocial, the notification policy —
  is asked once a run, not on every silence refresh. Muted and blocked lists no longer
  ask for an empty second page.
- A post's ⋯ menu is built when it opens, not with every card: two dozen actions and
  submenus per card were most of a lane's widgets and of its drawing time; what it shows
  (unread, subscribed, pinned) is how things are at that moment.
- The log's trend line gives the rate over the whole session beside start → now (and the
  last minutes apart): 245 → 763 MB over a night read "+1950/h", the rate of three minutes.

## 0.15.0 — 2026-10-19

- `feed.prefetch` is `"previews"` by default: new posts' previews, avatars and link
  pictures come ahead of time; the videos themselves and full originals only with
  `"all"` (it fetched every new post's video before).
- Logging in to a plain `http://` server is refused unless it is at home (localhost, a
  private address, `.local`/`.lan`): the token would travel in the clear.
- The web interface prints and opens a one-time link (good for 15 minutes) instead of one
  with its key; at most 32 connections, a silent client dropped after a minute; `#tag`
  links open the tag's page on your server.
- Leaving fedtail no longer throws "cannot schedule new futures" and "closed database"
  into the log: late jobs are turned away, running ones finish first.
- `state.db` is private (0600) like the token's file; on Windows the single-instance pipe
  needs the profile's key; no query string (search words, signed addresses) reaches the
  log.

- fedtail has a face: an opossum holding its own tail — the icon of the window, the tray,
  notifications and the menu entry (`--install-desktop`, the .deb, the Windows .exe), and
  the picture in About. `ui.app_icon = "bubble"` brings back the drawn thread bubble
  (in the theme's colours with `ui.themed_icon`).

- A boost no longer brings an old post into the feed again and again: a post comes into a
  lane once — as itself or with its first boost. A boost of a post the lane has had already,
  or of one read already (in a thread, in another lane), is not shown, not counted as
  unread and not notified about. `feed.repeat_boosts = true` shows every boost again, as
  other clients do. (The server drops a repeat only while the post is among the last
  few dozen of the feed.)

- The unread number on the icon (`ui.icon_count`) picks lanes the way notifications do:
  `"lists"` (all lists — it was accepted and counted nothing), `"list:Друзья"`, `"all"`,
  and the new `ui.icon_count_except` takes lanes away. The config's comments for both
  name every lane in the sidebar.

- Security: a post's link could wrap anything in `fedtail:resolve/…` — a local file (the
  token's `auth.json` too), a network share, `javascript:` — and a click on its text opened it
  when the server found nothing. Now that wrapper holds web addresses only, and nothing from
  a post or another server goes to the desktop but web, mail, XMPP, Gemini and magnet links:
  on Windows opening `file://host/share` alone hands the login's NTLM hash to that host.
  Profile, thread and account links from a post take an id, never a path.
- Security: someone else's words are shown as text, not markup — the content warning in an
  edited post's history, the alt text under a video and in picture tooltips, a link card's
  picture description, a cut name's tooltip, a link's hover address (it could show one
  address and lead to another). Desktop notifications too: a post saying `<a href=…>` in
  plain letters no longer becomes a link there; a name starting with `--` is a name.
- Links whose address has `&not=`, `&copy=`, `&para=`… in it are no longer garbled
  (`?a=1&not=2` became `?a=1¬=2`).
- The web interface: a POST with a negative Content-Length is refused instead of read to
  the end of the connection; a fediverse link it can't find opens in the browser only when
  it is a web address.
- Security: what other servers and posts point at — ActivityPub objects, nodeinfo,
  pictures, videos — is fetched from public addresses only (not this computer, the home
  network, a cloud's metadata service; your own server is exempt), each redirect checked
  again, and only so much: 2 MB of JSON, 20 MB a picture, 100 MB an original, 300 MB a
  video on disk. A server's nodeinfo is read only from that server.
- Security: logging out revokes the token on the server too (it used to stay good there);
  logging in anew revokes the old one.
- `D #id` asks first in the web interface (a "sure?" in the page) and in the terminal
  (Enter again within half a minute), as the window always did.
- The live stream goes through the same proxy as everything else (HTTPS_PROXY; a SOCKS
  proxy means polling only), only to your server's own site and only over TLS.
- Profile names start with a letter, a digit or `_`: `..` pointed outside the profiles.
  A broken `auth.json` or profile card means "log in", not a crash; the token's file is
  private even when a crash left a temp file behind.

- "Activity" follows `feed.order` like every other lane: with "oldest_first" the newest
  is at the bottom, it opens where the unseen begins (`feed.start_at`) and stays put when
  more comes (`feed.on_new`). It used to be newest-on-top whatever the config said.

- `feed.emoji = false`: no emoji in the feed at all — no server pictures (:blobcat:), no
  Unicode ones (🔥 🇬🇪 👨‍👩‍👧), no reactions line; a name made only of emoji shows the login.
  fedtail's own glyphs (⚠ ↔ ❯) stay.
- ≡ → "Try a theme", next to "Open themes folder": any theme at once, until restart — the
  sidebar and every card are drawn again in place, the reading place kept. `ui.theme` in
  the config stays what the next start brings.
- Lanes are named in the config as their titles say: `people` → `home`, `comments` →
  `replies`, `global` → `federated`, `mine` → `my_posts`, `favourites` → `my_likes`. The old
  names still work everywhere (config, command line, web API); the lane open, the columns
  and the choices over a lane that the window remembered move over by themselves. A lane's
  tooltip in the sidebar names its word. "Likes & boosts" is "Activity" now — it was always
  the follows and polls too, and its word was `activity` all along.
- `notify.lanes = ["all"]`: notifications about everything that arrives, in any lane; and
  `notify.except` — lanes never to notify about, whatever `notify.lanes` says (`"bots"`,
  `"federated"`, `"lists"`, `"list:News"`…).
- Why a notification didn't come is in the log at the normal level now: "not asked for"
  (notify.lanes / notify.except) or "that lane is on screen" (notify.when_focused).

## 0.14.0 — 2026-10-18

- Leak hunting for days-long runs. With every stats line a "trend" line: memory, Python
  objects, widgets, cards, pictures, threads, files — at start, now, per hour; a number that
  rose on each of the last `debug.leak_samples` checks (12: an hour), by more than noise,
  gets a "possible leak" warning (the first half hour doesn't count). In the debugging mode
  a census of Python objects by type and Qt widgets by class says what grew since the last
  check and since the start (`debug.object_census`). `debug.tracemalloc` traces every
  allocation from the start. The session ends with a summary line: hours, memory, peak,
  freezes, polls. Memory snapshots go next to the logs and leave with them.
- ≡ → Debugging: "What grows: stats and object census now", "Give free memory back to the
  system", "Memory tracing (tracemalloc)" on and off, "Memory snapshot" — who holds the
  most and what grew since the first snapshot, by line of code.
- TUI: new counts arriving before a lane's line was on screen no longer crash it (CI caught
  it now and then).
- A poll slower than `debug.slow_request_seconds` says where the time went: `poll #N took
  6.20 s (markers 5.80, home 0.30, …)`; the stats line has `core.max_poll_s` since the
  last one.
- The stats thread no longer walks Qt's widgets itself (from another thread that could
  crash a window kept open for days): the window counts them every 30 s and the stats
  line reads that.
- Scrolling up a big lane no longer jumps: while cards are built above the screen, the
  next step took the place from the scroll bar before it had caught up, so a card just
  built became "the post on top" and the reading place moved by thousands of pixels. The
  held anchor decides until it is let go (CI caught it, one run in two).
- ≡ → "Account and server" (was "Accounts") also holds "About the server…": one place for
  this account, its server and the other profiles.
- ≡ → "For the tender and sensitive": word filters, muted, blocked, blocked servers and
  filtered notifications in one submenu, each opening where it is; with `ui.arts_mode` on, a
  line on top says server filters don't apply there (mutes and blocks still do).
- The ≡ menu is shorter: no Write, Refresh and Search (they are on screen, and their keys
  stay), no My profile / Edit profile (My profile is under Accounts; the Edit button is on
  your profile page), no "Posts across the full width" — that is a button now, ↔ between ≡
  and ❯, a drawn ↔ (icon themes have no plain one).
- The sidebar's edge drags: a long name gets room. `ui.sidebar_width` (272) is the start;
  a dragged width is kept till the config's number changes. A long name is cut, not
  pushing the sidebar wider.
- ≡ ↔ ❯ at the top left are one size, icons from one set (or all glyphs), centred; ≡ no
  longer reserves room for a popup arrow that pushed its icon aside. ↔ and ❯ show when on.
- The main profile ★ is a mark, not a folder named "default": `~/.config/fedtail/main-profile`
  names the profile started without `--profile` (none: "default", as before). Accounts →
  "Make it the main one ★"; `--profiles` marks it with *.
- "Log in again" was dangerous: it threw the token away at once, and a cancelled login left
  the main profile logged out. Now, under "Account and server", with a question first: "Log in again…"
  keeps the old token until the new one is in and refuses another account; "Log out…"
  deletes the token, hands the main profile's ★ to another logged-in profile and switches
  the window there (none left: the login window).
- About links to the code on GitHub and to the author in the fediverse — that one opens
  in fedtail, with Follow. Which profile and account this is moved from About to the left
  of the status bar: "default: @me@server ★".

- Lanes side by side, in columns: ❯ right of the menu switches for now, `ui.layout` says how
  the window starts. A lane clicked on the left comes as one more column (or is scrolled
  to), ✕ takes one away, ‹ › move it; the set is remembered (`ui.columns` at first,
  `ui.column_width` each). The same lane widgets move over: place, filters and read marks
  as they were; browse lanes keep fetching while they stand in a column.
- `~~text~~` that came as it was typed (a Mastodon server knows no Markdown) is shown
  struck out, as the writer meant; not in links or code (`feed.text_markup`).
- All accounts in one window: "From another account" in a post's ⋯ menu — like, boost or
  reply as an account that didn't receive it; the post is looked up on that account's
  server by its address and the action goes from there (`ui.act_as`).
- "📄 Read it whole" in the ⋯ menu of a post from another server: the post as the author's
  server keeps it — an article whole, not a title and a link; an event with its time and
  place (asked without your token; `feed.long_form`).
- A profile says what the person's server runs, "🖥 GoToSocial 0.17.3", from its nodeinfo
  (asked without your token, kept a week per server; `feed.server_info`).
- `docs/FEATURES.md`: the boost carousel moves to "won't do", with the reasons.
- A post as a chain: a line of just `---` splits it into posts sent at once, each answering
  the one before (pictures and the poll with the first); the counter counts each part
  (`post.chain`).
- "👁 Preview" in the compose panel: the Markdown made into text (when the server takes
  it), the CW, who sees it, each part of a chain; Send or back to Edit from there
  (`post.preview`).
- A paragraph of nothing but hashtags (more than three) folds into the first three and
  "… +N", small, in a lane; whole but small in a thread (`feed.collapse_tags`).
- The server's own notices in Likes & boosts (Mastodon 4.3+): follows cut because a server
  was blocked — which, why, how many — and warnings from the moderators
  (`activity.server_notices`).
- All accounts in one window: the "→ @nick" mark of each account has a colour of its own,
  the same every time (`ui.account_colors`).
- A picture bigger than the server takes is made to fit before the upload (its pixel
  limit, then JPEG — PNG with transparency — under its size limit), instead of a refusal
  after it; your file stays as it is, gifs are never flattened (`post.resize_images`).
- An old post says so next to its date — "old, 45 days" — when it's older than
  `feed.old_days` (30): ones pulled from an outbox or an old thread aren't read as news.
- `fedtail open URL` opens a post or a profile in the running window (or starts it and
  opens it there); `--install-desktop` also makes fedtail the handler of `web+ap://` links.
- In the profile of someone you follow: "♻ hide their boosts" and "🌐 languages" (only their
  posts in these) — kept by the server, for every client (`feed.per_person_follow`).
- A moved account says so: "📦 Moved to @new" on the profile, with Open and Follow there
  (`feed.show_moved`).
- "Delete and redraft" in the ⋯ menu of a post of mine: deleted, and its text as typed,
  CW, visibility, language and what it answered open as a new draft; pictures go with the
  post on the server and are added again (`post.redraft`).
- Several hashtags as one lane: `#georgia #грузия -#politics` in the search (`+#tag` must
  have, `-#tag` without) opens one lane of them; "＋ to lanes" keeps it in the sidebar's new
  Tags group, browsed while open like Federated (right click: remove). Or in the config,
  `[[lanes.tag_groups]]` with name, any, all, none. Each tag is asked for on its own
  (GoToSocial reads one at a time) and put together by fedtail, each post once.

## 0.13.0 — 2026-10-18

**In short:** GoToSocial approvals of replies, likes and boosts; lists — who is in them,
your own order, author or booster, only people you follow; pictures and videos fetched
ahead to a disk cache with its own limits (1 GB pictures, 10 GB videos); a big lane lets go
of cards far behind and never builds them all at once (no more 6-second freezes and
gigabytes on a filter); freed memory goes back to the system; your own posts are always
read; the player goes between a post's videos; full-width posts, any post language,
a bigger compose panel, a boosts filter; errors in one line and once; `docs/CONFIG.md`
and a rewritten `docs/FEATURES.md`.

Everything in detail:

- Arts mode is called by its name: it is named after @arts, the founder of Point.im, and
  is not translated as «искусство» any more (config reference, docs).
- `docs/FEATURES.md`: each chapter is a table — feature, status, setting, API, other
  clients — with the details folded under it.
- `docs/CONFIG.md`: every option in tables by chapter, with its default — built from
  `config.example.toml` by `tools/config_doc.py` (a test keeps it in step).
  `docs/FEATURES.md` rewritten: every feature with its switch, API and the other clients,
  the plans and what won't be done, with reasons.
- Pictures of new posts are fetched to disk as soon as the posts come, by workers of their
  own: a lane opens with its pictures there, not loading for seconds from a slow server
  (`feed.prefetch`: "all" — the default, originals, videos and gifs too; "previews";
  "off").
- Videos, gifs and sounds have a disk cache of their own (`ui.video_disk_mb`, 10 GB): a
  video played once plays from disk the next time; with "all" they're fetched ahead, one
  at a time.
- The picture cache on disk keeps to `ui.image_disk_mb` (1000 MB): the ones not used the
  longest go, at start and along the way. It only grew before.
- Who is in a list: a server that answers "everyone at once" (limit=0) with nobody is asked
  again page by page; the log says how many came each way.
- Right click on a list in the sidebar: "Who is in it…" opens its people (the ones waiting
  to go in too), each with "Take out of the list"; "Move up" / "Move down" put the lists in
  your own order, kept by fedtail (servers have none) — new lists come at the end.
- The same error from every poll while a server is down is shown and logged once, again
  only when it changes or ten minutes later.
- A server behind a proxy that's down (a 502 from Cloudflare) showed the proxy's whole HTML
  page as the error; now "Bad Gateway — the server is down or not answering".
- "Add to list" for someone you don't follow: the lists are greyed out under "lists take
  only people you follow: follow first", with Follow right there (the server is asked when
  the menu opens, and the answer kept a few minutes).
- A right click on "♻ boosted by …": the booster's profile, or into a list.
- "♻ boosted by …" over a boost: the name opens the booster's profile.
- A boost's ⋯ menu says whom it puts in a list: "Author to a list (@…)" and "Booster to a
  list (@…)" (a relay bot, say), each its own submenu.
- A new list made from a post's menu with someone not followed stayed invisible until a
  restart (and a second try said it already exists): the refused add stopped the job
  before the lists were read again. The list now shows at once and the person waits to go
  in — the message says the server takes only people you follow.
- The short-buttons check measured every button on every resize of every card (a second's
  freeze when a lane opened); it measures once.
- Buttons under a post too wide for the card go short — icon (or glyph) and the count —
  instead of a label cut in half ("В избран…"); the full label stays in the tooltip.
- ≡ → "Posts across the full width": the column of posts takes the whole window (or back
  to `ui.max_width`), remembered for the next start.
- The language list of a post has "Another language…" at the bottom: any ISO 639 code (eo,
  es, cv, jbo, tok…), kept on the list after that; Toki Pona, Lojban and a few others
  get their names.
- The compose panel's size follows the window: `ui.compose_size` in % of it, and a ⤢
  button in the panel for normal / big (90 %), remembered.
- The filter next to Refresh can hide boosts too (for this run, like the rest of it).
- Switching the media filter (or "unread only") on a big lane froze the window for six
  seconds and took gigabytes: the lane decided the cards built reached both ends and built
  all of them. It now builds around the post on screen, as when it opens.
- A click on "older" at the very top ("nothing older") no longer jumps a few posts down:
  the button took the focus, and handed it to a card further down while it waited.
- My own posts are never unread, from whatever client: ones written in Tusky overnight came
  in as unread when they reached fedtail some other way than a lane (a catch-up after a
  restart, a thread). Ones stored before are put right on connect.
- A long lane lets go of the cards far behind the reading place (past 3 × build_at_once:
  back to that many behind and twice ahead; the post on top stays put). Reading a night's
  hundred posts kept every card built — over a megabyte each, pictures included — and took
  the client from 700 MB to 1.1 GB.
- A list add waiting for a follow to be confirmed, retried while the server was slow, showed
  "Read timed out" as an error; it now just waits for the next try.
- Approving: only the very request is answered — the same person, the same post, still
  waiting. It used to fall back to "something similar" and once approved a like for a
  reply. A request already answered elsewhere says so instead of an error; a miss logs what
  the server listed.
- Memory freed by fedtail goes back to the system every few minutes (glibc keeps it
  otherwise: a client open all night stayed at 1.3 GB holding almost nothing);
  `debug.trim_memory`. The stats show how much came back and open files by kind.
- Replies, likes and boosts waiting for my approval (GoToSocial interaction policies) come
  to Likes & boosts — "reply waiting for your approval" — with ✔ approve and ✘ reject
  right on the row; the server's request is answered and the notification goes. They came
  before only to clients that ask for every kind (`activity.approvals`).

## 0.12.0 — 2026-10-18

**In short:** tabs stop jumping (to the lanes, to the bots, from under the curtain); the
player goes between a post's gifs and videos; older posts of a profile from servers that
hide their outbox; `--update-config` puts new options where they belong; less memory for
pictures and fewer polls on a busy stream; old logs of the first versions cleaned up.

- Less memory and CPU for pictures: a feed picture is decoded at the size of its box
  (times the screen's pixel density), not at 1200 px — most of a lane's memory was
  pictures held at several times the pixels shown (`ui.image_decode = "box"`; "full" as
  before).
- The live stream wakes a poll at most every 10 s (`poll.stream_gap_seconds`): a busy server
  sends events many times a minute and each poll asks every lane. Refresh doesn't wait.
- The stats every 5 minutes count Python objects too (`py_objects`), to tell a leak.
- The log of the first versions (`fedtail.log`, `fedtail.log.1`…) now goes with the other
  old logs when a new version starts. Tabs coming to the front, the curtain lifting and
  Enter on the curtain are in the log.
- With every lane closed (Esc, the curtain), opening something whose tab was already open
  (my own profile from my name, a thread, a search) did nothing visible: the tab came to
  the front under the curtain. It now lifts the curtain.
- Several gifs or videos in a post: ‹ › at the top right of the player and the keys go
  between them without closing it (← → or the wheel for gifs; PgUp / PgDn for videos, where
  ← → seek), with "2 / 3" next to them and the keys in a faint line at the bottom.
- With every lane closed (the curtain), Enter in the sidebar search box opened the search
  and then the last lane on top of it: the box let its Enter go on to the window, where
  Enter on the curtain means "back to the lane". A tab opened from the curtain now shows.
- `--update-config`: a new option went under the next chapter's banner (inside the next
  section's comments) instead of at the end of its own section; and a file without blank
  lines between options stayed packed. Now options sit where they belong, a blank line
  between each.
- A search, thread or profile tab no longer jumps back to the lanes: when the sidebar was
  rebuilt (lists refreshed, say), choosing the lane again brought the lanes tab to the
  front. The lanes tab comes forward only when I choose a lane (a click, the sidebar
  keys, Alt+N, start-up). Enter in the search field stays in the search field.
- Older posts of a profile from a server that won't show its outbox to strangers
  (GoToSocial, Mastodon with authorized fetch): read through that server's public API
  instead, when it answers without a token.
- Those older posts show four at a time as my server fetches them (it takes seconds a
  post), with "n of total" on the button, instead of all at once a minute later.

## 0.11.0 — 2026-10-18

**In short:** no more freezes when a lane opens (cards are built around where you read,
the rest as you scroll); video, audio and gifs play in the window, with a download button;
who liked and boosted, quotes of your posts, muted threads, trends, suggestions, the
directory, server info; a media filter next to Refresh; older posts of a profile straight
from the author's server; lists right after a follow; times in Likes & boosts and the
follow date in your private note; logs in the profile's folder, much more detailed.
Video needs `python3-pyside6.qtmultimedia` and `python3-pyside6.qtmultimediawidgets`.

Everything in detail:

- Likes & boosts: each row says when (for a group, from when to when; the tooltip lists
  everyone with their time). A profile says "following since …" for people followed
  through fedtail — the server itself doesn't keep that date, so fedtail writes it as the
  last line of my private note on them, `[fedtail followed YYYY-MM-DD]`: seen on every
  device and in other clients, hidden in fedtail and kept when the note is edited, taken
  out on unfollow (`feed.follow_date_note`).
- The player has a ⤓ download button (key S), for gifs too; right click on a video or a
  gif in a post says "Download". Big files go to disk a piece at a time.
- A profile from another server: once my server has nothing older, "▼ further back —
  from their server" reads on in their own outbox, a page at a time (`feed.remote_profiles`).
- Putting someone just followed into a list: the server refuses until the follow is
  confirmed (a 404). They now go into the list in fedtail at once, and fedtail puts them
  into the server's list by itself on a later lists refresh (given up after 30 days).
- `docs/FEATURES.md`: what fedtail does and doesn't, next to other clients, with the config
  switch for each; linked from both READMEs.
- Terminal interface: a poll landing while a thread, a profile or the composer was open
  (right after sending a reply, say) failed and printed its traceback over the screen. The
  update now finds the lanes on the main screen, and no log lines go to the terminal while
  the interface owns it (they are in the log file).
- Logs live in the profile's data folder, `logs/` (≡ → Debugging → Open the log folder),
  not in `~/fedtail-logs` any more; `debug.log_dir` still sends them elsewhere. A new
  version deletes the old version's logs at its first start, and the old home folder ones.
- Read on scroll (`read.mark_read = "on_scroll"`) marks what you actually scrolled through:
  a post that was on screen and that you went on past counts as read even if it never
  stood all on screen at a pause; scrolling a window without focus with the wheel (KDE
  does that) counts too; and pictures still arriving no longer hold the marks back.
- `ui.arts_mode` (on by default): every post as its author made it — content warnings
  open, sensitive pictures uncovered, server filters neither hide nor fold posts, no
  "Report" item. Your own mutes and blocks keep working; what the server itself cuts off
  never reaches a client. `false` brings back the separate switches.
- Pictures: originals (a single picture made sharp, the viewer, saving) have their own
  workers and no longer hold up the previews; a preview that hasn't come in 12 s is asked
  again 1.5 s later with a minute of patience (a server fetching it from elsewhere usually
  has it by then — before, all workers sat 30 s on such pictures and the rest waited);
  pictures are decoded straight at the size they're shown (a big JPEG is read at a fraction
  of its size), which costs less time and memory; a broken picture is retried after a
  minute, not five.
- A like, a boost or an edit redraws only the cards of that post. Every card in every lane
  used to be fetched from the database again — over a second of frozen window with a few
  hundred cards open.
- `ui.unload_hidden_minutes` (10): a lane not opened that long lets its cards go; opened
  again, it's drawn anew at the first unread. A client kept open for days held over a
  gigabyte in cards and their pictures. The lane in front is never unloaded; 0 keeps all.
- A funnel next to Refresh in lanes, profiles and tags: show only posts with pictures,
  gifs, video, audio or plain text; for this run only.
- "To new" with nothing unread scrolls to the newest end instead of going grey.
- Video, gifv and audio in the window (`ui.video_player`, QtMultimedia): a video plays over
  the window (Space, ← →, M, O for the browser, Esc); gifvs loop in their cards, muted,
  only while on screen and at most three at once (`ui.gifv`); audio gets a player in its
  card. Without QtMultimedia, or with `"browser"`, they open in the browser as before.
- Around posts and people, where the server can (a feature it hasn't got disappears after
  its first "no"): who liked and who boosted a post (also the rest from the post's own
  server; a right click on ★ or ♻), mute a thread, who quoted my post and taking my post
  out of a quote; on profiles — remove a follower, feature someone, people in common; a
  tag on my profile; ≡ → Find people (server suggestions, profile directory, trends) and
  About the server (rules, description, privacy); Activity — dismiss one, clear all;
  emoji reactions shown on posts from servers that have them; reactions to announcements.
- `post.default_visibility = "server"`: what you set on the server's web side.
- Direct messages read here are read on the server too (Mastodon conversations).
- A right click on a post's text opens the post's menu.
- Read by hand, one post at a time: "Mark read" and "Read up to here" (this one and
  everything older) in every post's menu; with `read.mark_read = "manual"` the lane waits
  exactly where you stopped. `read.read_button` puts a ✓ under each unread post.
- A bookmark button under every post (`ui.bookmark_button`; it was only in the ⋯ menu).
- Opening a lane no longer builds a card for every post in it: only those around the place
  reading starts at (`feed.build_at_once`, 40), the rest a few at a time as you scroll near
  an edge. Cards built above the screen are held in place by the same anchor that keeps
  your place when new posts come, so nothing jumps; finding (Ctrl+F), "to the first
  unread" and "all read" still cover the whole lane. `0` builds everything at once.
- Lanes with many posts under content warnings opened in seconds instead of tens of
  seconds: every such card made, and threw away, a native window of its own while it was
  built (the log showed a 16 s freeze for a list of 300 posts). Word-wrapped text also no
  longer lays itself out twice for every resize.
- Threads from other servers come whole faster: where the post's server keeps a list of
  the whole conversation (its "context", Mastodon 4.5 and others), it is read in one go
  instead of walking replies of replies; the missing posts are fetched four at a time.
- Someone from another server with no pins known here: their pins as their own server
  lists them (`feed.remote_profiles`).
- Honest counters (`feed.honest_counters`): when the author's server won't tell a
  stranger, the numbers are asked as one of your other accounts — on the author's server
  if you have one there, or on another server that already has the post
  (`feed.counters_via_accounts`, on). Each token goes only to its own server.
- `activity.types = ["all"]`: every kind of activity, now and those added later.
- The config reference reads easier: a blank line between options, and every launch key
  (`--profile`, `--ui`, `--debug`, `--bug-report`…) listed at the top of the file.
  `--rebuild-config` lays your file out the new way, with your values kept.
- The log tells where a freeze is: any freeze of the window over `debug.stall_ms` (250 ms)
  gets a line with how long it was and what the window was busy with — an event, a
  lane being drawn, a picture coming in, or Qt itself laying out and painting — with the
  stack. Every picture gets its queue, download and decode time; the stats line counts
  freezes (`freezes.*`) and pictures (`img.*`).

## 0.10.0 — 2026-10-17

- The whole interface in a terminal: `fedtail --ui tui` (or `ui.frontend = "tui"`) — lanes,
  posts with what they answer, threads as trees, profiles, the command line; keys as in the
  window (`j` / `k`, `Enter`, `r`, `f`, `b`, `m`, `n`, `p`, `x`, `Esc`, `q`); log in from it too.
  Needs Textual (`python3-textual`, or `pip install fedtail[tui]`). New `[tui]`: `theme`,
  `lanes_width`, `show_context`.
- fedtail in a browser: `fedtail --ui web` (or `ui.frontend = "web"`) — lanes, threads,
  profiles, writing, the command line, live updates, keys as in the window; standard library
  only. A link with a key (kept in the profile, `web.key`) lets you in; the page loads scripts
  from fedtail only, server HTML is cleaned before it gets there. New `[web]`: `host`, `port`,
  `open_browser`.
- A Debian package with every release: `fedtail_<version>_all.deb` — `sudo apt install ./…`
  brings Qt and requests from Debian and puts fedtail in the menu (`packaging/deb.py`).

## 0.9.0 — 2026-10-17

- In the terminal: `fedtail lanes`, `fedtail show LANE`, `fedtail tail [LANE…]`,
  `fedtail post [--reply ALIAS] TEXT|-`, `fedtail read LANE` — the same profile, database and
  read marks as the window, no Qt needed. New config chapter `[cli]`: `enabled`, `color`,
  `max_lines`, `tail_lanes`.
- Server announcements: a strip above the lanes, one at a time, until "Got it" (dismissed on
  the server, so for other apps too). `ui.announcements = "off"` hides them.
- Filtered notifications (Mastodon 4.3+): ≡ → Filtered notifications… — the senders held back
  (let through, dismiss, open the profile) and the policy for each kind of sender;
  `notify.filtered` = `"remind"` (also a line at start when someone waits), `"menu"`, `"off"`.
- A profile shows the person's featured tags and the people they recommend
  (`feed.profile_featured`).
- `ui.media_grid = "square"`: several pictures as even squares, cut around the author's
  focus point (the default, `"natural"`, keeps each whole). Your own pictures get one too:
  double-click a picture in a new post, click where the main thing is (`post.focus_point`).
- Accessibility: alt text as a caption under pictures (`ui.alt_text = "caption"`), a question
  before sending a picture without one (`post.alt_reminder`), names for screen readers on the
  post buttons, avatars and pictures.
- `:bl` in a post offers the server's custom emoji (`post.complete_emoji`).
- Live stream: the server's WebSocket stream wakes the poll the moment something arrives
  instead of up to 90 s later (`poll.stream = "auto"`; `"off"` — polling only). No new
  dependency; a dropped stream reconnects and loses nothing.

## 0.8.0 — 2026-10-17

- "My likes" lane: the posts you liked (`"favourites"` in `lanes.enabled`; off by default).
- The bell on a profile of someone you follow: each of their new posts comes as a
  notification (shown in Likes & boosts when `activity.types` includes `"status"`).
- Scheduled posts: "⏰ Later" in the post panel sends it at a set time — the server keeps it,
  fedtail needn't be running; ≡ → Scheduled posts lists what's waiting, with cancel.
  `post.schedule = false` hides both.
- Who may reply to, boost and like your new posts, on GoToSocial: `post.who_can_reply`,
  `who_can_boost`, `who_can_like` — everyone, followers, those you follow, the mentioned, or
  just you; left empty, the account's settings decide. Other servers aren't sent it.
- Block a whole server from a post's ⋯ menu: nobody from there in any lane; ≡ → Silence →
  Servers lists them, with unblock.
- A private note on someone ("Note…" on their profile): only you see it, it's kept on your
  server and shows under their card.
- Quote a post (Mastodon 4.5+): "Quote" in the ⋯ menu of a post its author lets quote ("the
  author approves" when they decide by hand); the post panel shows what you quote.
  `post.quote_policy` says who may quote your new posts (everyone, followers, nobody, or as
  set on the server); `post.quote_action = false` drops the menu item.
- "Translate" in the ⋯ menu of a post in another language, when your server translates
  (Mastodon with DeepL or LibreTranslate): the translation shows in the card, with
  "original" to go back. `feed.translate = false` drops the menu item.
- Keys in lanes and threads: j / k walk the posts (the current one framed), r replies, f
  likes, b boosts, m bookmarks, o or Enter opens the thread. `ui.post_keys = false` turns the
  letters off.
- Report a post to your server's moderators from its ⋯ menu: what kind, what's wrong, and
  for someone from another server whether their moderators hear too (without your name;
  `post.report_forward` sets that tick's default).
- Pinned posts come first on a profile, marked 📌 (`feed.profile_pinned`); your own public
  posts can be pinned and unpinned from their ⋯ menu.
- Pictures the author marked sensitive (without a content warning) stay covered until
  clicked — not even downloaded before that (`feed.sensitive_media = "show"` to see them at
  once). Your own pictures can be marked so: "🔞 Sensitive" in the post panel.
- Polls in the post panel: "📊 Poll" — up to as many choices as the server allows, how long
  it runs, one choice or several; a draft keeps it. A post has either pictures or a poll.
- "Direct" lane: private messages to you (posts only the mentioned can see), in Personal and
  notified about by default; they no longer double up in Replies to me and Mentions
  (`lanes.direct_apart = false` to keep them there too). A config written earlier lists its
  lanes itself: add `"direct"` to `lanes.enabled` (and `notify.lanes`) to get it.
- Followers and follows of someone from another server: your server knows only part of
  them; the end of such a list offers "more — from their server", read there (ActivityPub,
  without your token) and found through yours, with the total their server reports.
  `feed.remote_people = false` hides that button.
- A profile of someone from another server that yours knows little about fills in: fedtail
  reads their newest public posts from their own server's outbox (ActivityPub, without your
  token) and has your server fetch them, so they are ordinary posts — answerable, likeable;
  the header says how many came and from where. `feed.remote_profiles`, `feed.remote_posts`.
- Mastodon 4.5+ fetches a thread's missing replies itself and says so
  (`Mastodon-Async-Refresh`): fedtail waits for it and the open thread grows when the server
  is done — alongside its own asking of the author's server (`feed.complete_threads`).
- The read position is shared with your other clients (Mastodon markers, also in GoToSocial
  and Akkoma): Home or mentions read up to some post on the phone are read here too, and how
  far you've read here — everything from the oldest on — goes to the server for them.
  `read.sync_markers = false` keeps reading marks here only.
- @names complete while you write: the people seen most in the lanes first, then those the
  server finds (a moment later, without fetching from other servers); the list shows the
  name next to the address. `post.complete_mentions` and `post.complete_tags` turn either off.
- Quote posts (Mastodon 4.5+, Akkoma, Misskey, Fedibird): the quoted post framed inside the
  quoting one, a click opens its thread; a quote that can't be shown says why (awaiting
  approval, withdrawn, deleted, its author muted or blocked — with "open anyway"); the
  "RE: link" line servers add for older clients is gone. `feed.quotes = "card"`, `"link"`
  (one line) or `"off"`.
- Servers' own emoji (`:blobcat:`) are pictures now — in posts, content warnings, names and
  "boosted by"; the ones not downloaded yet come in by themselves. `feed.custom_emoji =
  false` keeps them as text.
- Link cards: a post that links to a page shows the page's card — site, title, a line or
  two of description, its picture — as the server collected it; a click opens the link.
  `feed.link_cards = "full"`, `"text"` (no picture, no description) or `"off"`.
## 0.7.0 — 2026-10-17

- In the debugging mode the status bar's right end says how the window is drawn: theme, Qt
  style, font, platform, scale, one-file build or source. The log adds the window's size,
  the least it needs and the widest widgets.
- The one-file build in KDE uses Plasma's default font (Noto Sans 10) when `kdeglobals` names
  none — KDE writes it there only once it's been changed — instead of Qt's bare "Sans Serif 9".
- The Linux one-file build brings all of Qt's platform plugins, Wayland's included: without
  them Plasma on Wayland ran it through XWayland, unscaled — tiny letters and a window of
  the wrong size.
- Links, the config, folders and notifications from the one-file build open with the
  system's programs in the system's environment (they were handed the build's own Qt
  libraries, so KDE asked every time what to open the config with).
- Hashtags complete while you write: `#ge` offers the tags already in use — the ones you
  follow first, then the most used in the posts fedtail has seen (`#georgia`,
  `#GeorgiaNews`…); ↑ ↓ and Enter or Tab pick one.
- Pictures stuck in "loading": with avatars and pictures asked for all the time, newest
  first, an older request could wait behind them forever — now one that has waited 6 s
  goes next, and there are six downloads at a time, not four. A preview that gave up is
  asked again as soon as its original comes (opened in the viewer), so closing the viewer
  shows it in the lane too.
- The Linux one-file build uses the system's fontconfig and freetype instead of the build
  machine's older ones, which couldn't read a newer system's font setup — every font fell
  apart. In KDE it takes the colour scheme, the font and the icon theme from `kdeglobals`
  (its Qt can't load KDE's own integration), instead of plain washed-out grey.
- The one-file build keeps its window size and place apart from the one run from the
  source: they may scale differently, and one stretched the other's window.
- The log's first lines say more about the display: Qt platform, style, font, screen scale
  and DPI, one-file build or not.

## 0.6.1 — 2026-10-17

- The config is in chapters now — look & window, reading, lanes, posts, notifications… with
  a list of them at the top and sub-headings inside `[ui]` — and every option is written with
  its default value (not commented out), so an editor colours it. A value written there stays
  yours even when a later default changes; comment it out to follow the program.
  `--rebuild-config` lays an existing config out anew in the chapters, keeping your values
  (a `.bak` keeps the old file).
- The detailed log (debugging mode) is on only in development versions from git now, not in
  releases or the one-file builds; `debug.mode = "on"` or `--debug` turns it on there.
- README: a download line at the top and a table of contents.

## 0.6.0 — 2026-10-16

- Somebody's boost of a post by a person you put in a list stays out of Home (and the other
  lanes in `lists.hide_in`) too, not only that person's own posts and boosts.
- Theme `bnw` — bnw.im: a black frame, grey posts on white, everything monospace, bright
  green buttons. Themes may now colour the left panel apart from the posts
  (`sidebar_text`, `sidebar_muted`) and give the post panel and dialogs their own background
  (`panel`); left at "auto" they follow `text`, `muted` and `window` as before.
- A lane opens at once on a click: first the switch, with "loading…" over the lane, then the
  drawing (a lane of a few hundred cards takes a moment); the same over All | Posts | New.
- Quit (from the tray or the menu) quits at once: the process no longer lingers for minutes
  after the window is gone, waiting for downloads nobody needs any more (a picture's
  original may take two minutes). The log says which were left behind.
- Notifications about one list, by its title: `notify.lanes = [..., "list:Друзья"]` —
  not all lists at once (`"lists"`), which with bots in them would never stop. The log
  says which new posts got no notification because their lane isn't in `notify.lanes`.
- A picture, avatar or profile banner that doesn't come within 30 s (a server still fetching
  it from elsewhere) is asked for once more a few seconds later, with more patience, instead
  of staying grey until a restart. A request with no answer for three minutes is asked again.
- Opening a thread no longer makes the window wider: a long title or note above a lane, thread
  or account ends in "…" and shows the whole text in its tooltip.
- Short texts (conversation lines, notifications) no longer glue words across a quote or a
  list item: "@annaquote" is "@anna quote" again.
- Feed | Conversations is offered only where it changes something — Replies to me, Mentions,
  Subscriptions (many replies to the same threads); in Home nearly every post is a
  conversation of its own and both views looked the same. The tooltip says what it does.
- Switching All | Posts | New or Feed | Conversations: the pressed button turns at once and the
  lane is redrawn after it, under a wait cursor and in one paint (it took over a second with
  both buttons lit). The choices start fresh every run — All and Feed, or what
  `lanes.posts_only` says — unless `feed.remember_choices = true`.
- The post window is a panel inside the main window now (`ui.compose = "inline"`): KDE keeps a
  keyboard layout per window, so a new window could come up in another language mid-thought.
  It sits in the middle of the window; what the post is (who sees it, language, pictures,
  warning) is one row and what to do with it (Close, Discard, Send) another, so nothing is
  cut off in a narrow window. One panel at a time (opening another keeps the first as a
  draft), ✕ or Esc closes it, pictures dropped on the window go into it. `"window"` brings the separate window back.
- A tidier lane header: what to show is one control — All | Posts | New — and how to show it
  another — Feed | Conversations (each with a tooltip saying what it does); "↓ To new" no
  longer looks like a drop-down; buttons with nothing to do grey out instead of vanishing,
  so the others stay where they were. "Posts only" and "New" are one choice now.
- Pictures come quicker: a single big picture shows its preview at once and the full file
  replaces it when it arrives (it used to wait for the full file); the picture asked for
  last loads first, so the one on screen doesn't queue behind everything scrolled past; the
  log says when a picture waited for a worker.
## 0.5.0 — 2026-10-16

- One file, no installing: every release has `fedtail-X.Y.Z-linux-x86_64` (built on Debian 12)
  and `fedtail-X.Y.Z-windows.exe` with Python and Qt inside; `--install-desktop` works from
  them; `packaging/build.py` builds one locally. Running from the source stays as it was.
- "Unread" over a lane: only what was unread when you opened it, plus what arrives. Reading
  doesn't make posts vanish under your eyes — they grey out and stay until you leave the
  lane; the next time it opens without them. Remembered per lane.
- A video a server calls a picture (an mp4 as "image") shows as a video, and a video whose
  still frame won't load says "▶ video — click to open in the browser" instead of "picture
  didn't load"; still frames of videos get a ▶ on them.

## 0.4.0 — 2026-10-16

The public beta.

- Ready to be shown: CONTRIBUTING.md, SECURITY.md (what fedtail promises about the token,
  other servers, HTML and logs), issue templates that ask for the log, a pull request
  checklist, package metadata; CI checks that `pip install` gives a working `fedtail`
  command. The README says what fedtail is now, with a screenshot.

- Windows: a zip with `fedtail.exe` in every release (built by CI with PyInstaller, no Python
  needed); config in `%APPDATA%\fedtail`, data in `%LOCALAPPDATA%\fedtail`; one window per
  profile through a named pipe; `--install-desktop` makes a Start menu shortcut; the tests
  run on Windows too.

## 0.3.0 — 2026-10-16

- A profile's card no longer looks like one more post: a tinted block with an accent edge,
  the header picture as a banner, the name in large type, and a "Posts" heading under it.
- The debugging mode can be turned off: `debug.mode` = `auto` (on before 1.0 and in
  development builds, off in releases), `on` or `off`. Off: warnings and errors only, a few
  MB in the profile's data folder, no stats, no freeze watchdog; crash traces stay.
  `--debug` turns it on for one run.
- Logs where you can find them: `~/fedtail-logs/<profile>/`, a new file at every start and
  every hour (`2026-10-16_15-04-12.log`), `latest.log` pointing at the current one, the
  folder kept under `debug.keep_mb` (500 MB) — the oldest go by themselves. `debug.log_dir`
  moves them ("" — back into the data folder). The log also tells what you did: lanes and
  tabs opened, post actions by id, what was sent (its length, not its text), how long lanes
  took to draw, slow window events. `--bug-report` takes the last two days.
- All accounts in one window (≡ → Accounts → "All accounts in one window", or `ui.merge`):
  lanes of the same name merge, the other accounts' lists are lanes of their own, a post
  another account received is marked "→ @handle" and a reply, like or boost on it goes from
  that account. A profile already open in its own window stays there.
- At start no lane is open (the curtain, with the counts on the left; Enter opens the last
  one): starting fedtail no longer reads anything for you. `ui.start_lane`: `none`, `last`
  (the old way) or a lane's name.
- The picture viewer no longer says "loading…" forever: it shows the feed's smaller copy at
  once while the original loads, and when the original won't show it says why — a format
  Qt can't read (webp/avif without `qt6-image-formats-plugins`; Save still works) or the
  server didn't answer (R tries again). An original opened in the viewer is waited for up to
  two minutes (a server may be fetching it from the author's server just then).
- A thread is the same whichever post it's opened from: a server's context of a post holds
  only its own branch, so the tree is now read from the top post.
- Threads with holes fill themselves: on opening, fedtail reads the list of replies the
  post's own server publishes and asks your server to fetch the ones it never got; the
  thread grows a moment later, the new replies answerable like any other
  (`feed.complete_threads`; requests to other servers go without your token).
- "N new" over a lane could stay after everything was read (posts of someone just put in
  a list stayed drawn in Home while the counts already left them out): lanes redraw when
  lists change, and the pill checks the read marks themselves before it says anything.
- Accounts: right-click your avatar (or ≡ → Accounts) for the list of profiles, each named
  "@you@server"; pick one and its window opens with its own theme and config, this one closes
  (`ui.switch_closes`). "Add an account…" makes a new profile and opens the login window.
  `--profiles` lists them in the terminal. A profile keeps a small `profile.json` (who and
  which server, never the token) so the list knows names without logging in. Only real
  profiles are listed (a config.toml, a login or a database), not the shared themes folder.
- Someone you put in a list leaves the general lanes — Home, Bots, Federated, Local — and
  is read in their list, so subscriptions don't clutter the feed. `lists.hide_members`:
  `all` (default), `exclusive` (only lists marked exclusive, the old way) or `off`;
  `lists.hide_in` — which lanes. Replaces `lists.exclusive_hides`.
- A profile's buttons wrap onto the next line when the window is narrow instead of being
  squeezed until their words are cut.
- The language of a post: a list in the post window (each language by its own name), the
  default in `post.language` (`""` — as in the account's settings), the list in
  `post.languages`; drafts keep it.
- The image viewer has half-transparent buttons in the top right corner: Save, open in the
  browser, close.
- A post's `#abc` is a link: a click puts it at the start of the command line (replacing the
  number already there), ready for the text; the command line takes the whole width until
  there's a hint to show.
- Polls: the options right on the card (one or several, as the poll allows) and a Vote
  button; the results — bars, percentages, your choice ticked, the leader in bold — once
  you voted, when it's over, on your own poll, or by "Results"; how many voted, until when,
  "refresh" for fresh counts.
- `--update-config` also refreshes the explanations of options already in your file (the
  themes and choices of this version) and drops commented-out options that no longer exist;
  your values and your own notes stay.
- `--install-desktop` writes the icon's full path into the menu entry: Plasma takes a
  window's icon from its entry, and a bare name in a freshly filled icon theme often came
  out as a blank page on the task bar and in the title bar. A profile's window now names
  its own entry (`fedtail-<profile>`), not the default one.
- Sidebar sections fold: a click on "Lists" (or any section title) hides its lanes and
  shows their unread as one number next to the title; remembered across restarts.
- The unread count on the icon: drawn into the tray icon and shown on the task bar button
  (the LauncherEntry signal KDE Plasma listens to; needs the menu entry from
  `--install-desktop` and QtDBus — Debian: `python3-pyside6.qtdbus`). Which lanes count:
  `ui.icon_count` (Replies to me, Mentions, Subscriptions, Follow requests; `[]` — none).
- Network failures in the log and the terminal take one line instead of a page of
  traceback (the request itself is logged with its timing); pictures give up after 30 s
  of silence instead of 60, so a server stuck on a remote original doesn't stall the rest;
  the follow-requests tab is no longer rebuilt on every poll; a picture that just failed
  isn't asked for again for 5 minutes (and is logged once, not twice).
- Post HTML goes through an allow-list: text formatting, lists, quotes, code and links
  stay; scripts, styles, frames, pictures by path, headings, fonts and tables don't (headings
  and boxes become paragraphs). Links only to the web (and mail, xmpp, gemini, magnet) or
  inside fedtail to a profile, tag or thread — a post can't carry a link that deletes,
  boosts or follows on your behalf. There never was a browser engine here to run scripts.
- An open thread takes new replies in by itself as the poll brings them (and F5 reloads
  it as before).
- A thread you don't follow but whose replies still come says why: "not followed, but
  replies by @a, @b show in Home" — the server puts into Home replies between people you
  follow; following the thread brings everyone's.
- A command line like on Point at the bottom (`Ctrl+L`): `#a3f` opens, `#a3f text` replies,
  `#a3f/2 text` answers comment /2, `S`/`U #a3f` (un)subscribes to the thread, `S`/`U @user`
  (un)follows, `! #a3f` boosts, `~ #a3f` bookmarks, `D #a3f` deletes, `@user` opens the
  profile, `@user text` writes directly, plain text posts, `?` lists it all; while you type
  it says what Enter will do; ↑ ↓ bring earlier commands back (`ui.command_line`,
  `post.plain_posts`).
- Conversations view: a button over a lane shows each conversation once — where it started,
  how many messages, how many new, who wrote last; seeing the card marks them read.
- Edit your posts: "Edit" in the ⋯ menu opens the composer with the text as you typed it
  (Markdown included); text and warning change, pictures and visibility stay. Edited posts
  say "edited", a click shows every version.
- Silence: mute or block from a post's ⋯ menu or the profile (their posts vanish from every
  lane at once); word filters kept on the server (≡ → Silence…: fold or hide, where);
  a post folded by a filter says which; muted/blocked lists with undo.
- The last `Esc` closes every lane behind a curtain instead of hiding the window: the
  sidebar with its counts stays, nothing is marked read, new posts pile up ("Piling up:
  Replies to me — 3, Home — 12"); a lane click or Enter opens again. `ui.esc` (was
  `ui.esc_hides`; an old `esc_hides = false` still means `off`): `curtain`, `tray` (the old
  way) or `off`.
- Bookmarks, like on Point: "Bookmark" in a post's ⋯ menu, a Bookmarks lane (the server's
  bookmarks; a post bookmarked here shows up at once).
- Notifications: no longer all silent while the window is active — only the lane on screen
  stays quiet; every decision and notify-send's answer go to the log; a missing notify-send
  is said out loud (with the package to install); Debugging → Send a test notification.

## 0.2.0 — 2026-10-16

- Themes `pink`, `nord` and `solarized`.
- Diagnostics on by default until 1.0: a rotating log with every request and its timing,
  polls, errors with tracebacks and stats (memory, CPU, threads, caches, widgets) every few
  minutes; crash.log with all thread stacks on a fatal crash; stacks on demand
  (`kill -USR1`, the menu) and by themselves when the window freezes; Qt's own messages
  go to the log, not the terminal; `--bug-report` packs it all (no token, no database).
- Sidebar in sections: Timelines from the widest down (Federated, Home, Local, Bots), Personal
  (My posts, Mentions, Replies to me, Subscriptions, Likes & boosts, Follow requests), Lists at
  the bottom; every lane explains itself on hover. "People" is now "Home" and opens first;
  "Activity" is "Likes & boosts". New: Federated — the whole fediverse as your server
  knows it; Local and Federated are fetched only while open, without unread counts.
- Search (`Ctrl+K`, the box under Write): people by name, @user@server or link, tags, posts;
  Follow and Follow tag right in the results; followed tags with an empty query; a tag tab
  has Follow tag; a profile opens whom they follow / their followers, each with Follow.
- New icon: a talk bubble with a curled tail and a thread inside; drawn in the current
  theme's colours for the window, tray and notifications (`[icon]` in theme files, "auto"
  follows the accent; `ui.themed_icon`).
- Decoded pictures are kept within `ui.image_cache_mb` (128 MB), least recently used out
  first — the first bug report showed 800 MB after a few minutes with a cache bounded only by
  count.
- Links stay inside: @mentions → profile tab, #hashtags → tag timeline, fediverse links →
  looked up through your server; profiles get an info card with Follow, Mention, Add to
  list; clicking the name in its own profile tab goes back to the card.
- Docs: ARCHITECTURE.md (the whole system for the next developer, human or AI),
  DEBUGGING.md (logs and bug reports), AGENTS.md (rules on one page).
- Save pictures: `S` in the viewer or a right click on a picture; to the desktop's Downloads
  folder (`ui.save_dir`), under the file's own name, never overwriting.
- Fixed: "Failed to disconnect" warning on every card rebuild.
- Notifications per lane with "Open" to the thread; privacy levels `full` / `sender` / `count`.
- App icon; `--install-desktop` adds a menu entry with it.
- Pictures by drag and drop (compose or main window) and `Ctrl+V`; thumbnails in compose;
  the content warning field is hidden behind a button.
- Themes `point` (point.im today), `juick` and `juick-classic` (juick.com of 2013 and 2011),
  `night`, `paper`, `contrast` (for weak eyes).
- Honest counters from the post's own server (`feed.honest_counters`, off by default).
- CamelCase hint for one-case hashtags in the composer (`post.camelcase_hint`).
- Activity lane and notifications: favourites, boosts, new followers, gathered per post.
- Lists as lanes in a block of their own; "Add to list" from a post's menu or a right click;
  create, rename, delete, exclusive (hidden from People and Bots).
- A right click on a post opens its menu.
- Pictures that fail to load fall back to the preview, then say so.
- Thread subscriptions like on Point: a "Subscriptions" lane with new comments in followed
  threads; own posts and threads you comment in are followed automatically; follow/unfollow
  from the ⋯ menu or the thread header; `[subs]` settings.
- My profile: a tab with counts, and an editor for name, bio, avatar, header, fields and
  switches (approve followers, bot, directory).
- Version from git: `0.2.0.devN+gSHA`; About shows build, commit date, Python/Qt, profile.
- The last `Esc` takes the window off the screen at once (to the tray) — `ui.esc_hides`.
- `Ctrl+F` → "Deeper": search everything stored for the lane, the lane grows down to the match.
- `Ctrl+F`: find in the open lane, thread or profile; `F3` / `Shift+F3`, "3 of 12".

## 0.1.0 — 2026-10-15

- Core without GUI: profiles, TOML config with validation, token file, SQLite state.
- Lanes: people, replies to me, other mentions, bots, my posts, local, follow requests.
- Forward catch-up with `min_id`: reading stays chronological, no holes.
- Read marks per post; start at the first unread; new posts never move the view.
- Reply context strip above every reply; threads as trees with `/N` numbering.
- Composer: drafts saved while typing, Markdown when the server supports it,
  attachments with alt text, reply visibility never wider than the parent.
- Qt frontend: tray, notifications.
- New look (from the mockup): sidebar with account, Write button and unread badges; lane
  header with "N new", All | Posts only; cards with round avatars, short `#ids`, quoted reply
  context, flat action buttons; "new below" divider; thread rails and `/N` numbers.
- Themes are files: `system` (follows KDE light/dark) and `terminal`; your own in
  `~/.config/fedtail/themes/`, with inheritance.
- Image viewer over the main window; "you replied" under comments; posts-only toggle;
  `--update-config`; Russian plural forms.
