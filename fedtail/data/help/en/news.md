# What's new and what's next

What's new in the latest versions, and the plans.

## What's new

<!-- include: parts/whats-new -->
**What's next:**

- Nostr: read and follow without a key
- Nostr: writing — with a key from the system's keyring, or a remote signer
- Nostr: articles — long posts with a title and Markdown
- Nostr: calendar events — read, answer, make
- Nostr: reports — public ones
- Nostr: direct messages — sealed and gift-wrapped
- Nostr: mutes, filters, bookmarks and folders, pins, hashtags, lists — on the relays
- Nostr: communities, groups, public chats, relays' lanes — read and write
- Nostr: zaps — shown on each post, sent to a post or a person
- Nostr: the key carried to another device by sync, under its own password
- Nostr: dislikes, my likes, a post's quotes
- Nostr: proof of work and protected events
- Nostr: pictures, video, voice, highlights, wiki, ads, live streams
- Nostr: status, accounts elsewhere, badges, a bridged post's original

**0.25.6:**

- Dislikes (Friendica, Hubzilla)
- A mark of which software a post comes from
- Pictures in the text, where the author put them
- A post's title (Friendica)
- Posting to a circle (Friendica)
- A Friendica server
<!-- /include -->

Everything that changed, fixes included, is in the
[CHANGELOG](https://github.com/eugene-vereshchagin/fedtail/blob/main/CHANGELOG.md).

## What's next

<!-- include: parts/roadmap shift=1 -->
### Plans

Each feature comes switchable, one at a time, with its entry here and a line in the CHANGELOG. The order is rough: the cheap first, the big later.

| What | Chapter | Config | Size |
|---|---|---|---|
| Toga (BeeWare) | Interfaces | — | large |

### Won't do

| What | Why |
|---|---|
| Subscribing to old threads in a batch | Taken off the queue. |
| Boost carousel | Sideways is awkward to read, and it fits badly with “nothing jumps” and read marks. Boosts are hidden with the filter, per person or with a list. |
| Card templates (like tut's `toot.tmpl`) | A theme already sets the look of the whole app; a second layer of templates over themes adds nothing. |
| AI helpers in the compose panel (as in Ice Cubes) | Writing is the author's job. |
| A node admin panel in the client | Sitting in a client logged in as an admin is irresponsible. If a node ever needs setting up, there'll be a separate tool for it. |
| Mastodon's annual report | It's about neither reading nor conversation. |
| An XMPP gateway | Taken off the queue. |

### Not there and not decided

| What | Others | Note |
|---|---|---|
| The token from an external command (`pass`, `gopass`) | tut | It's unclear what this would add over a file readable by its owner only. |
<!-- /include -->
