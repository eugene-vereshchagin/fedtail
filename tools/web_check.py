"""A walk through the web interface on a fake server: the page in a real browser at a
desktop's and a phone's width, every lane, the ≡ menu and a post's ⋯ menu (and what's in
them), the editor, a thread, a profile, the picture viewer — a screenshot of each, and
what the page's console said. What went wrong goes to errors.txt.

    python3 tools/web_check.py OUT_DIR [--real[=PROFILE]]

--real: your own account, read-only, instead of the fake server (tools/real.py).

With Playwright (python3 tools/devenv.py) it clicks through all of that; without it, a
Chromium or Chrome found on the system takes one screenshot of the page; with neither,
only the server's answers are checked (the page, the API, the menus' code)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools import real  # noqa: E402

_tmp = tempfile.mkdtemp(prefix="fedtail-web-")
REAL = real.snapshot(_tmp)  # before XDG_* point at the temporary folder
os.environ["XDG_CONFIG_HOME"] = str(Path(_tmp) / "config")
os.environ["XDG_DATA_HOME"] = str(Path(_tmp) / "data")

ERRORS, NOTES = [], []


def make_core():
    if REAL:
        core = real.core(REAL, real.config(REAL))
        core.connect().result()
        core.poll_once()
        return core
    from fedtail.core import auth, config, paths
    from fedtail.core.app import Core
    from tests import fakes
    from tests.fakes import BOB, ME, FakeApi, status
    FakeApi.world = w = fakes.World()
    mine = w.add(status("001", ME, minute=1, text="мой <b>пост</b>", vis="public"), home=True)
    w.add(status("002", BOB, mine["id"], "ME", minute=2, text="ответ мне"), home=True,
          mention=True)
    # a branch to fold: an answer to the answer, and one more under it
    w.add(status("0021", ME, "002", "B", minute=3, text="и мой ответ на ответ", vis="public"))
    w.add(status("0022", BOB, "0021", "ME", minute=4, text="и ещё глубже", vis="public"))
    for i in range(3, 25):
        st = status(f"{i:03d}", BOB, minute=i, vis="public",
                    text=f"пост номер {i} " + "текст " * (i % 9 + 3))
        if i % 4 == 0:
            st["media_attachments"] = [{"id": f"m{i}", "type": "image",
                                        "url": f"https://img.example/{i}.png",
                                        "preview_url": f"https://img.example/{i}s.png",
                                        "description": "картинка"}]
        w.add(st, home=True)
    # a post far taller than the screen: read once its end has been on screen (it never
    # reached "90% in view" and stayed unread for good, 29.10)
    w.add(status("030", BOB, minute=30, vis="public",
                 text="<p>" + "<br>".join(f"длинная строка {n}" for n in range(120)) + "</p>"),
          home=True)
    w.act("a1", "favourite", BOB, st=mine, minute=5)
    # a post as its author laid it out (feed.inline_images): text, picture, text; a second
    # picture of it stays in the grid (laid out below, once the round has stored it)
    lay = status("031", BOB, minute=31, vis="public", text="<p>layout-before</p>")
    lay["media_attachments"] = [
        {"id": f"L{n}", "type": "image", "url": f"https://img.example/L{n}.png",
         "preview_url": f"https://img.example/L{n}s.png", "description": f"layout {n}"}
        for n in (1, 2)]
    w.add(lay, home=True)
    # what a lived-in account has and an empty one hides: a list (26.10 — columns
    # broke on the first account with one), a followed tag
    w.lists["7"] = {"id": "7", "title": "Друзья", "exclusive": False,
                    "replies_policy": "list", "members": set()}
    w.followed_tags.add("linux")
    cfg, _ = config.validate({"feed": {"first_run_mark_read": False}})
    p = paths.resolve("web", config=str(Path(_tmp) / "c.toml"), data=str(Path(_tmp) / "d"))
    auth.save(p.auth_file, {"server": "https://example.test", "token": "tok"})
    core = Core(cfg, p, api_class=FakeApi)
    core._origin_json = lambda url: None
    core.connect().result()
    core.poll_once()
    core.store.set_inline("031", {"v": 1, "edited": "", "blocks": [
        {"kind": "text", "html": "<p>layout-before</p>"},
        {"kind": "image", "src": "https://img.example/L1.png", "alt": "layout 1",
         "link": "https://img.example/photo/1", "media_id": "L1"},
        {"kind": "text", "html": "<p>layout-after</p>"}]})
    return core


def http_checks(base, key):
    from fedtail.frontends.web import server as web

    def get(path):
        r = urllib.request.Request(base + path, headers={"Cookie": f"{web.COOKIE}={key}"})
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.read().decode()
    page = get("/")
    for wanted in ('id="more"', 'id="menu"', 'id="write"', 'id="lanes"', 'id="compose"',
                   'id="viewer"', 'id="cmdline"'):
        if wanted not in page:
            ERRORS.append(f"the page has no {wanted}")
    js = get("/app.js")
    for fn in ("function postMenu", "function mainMenu", "function compose",
               "function selectLane", "function openThread", "function openAccount"):
        if fn not in js:
            ERRORS.append(f"app.js has no {fn}")
    paths = ["/api/me", "/api/lanes", "/api/lane?name=home"]
    if not REAL:  # the fake world's post; your account's: whatever home has first
        paths.append("/api/thread?id=002")
    else:
        try:
            rows = json.loads(get("/api/lane?name=home")).get("rows") or []
            first = next((r.get("id") or (r.get("post") or {}).get("id") for r in rows
                          if isinstance(r, dict) and (r.get("id") or r.get("post"))), None)
            if first:
                paths.append(f"/api/thread?id={first}")
        except Exception:  # noqa: BLE001 — said by the lane's own check above
            pass
    for path in paths:
        try:
            json.loads(get(path))
        except Exception as e:  # noqa: BLE001
            ERRORS.append(f"{path}: {e}")


def with_playwright(base, key, out, core):
    from playwright.sync_api import sync_playwright
    exe = os.environ.get("FEDTAIL_CHROMIUM")
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(**({"executable_path": exe} if exe else {}))
        except Exception:  # noqa: BLE001 — no browser of its own: the system's
            found = _chromium()
            if not found:
                raise
            browser = pw.chromium.launch(executable_path=found)
        for label, size in (("desktop", (1280, 860)), ("phone", (390, 844))):
            page = browser.new_page(viewport={"width": size[0], "height": size[1]})
            if not REAL:  # pictures and faces of the fake world: drawn here, no network
                # (and fedtail's /pic for them: its fetch can't reach the fake world)
                page.route(lambda url: not url.startswith(base) or "/pic?" in url,
                           lambda route: route.fulfill(status=200, content_type="image/png",
                                                       body=_png(route.request.url)))
            page.on("console", lambda m, label=label: m.type in ("error", "warning") and
                    (NOTES if "Failed to load resource" in m.text else ERRORS).append(
                        f"{label} console {m.type}: {m.text}"))
            # a picture another server didn't give (502, 404, 429) is the network's
            # business, not the page's: noted, not an error
            page.on("pageerror", lambda e, label=label: ERRORS.append(f"{label} page error: {e}"))
            # fedtail's own answers failing are the page's problem, whatever the page made
            # of them (26.10: a 502 from /api/columns only hid ❯, and the console note of
            # it went to the network's notes above)
            page.on("response", lambda r, label=label: "/api/" in r.url and r.status >= 500
                    and ERRORS.append(f"{label} {r.request.method} {r.url.split('?')[0]}"
                                      f" -> {r.status}"))
            page.goto(base + "/?k=" + key)
            page.wait_for_selector(".post, article, #posts > *", timeout=10000)
            page.wait_for_timeout(800)
            # ui.start_lane = "none": the curtain first, as the windows open; then Home
            if page.locator("#posts .curtain").count():
                page.screenshot(path=str(out / f"{label}-00-curtain.png"))
                page.evaluate("() => goLane('home')")
                page.wait_for_selector("#posts .post", timeout=10000)
                page.wait_for_timeout(800)
            else:
                NOTES.append(f"{label}: no curtain at start (ui.start_lane)")
            page.screenshot(path=str(out / f"{label}-01-home.png"))
            if label == "desktop":
                read_by_scrolling(page, base, key)
                holds_place(browser, base, key)
                answered_request(browser, base, key, core)
                events_start(browser, base, key, core)
                if not REAL:
                    laid_out(page, out, label)
            if label == "phone":
                page.click("#menu")
                page.wait_for_timeout(400)
                page.screenshot(path=str(out / "phone-02-lanes.png"))
                page.keyboard.press("Escape")
                phone_editor(page, out)
                page.close()
                continue
            lanes = page.eval_on_selector_all("#lanes a[data-lane]",
                                              "els => els.map(e => e.dataset.lane)")
            NOTES.append("lanes: " + ", ".join(lanes))
            for name in lanes:
                page.click(f'#lanes a[data-lane="{name}"]')
                page.wait_for_timeout(500)
                page.screenshot(path=str(out / f"desktop-02-lane-{name.replace(':', '-')}.png"))
            page.click('#lanes a[data-lane="home"]' if "home" in lanes else "#refresh")
            page.wait_for_timeout(400)
            main_menu(page, out)
            walk_places(page, out)
            # Ctrl+F: a word every fake post has, and one none has
            # (not a click in the middle of the lane: on a real account that is somebody's
            # picture, a thread or a card's button — the viewer or the thread's panel
            # opened over the find bar, 24.11)
            page.focus("#posts")
            page.keyboard.press("Control+f")
            # your account: the longest word of the first post on screen
            word = "пост номер 1" if not REAL else page.evaluate(
                "(() => { const t = (document.querySelector('#posts .post .body') || {})"
                ".innerText || ''; return t.split(/\\s+/).filter(w => /^[\\p{L}]{4,}$/u"
                ".test(w)).sort((a, b) => b.length - a.length)[0] || ''; })()")
            page.fill("#find-q", word)
            if word:
                # a big lane of a real account answers slower than a made-up one: waited
                # for, and how long said (700 ms flat called a slow answer a miss, 24.11)
                t0 = time.monotonic()
                try:
                    page.wait_for_selector("#posts .post.found", timeout=15000)
                    NOTES.append(f"Ctrl+F: marked in {time.monotonic() - t0:.1f} s")
                except Exception:  # noqa: BLE001 — Playwright's timeout
                    first = page.evaluate(
                        "(() => { const c = document.querySelector('#posts .post');"
                        " const b = c && c.querySelector('.body');"
                        " return c ? {id: c.dataset.id, cls: c.className,"
                        " quote: !!(b && b.closest('.quote')),"
                        " hidden: !!(b && b.closest('details:not([open])'))} : null; })()")
                    ERRORS.append(
                        f"Ctrl+F: nothing marked for a word the lane has ({word!r}) — "
                        f"lane {page.evaluate('state.lane')}, "
                        f"{page.locator('#posts .post').count()} posts on screen, the "
                        f"count says {page.inner_text('#find-count')!r}, its post: {first}")
            else:
                page.wait_for_timeout(700)
            page.screenshot(path=str(out / "desktop-09-find.png"))
            # "Deeper" (what's stored, not only shown) and "in every lane", as the windows
            page.click("#find-deeper")
            page.wait_for_timeout(700)
            page.check("#find-every")
            page.fill("#find-q", "пост")
            page.wait_for_timeout(900)
            if not page.inner_text("#find-count").strip():
                ERRORS.append("find in every lane: no count for a word the posts have")
            page.screenshot(path=str(out / "desktop-09b-find-everywhere.png"))
            page.uncheck("#find-every")
            page.keyboard.press("Escape")
            # the sidebar's sections fold and unfold (kept for every window)
            group = page.locator("#lanes button.group").first
            if group.count():
                before = page.locator("#lanes a[data-lane]:visible").count()
                group.click()
                page.wait_for_timeout(500)
                if page.locator("#lanes a[data-lane]:visible").count() >= before:
                    ERRORS.append("sidebar: a folded section still shows its lanes")
                page.screenshot(path=str(out / "desktop-09c-folded.png"))
                page.locator("#lanes button.group").first.click()
                page.wait_for_timeout(500)
            else:
                ERRORS.append("sidebar: no section headings")
            more = page.locator("#posts article.post button", has_text="⋯").first
            if more.count():
                more.click()
                page.wait_for_timeout(300)
                NOTES.append("⋯ menu: " + " | ".join(page.locator("#pop button, #pop a")
                                                      .all_inner_texts()))
                page.screenshot(path=str(out / "desktop-04-post-menu.png"))
                # a link of the menu, done through the server: "call into the thread"
                # opens the editor with "@" in it
                invite = page.locator("#pop button", has_text="Позвать в тред")
                if invite.count():
                    invite.first.click()
                    page.wait_for_timeout(800)
                    if not page.is_visible("#compose") or \
                            page.input_value("#text").strip() != "@":
                        ERRORS.append("⋯ → Позвать в тред: the editor didn't open with @")
                    else:
                        page.screenshot(path=str(out / "desktop-04b-invite.png"))
                    page.click("#compose-close")
                page.mouse.click(5, 5)
            else:
                ERRORS.append("no ⋯ button on a post")
            page.click("#write")
            page.wait_for_timeout(300)
            page.screenshot(path=str(out / "desktop-05-compose.png"))
            page.click("#poll-toggle")
            page.click("#sched-toggle")
            page.wait_for_timeout(200)
            if page.locator("#pollbox input").count() < 2:
                ERRORS.append("editor: the poll has no choices to fill in")
            page.screenshot(path=str(out / "desktop-05b-compose-poll.png"))
            page.click("#poll-toggle")
            # the line under the text: #CamelCase for screen readers; then the preview
            page.fill("#text", "привет #fedtailrocks")
            page.wait_for_timeout(900)
            if page.is_hidden("#compose-hint"):
                ERRORS.append("editor: no #CamelCase hint for a flat tag")
            page.click("#preview")
            page.wait_for_timeout(500)
            if not page.is_visible("#preview-dlg") or \
                    "fedtailrocks" not in page.inner_text("#preview-body"):
                ERRORS.append("editor: the preview didn't show the text")
            page.screenshot(path=str(out / "desktop-05c-preview.png"))
            page.click("#preview-back")
            page.once("dialog", lambda d: d.accept())  # "Throw this text away?"
            page.click("#compose-more")  # Discard is in the ⋯ menu now
            page.click("#discard")
            page.wait_for_timeout(300)
            if page.is_visible("#compose"):
                ERRORS.append("editor: Discard left the editor open")
            page.click("#write")
            page.wait_for_timeout(300)
            if page.input_value("#text"):
                ERRORS.append("editor: Discard kept the draft")
            page.click("#compose-close")
            by_hand(page, out)
            if label == "desktop":
                keys_and_title(page, core)
            img = page.locator("#posts article.post img[src*='img.example'], "
                                "#posts article.post .media img").first
            if img.count():
                img.click()
                page.wait_for_timeout(400)
                page.screenshot(path=str(out / "desktop-06-viewer.png"))
                if not page.inner_text("#viewer-save").strip():
                    ERRORS.append("viewer: no Save")
                page.keyboard.press("z")  # the picture at its own size, as the windows'
                page.wait_for_timeout(200)
                page.screenshot(path=str(out / "desktop-06b-viewer-full.png"))
                page.keyboard.press("Escape")
                page.mouse.click(5, 5)
            if label == "desktop":
                editor_layout(page, out)
            columns(page, out)
            hold_card(page)
            column_dwell(page)
            page.close()
        browser.close()


def laid_out(page, out, label):
    """A post with its own layout: text, picture, text in that order; the picture not
    again in the grid (only the second one is); a click opens the viewer at it."""
    card = page.locator('#posts .post:has-text("layout-before")')
    if not card.count():
        ERRORS.append(f"{label}: the post with its layout isn't in Home")
        return
    card.first.evaluate("c => c.scrollIntoView({block: 'center'})")
    page.wait_for_timeout(1500)  # the lane redraws once on the version the layout bumped
    card = page.locator('#posts .post:has-text("layout-before")')
    order = card.first.evaluate("""c => [...c.querySelector('.body').children]
                                     .map(e => e.className)""")
    if order != ["btext", "bimg", "btext"]:
        ERRORS.append(f"{label}: the layout's blocks drawn as {order}")
    if card.first.locator(".media img").count() != 1:
        ERRORS.append(f"{label}: the grid should keep only the picture not in the text")
    page.wait_for_timeout(300)
    card.first.screenshot(path=str(out / f"{label}-01b-layout.png"))
    card.first.locator(".bimg img").click()
    page.wait_for_timeout(300)
    if page.locator("#viewer").is_hidden():
        ERRORS.append(f"{label}: a click on the layout's picture opened no viewer")
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)


def editor_layout(page, out):
    """The editor's layout (as the Qt one): the bar by the text holds what goes INTO the
    post — with "left" the insert buttons in it; in a low window with an attachment they
    stand in a second column on the other side, no two buttons over each other; "top" and
    "off" make one row; the ⋯ by Send has the draft, the drafts, Discard and Close."""
    ids = ["attach", "emoji-pick", "poll-toggle", "cw-toggle"]
    where = "ids => ids.map((i) => document.getElementById(i).parentNode.id)"
    page.set_viewport_size({"width": 1280, "height": 860})
    page.evaluate("compose(null)")
    page.wait_for_timeout(500)
    ed = page.evaluate("state.me.editor")
    if not ed.get("format_bar"):
        NOTES.append("editor layout: no formatting buttons here (no Markdown?)")
    shot = page.locator("#compose")
    # (a) the default: one column, the inserts in the bar
    if ed.get("format_bar") and ed.get("format_place") == "left":
        if page.evaluate(where, ids) != ["format-bar"] * 4:
            ERRORS.append("editor layout: with 'left' the insert buttons aren't in the bar: "
                          + str(page.evaluate(where, ids)))
        shot.screenshot(path=str(out / "editor-1-column.png"))
        # (b) a low window and an attachment: the inserts go to the other side
        page.set_viewport_size({"width": 1280, "height": 540})
        page.evaluate("""() => new Promise((done) => {
            const c = document.createElement('canvas');
            c.width = 90; c.height = 60;
            c.getContext('2d').fillRect(0, 0, 90, 60);
            c.toBlob((b) => attachFiles([new File([b], 'low.png', { type: 'image/png' })])
                     .then(done), 'image/png');
        })""")
        page.wait_for_timeout(700)
        if page.evaluate(where, ids) != ["bar2"] * 4:
            ERRORS.append("editor layout: in a low window the inserts didn't move to the "
                          "second column: " + str(page.evaluate(where, ids)))
        else:
            xs = page.evaluate("""() => ['format-bar', 'text', 'bar2'].map(
                (i) => document.getElementById(i).getBoundingClientRect().x)""")
            if not xs[0] < xs[1] < xs[2]:
                ERRORS.append(f"editor layout: the second column isn't opposite ({xs})")
        boxes = page.evaluate("""() => [...document.querySelectorAll(
            '#format-bar button, #bar2 button')].filter((b) => b.offsetParent)
            .map((b) => { const r = b.getBoundingClientRect();
                          return [b.id || b.className, r.x, r.y, r.right, r.bottom]; })""")
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                if a[1] < b[3] - 0.5 and b[1] < a[3] - 0.5 and \
                        a[2] < b[4] - 0.5 and b[2] < a[4] - 0.5:
                    ERRORS.append(f"editor layout: bar buttons overlap: {a[0]} / {b[0]}")
        if not page.is_visible("#strip"):
            ERRORS.append("editor layout: no strip under the text with an attachment")
        shot.screenshot(path=str(out / "editor-2-two-columns.png"))
        page.evaluate("state.media = []; drawAttached()")
        page.set_viewport_size({"width": 1280, "height": 860})
        page.wait_for_timeout(400)
        if page.is_visible("#strip") or page.evaluate(where, ids) != ["format-bar"] * 4:
            ERRORS.append("editor layout: strip or column didn't go back with the room")
    # a row: "top" (and "off": no marks, the inserts alone)
    for place, marks in (("top", ed.get("format_bar") or []), ("top", [])):
        page.evaluate("([m, p]) => formatBar(m, p)", [marks, place])
        page.wait_for_timeout(300)
        if page.evaluate(where, ids) != ["format-bar"] * 4:
            ERRORS.append(f"editor layout: '{place}' ({len(marks)} marks): "
                          "inserts not in the bar")
        ys = page.evaluate("""() => [
            document.getElementById('format-bar').getBoundingClientRect().bottom,
            document.getElementById('text').getBoundingClientRect().top]""")
        if ys[0] > ys[1] + 1:
            ERRORS.append(f"editor layout: '{place}': the row isn't over the text ({ys})")
        shot.screenshot(path=str(out / f"editor-3-row{'' if marks else '-off'}.png"))
    page.evaluate("([m, p]) => formatBar(m, p)",
                  [ed.get("format_bar") or [], ed.get("format_place")])
    # (c) the ⋯ menu
    page.evaluate("state.shelvable = true;"
                  " showDrafts({drafts_waiting: 2, drafts_label: 'Drafts (2)'})")
    if page.inner_text("#compose-more").strip() != "⋯ 2":
        ERRORS.append("editor layout: ⋯ doesn't say how many drafts wait")
    page.click("#compose-more")
    page.wait_for_timeout(200)
    for i in ("draft-shelve", "drafts-open", "discard", "compose-close-item"):
        if not page.is_visible(f"#pop #{i}"):
            ERRORS.append(f"editor layout: no #{i} in the ⋯ menu")
    page.screenshot(path=str(out / "editor-4-more-menu.png"))
    page.keyboard.press("Escape")
    page.evaluate("state.shelvable = false; showDrafts({})")
    if page.is_visible("#pop") or not page.is_visible("#compose"):
        ERRORS.append("editor layout: Esc on the ⋯ menu closed more than the menu")
    page.click("#compose-close")
    page.wait_for_timeout(300)


def by_hand(page, out):
    """What a person does that the page's own code has to let through (21.11): a file
    dropped on the page is attached (the browser opened it in place of the page); Enter
    on a focused button presses it; a dialog keeps its keys (Enter, Esc) — the lane's
    keys acted on the post behind it."""
    url = page.url
    page.evaluate("""() => {
        const dt = new DataTransfer();
        const png = Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAA'
            + 'DUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='), c => c.charCodeAt(0));
        dt.items.add(new File([png], 'drop.png', { type: 'image/png' }));
        const at = document.querySelector('#posts');
        for (const type of ['dragenter', 'dragover', 'drop'])
            at.dispatchEvent(new DragEvent(type, { dataTransfer: dt, bubbles: true,
                                                   cancelable: true }));
    }""")
    page.wait_for_timeout(1200)
    if page.url != url:
        ERRORS.append("drop: a file dropped on the page took the page away")
    elif not page.is_visible("#compose"):
        ERRORS.append("drop: a file dropped on the page opened no editor")
    elif page.evaluate("state.media.length") != 1:
        ERRORS.append("drop: a file dropped on the page wasn't attached")
    else:
        page.screenshot(path=str(out / "desktop-05d-dropped.png"))
        picture_editor(page, out)
    if page.is_visible("#compose"):
        page.evaluate("state.media = []; drawAttached()")
        page.click("#compose-close")
        page.wait_for_timeout(300)
    # Enter on a focused button presses it (the thread under the cursor opened instead)
    page.focus("#write")
    page.keyboard.press("Enter")
    page.wait_for_timeout(400)
    if not page.is_visible("#compose"):
        ERRORS.append("keys: Enter on a focused button (✎) didn't press it")
    else:
        page.click("#compose-close")
        page.wait_for_timeout(300)
    # a dialog's keys are its own: Esc closes it, the lane's keys don't go behind it
    page.evaluate("info('text')")
    page.wait_for_timeout(200)
    before = page.evaluate("state.cursor")
    page.keyboard.press("j")
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    if page.evaluate("document.querySelector('#info').open"):
        ERRORS.append("keys: Esc didn't close a dialog")
    if page.evaluate("state.cursor") != before:
        ERRORS.append("keys: j in a dialog moved the cursor of the lane behind it")
    # typed, closed, opened again: the draft is the core's, the whole editor (the page
    # kept the text alone in the browser, whatever post.drafts_autosave said: 21.11)
    page.click("#write")
    page.wait_for_timeout(500)
    page.click("#text")
    page.keyboard.type("a draft typed by hand")
    page.wait_for_timeout(1500)  # post.autosave_ms and the request
    page.keyboard.press("Escape")
    page.wait_for_timeout(400)
    kept = page.evaluate("api('/api/draft_start', {}).then((st) => st.text)")
    if kept != "a draft typed by hand":
        ERRORS.append(f"drafts: the editor's text not kept by the core ({kept!r})")
    page.click("#write")
    page.wait_for_timeout(800)
    if page.input_value("#text") != "a draft typed by hand":
        ERRORS.append("drafts: the editor opened again without its draft")
    page.evaluate("api('/api/draft_drop', { key: 'new' })")
    page.evaluate("$('#text').value = ''")
    page.click("#compose-close")
    page.wait_for_timeout(300)


def picture_editor(page, out):
    """"Edit the picture…" (common/imageedit, a tester, 102): a picture attached, the
    editor opened from it, a crop and a rectangle dragged, OK — the attachment is the
    edited copy (a new token, its thumbnail the core's)."""
    page.evaluate("""() => new Promise((done) => {
        const c = document.createElement('canvas');
        c.width = 300; c.height = 200;
        const g = c.getContext('2d');
        g.fillStyle = '#3070b0'; g.fillRect(0, 0, 300, 200);
        g.fillStyle = '#f0c020'; g.fillRect(100, 50, 100, 100);
        c.toBlob((b) => attachFiles([new File([b], 'edit.png', { type: 'image/png' })])
                 .then(done), 'image/png');
    })""")
    page.wait_for_timeout(500)
    if not page.evaluate("((state.me || {}).editor || {}).image_edit"):
        NOTES.append("picture editor: not offered (no Pillow on this side)")
        return
    before = page.evaluate("state.media[state.media.length - 1].token")
    btn = page.locator("#attached button.img-edit").last
    if not btn.count():
        ERRORS.append("picture editor: no “Edit the picture…” on an attached PNG")
        return
    btn.click()
    try:
        page.wait_for_function("() => { const i = document.querySelector('#imgedit-dlg img');"
                               " return i && i.naturalWidth > 0; }", timeout=8000)
    except Exception:  # noqa: BLE001 — said, the walk goes on
        ERRORS.append("picture editor: the core's preview didn't come")
        return
    page.wait_for_timeout(200)
    box = page.locator("#imgedit-dlg canvas").bounding_box()
    if not box or box["width"] < 50:
        ERRORS.append(f"picture editor: the drawing layer has no size ({box})")
        return

    def drag(tool, a, b):
        page.locator(f"#imgedit-dlg button[data-tool={tool}]").click()
        page.mouse.move(box["x"] + a[0] * box["width"], box["y"] + a[1] * box["height"])
        page.mouse.down()
        page.mouse.move(box["x"] + b[0] * box["width"], box["y"] + b[1] * box["height"],
                        steps=5)
        page.mouse.up()
        page.wait_for_timeout(500)
    drag("rect", (0.3, 0.3), (0.6, 0.6))
    drag("crop", (0.1, 0.1), (0.9, 0.8))
    if page.evaluate("document.querySelector('#imgedit-dlg input[type=range]') === null"):
        ERRORS.append("picture editor: no brightness slider")
    page.screenshot(path=str(out / "desktop-05e-picture-editor.png"))
    page.locator("#imgedit-dlg button.primary").click()
    page.wait_for_timeout(1500)
    if page.evaluate("!!document.querySelector('#imgedit-dlg')"):
        ERRORS.append("picture editor: OK left the dialog open")
        page.evaluate("document.querySelector('#imgedit-dlg').close()")
        return
    after = page.evaluate("state.media[state.media.length - 1]")
    if after["token"] == before:
        ERRORS.append("picture editor: OK kept the picture as it was (same token)")
    elif not str(after.get("url", "")).startswith("data:image/png"):
        ERRORS.append("picture editor: the attachment's thumbnail isn't the edited copy's")
    else:
        page.screenshot(path=str(out / "desktop-05f-picture-edited.png"))


def walk_keys(page, core, at_top, steps_from, where_now):
    """j, k and the config's own key for the next post, walked from the lane's first
    post (keys_and_title)."""
    start = at_top()
    page.keyboard.press("j")
    page.keyboard.press("j")
    if (got := steps_from(start)) != 2:
        ERRORS.append(f"keys: j twice from the first post went {got} posts, not 2 "
                      f"({where_now(start)})")
    page.keyboard.press("k")
    if steps_from(start) != 1:
        ERRORS.append("keys: k didn't go one post back")
    # another's own letter does it, the old doesn't (the page asks /api/me anew)
    core.cfg["keys"]["next_post"] = "n"
    core.cfg["web"]["keys"] = ["new = c"]
    page.evaluate("async () => { state.me = await api('/api/me'); }")
    start = at_top()
    page.keyboard.press("j")
    if steps_from(start) != 0:
        ERRORS.append("keys: j still moves after [keys] next_post = \"n\"")
    page.keyboard.press("n")
    if steps_from(start) != 1:
        ERRORS.append("keys: the config's own key (n) for the next post does nothing")


def keys_and_title(page, core):
    """What came on 23.11, done as a person does, in the real browser: the posts' keys
    are the config's ([keys] — the server says what a key means) and the page's own are
    set by name (web.keys); ↑ / ↓ in the command line walk the lines run before; the
    tab's title carries the unread number; ≡ → Debug has the snapshot and the sound
    test, "Try a theme" the two file items."""
    page.keyboard.press("Escape")
    # news the core tells the page of are read from the core — no round asked of the
    # server for them (the long poll pressed "Refresh" for every change, since 30.10)
    if not REAL:
        from tests.fakes import BOB, FakeApi, status
        before = core.hand_refreshes
        FakeApi.world.add(status("0900", BOB, minute=58, vis="public", text="news"), home=True)
        core.poll_once()
        page.wait_for_timeout(2500)
        if core.hand_refreshes != before:
            ERRORS.append(f"the page asked for {core.hand_refreshes - before} round(s) of its "
                          "own after the core's news")
    page.locator("#posts").focus()

    def at_top():
        """The cursor on the first post, settled: on your account the top loads older
        posts above it, and the cursor's number moves with them (13.12: "j twice stands
        at 217") — the steps are counted from the post it stands on, not from 0."""
        page.evaluate("() => setCursor(0)")
        # till the lane stops growing: a second with the same posts and the same cursor
        # (up to 15 s — on a slow server older ones keep coming)
        last, still = None, 0
        for _ in range(60):
            page.wait_for_timeout(250)
            now = page.evaluate("() => [state.posts.length, state.cursor]")
            still = still + 1 if now == last else 0
            last = now
            if still >= 4:
                break
        # the posts as they stand now: in a lane of unread only (your account's) a post
        # read on the way goes from state.posts, and counting there missed a step
        return page.evaluate("() => state.posts.map((p) => p.id)"), page.evaluate(
            "() => state.posts[state.cursor] && state.posts[state.cursor].id")

    def steps_from(start):
        ids, pid = start
        now = page.evaluate("() => state.posts[state.cursor] && state.posts[state.cursor].id")
        return ids.index(now) - ids.index(pid) if now in ids and pid in ids else None

    def where_now(start):
        """For the report: where the cursor stands against the posts it started on."""
        ids, pid = start
        now = page.evaluate("() => [state.cursor, state.posts.length, state.lane, "
                            "state.posts.slice(0, 4).map((p) => p.id), "
                            "state.posts[state.cursor] && state.posts[state.cursor].id]")
        return (f"started on {pid} of {len(ids)} {ids[:4]}; now cursor {now[0]} of "
                f"{now[1]} in {now[2]}, on {now[4]}, the first {now[3]}")

    # a lane with posts to walk: on your account the one open may be empty (unread only,
    # all read: "went None posts", 13.12)
    if page.evaluate("() => state.posts.length") < 3:
        for name in page.eval_on_selector_all("#lanes a[data-lane]",
                                              "els => els.map(e => e.dataset.lane)"):
            page.evaluate("(n) => selectLane(n)", name)
            page.wait_for_timeout(1500)
            if page.evaluate("() => state.posts.length") >= 3:
                break
        page.locator("#posts").focus()
    if page.evaluate("() => state.posts.length") < 3:
        NOTES.append("keys: no lane with 3 posts to walk — j/k not checked")
    else:
        walk_keys(page, core, at_top, steps_from, where_now)
    core.cfg["keys"]["next_post"] = "n"
    core.cfg["web"]["keys"] = ["new = c"]
    page.evaluate("async () => { state.me = await api('/api/me'); }")
    page.keyboard.press("c")  # web.keys: new = c — the editor
    page.wait_for_timeout(300)
    if not page.evaluate("() => document.querySelector('#compose').open"):
        ERRORS.append("keys: web.keys \"new = c\" didn't open the editor")
    page.keyboard.press("Escape")
    page.wait_for_timeout(300)
    if page.evaluate("() => document.querySelector('#compose').open"):
        page.evaluate("() => document.querySelector('#compose').close()")
    core.cfg["keys"]["next_post"] = "j"
    core.cfg["web"]["keys"] = []
    page.evaluate("async () => { state.me = await api('/api/me'); }")
    # the command line: two lines run, then ↑ ↑ ↓
    for line in ("#zzz1 one", "#zzz2 two"):
        page.evaluate("() => cmdInput().focus()")
        page.keyboard.type(line)
        page.keyboard.press("Enter")
        page.wait_for_timeout(500)
        page.evaluate("() => { const c = cmdInput(); c.disabled = false; c.value = ''; }")
    page.evaluate("() => cmdInput().focus()")
    page.keyboard.press("ArrowUp")
    page.wait_for_timeout(400)
    got = [page.evaluate("() => document.querySelector('#cmd').value")]
    page.keyboard.press("ArrowUp")
    page.wait_for_timeout(200)
    got.append(page.evaluate("() => document.querySelector('#cmd').value"))
    page.keyboard.press("ArrowDown")
    page.wait_for_timeout(200)
    got.append(page.evaluate("() => document.querySelector('#cmd').value"))
    if got != ["#zzz2 two", "#zzz1 one", "#zzz2 two"]:
        ERRORS.append(f"command line: ↑ ↑ ↓ gave {got}")
    page.keyboard.press("Escape")
    # the tab's title: "(N) …" for the lanes window.icon_count chose
    core.cfg["ui"]["icon_count"] = ["all"]
    page.evaluate("async () => { await loadLanes(); }")
    title = page.title()
    n = page.evaluate("() => state.lanes.reduce((s, l) => s + (l.unread || 0), 0)")
    if n and not title.startswith(f"({n}) "):
        ERRORS.append(f"title: {n} unread, the tab says {title!r}")
    NOTES.append(f"title with {n} unread: {title}")
    # a thread's branch folded by a click (the windows' "-") and shown again
    # (the fake world's thread has a branch; your account's lanes may show none — then
    # there is nothing to fold, which is no problem of the page)
    if not REAL:
        page.evaluate("() => openThread('001')")
        try:
            page.wait_for_selector("#side-body .post .fold", timeout=8000)
            shown = "() => [...document.querySelectorAll('#side-body .post')]" \
                    ".filter(c => !c.hidden).length"
            before = page.evaluate(shown)
            page.click("#side-body .post .fold")
            folded = page.evaluate(shown)
            # someone answers meanwhile: the thread is drawn again — where the reader
            # stands, the branch still folded (it unfolded and jumped back, 24.11)
            from datetime import UTC, datetime

            from tests.fakes import BOB, FakeApi, status
            w = FakeApi.world
            new_id = str(max(int(i) for i in w.statuses if i.isdigit()) + 1)
            st = status(new_id, BOB, "001", "ME", vis="public", text="ещё один ответ")
            st["created_at"] = datetime.now(UTC).isoformat().replace("+00:00", "Z")
            w.add(st, home=True)  # (brought by a round, as from a server)
            core.poll_once()
            page.wait_for_function(
                "() => [...document.querySelectorAll('#side-body .post')]"
                ".some(c => c.innerText.includes('ещё один ответ'))", timeout=8000)
            if not page.evaluate("() => [...document.querySelectorAll('#side-body .post')]"
                                 ".some(c => c.hidden)"):
                ERRORS.append("thread: the folded branch unfolded when the thread grew")
            page.click("#side-body .post .fold")
            if not (folded < before and page.evaluate(shown) == before + 1):  # (+ the answer)
                ERRORS.append(f"thread: folding a branch showed {before} → {folded} → "
                              f"{page.evaluate(shown)} cards")
            # read since, the thread opened again: opened anew — the answer no longer lit
            # (the lights of the first opening stayed, opening after opening: 04.12)
            lit = "() => [...document.querySelectorAll('#side-body .post.fresh')]" \
                  ".some(c => c.innerText.includes('ещё один ответ'))"
            if not page.evaluate(lit):
                ERRORS.append("thread: an answer come while it is open is not lit")
            core.mark_read([new_id])
            page.evaluate("async () => { await openThread('001'); }")
            if page.evaluate(lit):
                ERRORS.append("thread: opened again, it kept the lights of the first opening")
        except Exception as e:  # noqa: BLE001 — said as a problem of the walk
            ERRORS.append(f"thread: no branch to fold on the page ({type(e).__name__})")
        page.evaluate("() => closeSide()")
    items = page.evaluate("() => Object.keys(menuItems())")
    for want in ("report", "sound_test"):
        if want not in items:
            ERRORS.append(f"≡ → Debug: no {want}")
    themes = page.evaluate("async () => await api('/api/themes')")
    if not (themes.get("save") and themes.get("add")):
        ERRORS.append("Try a theme: no file items")


def columns(page, out):
    """❯: lanes side by side — Home, Replies, Activity at first; a lane picked on the
    left joins them; a click in a column brings it into focus; ✕ takes one away; ❯
    again — one lane."""
    if page.is_hidden("#cols-btn"):
        ERRORS.append("columns: no ❯ on the bar")
        return
    if page.is_visible("#side"):
        page.click("#back")  # a profile or a place open at the side: the columns wide
    page.click("#cols-btn")
    page.wait_for_timeout(1200)
    n = page.locator("#cols > .col, #cols > #main").count()
    if n < 1:
        ERRORS.append("columns: none after ❯")
        return
    if n < 2:  # left so last time (an account's own set may be one lane): add one
        NOTES.append("columns: one column remembered — another added for the walk")
    page.screenshot(path=str(out / "desktop-10-columns.png"))
    lanes = page.eval_on_selector_all("#lanes a[data-lane]",
                                      "els => els.map(e => e.dataset.lane)")
    shown = page.evaluate("cols.names")
    extra = next((x for x in lanes if x not in shown), None)
    if extra:
        page.click(f'#lanes a[data-lane="{extra}"]')
        page.wait_for_timeout(900)
        if page.locator("#cols > .col, #cols > #main").count() != n + 1:
            ERRORS.append(f"columns: a lane picked on the left ({extra}) didn't join them")
    n = page.locator("#cols > .col, #cols > #main").count()
    pane = page.locator("#cols > .col .colhead h2").first
    if pane.count():
        name = page.locator("#cols > .col").first.get_attribute("data-lane")
        pane.click()
        page.wait_for_timeout(900)
        if page.evaluate("state.lane") != name:
            ERRORS.append(f"columns: a click on {name}'s header didn't bring it into focus")
    if page.locator("#cols > .col").count() and not page.locator(
            "#cols > .col .colposts > *").count():
        ERRORS.append("columns: a column beside the focused one is empty")
    page.screenshot(path=str(out / "desktop-10b-columns-focus.png"))
    before = page.locator("#cols > .col, #cols > #main").count()
    page.locator("#coltools button[aria-label]").last.click()  # ✕ on the focused one
    page.wait_for_timeout(900)
    if page.locator("#cols > .col, #cols > #main").count() != before - 1:
        ERRORS.append("columns: ✕ didn't take the column away")
    page.click("#cols-btn")
    page.wait_for_timeout(600)
    if page.locator("#cols").count():
        ERRORS.append("columns: ❯ again didn't go back to one lane")


def hold_card(page):
    """The card a lane opened on stays where it stood while pictures without a size come
    in above it (app.js holdCard — a lane's and each column's), till the reader moves."""
    got = page.evaluate("""async () => {
      const box = document.createElement("div");
      box.style.cssText = "position:fixed;left:0;top:0;width:300px;height:300px;overflow-y:auto";
      const pic = document.createElement("img");  // no width/height: the server didn't say
      const card = document.createElement("div");
      card.style.height = "120px";
      const tail = document.createElement("div");
      tail.style.height = "600px";
      box.append(document.createElement("div"), pic, card, tail);
      box.firstChild.style.height = "400px";
      document.body.append(box);
      box.scrollTop = card.offsetTop + card.offsetHeight - box.clientHeight;
      holdCard(box, card, true, 0);
      const before = card.getBoundingClientRect().bottom;
      const c = document.createElement("canvas");
      c.width = 10; c.height = 200;
      await new Promise((ok) => { pic.onload = ok; pic.src = c.toDataURL(); });
      await new Promise((ok) => requestAnimationFrame(ok));
      const held = card.getBoundingClientRect().bottom;
      box.dispatchEvent(new WheelEvent("wheel"));  // the reader moved: let go
      const was = box.scrollTop;
      const more = document.createElement("img");
      box.insertBefore(more, card);
      await new Promise((ok) => { more.onload = ok; more.src = c.toDataURL(); });
      await new Promise((ok) => requestAnimationFrame(ok));
      const after = box.scrollTop;
      box.remove();
      return { before, held, was, after };
    }""")
    if abs(got["held"] - got["before"]) > 2:
        ERRORS.append(f"hold: the card moved from {got['before']} to {got['held']} px "
                      "as a picture came in")
    if got["after"] != got["was"]:
        ERRORS.append("hold: still held after the reader moved")


def column_dwell(page):
    """A column's card seen whole counts read only once it stayed so reading.dwell_ms (the
    lane's rule); one that went by faster stays unread (it was read at a glance)."""
    got = page.evaluate("""async () => {
      const keep = state.me.mark_read, dwell = state.me.dwell_ms;
      state.me.mark_read = "on_scroll"; state.me.dwell_ms = 300;
      const body = document.createElement("div");
      body.style.cssText = "position:fixed;left:0;top:0;width:300px;height:300px;overflow-y:auto";
      const make = (id) => { const c = document.createElement("article");
        c.className = "post unread"; c.dataset.id = id; c.style.height = "120px"; return c; };
      const a = make("dwell-a"), b = make("dwell-b");
      const gap = document.createElement("div"); gap.style.height = "800px";
      body.append(a, gap, b);
      document.body.append(body);
      const p = { body, posts: [{ id: "dwell-a", unread: true }, { id: "dwell-b", unread: true }],
                  count: document.createElement("span"), name: "dwell-test" };
      paneRead(p);
      await new Promise((ok) => setTimeout(ok, 100));
      const early = a.classList.contains("unread");  // seen, not yet long enough
      body.scrollTop = 900;  // b comes in, a goes away before its time? (it had 100 ms)
      await new Promise((ok) => setTimeout(ok, 500));
      const res = { early, a: a.classList.contains("unread"), b: b.classList.contains("unread") };
      if (p.obs) p.obs.disconnect();
      body.remove();
      state.me.mark_read = keep; state.me.dwell_ms = dwell;
      return res;
    }""")
    if not got["early"]:
        ERRORS.append("columns: a card counted read before reading.dwell_ms")
    if not got["a"]:
        ERRORS.append("columns: a card that went by faster than dwell_ms counted read")
    if got["b"]:
        ERRORS.append("columns: a card that stayed dwell_ms wasn't counted read")


def didnt_load(what, body):
    """A place that didn't load: an error — but your account's server saying "too many
    requests" (429) is its limit, not ours: a note."""
    if REAL and ("429" in body or "rate limit" in body):
        NOTES.append(f"{what}: the server's rate limit (429) — not checked")
    else:
        ERRORS.append(f"{what}: didn't load: {body[:200]}")


def read_by_scrolling(page, base, key):
    """Home scrolled through to its end: every post read, the tall one too (the windows'
    rule, common/lane.py seen())."""
    import json
    import urllib.request

    def unread():
        r = urllib.request.Request(base + "/api/lane?name=home&keep=1",
                                   headers={"Cookie": f"fedtail_web={key}"})
        with urllib.request.urlopen(r, timeout=20) as resp:
            return {p["sid"] for p in json.loads(resp.read())["posts"] if p["unread"]}
    if "030" not in unread():
        NOTES.append("reading: the tall post was read before scrolling (already marked)")
    for _ in range(60):  # the wheel down, a screen at a time, to the end
        page.evaluate("() => { const b = document.querySelector('#posts');"
                      " b.scrollTop += b.clientHeight * 0.8; }")
        page.wait_for_timeout(120)
    page.wait_for_timeout(1500)  # the look after the scroll, and the read sent
    left = unread()
    if "030" in left:
        ERRORS.append("reading: the post taller than the screen stayed unread after "
                      "scrolling past it")
    elif left:
        ERRORS.append(f"reading: Home read through by the wheel, still unread: {sorted(left)}")
    NOTES.append(f"reading: unread after scrolling Home through: {sorted(left) or 'none'}")


def holds_place(browser, base, key):
    """A lane opens on the card read last and keeps it there while the pictures above
    it come in, slowly: they pushed it down, and the page showed posts five back, older
    and read (29.10)."""
    import urllib.request
    if REAL:
        return
    body = json.dumps({"lane": "home", "key": "024"}).encode()
    urllib.request.urlopen(urllib.request.Request(
        base + "/api/stood", body, {"Cookie": f"fedtail_web={key}", "X-Fedtail": "1",
                                    "Content-Type": "application/json"}), timeout=20)
    page = browser.new_page(viewport={"width": 1280, "height": 800})

    def slow(route):
        time.sleep(0.15)  # a slow server's pictures: in after the lane is drawn
        route.fulfill(status=200, content_type="image/png", body=_png(route.request.url))
    page.route(lambda url: not url.startswith(base) or "/pic?" in url, slow)
    page.goto(base + "/?k=" + key)
    page.wait_for_timeout(1500)
    if not page.query_selector("#posts .post"):  # the curtain: Home by hand
        page.evaluate("() => goLane('home')")
    page.wait_for_selector('.post[data-id="024"]', timeout=15000)
    page.wait_for_timeout(5000)
    got = page.evaluate("""() => {
      const b = document.querySelector('#posts').getBoundingClientRect();
      const c = document.querySelector('.post[data-id="024"]').getBoundingClientRect();
      return [c.top - b.top, b.bottom - c.bottom, state.startWhere]; }""")
    top, gap, where = got
    off = abs(gap) if where == "bottom" else abs(top)
    (ERRORS if off > 24 else NOTES).append(
        f"place: the card read last stands {off:.0f} px off the screen's {where} "
        "after slow pictures came in" + (" — pushed away" if off > 24 else ""))
    page.close()


def events_start(browser, base, key, core):
    """Activity (events only, no posts) opens on its first unread event, not at the newest
    end (12.12): with the lane read, forty new likes and boosts come (each of its own post, so
    none are grouped); the oldest of them is on screen."""
    if REAL:
        return
    from fedtail.core.view import View
    from tests import fakes
    w = fakes.FakeApi.world
    w.requests.clear()  # answered_request's left over: they'd stand first in the lane
    core.poll_once()
    View(core).mark_lane_read("activity")
    targets = [w.statuses[f"{i:03d}"] for i in range(3, 25)]  # one row each: not grouped
    for n in range(40):
        w.act(f"e{n:03d}", ("favourite", "reblog")[n // 22],
              fakes.acct(f"F{n}", f"f{n}@example.org"), st=targets[n % 22], minute=10 + n)
    core.poll_once()
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.goto(base + "/?k=" + key)
    page.wait_for_timeout(1500)
    page.evaluate("() => goLane('activity')")
    page.wait_for_selector("#posts .event", timeout=15000)
    page.wait_for_timeout(1200)
    seen = page.evaluate("""() => [...document.querySelectorAll('#posts .event')]
      .filter((e) => { const r = e.getBoundingClientRect();
                       return r.bottom > 0 && r.top < innerHeight; })
      .map((e) => e.dataset.id)""")
    if not any(x.endswith(":e000") for x in seen):
        ERRORS.append(f"events lane: the first unread event is not on screen ({seen[:4]}…)")
    else:
        NOTES.append("events lane: opens on its first unread event")
    page.close()


def answered_request(browser, base, key, core):
    """A follow request on top of the screen answered: the row under it takes its place
    — the lane jumped to where reading starts (02.11)."""
    if REAL:
        return
    from tests import fakes
    w = fakes.FakeApi.world
    for i in range(30):
        w.requests.append(fakes.acct(f"Q{i}", f"q{i}@example.org"))
    core.poll_once()
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.goto(base + "/?k=" + key)
    page.wait_for_timeout(1500)
    page.evaluate("() => goLane('activity')")  # where the requests are, with the rest
    page.wait_for_selector("#posts .event", timeout=15000)
    page.wait_for_timeout(800)
    page.hover("#posts")
    page.mouse.wheel(0, 900)  # by the reader's hand: the opening place lets go
    page.wait_for_timeout(800)
    on_top, under, was = page.evaluate("""() => {
      const r = firstVisible();
      const u = r.nextElementSibling;
      return [r.dataset.id, u.dataset.id, u.getBoundingClientRect().top]; }""")
    page.click(f'#posts .event[data-id="{on_top}"] .ev-answers button.primary')
    page.wait_for_function(f"""() => !document.querySelector('#posts [data-id="{on_top}"]')""",
                           timeout=15000)
    page.wait_for_timeout(800)
    now = page.evaluate(f"""() => {{ const u = document.querySelector('#posts [data-id="{under}"]');
      return u ? u.getBoundingClientRect().top : null; }}""")
    if now is None or abs(now - was) > 24:  # the click itself moves it a little
        ERRORS.append(f"answered request: the row under it went from {was:.0f} px to {now}")
    else:
        NOTES.append("answered request: the row under it stayed where it stood")
    page.close()


def phone_editor(page, out):
    """The editor at a phone's width, a column of format buttons beside the text: names
    offered as "@mi" is typed stand under the text, not beside it (31.10: the list
    squeezed the text to a letter wide), and a tap elsewhere closes them."""
    page.evaluate("compose(null)")  # ✎ Write is in the closed menu at this width
    page.wait_for_timeout(500)
    page.evaluate("document.querySelector('#text-wrap').className = 'fmt-left'")
    page.fill("#text", "@mi")
    page.dispatch_event("#text", "input")
    page.wait_for_timeout(800)
    page.screenshot(path=str(out / "phone-05-compose-complete.png"))
    width = page.eval_on_selector("#text", "e => e.getBoundingClientRect().width")
    if width < 200:
        ERRORS.append(f"phone editor: the text is {width:.0f} px wide beside the buttons")
    if not page.is_visible("#complete"):
        NOTES.append("phone editor: no names offered for @mi (the fake world's?)")
    else:
        page.mouse.click(5, 5)  # a tap elsewhere
        page.wait_for_timeout(300)
        if page.is_visible("#complete"):
            ERRORS.append("phone editor: the names offered stay after a tap elsewhere")
    page.keyboard.press("Escape")


def curtain_tiles(base, key, out, core):
    """window.tiles: the curtain has the lanes as tiles under the opossum, the lanes' list
    steps aside meanwhile; a tile opens its lane and the list is back."""
    from playwright.sync_api import sync_playwright
    keep = dict(core.cfg["ui"])
    core.cfg["ui"].update(tiles="lanes", start_lane="none")
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 860})
            page.goto(base + "/?k=" + key)
            page.wait_for_selector(".curtain .tile", timeout=15000)
            page.wait_for_timeout(500)
            page.screenshot(path=str(out / "desktop-00c-curtain-tiles.png"))
            if page.is_visible("#lanes"):
                ERRORS.append("curtain tiles: the lanes' list didn't step aside")
            page.locator(".curtain .tile").first.click()
            page.wait_for_timeout(800)
            if page.locator(".curtain").count() or not page.is_visible("#lanes"):
                ERRORS.append("curtain tiles: a tile didn't open its lane, the list back")
            browser.close()
    finally:
        core.cfg["ui"].clear()
        core.cfg["ui"].update(keep)


def main_menu(page, out):
    """≡: a window over the page — the everyday buttons on top, the groups (the windows'
    submenus) at the left, a group's items beside them; every place of the menu is in
    some group; Esc closes it."""
    page.click("#more")
    page.wait_for_timeout(300)
    if page.is_hidden("#menuwin"):
        ERRORS.append("≡: the menu window didn't open")
        return
    groups = page.locator("#menu-groups button")
    seen = []
    for i in range(groups.count()):
        groups.nth(i).hover()
        page.wait_for_timeout(80)
        items = page.locator("#menu-items button").all_inner_texts()
        if not items:
            ERRORS.append(f"≡: the group {groups.nth(i).inner_text()!r} is empty")
        seen += items
        NOTES.append(f"≡ {groups.nth(i).inner_text()}: " + " | ".join(items))
        page.screenshot(path=str(out / f"desktop-03-main-menu-{i}.png"))
    places = page.evaluate(
        "(state.me.places || []).filter(p => !['help', 'news', 'about'].includes(p.name))"
        ".map(p => p.title.endsWith('…') ? p.title : p.title + ' …')")
    lost = [x for x in places if x not in seen]
    if lost:
        ERRORS.append("≡: places in no group: " + ", ".join(lost))
    if groups.count() < 4:
        ERRORS.append(f"≡: {groups.count()} group(s) — the menu is one long list again?")
    page.keyboard.press("Escape")
    page.wait_for_timeout(150)
    if page.is_visible("#menuwin"):
        ERRORS.append("≡: Esc didn't close the menu window")
    # a place from it: a window over the page, not the column at the right
    page.click("#more")
    page.locator("#menu-groups button").first.click()
    page.locator("#menu-items button").first.click()
    page.wait_for_timeout(700)
    if "floating" not in (page.get_attribute("#side", "class") or ""):
        ERRORS.append("≡ → a place: not in a window over the page")
    page.screenshot(path=str(out / "desktop-03b-place-window.png"))
    page.evaluate("closeSide()")


def walk_places(page, out):
    """Every place of the ≡ menu (common/places.py) in the side panel, each of its tabs:
    a screenshot each, and an error where one didn't load; a link inside the help."""
    from fedtail.i18n import _
    failed = _("web_load_error", err="").strip()
    names = page.evaluate("(state.me.places || []).map(p => p.name)")
    names += [n for n in ("help", "news") if n not in names]
    NOTES.append("places: " + ", ".join(names))
    for n in names:
        page.evaluate(f"openPlace({json.dumps(n)})")
        page.wait_for_timeout(700)
        body = page.inner_text("#side-body")
        if failed and failed in body or body.strip() == "…":
            didnt_load(f"place {n}", body)
        page.screenshot(path=str(out / f"desktop-07-place-{n}.png"))
        tabs = page.locator("#side-body .tabs button")
        labels = tabs.all_inner_texts()  # a click redraws the panel: by words, not index
        for i, label in enumerate(labels):
            tab = page.locator("#side-body .tabs button", has_text=label).first
            try:  # (a real server answers the tab before slowly: the panel is being redrawn)
                tab.wait_for(state="attached", timeout=8000 if REAL else 1500)
            except Exception:  # noqa: BLE001 — said just below
                pass
            if not tab.count():
                ERRORS.append(f"place {n}: the tab {label!r} went after a click")
                continue
            tab.click()
            page.wait_for_timeout(500)
            body = page.inner_text("#side-body")
            if failed and failed in body:
                didnt_load(f"place {n}, tab {label}", body)
            page.screenshot(path=str(out / f"desktop-07-place-{n}-{i}.png"))
    page.evaluate("openPlace('help')")
    page.wait_for_timeout(600)
    inner = page.locator('#side-body a[href^="fedtail:help/"]')
    if inner.count():
        inner.first.click()
        page.wait_for_timeout(600)
        if page.locator("#side-body h1, #side-body h2").count() == 0:
            ERRORS.append("help: a link inside the help opened no page")
        page.screenshot(path=str(out / "desktop-08-help-link.png"))
    else:
        ERRORS.append("help: no links between its pages")
    page.evaluate("closeSide()")


def _png(url):
    import struct
    import zlib
    w, h = 160, 100
    c = (60 + len(url) * 7 % 160, 120, 170)
    raw = b"".join(b"\0" + bytes(c) * w for _ in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _chromium():
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable",
                 "chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"):
        if os.path.exists(p):
            return p
    return None


def with_chromium(base, key, out):
    exe = _chromium()
    if not exe:
        NOTES.append("no Playwright, no Chromium/Chrome: the server's answers only")
        return
    # the page keeps a connection open for news (it never "finishes loading"), so the
    # browser may wait for ever and take none: it gets 20 s
    shot = out / "desktop-01-home.png"
    with tempfile.TemporaryDirectory() as prof:
        p = subprocess.Popen([exe, "--headless=new", "--disable-gpu", "--no-first-run",
                              f"--user-data-dir={prof}", "--window-size=1280,860",
                              "--virtual-time-budget=6000", f"--screenshot={shot}",
                              base + "/?k=" + key],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.monotonic() + 20
        while time.monotonic() < end and p.poll() is None and not shot.exists():
            time.sleep(0.5)
        time.sleep(1)
        if p.poll() is None:
            p.kill()
            p.wait(10)
    if shot.exists():
        NOTES.append(f"one screenshot by {exe} (Playwright clicks through the menus too: "
                     "python3 tools/devenv.py)")
    else:
        NOTES.append(f"{exe} took no screenshot in 20 s (the page never ends loading "
                     "for it); python3 tools/devenv.py — "
                     "and the walk clicks through all of it")


def main():
    out = Path(next((a for a in sys.argv[1:] if not a.startswith("--")), "web-check"))
    out.mkdir(parents=True, exist_ok=True)
    from fedtail import i18n
    from fedtail.frontends.web import server as web
    i18n.setup("ru")
    try:
        core = make_core()
    except Exception as e:  # noqa: BLE001 — your server unreachable, a login gone…
        (out / "errors.txt").write_text(f"no start: {type(e).__name__}: {e}\n", "utf-8")
        print(f"no start: {e}")
        return 1
    key = web.load_key(core.paths.data_dir)
    srv = web.make_server(core, "127.0.0.1", 0, key)
    srv.handle_error = lambda *a: None  # a browser dropping a connection: not a problem
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        http_checks(base, key)
        try:
            import playwright  # noqa: F401
            with_playwright(base, key, out, core)
            curtain_tiles(base, key, out, core)
        except ImportError:
            with_chromium(base, key, out)
    except Exception:  # noqa: BLE001
        ERRORS.append(traceback.format_exc(limit=8))
    finally:
        srv.shutdown()
        core.shutdown()
    if REAL:
        ERRORS[:] = [e for e in ERRORS if real.READ_ONLY not in e]
    (out / "notes.txt").write_text("\n".join(NOTES) + "\n", "utf-8")
    (out / "errors.txt").write_text("\n\n".join(ERRORS) + "\n" if ERRORS else "none\n",
                                    "utf-8")
    print("\n".join(NOTES))
    print(f"{len(ERRORS)} problems; {out}")
    return 1 if ERRORS else 0


if __name__ == "__main__":
    sys.exit(main())
