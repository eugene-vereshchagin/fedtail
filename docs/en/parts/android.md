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
