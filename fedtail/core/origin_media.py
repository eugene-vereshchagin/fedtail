"""A video the user's server wouldn't take, seen on the author's server.

A server that can't carry a remote video (too big, a type it doesn't know) passes the
post on with the attachment as `unknown`, with no picture and no copy — only its address
on the author's server: every interface drew a file line. Here the author's server is
asked, once per post and without a token (`feed.media_from_origin`), for its picture,
length and size: first the post's ActivityPub object (a PeerTube video is the object
itself; a Mastodon attachment may carry an `icon`), then, with no picture from it, its
public API when the address looks like a Mastodon post's. The answer is kept (a month; a
nothing — a day) and the post comes out of `media_filled` with the attachment drawn as a
video, in every interface (view.entry asks it, as it asks emoji_filled); played from the
author's server on a click. The lanes are drawn anew when an answer comes.

A video with no picture anywhere gets one taken from the video itself
(`feed.frame_from_video`, core/videoframe.py: ffmpeg, or the phone's own decoder in
`Core.frame_grabber`), put in the pictures' disk cache; and its size is asked of the file's
server (a HEAD): the stand-in says "video · 12 MB".
"""

import hashlib
import logging
import os
import re
import time
from urllib.parse import urlsplit

from . import proto, remote, videoframe
from .proto import raw
from .state import CoreState

log = logging.getLogger(__name__)

KEEP_S = 30 * 86400    # what was found, kept this long
RETRY_S = 86400        # nothing found: asked again after this
MEMORY = 500           # posts' answers in memory at once
MARKS = {"bytes", "sized_at", "frame_failed"}  # what _take_frame adds: no answer of the author's
WIDE = 480             # a picture at least this wide is wide enough: the smallest of those


def pick_picture(icon, wide=WIDE):
    """The address of one picture out of an ActivityPub `icon` (or `image`): a picture, a
    link, an address, or a list of them in several sizes — the smallest at least `wide`
    pixels across, else the biggest; "" — none (https addresses only)."""
    found = []
    for i in icon if isinstance(icon, list) else [icon]:
        url = i.get("url") or i.get("href") if isinstance(i, dict) else i
        if isinstance(url, dict):
            url = url.get("href")
        if not (isinstance(url, str) and url.startswith("https://")):
            continue
        try:
            w = int(i.get("width") or 0) if isinstance(i, dict) else 0
        except (TypeError, ValueError):
            w = 0
        found.append((w, url))
    if not found:
        return ""
    enough = sorted(f for f in found if f[0] >= wide)
    return enough[0][1] if enough else max(found, key=lambda f: f[0])[1]


def seconds(text):
    """An ISO 8601 length ("PT889S", "PT1H2M3.5S") — or a number — in seconds; 0 — none."""
    if isinstance(text, (int, float)):
        return float(text)
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
                     str(text or ""))
    if not m:
        return 0.0
    d, h, mi, s = (float(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def _links(url):
    """The addresses an ActivityPub `url` holds (an address, a link, a list of them)."""
    out = []
    for u in url if isinstance(url, list) else [url]:
        u = u.get("href") if isinstance(u, dict) else u
        if isinstance(u, str):
            out.append(u)
    return out


def _num(v):
    try:
        return max(int(v or 0), 0)
    except (TypeError, ValueError):
        return 0


def info_of(obj):
    """What an ActivityPub object (a video itself, or an attachment) says of its
    picture: {kind, preview, duration, width, height, blurhash} — only what it says."""
    kind = "video" if obj.get("type") == "Video" or \
        str(obj.get("mediaType") or "").startswith("video/") else ""
    out = {"kind": kind,
           "preview": pick_picture(obj.get("icon")) or pick_picture(obj.get("image")),
           "duration": seconds(obj.get("duration")), "width": _num(obj.get("width")),
           "height": _num(obj.get("height")), "blurhash": str(obj.get("blurhash") or "")}
    return {k: v for k, v in out.items() if v}


def from_object(obj, wanted):
    """{address: info} for the wanted attachments' addresses, out of a post's ActivityPub
    object: its own attachments (matched by address), or the object itself when it is
    the video (PeerTube): then it is the one wanted video, or the one whose links hold
    the address."""
    if not isinstance(obj, dict):
        return {}
    out = {}
    atts = obj.get("attachment")
    for a in atts if isinstance(atts, list) else [atts]:
        if isinstance(a, dict):
            info = info_of(a)
            for u in _links(a.get("url")):
                if u in wanted and info:
                    out[u] = info
    if obj.get("type") == "Video":
        info = info_of(obj)
        links = set(_links(obj.get("url")))
        for u in wanted:
            if u not in out and (u in links or len(wanted) == 1):
                out[u] = info
    return out


def from_api(infos, wanted):
    """{address: info} for the wanted addresses, out of what the author's server's API
    gave of the post (raw.media_infos): each by its attachment's addresses; the one
    wanted of the one given — whatever it is called."""
    out = {}
    for want in wanted:
        hit = next((inf for urls, inf in infos if want in urls), None)
        if hit is None and len(infos) == len(wanted) == 1:
            hit = infos[0][1]
        if hit:
            out[want] = {k: v for k, v in hit.items() if v}
    return out


class OriginMediaMixin(CoreState):
    def media_filled(self, st):
        """The post with its attachments the server couldn't carry drawn as videos (their
        picture, length, size from the author's server, when known); None — nothing to
        change (then the post not asked yet is asked, and the lanes drawn anew when it is
        answered). Only a post of another server, only with the switch on."""
        if not isinstance(st, dict) or not self.cfg["feed"].get("media_from_origin", True):
            return None
        post = raw.real(st)
        media = raw.media(post)
        todo = [(i, w) for i, m in enumerate(media) if (w := raw.media_unseen(m))]
        if not todo:
            return None
        known = self._origin_media_known(str(post.get("uri") or ""), todo)
        out, changed = list(media), False
        for i, want in todo:
            info = dict(known.get(want) or {})
            if info.get("preview") == videoframe.frame_key(want) and \
                    not self._frame_path(want).exists():
                del info["preview"]  # the cache was cleaned: taken again (_frames_wanted)
            if not info.get("kind") and raw.video_name(want):
                info["kind"] = "video"  # the file's name says so: no need to ask for that
            if info:
                out[i] = raw.media_with(media[i], info)
                changed = True
        if not changed:
            return None
        filled = raw.with_media(post, out)
        return raw.with_boosted(st, filled) if raw.boosted(st) else filled

    def _origin_media_known(self, uri, todo):
        """What is known of the attachments of the post at uri ({address: info}); a post
        not known yet — or whose answer is old — is asked in the background, once."""
        state = self._origin_media
        host = (urlsplit(uri).hostname or "").lower() if uri.startswith("https://") else ""
        if not host or host in self._own_hosts():
            return {}
        with state["lock"]:
            got = state["got"].get(uri)
        if got is None:
            got = (self.store.kv_get(f"origin_media:{uri}") or {}) if self.store else {}
            with state["lock"]:
                state["got"][uri] = got
                while len(state["got"]) > MEMORY:
                    state["got"].popitem(last=False)
        items = got.get("items") or {}
        told = any(set(i) - MARKS for i in items.values())  # the marks of _take_frame aren't
        fresh = time.time() - float(got.get("at") or 0) < (KEEP_S if told else RETRY_S)
        if not fresh:
            with state["lock"]:
                ask = uri not in state["asked"]
                state["asked"].add(uri)
            if ask:  # out of the lock: the job takes it too
                self.bg.submit(self._ask_origin_media, uri, [w for _i, w in todo])
            with state["lock"]:
                got = state["got"].get(uri) or got  # a job done at once (a test) is seen
        else:
            self._frames_wanted(uri, got, [w for _i, w in todo])
        return got.get("items") or {}

    def _frame_path(self, url):
        """Where the still frame of the video at url lives in the pictures' cache."""
        name = hashlib.sha1(videoframe.frame_key(url).encode()).hexdigest()
        return self.paths.cache_dir / name

    def _frames_wanted(self, uri, got, wanted):
        """Videos of the post with no picture (or whose taken frame is gone from the cache)
        get their frame taken and their size asked, in the background, one job at a time
        for each; a failure is not tried again for RETRY_S."""
        if not self.cfg["feed"].get("media_from_origin", True):
            return
        grab = bool(self.cfg["feed"].get("frame_from_video", True) and self.frame_grabber)
        state, items, now = self._origin_media, got.get("items") or {}, time.time()
        for w in wanted:
            info = items.get(w) or {}
            if info.get("kind") != "video" and not raw.video_name(w):
                continue
            pic = info.get("preview")
            if pic and (pic != videoframe.frame_key(w) or self._frame_path(w).exists()):
                continue  # a picture, the author's server's or ours
            frame = grab and now - float(info.get("frame_failed") or 0) >= RETRY_S
            size = not info.get("bytes") and now - float(info.get("sized_at") or 0) >= RETRY_S
            if not (frame or size):
                continue
            with state["lock"]:
                if (uri, w) in state["framing"]:
                    continue
                state["framing"].add((uri, w))
            self.frames.submit(self._take_frame, uri, w, frame, size)

    def _take_frame(self, uri, url, frame, size):
        """The still frame of the video at url taken (frame), its size asked (size); kept
        with the post's answer, the lanes drawn anew."""
        state = self._origin_media
        own = self._own_hosts()
        new = {}
        try:
            if not videoframe.check_url(url, own):  # never to a private network, nor ours
                new = {"frame_failed": time.time(), "sized_at": time.time()}
            else:
                if size:
                    new["sized_at"] = time.time()
                    try:
                        new["bytes"] = videoframe.head_size(url, own)
                    except Exception as e:  # noqa: BLE001 — a server that won't tell
                        log.info("video size %s: %s", urlsplit(url).hostname,
                                 e.__class__.__name__)
                if frame:
                    if self._grab_frame(url):
                        new["preview"] = videoframe.frame_key(url)
                    else:
                        new["frame_failed"] = time.time()
        finally:
            with state["lock"]:
                state["framing"].discard((uri, url))
        new = {k: v for k, v in new.items() if v}
        if not new:
            return
        with state["lock"]:
            got = state["got"].get(uri)
            if got is None:
                return
            items = dict(got.get("items") or {})
            items[url] = {**(items.get(url) or {}), **new}
            got = {**got, "items": items}
            state["got"][uri] = got
        if self.store:
            self.store.kv_set(f"origin_media:{uri}", got)
        if new.get("preview") or new.get("bytes"):
            self.fill_gen += 1  # the lanes stand as they are, their cards are made anew
            self.emit("lanes_updated", {lane.name: [] for lane in self.lanes})

    def _grab_frame(self, url):
        """True when the frame of the video at url is in the cache now."""
        path = self._frame_path(url)
        if path.exists():
            return True
        part = path.with_name(path.name + ".grab")
        video = path.with_name(path.name + ".vid")  # the video's head: the grabber's input
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # the network is ours (remote.open_url: redirects checked, pinned, capped);
            # the decoder only ever gets a local file
            if not videoframe.download(url, video):
                return False
            if not (self.frame_grabber(str(video), part) and part.stat().st_size > 0):
                return False
            from . import imagesniff
            if imagesniff.readable(part.read_bytes())[0] is None:
                return False
            os.replace(part, path)
            return True
        except Exception as e:  # noqa: BLE001 — whatever a decoder does: no frame
            log.info("video frame %s: %s", urlsplit(url).hostname, e.__class__.__name__)
            return False
        finally:
            part.unlink(missing_ok=True)
            video.unlink(missing_ok=True)

    def _origin_api_json(self, url):
        """A stranger's public API: no token, short timeout, public https addresses only,
        the size capped (see remote)."""
        from ..version import USER_AGENT
        return remote.get_json(url, headers={"User-Agent": USER_AGENT,
                                             "Accept": "application/json"},
                               own_hosts=self._own_origins())

    def _ask_origin_media(self, uri, wanted):
        state = self._origin_media
        found = {}
        try:
            found = from_object(self._origin_json(uri), set(wanted))
            if any(not (found.get(w) or {}).get("preview") for w in wanted):
                api = proto.urls.status(uri)
                doc = self._origin_api_json(api) if api else None
                for w, info in from_api(raw.media_infos(doc), wanted).items():
                    if not (found.get(w) or {}).get("preview"):
                        found[w] = {**(found.get(w) or {}), **info}
        except Exception as e:  # noqa: BLE001 — a server that can't be reached: no picture
            log.info("origin media %s: %s", urlsplit(uri).hostname, e.__class__.__name__)
        got = {"at": time.time(), "items": found}
        with state["lock"]:
            state["got"][uri] = got
            state["asked"].discard(uri)
        if self.store:
            self.store.kv_set(f"origin_media:{uri}", got)
        log.info("origin media %s: %d", urlsplit(uri).hostname, len(found))
        if found:
            self.fill_gen += 1  # the lanes stand as they are, their cards are made anew
            self.emit("lanes_updated", {lane.name: [] for lane in self.lanes})
        self._frames_wanted(uri, got, wanted)
