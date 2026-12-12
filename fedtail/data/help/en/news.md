# What's new and what's next

What's new in the latest versions, and the plans.

## What's new

<!-- include: parts/whats-new -->
**What's next:**

- Copying the author's name and the post's time
- Whom a reply mentions
- Settings in two levels: “Main” and “Advanced”
- Back up your lists: follows, mutes, bookmarks, lists… from the server into a folder

**0.25.3:**

- The tools over a lane, each apart
- The window's own tools beside the lanes, each apart
- A thread opened again is opened anew
- Which buttons stand under a post, the ⋯ among them
- The numbers by the buttons can go
- What a post's card is made of, each part apart
- The mark of who sees a post: always, only on non-public ones, or never
- A video your server wouldn't take: its picture from the author's server
- A video with no picture anywhere: a frame taken from the video itself, and the file's size
- A mark on an attachment the server didn't fetch
- The editor by one idea: what is in the post by the text, how it goes at the bottom
- Which buttons and strips stand in the post editor
- The character counter: always, near the limit or never
- One post's pictures otherwise: presets and one's own
- A simple picture editor before sending
- The windows' status bar and tabs can go
- Looks: “full”, “standard” and “minimal” in one press
- The mouse in the terminal: all of it, clicks only, or none
- The terminal's line of key hints can be hidden
- tv's shadows, desk pattern and window frames, each apart
- The phone's strip of lanes and the thread's reply bar can be hidden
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
