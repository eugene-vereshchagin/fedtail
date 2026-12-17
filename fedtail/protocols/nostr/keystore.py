"""Where a Nostr account's secret key is kept: the system's keyring, never the config, the
log, auth.json or the bug report (docs/en/dev/protocols.md, "Nostr", N2).

The first that works (``nostr.keyring``, CHOICES) of: ``secretstorage`` and the
``secret-tool`` command (libsecret-tools) — the Secret Service: GNOME Keyring, KeePassXC,
KWallet 6 —, the ``keyring`` module (macOS Keychain, Windows Credential Locker…), KDE's
``kwallet-query``. None — a key can't be kept here: a remote
signer (NIP-46, signer.py) still works. A secret goes to a command on its standard input,
never on its command line (where other users' ``ps`` would see it)."""

import json
import logging
import os
import shutil
import subprocess
import sys

log = logging.getLogger(__name__)

SERVICE = "fedtail-nostr"
KWALLET_FOLDER = "Passwords"
TIMEOUT_S = 60  # the keyring may ask to be unlocked: a person types a password


class NoKeyring(Exception):
    """No keyring to keep a key in (or it refused)."""


def _run(args, stdin=None):
    try:
        r = subprocess.run(args, input=stdin, capture_output=True, text=True,
                           timeout=TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise NoKeyring(f"{args[0]}: {e}") from None
    if r.returncode != 0:
        raise NoKeyring(f"{args[0]}: {(r.stderr or r.stdout).strip()[:200]}")
    return r.stdout


class _KeyringModule:
    name = "keyring"

    @staticmethod
    def usable():
        try:
            import keyring
            from keyring.backends import fail
        except ImportError:
            return False
        return not isinstance(keyring.get_keyring(), fail.Keyring)

    @staticmethod
    def put(account, secret):
        import keyring
        keyring.set_password(SERVICE, account, secret)

    @staticmethod
    def get(account):
        import keyring
        return keyring.get_password(SERVICE, account)

    @staticmethod
    def drop(account):
        import keyring
        try:
            keyring.delete_password(SERVICE, account)
        except keyring.errors.PasswordDeleteError:
            pass


class _SecretStorage:
    name = "secretstorage"

    @staticmethod
    def usable():
        try:
            import secretstorage
            with secretstorage.dbus_init() as bus:
                return secretstorage.check_service_availability(bus)
        except Exception:  # noqa: BLE001 — no module, no session bus, no service
            return False

    @staticmethod
    def _items(bus, account):
        import secretstorage
        coll = secretstorage.get_default_collection(bus)
        if coll.is_locked():
            coll.unlock()
        return coll, list(coll.search_items({"service": SERVICE, "account": account}))

    @classmethod
    def put(cls, account, secret):
        import secretstorage
        with secretstorage.dbus_init() as bus:
            coll, _i = cls._items(bus, account)
            coll.create_item(f"fedtail: Nostr {account[:16]}…",
                             {"service": SERVICE, "account": account},
                             secret.encode(), replace=True)

    @classmethod
    def get(cls, account):
        import secretstorage
        with secretstorage.dbus_init() as bus:
            _c, items = cls._items(bus, account)
            return items[0].get_secret().decode() if items else None

    @classmethod
    def drop(cls, account):
        import secretstorage
        with secretstorage.dbus_init() as bus:
            for item in cls._items(bus, account)[1]:
                item.delete()


class _SecretTool:
    name = "secret-tool"

    @staticmethod
    def usable():
        return bool(shutil.which("secret-tool"))

    @staticmethod
    def put(account, secret):
        _run(["secret-tool", "store", f"--label=fedtail: Nostr {account[:16]}…",
              "service", SERVICE, "account", account], stdin=secret)

    @staticmethod
    def get(account):
        try:
            got = _run(["secret-tool", "lookup", "service", SERVICE, "account", account])
        except NoKeyring:
            return None  # (also: "no such secret")
        return got.strip() or None

    @staticmethod
    def drop(account):
        try:
            _run(["secret-tool", "clear", "service", SERVICE, "account", account])
        except NoKeyring:
            pass


class _KWallet:
    name = "kwallet"

    @staticmethod
    def usable():
        return bool(shutil.which("kwallet-query")) and sys.platform.startswith("linux")

    @staticmethod
    def _wallet():
        try:
            out = _run(["gdbus", "call", "--session", "--dest", "org.kde.kwalletd6",
                        "--object-path", "/modules/kwalletd6",
                        "--method", "org.kde.KWallet.networkWallet"])
            name = out.strip().strip("(),'\" ")
            return name or "kdewallet"
        except NoKeyring:
            return "kdewallet"

    @classmethod
    def put(cls, account, secret):
        _run(["kwallet-query", "-w", f"{SERVICE}:{account}", "-f", KWALLET_FOLDER,
              cls._wallet()], stdin=secret)

    @classmethod
    def get(cls, account):
        try:
            got = _run(["kwallet-query", "-r", f"{SERVICE}:{account}", "-f", KWALLET_FOLDER,
                        cls._wallet()])
        except NoKeyring:
            return None
        return got.strip() or None

    @classmethod
    def drop(cls, account):
        # kwallet-query can't delete: the entry is emptied
        try:
            _run(["kwallet-query", "-w", f"{SERVICE}:{account}", "-f", KWALLET_FOLDER,
                  cls._wallet()], stdin="")
        except NoKeyring:
            pass


class _File:
    """A file of the profile's own, nostr_key.json, mode 0600, beside auth.json (where a
    server's token is kept the same way): nostr.keyring = "file" only, never by itself —
    the key lies there as it is, as safe as the disk (an encrypted one: the author's
    choice, 17.12). Not the config: that one is shown, copied, sent with bug reports."""

    name = "file"
    FILE = "nostr_key.json"

    @staticmethod
    def usable():
        return True

    @classmethod
    def _read(cls, where):
        try:
            with open(os.path.join(where, cls.FILE), encoding="utf-8") as f:
                got = json.load(f)
        except (OSError, ValueError):
            return {}
        return got if isinstance(got, dict) else {}

    @classmethod
    def _write(cls, where, keys):
        os.makedirs(where, exist_ok=True)
        path = os.path.join(where, cls.FILE)
        tmp = path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(keys, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)

    @classmethod
    def put(cls, account, secret, where):
        if not where:
            raise NoKeyring("file: no profile folder")
        keys = cls._read(where)
        keys[account] = secret
        cls._write(where, keys)

    @classmethod
    def get(cls, account, where):
        return cls._read(where).get(account) if where else None

    @classmethod
    def drop(cls, account, where):
        if where:
            keys = cls._read(where)
            if keys.pop(account, None) is not None:
                cls._write(where, keys)


# nostr.keyring: which keyrings may be used, in this order. "auto": the Secret Service
# first (GNOME Keyring, KeePassXC: its "Login" collection is opened by logging in, so
# nothing asks for a password), then the keyring module (macOS, Windows), KWallet last
# (it asks for its own password, 17.12)
CHOICES = {
    "auto": ("secretstorage", "secret-tool", "keyring", "kwallet"),
    "secret-service": ("secretstorage", "secret-tool"),
    "keyring": ("keyring",),
    "kwallet": ("kwallet",),
    "file": ("file",),
}
BACKENDS: list = [_SecretStorage, _SecretTool, _KeyringModule, _KWallet, _File]
_chosen: list = []  # the backend found (once), or a test's
_wanted = ["auto"]


def choose(which):
    """nostr.keyring: auto | secret-service | keyring | kwallet | file (looked for
    again)."""
    which = which if which in CHOICES else "auto"
    if which != _wanted[0]:
        _wanted[0] = which
        _chosen.clear()


def backend():
    """The keyring in use, or None."""
    if not _chosen:
        names = CHOICES[_wanted[0]]
        order = sorted((b for b in BACKENDS if b.name in names),
                       key=lambda b: names.index(b.name))
        _chosen.append(next((b for b in order if b.usable()), None))
        log.info("nostr keystore (%s): %s", _wanted[0],
                 _chosen[0].name if _chosen[0] else "none")
    return _chosen[0]


def use(b):
    """A test's keyring (or None: none at all)."""
    _chosen[:] = [b]


def _where(b, where):
    return (where,) if b is _File else ()


def put(account, secret, where=None):
    """where: the profile's data folder (the "file" keyring's)."""
    b = backend()
    if b is None:
        raise NoKeyring("no keyring")
    try:
        b.put(account, secret, *_where(b, where))
    except NoKeyring:
        raise
    except Exception as e:  # noqa: BLE001 — a locked keyring refused, D-Bus went away
        raise NoKeyring(f"{b.name}: {type(e).__name__}") from None
    if get(account, where) != secret:
        raise NoKeyring(f"{b.name}: the key wasn't kept")


def get(account, where=None):
    b = backend()
    if b is None:
        return None
    try:
        return b.get(account, *_where(b, where))
    except Exception as e:  # noqa: BLE001
        log.info("nostr keystore %s: %s", b.name, type(e).__name__)
        return None


def drop(account, where=None):
    b = backend()
    if b is not None:
        try:
            b.drop(account, *_where(b, where))
        except Exception as e:  # noqa: BLE001
            log.info("nostr keystore %s: drop: %s", b.name, type(e).__name__)
