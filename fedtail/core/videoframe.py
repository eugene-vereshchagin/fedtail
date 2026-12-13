"""A still frame taken from a video, and the video file's size.

Some servers (Akkoma, Pleroma) make no picture for a video, and the author's server hands
none either: the card would be a grey stand-in. Here the picture is taken from the video
itself, on the author's server: `ffmpeg` on a computer (`ffmpeg_grabber`), the system's own
decoder on the phone (the bridge puts its function in `Core.frame_grabber`). A grabber is
`grab(video_path, out_path) -> bool`: a LOCAL file in, the JPEG written to out_path, or
False. A decoder never opens the network (it resolves, follows redirects and playlists
by itself, beyond remote's checks): the core downloads the video through
`remote.open_url` (`download`: every redirect checked and pinned, a size cap, a 0600
file) and hands the grabber the file. `check_url` (https, a public address, not the
user's own server) stays as the cheap early refusal; no token goes anywhere. The frame
lives in the pictures' shared disk cache under the sha1 of `frame_key(url)`, the synthetic
address that names it.
"""

import logging
import os
import shutil
import subprocess
import time
from urllib.parse import urljoin, urlsplit

from . import remote

log = logging.getLogger(__name__)

FRAME_MARK = "#fedtail-frame"
TIMEOUT_S = 25          # one grab, at most
FETCH_MAX = 64 << 20    # the first this-many bytes of a video are enough for a frame
FETCH_S = 90            # the whole download, at most
WIDE = 640              # the frame is scaled down to this width, never up


def frame_key(url):
    """The synthetic address whose sha1 names the cached frame of the video at url."""
    return url + FRAME_MARK


def check_url(url, own_hosts=()):
    """True when url may be handed to a grabber or asked for its size: https, a public
    address, a host that is not the user's own server."""
    host = (urlsplit(str(url)).hostname or "").rstrip(".").lower()
    if not host or host in {h.lower() for h in own_hosts}:
        return False
    try:
        remote.check(url)
    except remote.Refused:
        return False
    return True


def container(head):
    """The demuxers a downloaded file's first bytes allow, or "" (not a video container we
    know). Forced with -f: a playlist, a concat script or a "reference" file is never read
    as one — whatever the file says, ffmpeg gets no chance to open a path or an address."""
    if head[4:8] in (b"ftyp", b"moov", b"mdat", b"free", b"wide", b"skip"):
        return "mov,mp4,m4a,3gp,3g2,mj2"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "matroska,webm"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return "avi"
    if head[:3] == b"FLV":
        return "flv"
    return ""


def ffmpeg_argv(path, out, seek, fmt):
    """The command line for one frame of the local file at path (container fmt), `seek`
    seconds in. Nothing but `file` may be opened."""
    return ["ffmpeg", "-nostdin", "-loglevel", "error",
            "-protocol_whitelist", "file", "-f", fmt, "-ss", str(seek), "-i", str(path),
            "-frames:v", "1",
            "-vf", f"scale='min({WIDE},iw)':-2", "-q:v", "4", "-f", "image2", "-c:v",
            "mjpeg", "-y", str(out)]


def ffmpeg_grabber():
    """A `grab(video_path, out_path) -> bool` using ffmpeg on a local file, or None when
    there is no ffmpeg. Given an address (anything with a scheme) it does nothing."""
    exe = shutil.which("ffmpeg")
    if not exe:
        return None

    def grab(video_path, out_path):
        out = str(out_path)
        part = out + ".part"
        path = str(video_path)
        if "://" in path or not os.path.isfile(path):
            return False  # the network is not ffmpeg's to open
        try:
            with open(path, "rb") as f:
                fmt = container(f.read(16))
        except OSError:
            return False
        if not fmt:
            return False
        for seek in (1, 0):  # a clip shorter than a second has nothing at 1 s
            try:
                argv = ffmpeg_argv(os.path.abspath(path), part, seek, fmt)
                argv[0] = exe
                subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=TIMEOUT_S, check=False)
                if os.path.getsize(part) > 0:
                    os.replace(part, out)
                    return True
            except (OSError, subprocess.SubprocessError) as e:
                log.info("ffmpeg frame: %s", e.__class__.__name__)
            finally:
                try:
                    os.unlink(part)
                except OSError:
                    pass
        return False
    return grab


def download(url, dest, *, limit=FETCH_MAX, deadline=FETCH_S):
    """The first `limit` bytes of the video at url into the file dest (mode 0600), a piece
    at a time: through remote.open_url — https, public addresses only, the user's own
    server not excepted, each redirect checked and pinned. A video longer than limit is
    cut there (a frame needs the head; a file whose index is at its end gives none, and
    is tried again another day). Raises Refused / RequestException; the caller removes
    dest."""
    import requests

    from ..version import USER_AGENT
    t = time.monotonic()
    session = requests.Session()
    with remote.open_url(session, url, timeout=(6, 30), schemes=("https",), own_hosts=(),
                         headers={"User-Agent": USER_AGENT}) as r:
        if r.status_code != 200:
            raise remote.Refused(f"answer {r.status_code}")
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        size = 0
        with os.fdopen(fd, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk[:max(limit - size, 0)])
                size += len(chunk)
                if size >= limit or time.monotonic() - t > deadline:
                    break
    return min(size, limit)


def head_size(url, own_hosts=()):
    """The file's size in bytes from a HEAD (no token, public https addresses only,
    redirects followed by hand and checked); 0 — not told."""
    import requests

    from ..version import USER_AGENT
    session = remote.pinned(requests.Session())
    for _ in range(remote.MAX_REDIRECTS + 1):
        if not check_url(url, own_hosts):
            return 0
        r = session.head(url, timeout=8, headers={"User-Agent": USER_AGENT},
                         allow_redirects=False)
        try:
            if r.is_redirect and r.headers.get("Location"):
                url = urljoin(url, r.headers["Location"])
                continue
            size = r.headers.get("Content-Length") or ""
            return int(size) if r.status_code == 200 and size.isdigit() else 0
        finally:
            r.close()
    return 0
