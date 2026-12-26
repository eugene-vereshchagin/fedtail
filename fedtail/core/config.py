"""TOML config: defaults, validation, friendly errors.

The app never writes the user's config. If it's missing, the commented
example is copied there once so there's something to edit.
"""

import copy
import re
import tomllib
from importlib import resources
from typing import Any

from . import presets, taggroups

# the services a picture and a post are looked up in (core/lookup.py), as the file has them
IMAGE_SEARCH = ["Google Lens|https://lens.google.com/uploadbyurl?url={image}",
                "Yandex|https://yandex.ru/images/search?rpt=imageview&url={image}",
                "TinEye|https://tineye.com/search?url={image}",
                "Bing|https://www.bing.com/images/search?view=detailv2&iss=sbi&q=imgurl:{image}"]
FACT_CHECK = ["Google Fact Check|https://toolbox.google.com/factcheck/explorer/search/"
              "{query};hl={lang}"]

DEFAULTS: dict[str, dict[str, Any]] = {
    "account": {"markdown": "auto"},
    "ui": {
        "tiles": "none",          # the curtain's tiles (common/sidebar.overview)
        "frontend": "auto",
        "hung_copy_seconds": 20,  # a running copy's window hung this long: a start ends it
        "ctrl_c_force": True,     # Ctrl+C twice ends a hung run (diag.watch_ctrl_c)
        "adwaita": "auto",
        "accessibility": "auto",
        "gtk_headerbar": "auto",
        "desktop_entry": True,
        "language": "auto",
        "theme": "system",
        "font_size": 0,
        "line_spacing": 100,
        "corners": "theme",  # "theme" — rounded as the theme has them; "square" — none
        "relief": False,     # buttons raised and fields sunk, a frame of light and shade
        "fonts": "theme",
        "font": "",
        "mono_font": "",
        "tray": True,
        "close_to_tray": True,
        "esc": "curtain",
        "switch_closes": True,
        "compose": "inline",
        "compose_size": 0,
        "settings_edit": "double_click",  # the settings window: "double_click", "direct"
        "settings_advanced": False,  # the settings window opens at "Advanced" (not "Main")
        "account_colors": True,
        "act_as": True,
        "start_lane": "none",
        "merge": [],
        "sidebar_footer": True,
        # the window's own tools beside the lanes (common/lanetools.parts_on); a word left
        # out is gone: the account block, Write, the search box, ↔, ❯, the unread numbers
        "sidebar_parts": ["account", "write", "search", "wide", "columns", "counts"],
        # the tools over a lane and at its end (common/lanetools.tool_on)
        "lane_tools": ["info", "filters", "conversations", "media", "to_new", "read_all",
                       "clear", "refresh", "older", "follow_tag"],
        # the buttons in a thread's header (common/lanetools.thread_tool_on): a word left
        # out is gone; "subscribe", "cw_all" (open every warning), "next_new", "refresh"
        "thread_tools": ["subscribe", "cw_all", "next_new", "refresh"],
        # the buttons under a profile's header (common/profile.actions): a word left out
        # is gone; the same things stay in the post's ⋯ menu where it has them
        "profile_tools": ["follow", "mention", "message", "mute", "block", "relations",
                          "lists", "counts", "note", "translate", "copy_handle",
                          "open_browser", "collections", "details"],
        # the freshness words in the status line / the lane's bar ("updated 14:32")
        "poll_state": True,
        # "of them new" beside a lane's unread count
        "fresh_counts": True,
        # "New in this private talk" on a card and under the editor
        "dm_newcomer": True,
        # an empty live lane says the server turned it off
        "explain_empty": True,
        "sidebar_groups": True,
        "sidebar_width": 272,
        "command_line": False,
        "whats_this": False,
        "expand_cw": True,
        "bookmark_button": True,
        # the buttons under a post (common/actions.button_words): [] — none; "more" — the ⋯
        "post_buttons": ["reply", "boost", "like", "thread", "more"],
        "post_counts": True,  # the numbers by those buttons (and the terminal's foot line)
        # the parts of a card's head and foot (common/cardparts.part_on); a word left out is gone
        "post_parts": ["avatar", "handle", "time", "unread", "alias", "via", "reactions",
                       "replied", "edited", "bot"],
        # the visibility icon / word in the head: "always", "private" (not on a public post), "off"
        "visibility_mark": "always",
        "char_count": False,
        "additional_highlight": True,
        # a private message among posts, as in Fedilab: "theme" (the theme's [shape]
        # direct), "frame", "fill", "badge" or "none" (common/cardtext.direct_mark)
        "direct_highlight": "theme",
        # the tools over a post, under the mouse (common/actions.TOOLS): out of its menu
        "hover_tools": ["open", "copy_link", "translate", "quote", "reply_quote",
                        "sub_thread", "mute_thread", "read_upto", "edit", "delete"],
        "code_click": "auto",  # a post's #abc clicked: "auto", "thread" — open it; "line"
        "menu_groups": True,  # a post's menu in submenus: Author, Thread, More
        "arts_mode": True,
        "max_width": 760,
        "layout": "single",
        "open_columns": False,
        "themes_by_layout": "auto",
        "roster_on_top": False,
        "roster_threads": 15,
        "faces": True,
        "dock_commands": True,
        "split_tabs": "keep",
        "icons": "theme",
        "columns": [],
        "column_width": 460,
        "default_columns": 4,
        "message_percent": 100,
        "image_height": 360,
        "image_viewer": "internal",
        "video_player": "internal",
        "links_in_player": True,   # a link to a .mp4 / .mp3 in a post: the own player
        "far_mark": True,          # a mark on an attachment my server didn't fetch
        "origin_mark": True,       # a mark on a post of which software it comes from
        "place_mark": True,        # where a post was written, when its author said (GtS++)
        "video_decode": "software",
        "gifv": "play",
        "gifv_max": 3,
        "gifv_fps": 12,
        "image_upscale": 2,
        "save_dir": "",
        # a picture's right click: look it up there (core/lookup.py; "Name|URL", {image})
        "image_search": IMAGE_SEARCH,
        "links_in_app": True,
        "image_cache_mb": 64,
        "image_decode": 'box',
        "image_disk_mb": 1000,
        "video_disk_mb": 10000,
        "video_via": "auto",  # "auto" (the disk copy first through a proxy), "server", "disk"
        "video_max_mb": 300,  # one video or sound file fetched to play: bigger — refused
        "unload_hidden_minutes": 10,
        "keep_hidden_lanes": 3,
        "app_icon": "possum",
        "themed_icon": True,
        "icon_count": ["marked"],  # the lanes whose rules mark themselves for it (marks)
        "icon_count_except": [],
        "actions": "both",
        "post_keys": True,
        "number_keys": "alt",      # a lane by its number: Alt+1…9, Ctrl+1…9 or both
        "pin_tabs": False,         # a tab's right click: pinned (no ×, Ctrl+W passes it)
        "tab_bar": "auto",         # the windows' tab bar: auto (as before) or off (common/chrome)
        "tab_close": True,         # the × on a tab (the windows); false: middle click, Ctrl+W
        "status_bar": "on",        # the windows' status bar: on, messages (only with one), off
        "announcements": 'banner',
        "media_grid": 'natural',
        "alt_text": 'tooltip',
    },
    "feed": {
        "order": "oldest_first",
        "start_at": "first_unread",
        "on_new": "keep_position",
        "count_filtered": True,
        "show_reply_context": True,
        "parents_first": True,    # a reply comes into a lane with its parent, not before it
        "thread_indent_max": 8,
        "reply_context_chars": 160,
        "mute_tags_shown": 3,
        "link_chars": 40,
        "thread_news": True,
        "page_size": 40,
        "catch_up_limit": 400,
        "late_hours": 12,         # how far back a lane is looked through for late posts
        "late_minutes": 10,       # …how often (0 — never)
        "late_at_end": True,      # a late post at the lane's end, said so (not back by time)
        "render_limit": 300,
        "older_ahead": False,     # the end of a lane in sight: a page older by itself
        "repeat_boosts": False,
        "repeat_across_lanes": False,  # a boost of a post that came in another lane
        "first_run_mark_read": True,
        "honest_counters": False,
        "counts_minutes": 5,
        "thread_size_minutes": 60,  # the Thread button: the whole thread's comments
        "tag_click": "menu",
        "counters_via_accounts": True,
        "remember_choices": False,
        "complete_threads": True,
        "thread_from": "mixed",
        "thread_recheck_minutes": 0,
        "thread_recheck_for_minutes": 30,
        "thread_followed_only": False,
        "thread_layout": "tree",   # a thread's comments: a tree, or "flat" — by time, no branches
        "reply_to_number": "flat",  # "/34 in reply to /12": in a flat thread, always, or off
        "thread_progress": False,  # "fetching replies: 3 of 12" over an open thread
        "remember_folded": False,  # a thread's folded branches kept for the next time
        "highlight_new": True,     # a thread's comments new as it opened: lit till it closes
        "reopen_anew": True,       # a thread opened again while its tab is open: opened anew
        "open_at": "post",         # a thread opened from a card: at it, or "first_unread"
        "next_new": True,          # "to the next new one" in an open thread's head
        "comment_ids": "post",     # a comment's #id: its post's and number (#a3f/2), or "own"
        "around_post": False,
        "why_home": False,
        "stats": False,            # "Statistics" in the ≡ menu: the week, day by day
        "link_cards": 'full',
        "custom_emoji": True,
        "emoji_from_origin": True,  # an emoji with no picture: from the author's server
        "media_from_origin": True,  # a video my server won't carry: its picture, from theirs
        "frame_from_video": True,   # …none anywhere: a frame taken from the video itself
        "emoji": True,
        "quotes": 'card',
        "remote_profiles": True,
        "prefetch": 'previews',
        "per_person_follow": True,
        "show_moved": True,
        "old_days": 30,
        "collapse_tags": True,
        "fold_chars": 2000,
        "server_info": True,
        "long_form": True,
        # servers whose posts show their pictures where the author put them in the text,
        # fetched from the author's server (core/inline.py); [] — never
        "inline_images": ["friendica", "hubzilla", "akkoma"],
        "text_markup": True,
        "follow_date_note": True,
        "forget_unfollowed": True,
        "following_max": 1000,
        "search_limit": 20,
        "home_hide": False,
        "watch_replies": False,  # a profile's "Follow replies to all their posts"
        "aliases": False,
        "nick_colors": False,      # "Name colour…" on a profile: their name in my colour
        "remote_posts": 20,
        "remote_people": True,
        "sensitive_media": 'hide',
        "profile_pinned": True,
        "translate": True,
        "translate_all": False,
        "translate_auto": False,   # posts in languages I neither read nor write: translated
        "translate_backend": "server",  # "server" (its /translate), "libretranslate", "device"
        "translate_url": "",       # LibreTranslate's address (https://…)
        "translate_key": "",       # its API key, if it asks for one
        # a post's menu: check what it says there (core/lookup.py; "Name|URL", {query})
        "fact_check": FACT_CHECK,
        "fact_check_private": False,  # followers' and direct posts too
        "profile_featured": True,
        "profile_pronouns": True,  # their pronouns in the profile's table (GtS++)
        "profile_show": "posts",
    },
    "read": {
        "mark_read": "on_scroll",
        "read_button": False,
        "dwell_ms": 350,
        "unfocused_seconds": 5,
        "sync_markers": True,
        "mentions_by_marker": False,
        "replied_is_read": True,  # a post I answered (from any client) counts as read
        "own_posts": True,  # a post I wrote (from any client) is read as it comes in
    },
    "lanes": {
        "preset": "fedtail",
        "enabled": [],
        "hidden": [],
        "extra_bots": [],
        "posts_only": [],
        "languages": [],
        "languages_in": ["marked", "tags"],
        "detect_language": "untagged",
        "detect_min_words": 12,
        "detect_among": "auto",   # langdetect's profiles: Latin and Cyrillic, or "all"
        "tag_groups": [],
        "custom": [],
        "section_order": [],      # the sidebar's sections in my order; [] — the sets' own
        "unsorted": True,
        "browse_keep": 200,
        "browse_hole": "drop",
        "browse_fill_pages": 5,
        "funnel_fill_pages": 5,
        "browse_start": "last",
        "browse_start_hours": 2,
        "bubble": [],
        "federated_extra": [],
        "tags_extra": [],
        "extra_minutes": 10,
        "extra_posts": 20,
        "rss_items": 60,
        "rss_summary_chars": 1200,
        "tags_one_request": False,
    },
    "post": {
        "default_visibility": "private",
        "send_timeout": 90,
        "reply_never_wider": True,
        "drafts_autosave": True,
        "autosave_ms": 700,
        "cw_field": False,
        "reply_warning": "copy",   # a reply starts with the post's warning, or none
        "reply_mentions": "cc",  # a reply mentions: author | all | cc | none
        "camelcase_hint": True,
        "plain_posts": True,
        "language": "",
        "languages": ["ru", "en", "ka", "uk"],
        "spellcheck": True,
        "spell_languages": [],
        "complete_mentions": True,
        "complete_tags": True,
        "report_forward": True,
        "quote_policy": '',
        "quote_action": True,
        "quote_link": True,  # no quoting there: "Quote as a link" (the post's address)
        "invite": True,
        "who_can_reply": '',
        "who_can_boost": '',
        "who_can_like": '',
        "schedule": True,
        "alt_reminder": True,
        "lang_check": False,       # the text reads as another language: ask before sending
        "link_quote": False,       # a post's link at the end of the text: a quote of it
        "send_in_background": False,  # the editor closes at once; the post goes after
        "scheduled_to_draft": False,  # "Back to the editor" on a scheduled post
        "drafts_place": True,      # "Drafts" in the ≡ menu: every kept draft
        "redraft": True,
        "bookmark_folders": True,  # "Into a bookmark folder…" (Pleroma, Akkoma, GtS++)
        "resize_images": True,
        # pictures made lighter before the upload, each kind its own way: a photo (JPEG,
        # HEIC, AVIF, TIFF) and a PNG (BMP: screenshots, drawings) — the format, its
        # quality, the longest side; the copy loses its metadata (EXIF: place, camera)
        "photo_format": "webp",
        "photo_quality": 80,
        "photo_max_side": 2560,
        "png_format": "webp",
        "png_quality": 80,
        "png_max_side": 2560,
        # the editor's "Pictures:" — one post's otherwise, the settings untouched
        "picture_choice": True,
        "picture_editor": True,    # "Edit the picture…": crop, turn, light, marks, words
        "picture_edit_button": True,  # …a button by the attached picture (Qt, GTK)
        "picture_presets": ["full = png 100 0", "light = jpeg 40 1024",
                            "small = jpeg 70 480", "original = original"],
        "check_media_types": True,
        "chain": True,
        "preview": True,
        # the editor's own controls (common/editorparts); a word left out is gone
        "editor_parts": ["attach", "emoji", "poll", "cw", "visibility", "language", "title",
                         "more", "hints"],
        "char_counter": "always",  # the count by the text: "always", "near", "off"
        "format_bar": "left",
        "complete_emoji": True,
        "emoji_standard": True,    # the picker's "Standard" tab and :smile: as one types
        "focus_point": True,
        "quote_prefix": "> ",
    },
    "notify": {
        "enabled": True,
        "lanes": ["marked"],
        "except": [],
        "privacy": "full",
        "max_lines": 3,
        "seconds": 0,
        "when_focused": False,
        "backend": "auto",
        "filtered": 'remind',
    },
    "sound": {
        "enabled": "auto",
        "lanes": ["marked"],
        "except": [],
        "online": True,
        "sent": True,
        "when_focused": True,
        "scheme": "theme",
        "volume": 80,
        "player": "auto",
        "min_gap_seconds": 3,
    },
    "activity": {
        "types": ["favourite", "reblog", "follow"],  # ours: the config's own words
        "approvals": True,
        "requests": True,
        "my_follows": True,
        "names_shown": 3,
        "unfollows": True,
        "unfollows_minutes": 60,
        "unfollows_max": 5000,
        "unfollows_mass": 10,
        "unlikes": False,
        "unlikes_days": 3,
        "unlikes_posts": 20,
        "server_notices": True,
        "admin": True,            # a moderator's own: sign-ups and reports (if the server gives)
        "server_groups": True,
    },
    "lists": {
        "enabled": True,
        "hide_members": "all",
        "hide_posts": True,   # …and whatever a list's timeline brought (a moved author)
        "hide_in": ["marked"],
        "refresh_minutes": 10,
    },
    "subs": {
        "auto": ["posts", "comments"],
        "interval_minutes": 5,
        "active_days": 14,
        "max_threads": 30,
        "leave_mutes": True,
    },
    "poll": {
        "interval_seconds": 90,
        "stream_gap_seconds": 10,
        "stream": 'auto',
        "slow_minutes": 0,
        "announcements_minutes": 30,
    },
    "sync": {
        "url": "",
        "folder": "",
        "webdav": "",        # a WebDAV folder spoken directly (the password: data dir)
        "webdav_user": "",
        "read": True,
        "threads": True,
        "lanes": True,
        "drafts": True,
        "activity": True,
        "tiles": True,
        "lane_rules": True,
        "people": True,
        "nostr_key": True,   # a Nostr key's backup under its password, once put by hand
        "interval_seconds": 60,
        "net_quiet_minutes": 15,  # no network: said once it lasts this long; 0 — at once
        "device_name": "",   # how this device is named to the others; "" — the machine's
    },
    "updates": {
        "check": True,       # once a day: is a newer fedtail out? (the website; no id)
        "url": "https://fedtail.dmesg.online/update",
        "every_hours": 24,
    },
    # what one kind of server has and Mastodon hasn't: each switched on or off
    # (core/serverside.SWITCHES; shown only where my server has it)
    "servers": {
        "dislike_button": True,    # 👎 by the 👍 (Friendica, GtS++, Nostr)
        "dislike_count": True,     # the number of dislikes a post has (Friendica, Nostr)
        "post_title": True,        # the editor's title field (Friendica, GtS++, Nostr)
        "circles": True,           # my circles in "who sees it" (Friendica, GtS++; Nostr: places)
        "antennas": True,          # GtS++'s antennas among the lists
        "thread_follow": True,     # a thread followed here is followed on the server (GtS++)
        "event_answers": True,     # going / maybe / not going to an event (GtS++)
        "delivery_report": True,   # where a post of mine went (GtS++)
        "own_notifications": True, # GtS++'s own: dislikes, friend requests, emoji requests
        "server_inline_images": True,  # pictures my server put into the text (GtS++)
    },
    "nostr": {  # a Nostr account (protocols/nostr): no server, fedtail asks relays itself
        "relays": [],              # relays always asked (wss://…); a login adds those it names
        "gone_relays": [],         # my relays that are no more: not waited for
        "verify": True,            # every event's signature checked (BIP-340)
        "web_checks": True,        # names (NIP-05), zaps (NIP-57): only as their sites confirm
        "outbox": True,            # followed people's own write relays asked too (NIP-65)
        "max_relays": 12,          # at most so many relays a question goes to
        "timeout_seconds": 8,      # how long the relays' answers are waited for
        "mentions_from": "followed",  # mentions from: followed | all
        "search_relays": [],       # relays asked words (NIP-50); [] — mine that can
        "counts": True,            # replies, reposts, likes of each post counted
        "keyring": "auto",         # where the key is kept: auto | secret-service |
        #                            keyring | kwallet | file (protocols/nostr/keystore.py)
        "media_servers": [],       # where pictures go (Blossom, NIP-96) after my own list
        "private_lists": True,     # new entries of my mutes, bookmarks, lists: encrypted
        "relay_auth": True,        # sign in to a relay that asks (NIP-42), as my key
        "community_unapproved": False,  # a community's lane: posts not approved too
        "zaps": False,             # send zaps (NIP-57, a wallet: NIP-47) by reacting ⚡
        "zap_sats": 21,            # how many sats a zap sends
        "zap_amounts": [21, 100, 1000],  # the sums offered among a post's reactions
        "dm_legacy": False,        # a message to one who has no NIP-17 inbox: NIP-04 then
        "pow": 0,                  # NIP-13: bits of work on what I publish (0 — only if asked)
        "publish_relays": True,    # none of my 10002/10050 anywhere: the relays above sent
    },
    "backup": {
        "dir": "",           # where the dated folders of the lists' backup go; "" — the
        #                     profile's data folder, backups/ (core/backup.py)
        "days": 0,           # by itself once in so many days (0 — by hand only)
        "keep": 10,          # how many of its own dated folders stay (0 — all of them)
        "pause_ms": 500,     # between the server's pages and files, milliseconds
    },
    "net": {
        "proxy": "",               # http://host:port, socks5h://host:port, socks4a://…; "" — none
        "proxy_at_login": False,   # a proxy field in the login window
        "retry_seconds": 20,       # a connect that failed: tried again after so long
        "error_repeat_minutes": 10,  # the same error shown again after so long (0: every time)
        "idle_seconds": 30,        # a connection idle longer: not reused (0 — reused)
        "signup_url": "https://joinmastodon.org/servers",  # "no account?": "" — not said
    },
    "storage": {
        "max_mb": 1024,
        "keep_per_lane": 3000,
        "keep_activity": 3000,
        "gc_hours": 6,
        "grace_hours": 48,
    },
    "debug": {
        "level": "debug",
        "mode": "auto",
        "log_dir": "",
        "log_mb": 10,
        "keep_mb": 500,
        "stats_minutes": 5,
        "trim_memory": True,
        "watchdog_seconds": 8,
        "stall_ms": 250,
        "slow_request_seconds": 5,
        "rss_warn_mb": 1500,
        "leak_samples": 12,
        "object_census": True,
        "tracemalloc": False,
        "memory_map": True,
        "report_repo": "",
        "issue_repo": "",
        "raw_json": False,
    },
    "tui": {
        "theme": "",
        "sound": "bell",
        "lanes_width": 26,
        "cursor": "bar",  # the post under the cursor: "bar" at its side, "fill" (whole)
        "mouse": "all",   # what the terminal tells of the mouse: "all", "clicks", "off"
        "pictures": "auto",
        "picture_rows": 8,
        "viewer": "auto",
        "video": "auto",
        "keys": [],  # the terminal's own keys by their names: ["quit = Ctrl+Q"]
        "key_hints": True,  # the line of key hints at the foot of every screen (tv: status line)
    },
    "tv": {
        "theme": "turbo",
        "beside": 55,  # % of the lane's room a thread or a profile takes beside it; 0: over
        "shadows": True,  # the windows' and dialogs' shadows
        "desk": True,     # the ░ pattern of the desk
        "frames": True,   # the windows' frames and title bars (a dialog keeps its own)
    },
    "web": {
        "host": "127.0.0.1",
        "port": 8765,
        "open_browser": True,
        "login_days": 400,  # how long a browser stays logged in (its cookie's age)
        "lan_login_days": 1,  # the same, when the page listens beyond this computer
        "keys": [],  # the page's own keys by their names: ["new = c", "refresh = g"]
    },
    "phone": {
        "overview": "lanes",
        "layout": "auto",
        "to_new": "bottom",  # the "↓ N new" button: "bottom" (by the thumb), "top"
        "hold_text": "select",  # a long press on a post's words: "select" them, "menu"
        "free_memory": "background",  # caches let go: "background", "low", "off"
        "lane_strip": "icons",  # the strip over a lane: main lanes "icons", "names", "off"
        "thread_reply_bar": True,  # the "Reply in thread to @x" bar at a thread's foot
        "push": "auto",
        "stream": "always",        # the live stream: "always", "wifi" (Wi-Fi only), "off"
    },
    "cli": {
        "enabled": True,
        "color": "auto",
        "max_lines": 0,
        "tail_lanes": [],
    },
    # which key does what (core/keys.py): "Ctrl+N", "Shift+F3", "j"; several for one
    # action — by spaces ("o Enter"); "" — no key. Never F1 or Shift+F1.
    "keys": {
        "new_post": "Ctrl+N",
        "send": "Ctrl+Enter",
        "search": "Ctrl+K",
        "find": "Ctrl+F",
        "find_next": "F3",
        "find_previous": "Shift+F3",
        "command_line": "Ctrl+L",
        "refresh": "F5",
        "close_tab": "Ctrl+W",
        "quit": "Ctrl+Q",
        "next_post": "j",
        "previous_post": "k",
        "reply": "r",
        "like": "f",
        "boost": "b",
        "bookmark": "m",
        "open_thread": "o Enter",
        "next_comment": "]",
        "previous_comment": "[",
        "fold_branch": "-",
    },
}

CHOICES = {
    ("nostr", "mentions_from"): {"followed", "all"},
    ("nostr", "keyring"): {"auto", "secret-service", "keyring", "kwallet", "file"},
    ("lanes", "browse_start"): {"last", "hours", "newest"},
    ("lanes", "browse_hole"): {"drop", "keep"},
    ("feed", "thread_from"): {"local", "mixed", "remote"},
    ("feed", "open_at"): {"post", "first_unread"},
    ("feed", "comment_ids"): {"post", "own"},
    ("feed", "thread_layout"): {"tree", "flat"},
    ("feed", "reply_to_number"): {"flat", "always", "off"},
    ("feed", "tag_click"): {"menu", "author", "everywhere"},
    ("ui", "code_click"): {"auto", "thread", "line"},
    ("ui", "number_keys"): {"alt", "ctrl", "both"},
    ("ui", "tab_bar"): {"auto", "off"},
    ("ui", "status_bar"): {"on", "messages", "off"},
    ("ui", "direct_highlight"): {"theme", "frame", "fill", "badge", "none"},
    ("ui", "visibility_mark"): {"always", "private", "off"},
    ("feed", "translate_backend"): {"server", "libretranslate", "device"},
    ("phone", "stream"): {"always", "wifi", "off"},
    ("ui", "layout"): {'single', 'split'},
    ("ui", "themes_by_layout"): {"auto", "on", "off"},
    ("ui", "app_icon"): {'possum', 'bubble'},
    ("ui", "icons"): {'theme', 'desktop', 'own', 'additional', 'words'},
    ("ui", "split_tabs"): {'keep', 'close'},
    ("poll", "stream"): {'auto', 'off'},
    ("ui", "image_decode"): {'box', 'full'},
    ("feed", "prefetch"): {'previews', 'all', 'off'},
    ("ui", "alt_text"): {'caption', 'tooltip'},
    ("ui", "media_grid"): {'natural', 'square'},
    ("notify", "filtered"): {'menu', 'remind', 'off'},
    ("ui", "announcements"): {'off', 'banner'},
    ("post", "who_can_like"): {'', 'followers', 'mentioned', 'everyone', 'me', 'following'},
    ("post", "who_can_boost"): {'', 'followers', 'mentioned', 'everyone', 'me', 'following'},
    ("post", "who_can_reply"): {'', 'followers', 'mentioned', 'everyone', 'me', 'following'},
    ("post", "quote_policy"): {'', 'public', 'followers', 'nobody'},
    ("post", "format_bar"): {"left", "right", "top", "bottom", "off"},
    ("post", "char_counter"): {"always", "near", "off"},
    ("post", "photo_format"): {"", "webp", "jpeg", "png"},
    ("post", "png_format"): {"", "webp", "jpeg", "png"},
    ("post", "reply_warning"): {"copy", "none"},
    ("post", "reply_mentions"): {"author", "all", "none", "cc"},
    ("feed", "sensitive_media"): {'show', 'hide'},
    ("feed", "quotes"): {'card', 'link', 'off'},
    ("feed", "link_cards"): {'text', 'off', 'full'},
    ("account", "markdown"): {"auto", "on", "off"},
    ("ui", "frontend"): {"auto", "qt", "tui", "tv", "web", "gtk"},
    ("ui", "adwaita"): {"auto", "on", "off"},
    ("ui", "accessibility"): {"auto", "on", "off"},
    ("ui", "gtk_headerbar"): {"auto", "on", "off"},
    ("ui", "language"): {"auto", "ru", "en"},
    ("ui", "image_viewer"): {"internal", "browser"},
    ("ui", "video_player"): {"internal", "browser"},
    ("ui", "video_decode"): {"software", "hardware"},
    ("ui", "gifv"): {"play", "click"},
    ("ui", "actions"): {"both", "icons", "text"},
    ("feed", "order"): {"oldest_first", "newest_first"},
    ("feed", "profile_show"): {"posts", "all", "media"},
    ("feed", "start_at"): {"first_unread", "newest"},
    ("feed", "on_new"): {"keep_position", "jump_to_newest", "hold"},
    ("read", "mark_read"): {"on_scroll", "on_open", "manual"},
    ("notify", "privacy"): {"full", "sender", "count"},
    ("notify", "backend"): {"auto", "desktop", "tray"},
    ("post", "default_visibility"): {"public", "unlisted", "private", "direct", "server"},
    ("debug", "level"): {"debug", "info", "warning"},
    ("debug", "mode"): {"auto", "on", "off"},
    ("cli", "color"): {"auto", "always", "never"},
    ("phone", "overview"): {"lanes", "all", "list"},
    ("ui", "tiles"): {"lanes", "all", "none"},
    ("phone", "layout"): {"auto", "one", "two", "three"},
    ("phone", "to_new"): {"bottom", "top"},
    ("phone", "hold_text"): {"select", "menu"},
    ("phone", "free_memory"): {"background", "low", "off"},
    ("phone", "lane_strip"): {"icons", "names", "off"},
    ("phone", "push"): {"auto", "off"},
    ("ui", "esc"): {"curtain", "tray", "off"},
    ("ui", "fonts"): {"theme", "system", "custom"},
    ("ui", "compose"): {"inline", "window"},
    ("lists", "hide_members"): {"all", "exclusive", "off"},
    ("tui", "pictures"): {"auto", "blocks", "key", "off", "inline"},  # inline: before 0.19
    ("tui", "viewer"): {"auto", "app"},
    ("tui", "cursor"): {"bar", "fill"},
    ("tui", "mouse"): {"all", "clicks", "off"},
    ("ui", "video_via"): {"auto", "server", "disk"},
    ("ui", "corners"): {"theme", "square"},
    ("ui", "settings_edit"): {"double_click", "direct"},
    ("tui", "video"): {"auto", "window", "terminal", "browser"},
    ("tui", "sound"): {"bell", "scheme", "off"},
    ("sound", "enabled"): {"auto", "on", "off"},
    ("lanes", "detect_language"): {"off", "untagged", "always"},
    ("lanes", "detect_among"): {"auto", "all"},
}
# the lanes some set of the reference config has, and Unsorted (a config's own sets add
# theirs: validate asks presets.known_names(cfg))
LANE_NAMES = set(presets.known_names()) | {"unsorted"}
MARKED = "marked"  # in an option that picks lanes: those whose rules mark themselves (lanes.py)
# …and for what each such option reads a lane's `marks` (atoms.MARKS)
MARK_OF = {("notify", "lanes"): "notify", ("sound", "lanes"): "sound",
           ("ui", "icon_count"): "icon_count", ("lanes", "languages_in"): "languages",
           ("lists", "hide_in"): "hide_listed"}
# options that name lanes: their old names are read as the new ones
LANE_LISTS = [("lanes", "enabled"), ("lanes", "hidden"),
              ("lanes", "posts_only"), ("notify", "lanes"),
              ("notify", "except"), ("sound", "lanes"), ("sound", "except"),
              ("ui", "icon_count"), ("ui", "icon_count_except"), ("ui", "columns"),
              ("ui", "start_lane"),
              ("lists", "hide_in"), ("cli", "tail_lanes"), ("lanes", "languages_in")]
ACTIVITY_TYPES = {"favourite", "reblog", "follow",  # ours: the config's own words
                  "poll", "update", "status"}
# threads.auto: what follows a thread by itself — my post, my comment, and my acts on
# someone's post (core/thread_ops.py _follow_for)
SUBS_AUTO = {"posts", "comments", "boosts", "likes", "bookmarks", "quotes", "votes"}
SYNC_WHAT = ("read", "threads", "lanes", "drafts", "activity", "tiles",
             "lane_rules", "people", "nostr_key")  # sync.<each>
MINIMUM = {
    ("nostr", "max_relays"): 1,
    ("nostr", "zap_sats"): 1,
    ("nostr", "timeout_seconds"): 1,
    ("net", "retry_seconds"): 5,
    ("net", "idle_seconds"): 0,
    ("backup", "days"): 0, ("backup", "keep"): 0, ("backup", "pause_ms"): 0,
    ("post", "photo_quality"): 1, ("post", "png_quality"): 1,  # (over 100: 100)
    ("post", "photo_max_side"): 0, ("post", "png_max_side"): 0,
    ("ui", "video_max_mb"): 1,
    ("web", "login_days"): 1,
    ("web", "lan_login_days"): 1,
    ("lanes", "browse_start_hours"): 1,
    ("lanes", "browse_fill_pages"): 0,
    ("lanes", "funnel_fill_pages"): 0,
    ("ui", "message_percent"): 20,
    ("poll", "announcements_minutes"): 0,
    ("ui", "gifv_fps"): 1,
    ("ui", "gifv_max"): 1,
    ("feed", "link_chars"): 0,
    ("post", "autosave_ms"): 100,
    ("read", "unfocused_seconds"): 0,
    ("read", "dwell_ms"): 0,
    ("ui", "default_columns"): 1,
    ("feed", "mute_tags_shown"): 0,
    ("feed", "reply_context_chars"): 20,
    ("feed", "thread_indent_max"): 0,
    ("notify", "seconds"): 0,
    ("notify", "max_lines"): 1,
    ("activity", "names_shown"): 1,
    ("feed", "search_limit"): 1,
    ("feed", "following_max"): 40,
    ("lanes", "rss_summary_chars"): 100,
    ("lanes", "rss_items"): 1,
    ("lanes", "extra_posts"): 1,
    ("feed", "thread_recheck_for_minutes"): 1,
    ("feed", "thread_recheck_minutes"): 0,
    ("feed", "counts_minutes"): 0,
    ("feed", "thread_size_minutes"): 0,
    ("sound", "min_gap_seconds"): 0,
    ("poll", "interval_seconds"): 30,
    ("sync", "interval_seconds"): 15,
    ("sync", "net_quiet_minutes"): 0,
    ("poll", "stream_gap_seconds"): 0,
    ("poll", "slow_minutes"): 0,
    ("subs", "interval_minutes"): 1,
    ("tui", "picture_rows"): 2,
    ("tv", "beside"): 0,
    ("lists", "refresh_minutes"): 1,
    ("debug", "log_mb"): 1,
    ("ui", "image_cache_mb"): 16,
    ("ui", "unload_hidden_minutes"): 0,
    ("ui", "keep_hidden_lanes"): 0,
    ("debug", "keep_mb"): 20,
    ("debug", "stall_ms"): 0,
    ("debug", "leak_samples"): 3,
    ("subs", "active_days"): 1,
    ("subs", "max_threads"): 1,
    ("feed", "page_size"): 1,
    ("lanes", "detect_min_words"): 1,
    ("lanes", "browse_keep"): 20,
    ("lanes", "extra_minutes"): 1,
    ("activity", "unfollows_minutes"): 10,
    ("activity", "unfollows_max"): 0,
    ("activity", "unfollows_mass"): 1,
    ("activity", "unlikes_days"): 1,
    ("activity", "unlikes_posts"): 1,
    ("feed", "remote_posts"): 1,
    ("feed", "catch_up_limit"): 1,
    ("feed", "late_hours"): 0,
    ("feed", "late_minutes"): 0,
    ("feed", "render_limit"): 20,
    ("ui", "font_size"): 0,
    ("ui", "line_spacing"): 50,
    ("ui", "roster_threads"): 0,
    ("ui", "max_width"): 0,
    ("ui", "column_width"): 280,
    ("ui", "sidebar_width"): 180,
    ("ui", "compose_size"): 0,
    ("ui", "image_disk_mb"): 0,
    ("ui", "video_disk_mb"): 0,
    ("post", "send_timeout"): 10,
    ("feed", "old_days"): 0,
    ("ui", "image_height"): 80,
    ("ui", "image_upscale"): 1,
}


class ConfigError(Exception):
    pass


# ---- the file's layout ------------------------------------------------------------------
# config.toml is laid out by what one sets up (the settings window's chapters, the same
# order): its tables are these. Inside the program every option keeps the section it was
# born in (cfg["ui"]["theme"] — what DEFAULTS has): validate() reads both the file's
# tables and the older ones ([ui], [feed], [read], [subs], [poll], [account] — files of
# 0.20 and before), config_edit writes where the file's layout puts an option (and
# takes the older line out), `--rebuild-config` moves a whole older file.
# tests/test_config_layout.py holds this, DEFAULTS, both example files and the settings
# window to one another.
def _keys(section, names):
    return [(section, k) for k in names.split()]


FILE_LAYOUT = (
    ("lanes", _keys("lanes", "preset enabled hidden extra_bots posts_only unsorted browse_keep "
                             "browse_hole browse_fill_pages funnel_fill_pages browse_start "
                             "browse_start_hours section_order custom "
                             "tag_groups languages languages_in "
                             "detect_language "
                             "detect_min_words detect_among federated_extra tags_extra bubble "
                             "extra_minutes extra_posts rss_items rss_summary_chars "
                             "tags_one_request")),
    ("lists", _keys("lists", "enabled hide_members hide_posts hide_in refresh_minutes")),
    ("appearance", _keys("ui", "language theme font_size line_spacing corners relief fonts font "
                               "mono_font "
                               "max_width faces icons app_icon themed_icon adwaita gtk_headerbar "
                               "accessibility")
     + _keys("feed", "emoji custom_emoji emoji_from_origin media_from_origin "
                    "frame_from_video "
                    "text_markup")),
    ("window", _keys("ui", "frontend hung_copy_seconds ctrl_c_force "
                           "layout open_columns columns column_width default_columns "
                           "message_percent "
                           "themes_by_layout roster_on_top roster_threads split_tabs "
                           "dock_commands sidebar_groups sidebar_width sidebar_footer "
                           "sidebar_parts lane_tools thread_tools profile_tools "
                           "poll_state fresh_counts dm_newcomer explain_empty "
                           "start_lane tiles tray close_to_tray esc post_keys number_keys pin_tabs "
                           "tab_bar tab_close status_bar command_line "
                           "whats_this settings_edit settings_advanced icon_count "
                           "icon_count_except desktop_entry")),
    ("keys", _keys("keys", "new_post send search find find_next find_previous command_line "
                           "refresh close_tab quit next_post previous_post reply like boost "
                           "bookmark open_thread next_comment previous_comment fold_branch")),
    ("reading", _keys("feed", "order start_at on_new count_filtered page_size catch_up_limit "
                              "late_hours late_minutes late_at_end render_limit "
                              "older_ahead remember_choices first_run_mark_read "
                              "stats")
     + _keys("read", "mark_read read_button dwell_ms unfocused_seconds replied_is_read own_posts")),
    ("card", _keys("feed", "show_reply_context parents_first thread_indent_max reply_context_chars "
                           "mute_tags_shown link_chars thread_news repeat_boosts "
                           "repeat_across_lanes quotes link_cards "
                           "old_days collapse_tags fold_chars long_form sensitive_media "
                           "around_post why_home")
     + _keys("ui", "arts_mode expand_cw actions post_buttons post_counts post_parts "
             "visibility_mark origin_mark place_mark bookmark_button char_count "
             "additional_highlight "
             "direct_highlight hover_tools menu_groups code_click links_in_app")
     + _keys("feed", "show_moved honest_counters counts_minutes thread_size_minutes tag_click "
             "counters_via_accounts "
             "translate "
                     "translate_all translate_auto translate_backend translate_url "
                     "translate_key fact_check fact_check_private")),
    ("threads", _keys("feed", "complete_threads thread_from thread_recheck_minutes "
                              "thread_recheck_for_minutes "
                              "thread_followed_only thread_layout reply_to_number "
                              "thread_progress "
                              "remember_folded highlight_new reopen_anew "
                              "open_at "
                              "next_new "
                              "comment_ids")
     + _keys("subs", "auto interval_minutes active_days max_threads leave_mutes")),
    ("people", _keys("feed", "remote_profiles remote_people remote_posts server_info "
                             "profile_show profile_pinned profile_featured profile_pronouns "
                             "per_person_follow "
                             "follow_date_note forget_unfollowed following_max search_limit "
                             "home_hide watch_replies aliases "
                             "nick_colors")),
    ("media", _keys("ui", "image_height media_grid alt_text image_viewer video_player "
                          "links_in_player far_mark "
                          "video_decode gifv gifv_max gifv_fps image_upscale save_dir "
                          "image_search")
     + _keys("feed", "prefetch inline_images")
     + _keys("ui", "image_cache_mb image_decode image_disk_mb video_disk_mb video_via "
                         "video_max_mb "
                   "unload_hidden_minutes keep_hidden_lanes")),
    ("post", _keys("post", "default_visibility send_timeout reply_never_wider drafts_autosave "
                           "autosave_ms cw_field reply_warning reply_mentions "
                           "camelcase_hint plain_posts language "
                           "languages spellcheck "
                           "spell_languages complete_mentions complete_tags complete_emoji "
                           "emoji_standard "
                           "report_forward quote_policy quote_action quote_link quote_prefix "
                           "invite "
                           "who_can_reply who_can_boost who_can_like schedule alt_reminder "
                           "redraft bookmark_folders "
                           "resize_images photo_format photo_quality photo_max_side "
                           "png_format png_quality png_max_side picture_choice picture_presets "
                           "picture_editor picture_edit_button "
                           "check_media_types focus_point "
                           "chain preview editor_parts char_counter "
                           "format_bar lang_check "
                           "link_quote send_in_background scheduled_to_draft drafts_place")
     + _keys("account", "markdown")
     + _keys("ui", "compose compose_size")),
    ("notify", _keys("notify", "enabled lanes except privacy max_lines seconds when_focused "
                               "backend filtered")
     + _keys("ui", "announcements")),
    ("sound", _keys("sound", "enabled lanes except online sent when_focused scheme volume "
                             "player min_gap_seconds")),
    ("activity", _keys("activity", "types approvals requests my_follows names_shown unfollows "
                                   "unfollows_minutes unfollows_max unfollows_mass unlikes "
                                   "unlikes_days unlikes_posts server_notices admin "
                                   "server_groups")),
    ("accounts", _keys("ui", "merge switch_closes account_colors act_as")),
    ("sync", _keys("sync", "url folder webdav webdav_user interval_seconds net_quiet_minutes "
                           "device_name read threads lanes drafts activity tiles lane_rules "
                           "people nostr_key")
     + _keys("read", "sync_markers mentions_by_marker")),
    ("server", _keys("poll", "interval_seconds stream stream_gap_seconds slow_minutes "
                             "announcements_minutes")
     + _keys("net", "proxy proxy_at_login signup_url retry_seconds idle_seconds "
                           "error_repeat_minutes")),
    ("updates", _keys("updates", "check url every_hours")),
    ("backup", _keys("backup", "dir days keep pause_ms")),
    ("servers", _keys("servers", "dislike_button dislike_count post_title circles antennas "
                                 "thread_follow event_answers delivery_report "
                                 "own_notifications server_inline_images")),
    ("nostr", _keys("nostr", "relays gone_relays verify web_checks outbox max_relays "
                    "timeout_seconds mentions_from search_relays counts keyring media_servers "
                    "private_lists relay_auth community_unapproved zaps zap_sats zap_amounts "
                    "dm_legacy pow publish_relays")),
    ("storage", _keys("storage", "max_mb keep_per_lane keep_activity gc_hours grace_hours")),
    ("debug", _keys("debug", "level mode log_dir log_mb keep_mb stats_minutes trim_memory "
                             "watchdog_seconds stall_ms slow_request_seconds rss_warn_mb "
                             "leak_samples object_census tracemalloc memory_map report_repo "
                             "issue_repo raw_json")),
    ("cli", _keys("cli", "enabled color max_lines tail_lanes")),
    ("tui", _keys("tui", "theme sound lanes_width cursor mouse pictures "
                         "picture_rows viewer video key_hints keys")),
    ("tv", _keys("tv", "theme beside shadows desk frames")),
    ("web", _keys("web", "host port open_browser login_days lan_login_days keys")),
    ("phone", _keys("phone", "overview layout to_new hold_text free_memory lane_strip "
                             "thread_reply_bar push stream")),
)
# (internal section, key) → the file's table; (the file's table, key) → internal section
FILE_TABLE = {opt: table for table, opts in FILE_LAYOUT for opt in opts}
INTERNAL = {(table, key): section for table, opts in FILE_LAYOUT for section, key in opts}
FILE_TABLES = tuple(t for t, _o in FILE_LAYOUT)


def file_place(section, key):
    """Where the file keeps an option, named either way (the program's section or the
    file's table) → (table, key); as given when it is neither."""
    if (section, key) in INTERNAL:
        return section, key
    return FILE_TABLE.get((section, key), section), key


def internal_place(section, key):
    """The program's (section, key) of an option named either way."""
    if (section, key) in INTERNAL:
        return INTERNAL[(section, key)], key
    return section, key


# options the file kept in another of its tables before: (the program's section, key) →
# the file's tables they stood in. Read there still; --update-config and the settings'
# "Add the new options" move the line (config_update.moved), a change written from the
# settings goes to the new place and takes the older line out.
MOVED_TABLES = {
    # where to write a post was in "Window" (a tester, 01.12: looked for in "Writing")
    ("ui", "compose"): ("window",),
    ("ui", "compose_size"): ("window",),
}
MOVED_FROM = {(t, key): section for (section, key), tables in MOVED_TABLES.items()
              for t in tables}


def older_place(section, key):
    """Where a file of 0.20 and before had it (the program's section), when that isn't
    where the file keeps it now; else None."""
    inner = internal_place(section, key)
    return inner if file_place(*inner)[0] != inner[0] else None


def older_places(section, key):
    """Every place an older file may have it, besides where the file keeps it now: the
    program's section (0.20 and before) and the tables it moved from (MOVED_TABLES)."""
    inner = internal_place(section, key)
    out = [p for p in [older_place(section, key)] if p is not None]
    out += [(t, key) for t in MOVED_TABLES.get(inner, ()) if (t, key) not in out]
    return out


# options taken out, as the file names them → what to say instead of "unknown"
# options taken out, by the names a file may give them (this layout's and 0.20's): what
# says it now, in place of "unknown key"
_RULES_SAY = "the lanes' rules say it now (lanes.preset, [[lanes.custom]]: docs/en/dev/feeds.md)"
GONE = {
    "reading.build_at_once": "reading.build_at_once is gone: only the cards near the screen "
                             "are built now, however long the lane (0.22)",
    "feed.build_at_once": "feed.build_at_once is gone: only the cards near the screen are "
                          "built now, however long the lane (0.22)",
    "lanes.mentions_all": f"lanes.mentions_all is gone (0.21): {_RULES_SAY}",
    "lanes.direct_apart": f"lanes.direct_apart is gone (0.21): {_RULES_SAY} — a private "
                          "post stays out of the other lanes while a lane of them is shown "
                          "(apart = \"direct\")",
    "lanes.bots_in_home": f"lanes.bots_in_home is gone (0.21): {_RULES_SAY}",
    "subs.replies_to_me": f"subs.replies_to_me is gone (0.21): {_RULES_SAY}",
    "threads.replies_to_me": f"threads.replies_to_me is gone (0.21): {_RULES_SAY}",
    "tui.show_context": "tui.show_context is gone (0.25.3): card.show_reply_context says it "
                        "for every interface, the terminal too",
    "phone.tiles": "phone.tiles is gone (0.22.2): phone.overview = \"lanes\" | \"all\" | "
                   "\"list\" says it",
}

# phone.overview's values of 0.22.1 and before, with phone.tiles beside: what they are now.
# "tiles" was the example's own line, so every file written then has it; a start must not
# fail on it (the phone's did)
_OLD_OVERVIEW = {"lanes": "lanes", "all": "all", "none": "list"}


def _older_values(user, warnings):
    """The file's values an older version wrote, read as what they are now."""
    phone = user.get("phone")
    if isinstance(phone, dict) and phone.get("overview") == "tiles":
        now = _OLD_OVERVIEW.get(str(phone.get("tiles")), "lanes")
        warnings.append(f'phone.overview = "tiles" is read as "{now}" (0.22.2: lanes | all '
                        f'| list)')
        user = {**user, "phone": {**phone, "overview": now}}
    return user


def from_file(user):
    """The file's tables (either layout) → ({section: {key: value}} as the program keeps
    them, [options found in their older places], [unknown keys of the file's tables]).
    An option set in both places: the file's own wins. A table neither layout knows
    stays as it is (validate says so)."""
    out, older, unknown, own = {}, [], [], set()
    for table, values in user.items():
        if not isinstance(values, dict):
            out[table] = values
            continue
        if table not in FILE_TABLES or table in DEFAULTS:
            out.setdefault(table, {})  # validate speaks of a table it doesn't know
        for key, val in values.items():
            if (table, key) in INTERNAL:
                section = INTERNAL[(table, key)]
                own.add((section, key))
            elif (table, key) in MOVED_FROM:  # a table it stood in before (MOVED_TABLES)
                section = MOVED_FROM[(table, key)]
                if (section, key) in own:
                    continue
                older.append(f"{table}.{key}")
            elif table in DEFAULTS:
                section = table  # the older layout — or an older name validate knows
                if key in DEFAULTS[table]:
                    if (section, key) in own:
                        continue
                    older.append(f"{table}.{key}")
            else:
                if table in FILE_TABLES:
                    unknown.append(f"{table}.{key}")
                    continue
                section = table
            out.setdefault(section, {})[key] = val
    return out, older, unknown


_INNER_NAME = re.compile(r"\b(ui|feed|read|subs|poll|account)\.([a-z_]+)\b")


def file_names(text):
    """Words about options with each named as the file names it now (ui.theme →
    appearance.theme) — what validate says is what the person finds in the file."""
    def one(m):
        table = FILE_TABLE.get((m.group(1), m.group(2)))
        return f"{table}.{m.group(2)}" if table else m.group(0)
    return _INNER_NAME.sub(one, text)


def to_file(cfg_like):
    """{section: {key: value}} the program's way → the file's tables (for rebuilding a
    file of the older layout)."""
    out = {}
    for section, values in cfg_like.items():
        if not isinstance(values, dict):
            out[section] = values
            continue
        for key, val in values.items():
            table = FILE_TABLE.get((section, key), section)
            out.setdefault(table, {})[key] = val
    return out


EXAMPLE_LANGS = ("ru", "en")


def example_name(lang):
    """The reference file's name for a language: config.example.ru.toml…"""
    return f"config.example.{lang}.toml"


def example_text(lang="ru"):
    """The reference config of this version: every option at its default with an
    explanation, in Russian or in English (the same options, values and order)."""
    if lang not in EXAMPLE_LANGS:
        lang = "en"
    return resources.files("fedtail").joinpath("data", example_name(lang)).read_text("utf-8")


_CYRILLIC = re.compile(r"[а-яёА-ЯЁ]")


def language_of(text, fallback="ru"):
    """Which language a config file's explanations are in: the first line says it
    ("конфиг профиля" / "profile config"); failing that, the comments' letters decide."""
    head = text.lstrip().split("\n", 1)[0]
    if "конфиг профиля" in head:
        return "ru"
    if "profile config" in head:
        return "en"
    comments = "".join(x for x in text.splitlines() if x.lstrip().startswith("#"))
    if not comments.strip():
        return fallback
    cyr = len(_CYRILLIC.findall(comments))
    return "ru" if cyr > len(comments) * 0.1 else "en"


def default_language():
    """The language a brand-new config is written in: Russian on a Russian desktop,
    English everywhere else."""
    from .. import i18n
    return "ru" if i18n.detect() == "ru" else "en"


def _type_name(v):
    return {bool: "true/false", int: "number", str: "string", list: "list"}.get(type(v), "value")


# the tools over a post a window may show (ui.hover_tools; common/actions.TOOLS draws them)
HOVER_TOOLS = ("open", "copy_link", "translate", "quote", "reply_quote", "sub_thread",
               "mute_thread", "read_upto", "edit", "delete")

# the buttons under a post ui.post_buttons may list (common/actions.button_words); "more" is ⋯
POST_WORDS = ("reply", "boost", "like", "thread", "more")

# the window's tools ui.sidebar_parts may list, and the lane's ui.lane_tools (common/lanetools)
SIDEBAR_PARTS = ("account", "write", "search", "wide", "columns", "counts")
PROFILE_TOOLS = ("follow", "mention", "message", "mute", "block", "relations", "lists",
                 "counts", "note", "translate", "copy_handle", "open_browser", "collections",
                 "details")
THREAD_TOOLS = ("subscribe", "cw_all", "next_new", "refresh")
LANE_TOOLS = ("info", "filters", "conversations", "media", "to_new", "read_all", "clear",
              "refresh", "older", "follow_tag")

# the post editor's controls post.editor_parts may list (common/editorparts)
EDITOR_PARTS = ("attach", "emoji", "poll", "cw", "visibility", "language", "title", "more",
                "hints")

# the parts of a card ui.post_parts may list (common/cardparts)
POST_PARTS = ("avatar", "handle", "time", "unread", "alias", "via", "reactions", "replied",
              "edited", "bot")


def validate(user):
    """Merge user config over defaults. Returns (config, warnings) or raises ConfigError."""
    cfg = copy.deepcopy(DEFAULTS)
    warnings, errors = [], []
    # the sets of lanes and their words ([[lanes.sets.<set>]], [lanes.words.<lane>]…):
    # not options — tables of [lanes], the file's own over the reference's (presets.py)
    user = dict(user)
    own_sets = {}
    if isinstance(user.get("lanes"), dict):
        user["lanes"] = dict(user["lanes"])
        own_sets = {k: user["lanes"].pop(k) for k in presets.TABLES if k in user["lanes"]}
    errors += presets.problems(own_sets)
    cfg["lanes"].update(presets.merged({} if errors else own_sets))
    user = _older_values(user, warnings)
    user, older, unknown = from_file(user)
    warnings += [GONE.get(name, f"unknown key {name} — ignored") for name in unknown]
    if older:
        warnings.append(f"options in their places of 0.20 and before: {', '.join(older[:6])}"
                        + (" …" if len(older) > 6 else "")
                        + " — `--rebuild-config` puts the file in the new chapters")
    for section, values in user.items():
        if section not in DEFAULTS:
            warnings.append(f"unknown section [{section}] — ignored")
            continue
        if not isinstance(values, dict):
            errors.append(f"[{section}] must be a section, not a value")
            continue
        for key, val in values.items():
            if (section, key) == ("sound", "enabled") and isinstance(val, bool):
                val = "on" if val else "off"  # the first 0.19 dev builds had true/false
            if (section, key) == ("debug", "keep"):  # 0.3: a size for the folder instead
                warnings.append("debug.keep is gone: debug.keep_mb caps the log folder")
                continue
            if (section, key) == ("lists", "exclusive_hides") and "hide_members" not in values:
                # replaced in 0.3: hiding now covers every list unless told otherwise
                if val is False:
                    cfg["lists"]["hide_members"] = "off"
                warnings.append('lists.exclusive_hides is now lists.hide_members '
                                '("all", "exclusive" or "off")')
                continue
            if (section, key) == ("ui", "esc_hides") and "esc" not in values:
                # replaced in 0.3: false still means Esc does nothing; true was the old
                # default (to the tray) and now gets the new default, the curtain
                if val is False:
                    cfg["ui"]["esc"] = "off"
                warnings.append('ui.esc_hides is now ui.esc ("curtain", "tray" or "off")')
                continue
            if (section, key) == ("sync", "what"):
                # 0.19: a switch of its own for each thing that travels
                if isinstance(val, list):
                    for k in SYNC_WHAT:
                        if k not in values:
                            cfg["sync"][k] = k in val
                warnings.append("sync.what is now a switch for each: sync.read, sync.threads, "
                                "sync.lanes, sync.drafts, sync.activity, sync.tiles")
                continue
            if section == "sync" and key in ("enabled", "backend"):
                # gone in 0.19: sync is on when it has somewhere to go (url or folder)
                warnings.append(f"sync.{key} is gone: sync works when sync.url or "
                                "sync.folder is set, and is off without them")
                continue
            if key not in DEFAULTS[section]:
                from .config_update import RENAMED
                if (section, key) in RENAMED:  # an older name: say what it is now
                    warnings.append(f"{section}.{key} is {section}.{RENAMED[(section, key)][0]} "
                                    "now — `--update-config` moves it")
                else:  # taken out: what says it now (GONE), else just unknown
                    warnings.append(GONE.get(f"{section}.{key}",
                                             f"unknown key {section}.{key} — ignored"))
                continue
            default = DEFAULTS[section][key]
            # bool is a subclass of int: check it strictly
            if type(val) is not type(default):
                errors.append(f"{section}.{key} must be {_type_name(default)}, got {val!r}")
                continue
            if (section, key) == ("lanes", "preset"):  # "own": before every lane was a rule
                val = presets.OLD_NAMES.get(val, val)
            if (section, key) == ("post", "format_bar") and val in ("auto", "on"):
                val = "left"  # 0.22 dev: on/off first, where they stand came after
            if (section, key) == ("ui", "layout") and val in ("qip", "columns"):
                # "qip" was split's old name; "columns" is no layout of its own: the single
                # window opening with its lanes side by side (ui.open_columns)
                if val == "columns":
                    cfg["ui"]["open_columns"] = True
                    warnings.append('ui.layout = "columns" is ui.layout = "single" with '
                                    "ui.open_columns = true now")
                val = "split" if val == "qip" else "single"
            choices = CHOICES.get((section, key))
            if (section, key) == ("lanes", "preset"):  # a set the config has
                choices = set(presets.names(cfg))
            if choices and val not in choices:
                errors.append(f"{section}.{key} = {val!r}; allowed: {', '.join(sorted(choices))}")
                continue
            low = MINIMUM.get((section, key))
            if low is not None and val < low:
                errors.append(f"{section}.{key} must be at least {low}")
                continue
            cfg[section][key] = val

    # [keys]: a key that isn't one, F1, one key for two actions — said, never fatal: the
    # action is left without that key
    from . import keys as keys_mod
    warnings += keys_mod.problems(cfg["keys"], DEFAULTS["keys"])
    warnings += [f"web.keys: {w}" for w in keys_mod.own(cfg["web"]["keys"], keys_mod.PAGE)[1]]
    # lanes by their names before 0.15 ("people", "comments"…) are the same lanes now
    from .lanes import canonical
    for section, key in LANE_LISTS:
        val = cfg[section][key]
        if isinstance(val, list) and all(isinstance(x, str) for x in val):
            cfg[section][key] = list(dict.fromkeys(canonical(x) for x in val))
        else:
            cfg[section][key] = canonical(val)
    # pairs that pick lanes (lanes.chosen): "all" in the first, "list:Друзья" in both
    # the lanes some set of this config has (its own sets too), and Unsorted
    lane_names = set(presets.known_names(cfg)) | {"unsorted"}
    wanted = cfg["notify"]["lanes"] + cfg["ui"]["icon_count"] + cfg["sound"]["lanes"]
    picking = wanted + cfg["notify"]["except"] + cfg["ui"]["icon_count_except"] + \
        cfg["sound"]["except"]
    # free lanes ([[lanes.custom]]) are named "custom:<name>" in these lists
    free = {canonical(str(c.get("name"))) for c in cfg["lanes"].get("custom") or []
            if isinstance(c, dict) and c.get("name")}
    bad = [x for x in cfg["lanes"]["enabled"] + cfg["lanes"]["posts_only"] +
           picking + cfg["lists"]["hide_in"]
           if x not in lane_names | {"lists"} and x not in free
           and not taggroups.is_tags(x)  # a lane of tags ("tags:…"), made in the window
           # notify.lanes = ["all"]: everything, the except list takes away
           and not (x == "all" and x in wanted)
           # "marked": the lanes whose rules mark themselves for the option (`marks`)
           and not (x == MARKED and x in picking + cfg["lists"]["hide_in"])
           # one list: "list:Друзья" (its title, or its id)
           and not (x in picking and isinstance(x, str)
                    and x.startswith("list:") and len(x) > 5)]
    if bad:
        errors.append(f"lanes: unknown lanes {bad}; known: {', '.join(sorted(lane_names))}")
    if "all" in cfg["activity"]["types"]:  # everything there is, now and later
        cfg["activity"]["types"] = sorted(ACTIVITY_TYPES)
    bad_types = [x for x in cfg["activity"]["types"] if x not in ACTIVITY_TYPES]
    if bad_types:
        errors.append(f"activity.types: unknown {bad_types}; "
                      f"known: {', '.join(sorted(ACTIVITY_TYPES))}")
    bad_tools = [x for x in cfg["ui"]["hover_tools"] if x not in HOVER_TOOLS]
    if bad_tools:
        errors.append(f"card.hover_tools: unknown {bad_tools}; "
                      f"known: {', '.join(HOVER_TOOLS)}")
    bad_words = [x for x in cfg["ui"]["post_buttons"] if x not in POST_WORDS]
    if bad_words:
        errors.append(f"card.post_buttons: unknown {bad_words}; "
                      f"known: {', '.join(POST_WORDS)}")
    bad_parts = [x for x in cfg["ui"]["post_parts"] if x not in POST_PARTS]
    if bad_parts:
        errors.append(f"card.post_parts: unknown {bad_parts}; "
                      f"known: {', '.join(POST_PARTS)}")
    bad = [x for x in cfg["post"]["editor_parts"] if x not in EDITOR_PARTS]
    if bad:
        errors.append(f"post.editor_parts: unknown {bad}; known: {', '.join(EDITOR_PARTS)}")
    for key, known in (("sidebar_parts", SIDEBAR_PARTS), ("lane_tools", LANE_TOOLS),
                       ("thread_tools", THREAD_TOOLS), ("profile_tools", PROFILE_TOOLS)):
        bad = [x for x in cfg["ui"][key] if x not in known]
        if bad:
            errors.append(f"window.{key}: unknown {bad}; known: {', '.join(known)}")
    for section, key in (("ui", "image_search"), ("feed", "fact_check")):
        bad = [x for x in cfg[section][key]
               if not (isinstance(x, str) and "http" in x and "://" in x)]
        if bad:
            errors.append(f"{file_place(section, key)[0]}.{key}: {bad} — "
                          '"Name|https://…" lines')
    bad_auto = [x for x in cfg["subs"]["auto"] if x not in SUBS_AUTO]
    if bad_auto:
        errors.append(f"subs.auto: unknown {bad_auto}; known: {', '.join(sorted(SUBS_AUTO))}")
    vol = cfg["sound"]["volume"]
    if not 0 <= vol <= 100:
        errors.append(f"sound.volume = {vol}: from 0 to 100")
    from .remote import cleartext_ok
    url = cfg["sync"]["url"]
    # where a secret goes (the journal's, an invite code, a password, an API key):
    # https://, http:// only to a machine here or at home — the host as parsed, not a
    # prefix ("http://localhost.evil.example" isn't localhost)
    for section, key in (("sync", "url"), ("sync", "webdav"), ("feed", "translate_url")):
        where = str(cfg[section].get(key) or "")
        if where and not (where.startswith(("https://", "http://")) and cleartext_ok(where)):
            errors.append(f"{section}.{key} = {where!r}: https:// (http:// only to this "
                          "computer or one at home)")
    if url and cfg["sync"]["folder"]:
        errors.append("sync.url and sync.folder are both set: one place to meet, not two")
    if not isinstance(cfg["lanes"]["section_order"], list) or \
            not all(isinstance(x, str) for x in cfg["lanes"]["section_order"]):
        errors.append("lanes.section_order: a list of the sections' names")
    if not isinstance(cfg["lanes"]["custom"], list):
        errors.append("lanes.custom: tables [[lanes.custom]], one per lane")
    else:
        from .custom import load as load_custom
        warnings += load_custom(cfg)[1]
    if not isinstance(cfg["feed"]["inline_images"], list) or \
            not all(isinstance(x, str) for x in cfg["feed"]["inline_images"]):
        errors.append("feed.inline_images must be a list of server software names")
    else:
        cfg["feed"]["inline_images"] = list(dict.fromkeys(
            x.strip().lower() for x in cfg["feed"]["inline_images"] if x.strip()))
    if not all(isinstance(x, str) for x in cfg["lanes"]["extra_bots"]):
        errors.append("lanes.extra_bots must be a list of strings")
    langs = [cfg["post"]["language"]] + cfg["post"]["languages"]
    bad_merge = [x for x in cfg["ui"]["merge"]
                 if not (isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", x))]
    if bad_merge:
        errors.append(f"ui.merge: {bad_merge} — profile names, or [\"all\"]")
    start = cfg["ui"]["start_lane"]
    if start not in {"none", "last"} | lane_names | free:
        errors.append(f"ui.start_lane = {start!r}; allowed: none, last or a lane: "
                      f"{', '.join(sorted(lane_names))}")
    bad_lang = [x for x in langs
                if x and not (isinstance(x, str) and re.fullmatch(r"[a-z]{2,3}", x))]
    if bad_lang:
        errors.append(f"post.language(s): {bad_lang} — two or three small letters (ISO 639), "
                      f"like \"ru\" or \"en\"")
    bad_read = [x for x in cfg["lanes"]["languages"]
                if not (isinstance(x, str) and re.fullmatch(r"[a-z]{2,3}", x))]
    if bad_read:
        errors.append(f"lanes.languages: {bad_read} — two or three small letters (ISO 639), "
                      f"like \"ru\" or \"en\"")
    bad_in = [x for x in cfg["lanes"]["languages_in"]
              if x not in lane_names | {"lists", "tags", MARKED}]
    if bad_in:
        errors.append(f"lanes.languages_in: unknown lanes {bad_in}; known: "
                      f"{', '.join(sorted(lane_names))}, lists, tags")
    errors = [file_names(e) for e in errors]
    warnings = [w if w.startswith("options in their places") else file_names(w)
                for w in warnings]
    if errors:
        raise ConfigError("\n".join(errors))
    return cfg, warnings


# ui.arts_mode: the whole post as its author wrote it. Frontends ask these instead of
# reading the separate switches it overrides (server filters and the report item are
# checked where they act).
def expand_cw(cfg):
    """Content warnings open from the start."""
    return bool(cfg["ui"].get("arts_mode") or cfg["ui"]["expand_cw"])


def sensitive_media(cfg):
    """feed.sensitive_media as it applies now: "show" or "hide"."""
    if cfg["ui"].get("arts_mode"):
        return "show"
    return cfg["feed"].get("sensitive_media", "hide")


PROXY_SCHEMES = ("http", "https", "socks5", "socks5h", "socks4", "socks4a")
_PROXY_VARS = ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "https_proxy", "http_proxy",
               "all_proxy")
_proxy_set = None  # the proxy this run put into the environment (net.proxy), or None
_proxy_was: dict = {}  # what the system had there before: {name: value or None}


def proxy_ok(proxy):
    """"" or scheme://host:port with a scheme requests can speak (socks: PySocks)."""
    from urllib.parse import urlsplit
    proxy = (proxy or "").strip()
    if not proxy:
        return True
    try:
        p = urlsplit(proxy)
        return p.scheme in PROXY_SCHEMES and bool(p.hostname) and p.port is not None
    except ValueError:
        return False


def apply_proxy(cfg):
    """net.proxy: the whole of fedtail (the API, pictures, the stream, sync, login) goes
    through it — requests and urllib take it from the environment, so it is put there.
    "" leaves the environment as the system set it (and takes back one put there
    before, when the settings change it on the go)."""
    global _proxy_set
    import os
    proxy = str((cfg.get("net") or {}).get("proxy") or "").strip()
    if proxy and not proxy_ok(proxy):
        proxy = ""
    if proxy == (_proxy_set or ""):
        return
    if _proxy_set is None:
        _proxy_was.clear()
        _proxy_was.update({name: os.environ.get(name) for name in _PROXY_VARS})
    if proxy:
        for name in _PROXY_VARS:
            os.environ[name] = proxy
    else:
        env = system_proxy(os.environ)
        for name in _PROXY_VARS:  # all out, then back: on Windows both cases are one name
            os.environ.pop(name, None)
        os.environ.update({name: env[name] for name in _PROXY_VARS if name in env})
    _proxy_set = proxy or None


def system_proxy(env):
    """env (a mapping) as a dict with the system's own proxy in place of net.proxy: for a
    fedtail started from this one — it took ours for the system's, and one cleared in the
    settings went on for ever."""
    env = dict(env)
    if _proxy_set is not None:
        for name, was in _proxy_was.items():
            if env.get(name) != _proxy_set:  # changed by somebody since
                continue
            if was is None:
                del env[name]
            else:
                env[name] = was
    return env


def load(path):
    """Read config file (creating the commented example if absent)."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(example_text(default_language()), "utf-8")
    try:
        with open(path, "rb") as f:
            user = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from None
    from . import config_defaults  # a default changed since the file was written
    if config_defaults.bring(path, user):
        with open(path, "rb") as f:
            user = tomllib.load(f)
    cfg, warnings = validate(user)
    apply_proxy(cfg)
    from . import conns
    conns.configure(cfg)
    return cfg, warnings
