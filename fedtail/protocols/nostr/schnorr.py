"""BIP-340 Schnorr signatures on secp256k1: an event's signature checked (NIP-01).

Pure Python, after BIP-340's reference code with Jacobian coordinates — a few
milliseconds an event, so the client checks each event once and remembers it. When the
``coincurve`` package is there (libsecp256k1), it does the work instead, a hundred times
faster; it is not required (Debian has no package of it)."""

import hashlib

P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
     0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)

try:  # pragma: no cover — only where the package is installed
    from coincurve import PublicKeyXOnly as _XOnly
except Exception:  # noqa: BLE001 — ImportError, or a broken build of it
    _XOnly = None


def tagged_hash(tag, msg):
    t = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(t + t + msg).digest()


# points in Jacobian coordinates (X, Y, Z); None is the point at infinity
def _double(p):
    if p is None or p[1] == 0:
        return None
    x, y, z = p
    ysq = y * y % P
    s = 4 * x * ysq % P
    m = 3 * x * x % P
    nx = (m * m - 2 * s) % P
    ny = (m * (s - nx) - 8 * ysq * ysq) % P
    nz = 2 * y * z % P
    return nx, ny, nz


def _add(p, q):
    if p is None:
        return q
    if q is None:
        return p
    x1, y1, z1 = p
    x2, y2, z2 = q
    z1s, z2s = z1 * z1 % P, z2 * z2 % P
    u1, u2 = x1 * z2s % P, x2 * z1s % P
    s1, s2 = y1 * z2s * z2 % P, y2 * z1s * z1 % P
    if u1 == u2:
        return _double(p) if s1 == s2 else None
    h, r = (u2 - u1) % P, (s2 - s1) % P
    h2 = h * h % P
    h3 = h * h2 % P
    u1h2 = u1 * h2 % P
    nx = (r * r - h3 - 2 * u1h2) % P
    ny = (r * (u1h2 - nx) - s1 * h3) % P
    nz = h * z1 * z2 % P
    return nx, ny, nz


def _mul(p, n):
    r = None
    while n:
        if n & 1:
            r = _add(r, p)
        p = _double(p)
        n >>= 1
    return r


def _affine(p):
    if p is None:
        return None
    x, y, z = p
    zi = pow(z, P - 2, P)
    zi2 = zi * zi % P
    return x * zi2 % P, y * zi2 * zi % P


def lift_x(x):
    if x >= P:
        return None
    c = (pow(x, 3, P) + 7) % P
    y = pow(c, (P + 1) // 4, P)
    if y * y % P != c:
        return None
    return x, y if y % 2 == 0 else P - y


def verify(pubkey, msg, sig):
    """BIP-340: is `sig` (64 bytes) `pubkey`'s (32 bytes, x only) signature of `msg`?"""
    if len(pubkey) != 32 or len(sig) != 64:
        return False
    if _XOnly is not None:  # pragma: no cover
        try:
            return bool(_XOnly(pubkey).verify(sig, msg))
        except Exception:  # noqa: BLE001 — a key that isn't one
            return False
    pk = lift_x(int.from_bytes(pubkey, "big"))
    r = int.from_bytes(sig[:32], "big")
    s = int.from_bytes(sig[32:], "big")
    if pk is None or r >= P or s >= N:
        return False
    e = int.from_bytes(tagged_hash("BIP0340/challenge", sig[:32] + pubkey + msg), "big") % N
    jp = (pk[0], pk[1], 1)
    point = _add(_mul((G[0], G[1], 1), s), _mul(jp, N - e))
    a = _affine(point)
    return a is not None and a[1] % 2 == 0 and a[0] == r


# ---- signing: the tests' events only (N2 brings keys of people's own) --------------------
def pubkey_of(secret):
    """The x-only public key (32 bytes) of a secret key (32 bytes)."""
    d = int.from_bytes(secret, "big")
    if not 0 < d < N:
        raise ValueError("bad secret key")
    return _affine(_mul((G[0], G[1], 1), d))[0].to_bytes(32, "big")


def sign(secret, msg, aux=b"\0" * 32):
    """BIP-340 signature (64 bytes) — used by the tests to make events; fedtail itself
    signs nothing before stage N2."""
    d0 = int.from_bytes(secret, "big")
    if not 0 < d0 < N:
        raise ValueError("bad secret key")
    x, y = _affine(_mul((G[0], G[1], 1), d0))
    d = d0 if y % 2 == 0 else N - d0
    t = (d ^ int.from_bytes(tagged_hash("BIP0340/aux", aux), "big")).to_bytes(32, "big")
    px = x.to_bytes(32, "big")
    k0 = int.from_bytes(tagged_hash("BIP0340/nonce", t + px + msg), "big") % N
    if k0 == 0:
        raise ValueError("bad nonce")
    rx, ry = _affine(_mul((G[0], G[1], 1), k0))
    k = k0 if ry % 2 == 0 else N - k0
    rb = rx.to_bytes(32, "big")
    e = int.from_bytes(tagged_hash("BIP0340/challenge", rb + px + msg), "big") % N
    return rb + ((k + e * d) % N).to_bytes(32, "big")
