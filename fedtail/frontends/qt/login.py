"""Login: register the app, open the browser, paste the code. Logging in anew
(expect=the account this profile is) keeps the old token until the new one is in,
and refuses another account."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QLineEdit, QPushButton, QVBoxLayout

from ...i18n import _


class LoginDialog(QDialog):
    def __init__(self, win, expect=None):
        super().__init__(win)
        self.win, self.core = win, win.core
        self.expect = expect  # (server, acct) or None
        self.setWindowTitle(_("login_title", profile=self.core.paths.profile))
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(_("login_server")))
        self.server = QLineEdit()
        self.server.setPlaceholderText("example.social")
        if expect:
            self.server.setText(expect[0].split("://")[-1].rstrip("/"))
        else:  # what "Add an account…" was given, if it was an address
            self.server.setText(self.core.login_address_typed())
        lay.addWidget(self.server)
        nostr = QLabel(_("login_nostr_hint"))  # how a Nostr account logs in here
        nostr.setWordWrap(True)
        nostr.setObjectName("muted")
        nostr.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(nostr)
        signup = self.core.signup_url()
        if signup and not expect:  # an account is made on a server: where to find one
            import html
            no = QLabel(f'{html.escape(_("login_no_account"))} <a href="{html.escape(signup)}">'
                        f'{html.escape(_("login_signup"))}</a>')
            no.setWordWrap(True)
            no.setObjectName("muted")
            no.setTextFormat(Qt.TextFormat.RichText)
            no.linkActivated.connect(self._signup)
            lay.addWidget(no)
        self.proxy = None
        if self.core.cfg["net"].get("proxy_at_login"):  # before the first request
            lay.addWidget(QLabel(_("login_proxy")))
            self.proxy = QLineEdit(str(self.core.cfg["net"].get("proxy") or ""))
            self.proxy.setPlaceholderText("socks5h://127.0.0.1:1080")
            self.proxy.setToolTip(_("login_proxy_tip"))
            lay.addWidget(self.proxy)
        self.b1 = QPushButton(_("login_step1"))
        self.b1.clicked.connect(self.step1)
        lay.addWidget(self.b1)
        hint = QLabel(_("login_hint"))
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.hint = hint
        self.code = QLineEdit()
        self.code.setEnabled(False)
        lay.addWidget(self.code)
        self.b2 = QPushButton(_("login_step2"))
        self.b2.setEnabled(False)
        self.b2.clicked.connect(self.step2)
        lay.addWidget(self.b2)
        self.msg = QLabel()
        self.msg.setWordWrap(True)
        self.msg.setObjectName("muted")
        lay.addWidget(self.msg)
        self.url = None
        self.server.textChanged.connect(self._kind)
        self._kind(self.server.text())
        self.resize(480, 260)

    def _kind(self, text):
        """A Nostr account (npub…, wss://…) logs in at once: one button, no code."""
        browser = self.core.login_needs_browser(text)
        self.b1.setText(_("login_step1") if browser else _("login_nostr_go"))
        for w in (self.hint, self.code, self.b2):
            w.setVisible(browser)

    @staticmethod
    def _signup(url):
        from .opener import open_link
        open_link(url)

    def step1(self):
        if not self.server.text().strip():
            return
        self.b1.setEnabled(False)
        self.msg.setText(_("loading"))
        more = {"proxy": self.proxy.text()} if self.proxy is not None else {}
        self.win.bridge.call(self.core.begin_login(self.server.text(), **more),
                             ok=self._opened, fail=self._fail)

    def _opened(self, url):
        if not url:  # nothing to allow in a browser (Nostr): the login is done at once
            self.code.setText(self.core.NO_CODE)
            self.step2()
            return
        self.url = url
        from .opener import open_link
        open_link(url)
        self.code.setEnabled(True)
        self.b2.setEnabled(True)
        self.b1.setEnabled(True)
        self.code.setFocus()
        self.msg.setText(_("login_browser_opened", url=url))
        self.msg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    def step2(self):
        if not self.code.text().strip():
            return
        self.b2.setEnabled(False)
        self.win.bridge.call(self.core.finish_login(self.code.text(), expect=self.expect),
                             ok=lambda _me: self.accept(), fail=self._fail)

    def _fail(self, err):
        from ...core.app import OtherAccount
        if err.startswith(OtherAccount.PREFIX):
            self.msg.setText(_("login_other_account", got=err[len(OtherAccount.PREFIX):],
                               want="@" + self.expect[1]))
        else:
            self.msg.setText(_("error", err=err))
        self.b1.setEnabled(True)
        self.b2.setEnabled(self.url is not None)
