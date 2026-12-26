"""Zaps (stage N6, NIP-57): bitcoin paid over Lightning to a post's author, the
payment's receipt (kind 9735) published by the author's wallet service.

Read: each post's receipts counted — how many zaps and how many sats (the invoice's
own amount, BOLT-11) — and shown as one reaction, "⚡<sats>", its count the zaps: the
reactions are drawn by every interface already, so zaps need no screen of their own.

Sent only with ``nostr.zaps`` on and a wallet given (NIP-47, Nostr Wallet Connect: the
``nostr+walletconnect://`` address, kept as the signer's is — a file of the profile's,
0600, never in the config, the log, the report or sync): reacting "⚡" to a post asks
the author's Lightning address (LNURL, lud16/lud06) for an invoice carrying a zap
request (kind 9734, signed, not published) and has the wallet pay it."""

import json
import re

from . import events

ZAP = "⚡"
_BOLT11 = re.compile(r"^ln(?:bc|tb|bcrt|tbs|sb)([0-9]{1,18})([munp]?)1[02-9ac-hj-np-z]+$")
# sats in one of each: (times, over)
_SATS_PER = {"": (100_000_000, 1), "m": (100_000, 1), "u": (100, 1), "n": (1, 10),
             "p": (1, 10_000)}
_ALL_SATS = 21_000_000 * 100_000_000  # there is no more


def invoice_sats(bolt11):
    """A BOLT-11 invoice's amount in sats (whole ones, down); None when it names none."""
    m = _BOLT11.match(str(bolt11 or "").strip().lower())
    if not m:
        return None
    times, over = _SATS_PER[m.group(2)]
    sats = int(m.group(1)) * times // over
    return sats if sats <= _ALL_SATS else None


def receipt(ev, check_sig=True):
    """A zap receipt (kind 9735) → {e (the post), p (whom it paid), sats, sender} or None.
    What NIP-57 (appendix F) lets a reader check without the wallet: the zap request rides
    in the description tag, signed by the sender, for the same person and post, and the
    invoice is for the sum it asked. Whether the receipt's author is the recipient's
    wallet service (its LNURL's nostrPubkey) is the caller's to check (NostrApi._tally)."""
    if ev.get("kind") != events.ZAP_RECEIPT:
        return None
    target = events.tag_value(ev, "e")
    whom = events.tag_value(ev, "p")
    sats = invoice_sats(events.tag_value(ev, "bolt11"))
    if not target or not events._HEX.match(target) or not sats or not whom:
        return None
    req = events.loads(events.tag_value(ev, "description"))
    if not isinstance(req, dict) or req.get("kind") != events.ZAP_REQUEST \
            or not events.valid(req, check_sig):
        return None
    if events.tag_value(req, "p") != whom or events.tag_value(req, "e") not in (None, target):
        return None
    amount = events.tag_value(req, "amount")
    if amount is not None and (not re.fullmatch(r"[0-9]{1,20}", str(amount)) or
                               int(amount) // 1000 != sats):
        return None
    return {"e": target, "p": whom, "sats": sats, "sender": req["pubkey"]}


def lnurl_pubkey(session, endpoint, timeout=5):
    """The key a Lightning address's service signs zap receipts with (its nostrPubkey,
    NIP-57) → hex, or "" when it takes no zaps or can't be asked."""
    try:
        info = session.get(endpoint, timeout=timeout).json()
    except Exception:  # noqa: BLE001 — no answer, not JSON
        return ""
    pk = str((info or {}).get("nostrPubkey") or "").lower() if isinstance(info, dict) else ""
    return pk if (info or {}).get("allowsNostr") and events._HEX.match(pk) else ""


def short(sats):
    """2100 → "2.1k", 1500000 → "1.5M" — a reaction's few letters."""
    for size, mark in ((1_000_000, "M"), (1_000, "k")):
        if sats >= size:
            v = sats / size
            return (f"{v:.1f}".rstrip("0").rstrip(".") if v < 100 else f"{v:.0f}") + mark
    return str(int(sats))


def chip(found, me):
    """A post's receipts ({receipt id: receipt}) → [] or the one reaction showing them."""
    if not found:
        return []
    sats = sum(z["sats"] for z in found.values())
    return [{"name": ZAP + short(sats), "count": len(found),
             "me": bool(me) and any(z["sender"] == me for z in found.values()),
             "zap_sats": sats}]


def is_zap(name):
    return str(name or "").startswith(ZAP)


# ---- sending (nostr.zaps): LNURL for the invoice, NWC (NIP-47) to pay it ---------------
WALLET_FILE = "nostr_wallet.json"
NWC_INFO, NWC_REQUEST, NWC_RESPONSE = 13194, 23194, 23195
PAY_TIMEOUT_S = 60


class ZapError(Exception):
    """A zap that couldn't be made (its words, for the person)."""


class ZapUnsure(ZapError):
    """The wallet was asked and said nothing: the payment may have gone all the same."""


def parse_wallet(text):
    """nostr+walletconnect://<wallet pubkey>?relay=…&secret=<hex>[&lud16=…] → its parts;
    ValueError when it isn't one."""
    from urllib.parse import parse_qs, urlsplit
    u = urlsplit(str(text or "").strip())
    if u.scheme.lower() not in ("nostr+walletconnect", "nostrwalletconnect"):
        raise ValueError("not a wallet")
    pk = (u.netloc or u.path).strip("/").lower()
    q = parse_qs(u.query)
    secret = (q.get("secret") or [""])[0].lower()
    relays = [r for r in (events.norm_relay(x) for x in q.get("relay") or ()) if r]
    if not events._HEX.match(pk) or not events._HEX.match(secret) or not relays:
        raise ValueError("not a wallet")
    return {"wallet": pk, "relays": relays, "secret": secret}


def save_wallet(data_dir, wallet):
    """The wallet's address kept as the signer's is: a file of the profile's, 0600 (left
    out of the bug report: diag.REPORT_SKIP)."""
    import os
    path = os.path.join(str(data_dir), WALLET_FILE)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(wallet, f)
    os.chmod(path, 0o600)


def load_wallet(data_dir):
    import os
    if not data_dir:
        return None
    try:
        with open(os.path.join(str(data_dir), WALLET_FILE)) as f:
            got = json.load(f)
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) and got.get("secret") else None


def lnurl_of(profile):
    """Where a person takes payments (LUD-16 name@domain, or LUD-06's lnurl1…) → the
    LNURL-pay address, or None."""
    lud16 = str((profile or {}).get("lud16") or "").strip()
    if re.match(r"^[\w.+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$", lud16, re.I):
        name, domain = lud16.split("@")
        return f"https://{domain.lower()}/.well-known/lnurlp/{name}"
    lud06 = str((profile or {}).get("lud06") or "").strip().lower()
    if lud06.startswith("lnurl1"):
        from . import bech32
        try:
            _hrp, data = bech32.decode(lud06)
        except (ValueError, TypeError):
            return None
        url = data.decode("utf-8", "replace")
        return url if url.startswith("https://") else None
    return None


def invoice(session, endpoint, msats, zap_request, timeout=15):
    """LNURL-pay (LUD-06, NIP-57): the author's service asked for an invoice of msats
    carrying the zap request → the invoice (BOLT-11)."""
    from urllib.parse import urlencode
    try:
        info = session.get(endpoint, timeout=timeout).json()
    except Exception as e:  # noqa: BLE001 — no answer, not JSON: said
        raise ZapError(f"their Lightning address didn't answer ({type(e).__name__})") from None
    if not isinstance(info, dict) or not info.get("callback"):
        raise ZapError("their Lightning address gave no way to pay")
    if not info.get("allowsNostr") or not events._HEX.match(str(info.get("nostrPubkey"))):
        raise ZapError("their Lightning address takes no zaps")
    lo, hi = int(info.get("minSendable") or 1000), int(info.get("maxSendable") or 10 ** 12)
    if not lo <= msats <= hi:
        raise ZapError(f"they take {lo // 1000}–{hi // 1000} sats")
    cb = str(info["callback"])
    if not cb.startswith("https://"):
        raise ZapError("their Lightning address calls back unsafely")
    url = cb + ("&" if "?" in cb else "?") + urlencode(
        {"amount": msats, "nostr": json.dumps(zap_request)})
    try:
        got = session.get(url, timeout=timeout).json()
    except Exception as e:  # noqa: BLE001
        raise ZapError(f"no invoice came ({type(e).__name__})") from None
    pr = str((got or {}).get("pr") or "")
    if invoice_sats(pr) != msats // 1000:
        raise ZapError("the invoice isn't for the sum asked")
    return pr


def already_paid(e):
    """Does the wallet's refusal say that this invoice was paid before? ("Already being
    paid" doesn't: that payment may yet fail.)"""
    return bool(re.search(r"\balready (been |was |is )?paid\b|\bpaid already\b", str(e), re.I))


def pay(pool, wallet, bolt11, timeout=PAY_TIMEOUT_S):
    """NIP-47: the wallet asked to pay the invoice (kind 23194, encrypted to it with the
    address's own key, NIP-04 — or NIP-44 when the wallet says it can) → its preimage."""
    import secrets
    import threading
    import time

    from . import nip04, nip44
    from .signer import _sign_with, pubkey_of
    sk, wpk, relays = wallet["secret"], wallet["wallet"], wallet["relays"]
    me = pubkey_of(sk)
    v2 = False
    try:
        info = pool.query([{"kinds": [NWC_INFO], "authors": [wpk], "limit": 1}], relays)
        v2 = any("nip44_v2" in str(events.tag_value(e, "encryption") or "").split()
                 for e in info)
    except Exception:  # noqa: BLE001 — no info: NIP-04, as every wallet takes
        pass
    body = json.dumps({"method": "pay_invoice", "params": {"invoice": bolt11},
                       "id": secrets.token_hex(8)})
    if v2:
        content, tags = nip44.encrypt(body, nip44.conversation_key(sk, wpk)), \
            [["p", wpk], ["encryption", "nip44_v2"]]
    else:
        content, tags = nip04.encrypt(body, sk, wpk), [["p", wpk]]
    # a wallet that wakes up later mustn't pay what was given up (NIP-47)
    tags.append(["expiration", str(int(time.time() + timeout))])
    req = _sign_with(sk, {"kind": NWC_REQUEST, "content": content, "tags": tags})
    got, came = {}, threading.Event()

    def on_event(ev):
        if ev.get("pubkey") != wpk or ev.get("kind") != NWC_RESPONSE or \
                events.tag_value(ev, "e") != req["id"]:
            return
        try:
            text = nip44.decrypt(ev["content"], nip44.conversation_key(sk, wpk)) \
                if "?iv=" not in ev["content"] else nip04.decrypt(ev["content"], sk, wpk)
            got.update(json.loads(text))
        except (ValueError, TypeError):
            return
        came.set()
    watch = pool.watch([{"kinds": [NWC_RESPONSE], "#p": [me], "#e": [req["id"]],
                         "since": int(time.time()) - 10}], relays, on_event)
    watch.start()
    try:
        time.sleep(0.3)
        sent = pool.publish(req, relays)
        # a connection lost after it was sent: the relay may well have it
        if not any(ok or w in ("no answer", "connection lost") for ok, w in sent.values()):
            raise ZapError("the wallet's relay took no request")
        if not came.wait(timeout):
            raise ZapUnsure("the wallet didn't answer: the payment may have gone — look "
                            "in the wallet before trying again")
    finally:
        watch.stop()
    if got.get("error"):
        err = got["error"]
        raise ZapError("the wallet refused: " + str(err.get("message") if isinstance(err, dict)
                                                     else err)[:200])
    return str((got.get("result") or {}).get("preimage") or "")
