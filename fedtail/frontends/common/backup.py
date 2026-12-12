"""The backup of the account's lists (core/backup.py), as every interface says it: the
words of the menu item, of the start and of the end, the same in each — what is copied and
where is the core's, and so is the answer; this only turns it into a line."""

from ...i18n import _


def title():
    """The menu item: ≡ → Back up my lists…"""
    return _("backup_menu") + " …"


def message(got):
    """The line after a run, from backup_run()'s answer (a failure, a run going on, or the
    folder made, how much is in it and what the server hasn't)."""
    if got.get("ok"):
        text = _("backup_done", path=got["path"], files=len(got["files"]),
                 entries=got["entries"])
        if got.get("skipped"):
            text += " " + _("backup_skipped", names=", ".join(sorted(got["skipped"])))
        return text
    if got.get("busy"):
        return _("backup_busy")
    return _("backup_failed", error=got.get("error") or "?")
