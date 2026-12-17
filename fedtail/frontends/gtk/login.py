"""Login: register the app, open the browser, paste the code (as qt/login.py)."""

from ...i18n import _
from .gi_setup import GLib, Gtk, close_on_esc


class LoginDialog(Gtk.Window):
    def __init__(self, win, done, expect=None):
        super().__init__(transient_for=win, modal=True,
                         title=_("login_title", profile=win.core.paths.profile))
        close_on_esc(self)
        self.win, self.core, self.done, self.expect = win, win.core, done, expect
        self.url = None
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(16)
        box.append(Gtk.Label(label=_("login_server"), xalign=0))
        self.server = Gtk.Entry(placeholder_text="example.social")
        if expect:
            self.server.set_text(expect[0].split("://")[-1].rstrip("/"))
        else:  # what "Add an account…" was given, if it was an address
            self.server.set_text(self.core.login_address_typed())
        self.server.connect("activate", lambda _e: self.step1())
        box.append(self.server)
        nostr = Gtk.Label(label=_("login_nostr_hint"), xalign=0, wrap=True, selectable=True)
        nostr.add_css_class("ft-muted")  # how a Nostr account logs in here
        box.append(nostr)
        signup = self.core.signup_url()
        if signup and not expect:  # an account is made on a server: where to find one
            no = Gtk.Label(xalign=0, wrap=True)
            no.set_markup(f'{GLib.markup_escape_text(_("login_no_account"))} <a href="'
                          f'{GLib.markup_escape_text(signup)}">'
                          f'{GLib.markup_escape_text(_("login_signup"))}</a>')
            no.add_css_class("ft-muted")
            box.append(no)
        self.proxy = None
        if self.core.cfg["net"].get("proxy_at_login"):  # before the first request
            box.append(Gtk.Label(label=_("login_proxy"), xalign=0))
            self.proxy = Gtk.Entry(text=str(self.core.cfg["net"].get("proxy") or ""),
                                   placeholder_text="socks5h://127.0.0.1:1080",
                                   tooltip_text=_("login_proxy_tip"))
            box.append(self.proxy)
        self.b1 = Gtk.Button(label=_("login_step1"))
        self.b1.connect("clicked", lambda _b: self.step1())
        box.append(self.b1)
        hint = Gtk.Label(label=_("login_hint"), xalign=0, wrap=True)
        box.append(hint)
        self.hint = hint
        self.code = Gtk.Entry(sensitive=False)
        self.code.connect("activate", lambda _e: self.step2())
        box.append(self.code)
        self.b2 = Gtk.Button(label=_("login_step2"), sensitive=False)
        self.b2.add_css_class("suggested-action")
        self.b2.connect("clicked", lambda _b: self.step2())
        box.append(self.b2)
        self.msg = Gtk.Label(xalign=0, wrap=True, selectable=True)
        self.msg.add_css_class("ft-muted")
        box.append(self.msg)
        self.set_child(box)
        self.server.connect("changed", lambda e: self._kind(e.get_text()))
        self._kind(self.server.get_text())
        self.set_default_size(480, -1)

    def _kind(self, text):
        """A Nostr account (npub…, wss://…) logs in at once: one button, no code."""
        browser = self.core.login_needs_browser(text)
        self.b1.set_label(_("login_step1") if browser else _("login_nostr_go"))
        for w in (self.hint, self.code, self.b2):
            w.set_visible(browser)

    def step1(self):
        if not self.server.get_text().strip():
            return
        self.b1.set_sensitive(False)
        self.msg.set_text(_("loading"))
        more = {"proxy": self.proxy.get_text()} if self.proxy is not None else {}
        self.win.bridge.call(self.core.begin_login(self.server.get_text(), **more),
                             self._opened, self._fail)

    def _opened(self, url):
        if not url:  # nothing to allow in a browser (Nostr): the login is done at once
            self.code.set_text(self.core.NO_CODE)
            self.step2()
            return
        self.url = url
        self.win.open_url(url)
        self.code.set_sensitive(True)
        self.b2.set_sensitive(True)
        self.b1.set_sensitive(True)
        self.code.grab_focus()
        self.msg.set_text(_("login_browser_opened", url=url))

    def step2(self):
        if not self.code.get_text().strip():
            return
        self.b2.set_sensitive(False)
        self.win.bridge.call(self.core.finish_login(self.code.get_text(), expect=self.expect),
                             self._ok, self._fail)

    def _ok(self, _me):
        self.close()
        self.done()

    def _fail(self, err):
        from ...core.app import OtherAccount
        if err.startswith(OtherAccount.PREFIX) and self.expect:
            self.msg.set_text(_("login_other_account", got=err[len(OtherAccount.PREFIX):],
                                want="@" + self.expect[1]))
        else:
            self.msg.set_text(_("error", err=err))
        self.b1.set_sensitive(True)
        self.b2.set_sensitive(self.url is not None)
