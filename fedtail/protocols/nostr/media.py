"""Pictures for Nostr posts (stage N3): a file put on a media server, its address and
metadata given back for the note's text and its ``imeta`` tag (NIP-92).

Two kinds of server, tried in this order on each: Blossom (BUD-01/02: ``PUT /upload``,
the body the file itself, an ``Authorization: Nostr <base64 of a kind 24242 event>``
naming the file's SHA-256) and NIP-96 (``/.well-known/nostr/nip96.json`` says where to
POST, the file as a form, NIP-98's kind 27235 event as the authorization). The servers
are the user's own list (BUD-03, kind 10063) first, then ``nostr.media_servers``.
Nothing is sent that isn't the file and the signed authorization; the account's key
never leaves the signer.
"""

import base64
import hashlib
import json
import logging
import os
import time

log = logging.getLogger(__name__)

BLOSSOM_AUTH = 24242   # BUD-01: an authorization event
HTTP_AUTH = 27235      # NIP-98: an HTTP request authorized
SERVER_LIST = 10063    # BUD-03: where a person keeps their files
AUTH_TTL = 300         # seconds an authorization stays good
PROCESSING_WAIT_S = 90  # NIP-96: a server still making the file ready, waited so long


class UploadError(Exception):
    """No server took the file; the words say why (each server's answer)."""


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def _header(signed):
    return "Nostr " + base64.b64encode(json.dumps(signed, separators=(",", ":"))
                                       .encode()).decode()


def _norm(server):
    s = str(server or "").strip().rstrip("/")
    if s and "//" not in s:
        s = "https://" + s
    return s if s.startswith(("https://", "http://")) else ""


def servers_of(ev):
    """BUD-03: the servers of a kind 10063 event, in its order."""
    if not isinstance(ev, dict):
        return []
    return [u for u in (_norm(t[1]) for t in ev.get("tags") or ()
                        if isinstance(t, list) and len(t) > 1 and t[0] == "server") if u]


def dims(path):
    """(width, height) of a picture or None — Pillow, when it can read it."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:  # noqa: BLE001 — a video, a sound, no Pillow
        return None


def blossom(session, server, data, mime, name, sign, timeout=120):
    """BUD-02 upload → the blob's descriptor {url, sha256, size, type}. Raises
    UploadError(status, words) on a refusal; 404/405 mean "not a Blossom server"."""
    x = sha256_hex(data)
    auth = sign({"kind": BLOSSOM_AUTH, "content": f"Upload {name}",
                 "tags": [["t", "upload"], ["x", x],
                          ["expiration", str(int(time.time()) + AUTH_TTL)]]})
    r = session.put(server + "/upload", data=data, timeout=timeout,
                    headers={"Authorization": _header(auth), "Content-Type": mime,
                             "X-SHA-256": x, "User-Agent": "fedtail"})
    if not r.ok:
        raise UploadError(r.status_code, (r.headers.get("X-Reason") or r.text or "")[:200])
    got = r.json()
    if not isinstance(got, dict) or not got.get("url"):
        raise UploadError(502, "no address in the answer")
    # a server that strips a picture's metadata gives another hash: its own is the file's
    return dict(got, sha256=got.get("sha256") or x)


def nip96(session, server, data, mime, name, sign, alt="", timeout=120):
    """NIP-96 upload → {url, sha256, type, dim}. UploadError on a refusal, 404 when the
    server has no NIP-96 page."""
    r = session.get(server + "/.well-known/nostr/nip96.json", timeout=20,
                    headers={"User-Agent": "fedtail"})
    if not r.ok:
        raise UploadError(404, "no NIP-96 here")
    info = r.json() if r.content else {}
    api = str((info or {}).get("api_url") or "")
    if not api and (info or {}).get("delegated_to_url"):
        return nip96(session, _norm(info["delegated_to_url"]), data, mime, name, sign, alt,
                     timeout)
    if not api.startswith(("https://", "http://")):
        raise UploadError(404, "no NIP-96 here")
    x = sha256_hex(data)
    auth = sign({"kind": HTTP_AUTH, "content": "",
                 "tags": [["u", api], ["method", "POST"], ["payload", x]]})
    form = {"content_type": mime, "size": str(len(data))}
    if alt:
        form["alt"] = alt
    r = session.post(api, data=form, files={"file": (name, data, mime)}, timeout=timeout,
                     headers={"Authorization": _header(auth), "User-Agent": "fedtail"})
    got = r.json() if r.content else {}
    waited = 0.0
    while r.status_code == 202 and isinstance(got, dict) and got.get("processing_url") \
            and waited < PROCESSING_WAIT_S:
        time.sleep(2)
        waited += 2
        r = session.get(got["processing_url"], timeout=20, headers={"User-Agent": "fedtail"})
        got = r.json() if r.content else {}
    if not r.ok or not isinstance(got, dict) or got.get("status") == "error":
        raise UploadError(r.status_code if not r.ok else 502,
                          str((got or {}).get("message") or r.text or "")[:200])
    tags = ((got.get("nip94_event") or {}).get("tags")) or []
    fields = {t[0]: t[1] for t in tags if isinstance(t, list) and len(t) > 1}
    if not fields.get("url"):
        raise UploadError(502, "no address in the answer")
    return {"url": fields["url"], "sha256": fields.get("x") or fields.get("ox") or x,
            "type": fields.get("m") or mime, "dim": fields.get("dim", "")}


def upload(session, servers, path, mime, sign, alt=""):
    """The file put on the first server that takes it → {url, sha256, type, size, dim}.
    UploadError with every server's answer when none does."""
    with open(path, "rb") as f:
        data = f.read()
    name = os.path.basename(path)
    said = []
    for server in servers:
        for how in (blossom, nip96):
            try:
                got = how(session, server, data, mime, name, sign) if how is blossom \
                    else how(session, server, data, mime, name, sign, alt)
            except UploadError as e:
                status, words = e.args[0], e.args[1] if len(e.args) > 1 else ""
                if how is blossom and status in (404, 405, 501):
                    continue  # not a Blossom server: perhaps NIP-96
                said.append(f"{server}: {status} {words}".strip())
                break
            except Exception as e:  # noqa: BLE001 — the network, a page not JSON
                said.append(f"{server}: {type(e).__name__}")
                break
            log.info("nostr: a file put on %s (%s)", server, how.__name__)
            size = dims(path)
            return {"url": got["url"], "sha256": got.get("sha256") or sha256_hex(data),
                    "type": got.get("type") or mime, "size": len(data),
                    "dim": got.get("dim") or (f"{size[0]}x{size[1]}" if size else "")}
    raise UploadError(502, "; ".join(said) or "no media server (nostr.media_servers)")


def imeta_tag(m, alt=""):
    """NIP-92: the imeta tag of an uploaded file."""
    tag = ["imeta", "url " + m["url"]]
    if m.get("type"):
        tag.append("m " + m["type"])
    if m.get("sha256"):
        tag.append("x " + m["sha256"])
    if m.get("dim"):
        tag.append("dim " + m["dim"])
    if alt:
        tag.append("alt " + " ".join(str(alt).split()))
    return tag
