"""A still frame taken from a video, and the video file's size.

Some servers (Akkoma, Pleroma) make no picture for a video, and the author's server hands
none either: the card would be a grey stand-in. Here the picture is taken from the video
itself, on the author's server: `ffmpeg` on a computer (`ffmpeg_grabber`), the system's own
decoder on the phone (the bridge puts its function in `Core.frame_grabber`). A grabber is
`grab(url, out_path) -> bool`: the JPEG written to out_path, or False. The core calls it
only after `check_url` (https, a public address, not the user's own server), so both
kinds get the same rule; no token goes anywhere. The frame lives in the pictures' shared
disk cache under the sha1 of `frame_key(url)`, the synthetic address that names it.
"""

import logging
import os
import shutil
import subprocess
from urllib.parse import urljoin, urlsplit

from . import remote

log = logging.getLogger(__name__)

FRAME_MARK = "#fedtail-frame"
TIMEOUT_S = 25          # one grab, at most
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


def ffmpeg_argv(url, out, seek):
    """The command line for one frame of the video at url, `seek` seconds in."""
    from ..version import USER_AGENT
    return ["ffmpeg", "-nostdin", "-loglevel", "error",
            "-protocol_whitelist", "https,tls,tcp", "-rw_timeout", "15000000",
            "-user_agent", USER_AGENT, "-ss", str(seek), "-i", url, "-frames:v", "1",
            "-vf", f"scale='min({WIDE},iw)':-2", "-q:v", "4", "-f", "image2", "-c:v",
            "mjpeg", "-y", str(out)]


def ffmpeg_grabber():
    """A `grab(url, out_path) -> bool` using ffmpeg, or None when there is no ffmpeg."""
    exe = shutil.which("ffmpeg")
    if not exe:
        return None

    def grab(url, out_path):
        out = str(out_path)
        part = out + ".part"
        for seek in (1, 0):  # a clip shorter than a second has nothing at 1 s
            try:
                argv = ffmpeg_argv(url, part, seek)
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


def head_size(url, own_hosts=()):
    """The file's size in bytes from a HEAD (no token, public https addresses only,
    redirects followed by hand and checked); 0 — not told."""
    import requests

    from ..version import USER_AGENT
    session = remote.pinned(requests.Session(), {h.lower() for h in own_hosts})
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
