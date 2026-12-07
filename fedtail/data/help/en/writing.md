# Writing

The compose panel and everything in it.

## The compose panel and drafts

Write (`Ctrl+N`) opens a panel right in the main window: the keyboard layout isn't reset. ⤡ —
bigger / smaller, ✕ or Esc — close. Drag it by its title to where it doesn't hide what you read —
it stays there (a double click on the title: the middle again); a window of its own instead —
`post.compose = "window"`. The draft is saved as you type: close the panel and nothing
is lost. `Ctrl+Enter` — send.

The panel is laid out so: by the text — what goes into the post (the formatting and, after a
line, what is put in: a file, an emoji, a poll, a warning); under it, once something is attached,
the attachments strip with what is theirs; at the bottom — how the post goes (who sees it, its
language, "Later") and at the right "⋯", the preview, "Send".
Every one of these buttons and strips can be left out — `post.editor_parts` (a tick for each in
the settings); the character count by the text is `post.char_counter`: always, near the limit, or
never (a text over the limit is told all the same).

Several new posts at once: "New draft" under "⋯" sets the text in the panel aside and gives a
clean one. Everything set aside, and the drafts of replies and quotes, is in ≡ → Drafts; "Open" there
brings a draft back into the panel (what the panel held is set aside in its place).

## Visibility

A new post is seen by followers only, by default. A reply is never more public than the post it
answers. Change it for one post — the list in the panel; for all — `post.default_visibility`.

## Markdown, CW, language

- **Markdown** — if the server understands it (GoToSocial, Akkoma). "👁 Preview" shows how it
  comes out. The buttons by the text — **B** *I* ~~S~~, code, link, quote, list — put
  the marks around the selection for you, pressed again take them off (Ctrl+B, Ctrl+I,
  Ctrl+K). At the left by default; right, top, bottom or none — `post.format_bar`.
- **CW** — "⚠ Content warning": the text hides behind a "show" button. In a reply the original
  post's CW is filled in by itself.
- **Language** — servers filter and translate by it. "Another language…" adds any ISO 639 code.

## Emoji

"☺ Emoji" by the text opens the picker: "Standard" — every ordinary emoji by group, "Server's" —
your server's own (as pictures; they go into the text as `:name:`). The search takes English
words: smile, heart, cat. Typing `:smi` suggests both kinds as you go — the short names known
from GitHub and Slack work: `:smile:`, `:+1:`, `:tada:`. Only the server's —
`post.emoji_standard = false`.

## Pictures

Drag a file onto the window or paste it (`Ctrl+V`). A double click on a picture — its
description (alt) and focus point. Without a description fedtail asks before sending. A picture
too big for the server is shrunk to its limit; your file stays as it is. "Pictures:" in the
editor — this post's pictures otherwise, the settings untouched: whole without loss, crushed,
480 px, the original with its EXIF, or one's own ("jpeg 70 480"). "Edit the picture…" — a button by
the attached picture (also in the menu of a right click on it, and in the description's
window; `post.picture_edit_button`) — crop, turn, lighter or more contrast, a rectangle, an oval, a line, an
arrow, a pencil, words over it; a copy goes.

## Polls, quotes, chains, scheduled posts

- "📊 Poll" — instead of pictures.
- "Quote" in the ⋯ menu of a post its author lets quote.
- A line of nothing but `---` splits the text into a chain of posts: they go at once, each a
  reply to the one before.
- "⏰ Later" — the post waits on the server, even with fedtail closed. The list — ≡ → "Scheduled
  posts".

## Calling someone into a thread

⋯ → "Call into the thread…": a reply with only "@" in it and the people list open. The one you
name gets a notification and opens the thread at home. The thread's others aren't bothered.

## Edit, delete, redraft

In the ⋯ menu of your own post: "Edit", "Delete", "Pin" and "Delete and redraft" — the post is
deleted, and its text, CW, visibility and language open as a new draft.

In detail → [Writing](ref/features.md#writing) · [post settings](ref/config.md#9-writing-posts)
