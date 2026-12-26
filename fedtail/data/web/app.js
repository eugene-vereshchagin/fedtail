// fedtail in a browser: lanes, posts with what they answer, threads as trees, profiles,
// writing, the Point-style command line. Post HTML arrives cleaned on the server; the
// page puts post data into the document only through textContent and attributes —
// the one exception is that cleaned HTML (post text, bios), and it is marked where used.
"use strict";

const $ = (s) => document.querySelector(s);
const state = {
  dropped: new Set(),  // editors (state.turn) whose words were thrown away
  me: null, words: {}, lane: null, lanes: [], posts: [], cursor: -1, version: -1,
  soundSeq: -1, played: [], noteSeq: -1, shown: [],
  replyTo: null, readQueue: new Set(), side: null, older: false, busy: false,
  edit: null, quote: null,  // the editor correcting my post / quoting one
  media: [], poll: null, sensitive: false,  // the editor's pictures, poll, "sensitive"
};

// ---- small things ------------------------------------------------------------------
function w(key, vars) {
  let s = state.words[key] || key;
  for (const [k, v] of Object.entries(vars || {})) s = s.split("{" + k + "}").join(v);
  return s;
}

async function api(path, body) {
  const opts = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Fedtail": "1" },
    body: JSON.stringify(body) };
  const r = await fetch(path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const err = new Error(data.error || String(r.status));
    err.draft = data.draft;  // a post that failed: where its draft waits
    throw err;
  }
  return data;
}

// the page's own errors into fedtail's log (docs/en/dev/debugging.md): a browser's
// console nobody looks at was the only place they went. At most 20 a load.
let errorsSaid = 0;
function reportError(kind, message, where) {
  if (errorsSaid++ >= 20) return;
  api("/api/client_error", { kind, message: String(message || ""), where: String(where || "") })
    .catch(() => {});
}
window.addEventListener("error", (e) => {  // a script's error (a picture's doesn't bubble here)
  reportError("error", e.message, (e.error && e.error.stack) || `${e.filename}:${e.lineno}:${e.colno}`);
});
window.addEventListener("unhandledrejection", (e) => {
  const r = e.reason || {};
  reportError("promise", r.message || r, r.stack);
});

function toast(text) {
  const t = $("#toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toast.timer);
  // ui.message_percent: the windows' messages' time, as theirs (common/lane.message_seconds)
  toast.timer = setTimeout(() => (t.hidden = true),
                           5000 * Math.max(20, Number((state.me || {}).message_percent || 100)) / 100);
}

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}

function link(text, url, cls) {
  const a = el("a", cls || "", text);
  a.href = url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}

function locale() {  // the interface's language, else the browser's
  return document.documentElement.lang || [];
}

function when(iso) {
  const d = new Date(iso);
  if (isNaN(d)) return "";
  const now = new Date();
  const hm = d.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === now.toDateString()) return hm;
  const opts = { day: "numeric", month: "short" };
  if (d.getFullYear() !== now.getFullYear()) opts.year = "numeric";
  return d.toLocaleDateString(locale(), opts) + " " + hm;
}

function store(key, value) {  // a remembered draft: a convenience, never needed
  try {
    if (value === undefined) return localStorage.getItem("fedtail." + key) || "";
    if (value) localStorage.setItem("fedtail." + key, value);
    else localStorage.removeItem("fedtail." + key);
  } catch (e) { /* private mode: no drafts kept */ }
  return "";
}

const VIS = { public: "vis_public", unlisted: "vis_unlisted", followers: "vis_private",
              direct: "vis_direct" };
const VIS_MARK = { followers: "🔒", direct: "✉", unlisted: "🔓" };

// ---- one post -------------------------------------------------------------------------
function avatar(acc, cls) {
  if (!acc.avatar) return el("span", (cls || "ava") + " blank");
  const img = el("img", cls || "ava");
  img.src = acc.avatar;
  img.alt = "";
  img.loading = "lazy";
  img.referrerPolicy = "no-referrer";
  return img;
}

function bitEl(b, cls) {  // a piece of the card's words: plain, or a fedtail: link
  if (!b) return null;
  const x = b.link ? el("a", cls || "", b.text) : el("span", cls || "", b.text);
  if (b.link) x.href = b.link;
  if (b.tip) x.title = b.tip;
  return x;
}

// ui.post_parts (common/cardparts): is this part of a card drawn?
function partOn(name) {
  const parts = state.me.post_parts;
  return !parts || parts.includes(name);
}

// ui.lane_tools / ui.sidebar_parts (common/lanetools): is this tool over a lane, or this
// part beside the lanes, drawn? (the ≡ is in neither: it never goes)
function toolOn(name) {
  const tools = state.me && state.me.lane_tools;
  return !tools || tools.includes(name);
}
function sideOn(name) {
  const parts = state.me && state.me.sidebar_parts;
  return !parts || parts.includes(name);
}

function renderPost(p, inThread) {
  const card = el("article", "post" + (p.unread ? " unread" : "") + (p.own ? " own" : ""));
  card.dataset.id = p.id;
  // a private message stands out: the core's choice (ui.direct_highlight, the theme's)
  // (none in a lane of private messages only: p.lane_private, Core.only_private)
  const dm = p.visibility === "direct" && !p.lane_private
    ? (state.me.direct_mark || "none") : "none";
  if (dm === "frame" || dm === "fill") card.classList.add("dm-" + dm);
  if (inThread && p.indent) card.style.setProperty("--depth", String(p.indent));
  const wd = p.words;  // the windows' words around the card (common/cardtext.py)
  if (wd && wd.boosted) {
    const s = el("div", "shared");
    s.append(bitEl(wd.boosted));
    card.append(s);
  } else if (p.shared_by) {
    const s = el("div", "shared", "♻ ");
    const by = nameEl("a", "", p.shared_by);
    by.href = "#";
    by.onclick = (e) => { e.preventDefault(); openAccount(p.shared_by.id); };
    s.append(by);
    card.append(s);
  }
  const head = el("div", "head");
  const face = el("a", "face");  // the windows' avatar: a click opens the profile
  face.href = "#";
  face.title = w("a11y_avatar", { acct: p.account.handle });
  face.setAttribute("aria-label", face.title);
  face.onclick = (e) => { e.preventDefault(); openAccount(p.account.id); };
  face.append(avatar(p.account));
  if (partOn("avatar")) head.append(face);
  const names = el("div", "names");
  const who = nameEl("a", "who", p.account);
  if (p.account.color) who.style.color = p.account.color;  // people.nick_colors
  who.href = "#";
  who.onclick = (e) => { e.preventDefault(); openAccount(p.account.id); };
  names.append(who);
  if (partOn("handle")) names.append(el("span", "acct", "@" + p.account.handle));
  head.append(names);
  if (state.me.hover_tools) {  // ui.hover_tools: the post's tools, seen under the mouse
    const tools = el("span", "own-tools");
    head.append(tools);
    // asked of the server at each hover (common/actions.tools: a thread followed, a
    // post read meanwhile) — the same items the windows show over a post
    card.addEventListener("mouseenter", () => fillTools(p, tools));
  }
  const meta = el("div", "meta");
  // ui.code_click: an #id clicked — the thread (the hand reaches for it, 08.11), or the
  // command line
  const aliasClick = () => {
    if (state.me.code_click === "line") { const c = cmdInput(); c.value = "#" + p.alias + " "; c.focus(); }
    else openThread(p.sid, "post");
  };
  if (inThread) {
    const num = el("span", "num", p.number ? "/" + p.number : "#");
    if (p.number_alias) {  // its #id (a3f/13) said by the number alone, a click the #id's
      num.classList.add("alias");
      num.title = "#" + p.alias + " — " + w("short_id_tip");
      num.onclick = aliasClick;
    }
    meta.append(num);
  }
  if (inThread && p.answers) {  // "in reply to /12": a click goes there (the core says when)
    const to = el("span", "answers", p.answers.words + " ");
    const a = el("a", "", "/" + p.answers.n);
    a.href = "#";
    a.onclick = (e) => { e.preventDefault(); e.stopPropagation(); goToComment(p.answers.id); };
    to.title = p.answers.tip;
    to.append(a);
    meta.append(to);
  }
  if (p.unread && partOn("unread")) {  // the windows' mark of the new, its word on hover
    const dot = el("span", "dot", "●");
    dot.title = w("unread_tip");
    meta.append(dot);
  }
  if (dm === "badge") {  // the plate "DM" (the terminal, black-and-white themes)
    const plate = el("span", "dm-badge", w("direct_badge"));
    plate.title = w("direct_badge_tip");
    meta.append(plate);
  }
  if (p.via && partOn("via")) {  // all accounts in one window: which of mine got it
    const v = el("span", "via", p.via.text);
    v.title = p.via.tip;
    if (p.via.color) { v.style.background = p.via.color; v.style.color = "#fff"; v.classList.add("tinted"); }
    meta.append(v);
  }
  if (p.came_from) meta.append(el("span", "came-from", p.came_from));
  if (p.alias && partOn("alias") && !(inThread && p.number_alias)) {
    const a = el("span", "alias", "#" + p.alias);
    a.title = w("short_id_tip");
    a.onclick = aliasClick;
    meta.append(a);
  }
  if (VIS_MARK[p.visibility] && p.vis_mark !== false) {  // ui.visibility_mark
    const v = el("span", "vis", VIS_MARK[p.visibility]);
    v.title = w(VIS[p.visibility]);
    meta.append(v);
  }
  if (wd) {  // who sees it: the mark above (🔒 ✉ 🔓), the word in its tip
    wd.meta.filter((b) => b.kind !== "vis").forEach((b, i) => {
      if (i) meta.append(" · ");
      // the software of the post's server: a quiet word (ui.origin_mark, the core's text)
      meta.append(bitEl(b, b.kind === "time" ? "time" : b.kind === "origin" ? "mark origin" : "mark"));
    });
  } else {
    if (partOn("time")) {
      const t = el("span", "time", when(p.created) + (p.edited ? " · " + w("web_edited") : ""));
      t.title = new Date(p.created).toLocaleString(locale());
      meta.append(t);
    }
  }
  head.append(meta);
  card.append(head);
  if (wd && !inThread) {
    if (wd.context) card.append(bitEl(wd.context, "ctx"));
  } else if (p.context) {
    const c = el("div", "ctx", p.context.missing ? "↳ " + w("web_parent_gone")
      : "↳ @" + p.context.handle + ": " + p.context.text);
    if (p.context.id) c.onclick = () => openThread(p.context.id);
    card.append(c);
  }
  if (wd && wd.newcomer) card.append(bitEl(wd.newcomer, "newcomer"));
  const content = el("div", "content");
  const title = (wd ? wd.title : p.title) || "";  // a post's title (Friendica), over its text
  if (title) content.append(el("div", "post-title", title));
  const body = el("div", "body");
  // cleaned on the server: allowed tags, safe links, https pictures; a long post (feed.
  // fold_chars) its beginning, the whole on "Show all"
  // a post with its own layout (p.blocks: text, picture, text…): the whole body in that
  // order; folded, the beginning as text, the layout on "Show all"
  const laid = p.blocks && p.blocks.length > 0;
  if (laid && !p.fold) fillBlocks(body, p);
  else body.innerHTML = p.fold ? p.fold.html : p.html;
  if (p.lang) body.lang = p.lang;
  content.append(body);
  if (p.fold) {
    const more = el("button", "fold-more", p.fold.label);
    more.type = "button";
    more.onclick = (e) => {
      e.stopPropagation();
      if (laid) fillBlocks(body, p); else body.innerHTML = p.html;
      more.remove();
    };
    content.append(more);
  }
  if (p.poll) content.append(renderPoll(p));
  if (p.media.length > placedIn(p).size) content.append(renderMedia(p));
  if (p.card && !p.media.length) content.append(renderCard(p.card));
  if (p.quote && !p.quote.note) content.append(renderQuote(p.quote, wd && wd.quote_inner));
  else if (wd && wd.quote) content.append(bitEl(wd.quote, "quote-line"));
  else if (p.quote) content.append(renderQuote(p.quote));
  if (wd && wd.reactions) {
    const r = el("div", "muted reactions", wd.reactions);
    r.title = w("reactions_tip");
    content.append(r);
  }
  const warning = wd ? wd.warning : (p.warning ? "⚠ " + p.warning : "");
  if (warning) {
    const d = el("details", "cw");
    d.open = !!state.me.expand_cw && !(wd && wd.folded);
    d.append(el("summary", "", warning), content);
    card.append(d);
  } else card.append(content);
  if (wd) {
    for (const b of wd.my_replies) card.append(bitEl(b, "myreply"));
    if (wd.conversation) card.append(bitEl(wd.conversation, "ctx conv"));
    if (wd.thread_news) card.append(bitEl(wd.thread_news, "thread-news"));
  }
  const acts = renderActions(p, inThread);
  if (acts) card.append(acts);  // nothing in the row (ui.post_buttons: []): no strip
  card._post = p;
  card._inThread = !!inThread;
  card.addEventListener("click", (e) => {
    if (e.target.closest("a, button, summary, img, video, audio, input, label, .alias, .ctx"))
      return;
    const list = card.closest("#posts");
    if (list) setCursor(state.posts.findIndex((x) => x.id === p.id), true);
  });
  return card;
}

// the pictures a post's blocks place (their index in p.media): not in the grid again
function placedIn(p) {
  return new Set((p.blocks || []).filter((b) => b.kind === "image" && b.index >= 0)
                                 .map((b) => b.index));
}

// the body as the author laid it out: the text blocks as the text is drawn, between them
// each picture at the text's width (a click: the viewer at it, among the post's pictures)
function fillBlocks(body, p) {
  body.textContent = "";
  for (const b of p.blocks) {
    if (b.kind === "text") {
      const t = el("div", "btext");
      t.innerHTML = b.html;
      body.append(t);
    } else body.append(blockImage(p, b));
  }
}

function blockImage(p, b) {
  const at = b.index >= 0 && b.index < p.media.length ? b.index : -1;
  const m = at >= 0 ? p.media[at]
    : { kind: "image", url: b.src, preview: b.src, alt: b.alt || "", w: 0, h: 0 };
  const box = el("div", "bimg");
  const show = () => {
    const cell = renderOne(m, at >= 0 ? p.media : [m], p, Math.max(at, 0));
    cell.oncontextmenu = (e) => {
      e.preventDefault();
      if (at >= 0) mediaMenu(p, at, cell, b.link);
      else if (b.link) popup(cell, [[w("open_browser"), () => window.open(b.link, "_blank",
        "noopener")]]);
    };
    cell.append(farLine(m));
    box.replaceChildren(cell);
  };
  if (p.sensitive && !p.warning && state.me.sensitive_media === "hide") {
    const v = el("button", "veil", "⚠ " + w("web_sensitive"));
    v.type = "button";
    v.onclick = show;
    box.append(v);
  } else show();
  return box;
}

function renderMedia(p) {
  const placed = placedIn(p);
  const loose = p.media.map((m, i) => i).filter((i) => !placed.has(i));
  const box = el("div", "media n" + Math.min(loose.length, 4) +
                 (state.me.media_grid === "square" && loose.length > 1 ? " square" : ""));
  const veiled = p.sensitive && !p.warning && state.me.sensitive_media === "hide";
  const show = () => {
    box.textContent = "";
    loose.forEach((i) => {
      const m = p.media[i];
      const cell = renderOne(m, p.media, p, i);
      // a right click (a long press on a phone): the picture's own menu — save, open,
      // copy, look it up elsewhere (common/actions.media_items)
      cell.oncontextmenu = (e) => { e.preventDefault(); mediaMenu(p, i, cell); };
      cell.append(farLine(m));
      box.append(cell);
    });
  };
  if (veiled) {
    const v = el("button", "veil", "⚠ " + w("web_sensitive"));
    v.type = "button";
    v.onclick = show;
    box.append(v);
  } else show();
  return box;
}

// s: a picture that didn't come is asked again by itself — the windows' times (me's)
const later = () => (state.me && state.me.picture_later) || [];

// media.far_mark: my server didn't fetch it (too big), it plays from the author's
function farLine(m) {
  return m.far ? el("figcaption", "alt far", "↗ " + m.far) : document.createDocumentFragment();
}

function renderOne(m, all, p, i) {
  const cell = el("figure", "cell");
  if (m.file) {  // a file (no picture, video, sound): its name; a text file is read here
    const a = link(m.file.name, m.url, "file");
    if (m.file.text && p) a.onclick = (e) => { e.preventDefault(); textFile(p, i, m); };
    cell.classList.add("file");
    cell.append(a);
    return cell;
  }
  // ui.alt_text: the description under the picture ("caption"), or on hover only
  const caption = m.alt && state.me.alt_text === "caption" ? el("figcaption", "alt", m.alt) : null;
  if (caption) {  // three lines; a click: the whole description (and back)
    caption.title = m.alt.length > 200 ? m.alt.slice(0, 200) + "…" : "";
    caption.onclick = (e) => { e.stopPropagation(); caption.classList.toggle("open"); };
  }
  const fail = (again) => {  // a box that says so (with a link), and a try later
    const box = broken(m);
    cell.replaceChildren(box);
    if (caption) cell.append(caption);
    cell.append(farLine(m));
    const n = (cell._tries = (cell._tries || 0) + 1);
    const times = later();
    if (again && times.length && n <= times.length + 3)
      setTimeout(() => { if (cell.isConnected) again(); }, times[Math.min(n - 1, times.length - 1)] * 1000);
  };
  if (m.kind === "image" && (m.preview || m.url)) {
    const put = () => {
      const img = el("img");
      img.alt = m.alt;
      img.title = m.alt || w("image_loading");  // the windows' "loading…" till it comes
      img.loading = "lazy";
      img.referrerPolicy = "no-referrer";
      // its place kept before it comes (the server says its size): pictures coming in
      // pushed the posts below away, and the one the lane opened on went off screen
      if (m.w && m.h) { img.width = m.w; img.height = m.h; }
      if (m.focus) img.style.objectPosition = focusAt(m.focus);  // a square: around it
      img.onload = () => { img.title = m.alt; };
      // ui.image_viewer = "browser": the picture opens there, as in the windows
      img.onclick = () => (state.me.image_viewer === "browser" ? window.open(m.url, "_blank",
        "noopener") : view(m, all));
      // a preview the server couldn't make: the original; neither — say so, try later
      img.onerror = () => {
        const src = img.getAttribute("src");
        if (m.url && src !== m.url && src !== m.elsewhere) img.src = m.url;
        else if (m.elsewhere && src !== m.elsewhere) img.src = m.elsewhere;  // its author's
        else fail(put);
      };
      img.src = m.preview || m.url;
      cell.replaceChildren(img);
      if (caption) cell.append(caption);
    };
    put();
    return cell;
  }
  if ((m.kind === "video" || m.kind === "gifv") && m.url) {
    const v = el("video");
    v.src = m.url;
    if (m.preview) v.poster = m.preview;
    v.preload = "none";
    v.playsInline = true;
    if (m.kind === "gifv") {  // ui.gifv, as the windows: loops on screen, or on a click
      v.loop = true;
      v.muted = true;
      if (state.me && state.me.gifv === "click") {
        v.title = w("gif_click_play");
        v.onclick = (e) => { e.stopPropagation(); if (v.paused) v.play(); else v.pause(); };
      } else {
        v.preload = "auto";
        gifWatch(v);
      }
    } else v.controls = true;
    v.title = m.alt;
    v.onerror = () => fail(null);
    cell.append(v);
  } else if (m.kind === "audio" && m.url) {
    const a = el("audio");
    a.src = m.url;
    a.controls = true;
    a.preload = "none";
    cell.append(a);
  } else cell.append(broken(m));
  if (caption) cell.append(caption);
  return cell;
}

// the author's focus point (x, y in -1…1, y up) as CSS's object-position: a square of
// the grid cut around it, as the windows cut it (the page cut around the centre)
function focusAt(f) {
  const pc = (v) => Math.round(Math.max(0, Math.min(100, v * 100))) + "%";
  return pc((f[0] + 1) / 2) + " " + pc((1 - f[1]) / 2);
}

// ui.gifv = "play": a gif loops while it is on screen, three at most at once (the
// windows' bound) — the page played every one on the page, seen or not
const gifs = { playing: new Set(), seen: null };
function gifWatch(v) {
  if (!gifs.seen) {
    gifs.seen = new IntersectionObserver((all) => {
      for (const e of all) {
        const g = e.target;
        if (e.isIntersecting && gifs.playing.size < 3) {
          gifs.playing.add(g);
          g.play().catch(() => gifs.playing.delete(g));
        } else if (!e.isIntersecting && gifs.playing.has(g)) {
          gifs.playing.delete(g);
          g.pause();
        }
      }
    }, { threshold: 0.3 });
  }
  gifs.seen.observe(v);
}

async function mediaMenu(p, i, anchor, page) {  // page: the author's page of the picture
  let r;
  try { r = await api("/api/media_menu?id=" + encodeURIComponent(p.sid) + "&i=" + i); }
  catch (err) { toast(err.message); return; }
  const items = r.items.map((it) => it.kind === "separator" ? "-" : [it.label, () => {
    if (it.kind === "save") {
      toast(w("saving"));
      api("/api/save", { url: it.url }).then((x) => toast(x.message), (e) => toast(e.message));
    } else if (it.kind === "copy") copyText(it.text);
    else window.open(it.url, "_blank", "noopener");
  }]);
  if (page) items.push("-", [w("open_browser"), () => window.open(page, "_blank", "noopener")]);
  popup(anchor, items);
}

function broken(m) {  // nothing to show here: still a way to the file
  const box = el("div", "broken", m.stand_in ? m.stand_in : "▣ " + (m.kind === "image" ? w("image_failed") : w("web_media")));
  if (m.stand_in) box.style.whiteSpace = "pre-line";
  if (m.url) box.append(" ", link(w("web_original") + " ↗", m.url));
  return box;
}

function view(m, all) {  // a picture over the page; ←/→ through the post's; click or Esc — gone
  const list = (all || [m]).filter((x) => x.kind === "image" && (x.url || x.preview));
  state.viewer = { list, at: Math.max(0, list.indexOf(m)) };
  $("#viewer-prev").hidden = $("#viewer-next").hidden = list.length < 2;
  $("#viewer-img").src = m.url || m.preview;
  $("#viewer-img").alt = m.alt;
  $("#viewer-alt").textContent = m.alt;
  const o = $("#viewer-open");
  o.textContent = w("web_original") + " ↗";
  o.href = m.url || m.preview;
  o.hidden = !(m.url || m.preview);
  state.viewer.url = m.url || m.preview;
  $("#viewer").classList.remove("full");
  $("#viewer-note").textContent = w("viewer_keys");
  // the original that didn't come: say so (the windows' words), the link still there
  $("#viewer-img").onerror = () => {
    $("#viewer-note").textContent = w("viewer_unreachable", { err: "HTTP" });
  };
  $("#viewer").hidden = false;
}

async function saveViewed() {  // "Save": the original into media.save_dir on this machine
  const v = state.viewer;
  if (!v || !v.url) return;
  toast(w("saving"));
  try { toast((await api("/api/save", { url: v.url })).message); }
  catch (e) { toast(e.message); }
}

function stepViewer(d) {
  const v = state.viewer;
  if (!v || v.list.length < 2) return;
  v.at = (v.at + d + v.list.length) % v.list.length;
  view(v.list[v.at], v.list);
}

function closeViewer() {
  $("#viewer").hidden = true;
  $("#viewer-img").removeAttribute("src");
}

function renderPoll(p, peek) {
  const poll = p.poll;
  const box = el("div", "poll");
  const open = !poll.expired && !poll.voted && !p.own && !peek;  // peek: the results first
  const picked = new Set();
  poll.options.forEach((o, i) => {
    const row = el(open ? "label" : "div", "opt" + (poll.mine.includes(i) ? " mine" : ""));
    if (open) {
      const inp = el("input");
      inp.type = poll.multiple ? "checkbox" : "radio";
      inp.name = "poll-" + p.id;
      inp.onchange = () => {
        if (!poll.multiple) picked.clear();
        if (inp.checked) picked.add(i); else picked.delete(i);
      };
      row.append(inp, el("span", "", o.title));
    } else {
      const bar = el("span", "bar");
      bar.style.setProperty("--share", o.share + "%");
      row.append(bar, el("span", "pct", o.share + "%"), el("span", "", o.title));
    }
    box.append(row);
  });
  const foot = el("div", "poll-foot", poll.summary);
  if (open) {
    const b = el("button", "primary small", w("poll_vote"));
    b.type = "button";
    b.onclick = async () => {
      if (!picked.size) return;
      b.disabled = true;
      b.textContent = w("poll_sending");
      try { redraw(await api("/api/vote", { id: p.sid, choices: [...picked] })); toast(w("poll_voted")); }
      catch (e) { toast(e.message); b.disabled = false; b.textContent = w("poll_vote"); }
    };
    // the results before voting (the windows' "Results"): the same poll, as bars
    const look = el("button", "tool small", w("poll_results"));
    look.type = "button";
    look.onclick = () => box.replaceWith(renderPoll(p, true));
    foot.prepend(b, " ", look, " ");
  }
  if (!poll.expired) {  // fresh counts from the server
    const again = el("a", "", w("poll_refresh"));
    again.href = "#";
    again.onclick = async (e) => {
      e.preventDefault();
      try { redraw(await api("/api/poll_refresh", { id: p.sid })); }
      catch (err) { toast(err.message); }
    };
    foot.append(" · ", again);
  }
  box.append(foot);
  return box;
}

function renderCard(c) {
  const a = link("", c.url, "card");
  if (c.image) {
    const img = el("img");
    img.src = c.image;
    img.alt = "";
    img.loading = "lazy";
    img.referrerPolicy = "no-referrer";
    img.onerror = () => img.remove();
    a.append(img);
  }
  const t = el("div", "card-text");
  if (c.provider) t.append(el("div", "card-provider", c.provider));
  t.append(el("div", "card-title", c.title || c.url));
  if (c.description) t.append(el("div", "card-desc", c.description));
  a.append(t);
  return a;
}

// a person's name, its :emoji: as pictures (the server's name_html: escaped there, the
// pictures through /pic) — they stood as :code: on the page (29.10)
function nameEl(tag, cls, acc) {
  const e = el(tag, cls);
  if (acc.name_html) e.innerHTML = acc.name_html;
  else e.textContent = acc.name || acc.handle;
  return e;
}

function renderQuote(q, inner) {
  const box = el("div", "quote");
  if (q.note) { box.append(el("span", "muted", "❝ " + q.note)); return box; }
  const head = el("div", "quote-head");
  head.append(avatar(q.account, "ava small"), nameEl("b", "", q.account),
              el("span", "acct", " @" + q.account.handle), el("span", "time", " · " + when(q.created)));
  box.append(head, el("div", "", q.text));
  // it quotes too: a line, as Mastodon's page (common/cardtext.inner_quote_bit)
  if (inner) box.append(bitEl(inner, "quote-line"));
  if (q.id) box.onclick = (e) => { if (!e.target.closest("a")) openThread(q.id); };
  return box;
}

function renderActions(p, inThread) {
  const row = el("div", "acts");
  // card.actions: "icons" — the glyph, "text" — the word, "both" — the two (the windows'
  // switch; the page drew glyphs whatever it said, 21.11). The word is the tip always.
  const style = (state.me && state.me.actions) || "both";
  const counts = !state.me || state.me.post_counts !== false;  // ui.post_counts
  const n = (x) => (x && counts ? " " + x : "");
  const btn = (glyph, title, on, fn, count) => {
    const label = style === "icons" ? glyph : style === "text" ? title : glyph + " " + title;
    const b = el("button", on ? "on" : "", label + n(count));
    b.type = "button";
    b.title = title;
    b.onclick = fn;
    row.append(b);
    return b;
  };
  if (p.chars) {  // card.char_count: the core's words, on the left before Reply
    const c = el("span", "chars", p.chars);
    c.title = w("char_count_tip");
    row.append(c);
  }
  // which buttons, in which order: the core's word (p.buttons — common/actions.
  // button_words: the lane's own `buttons`, else by what the post is); how each looks
  // now (liked, boosted, the counts) is the post's own state, fresh after an action
  const draw = {
    reply: () => btn("↩", w("reply"), false, () => compose(p)),
    like: () => btn(p.mine.liked ? "★" : "☆", p.mine.liked ? w("faved") : w("fav"),
                    p.mine.liked, () => act("like", p), p.counts.likes),
    // Friendica's 👎: the core says where (can_dislike), the word is in p.buttons
    dislike: () => btn("👎", p.disliked ? w("disliked") : w("dislike"), p.disliked,
                       () => act(p.disliked ? "undislike" : "dislike", p), p.dislikes),
    boost: () => btn("♻", p.mine.shared ? w("boosted") : w("boost"), p.mine.shared,
                     () => act("share", p), p.counts.shares),
    bookmark: () => btn("🔖", p.mine.bookmarked ? w("unbookmark") : w("bookmark"),
                        p.mine.bookmarked, () => act("bookmark", p)),
    // the whole thread's comments when known (common/actions.thread_count)
    thread: () => { if (!inThread) btn("⤷", w("thread"), false,
                                       () => openThread(p.sid, p.open_at), p.counts.thread); },
    read: () => { if (p.unread) btn("✓", w("mark_one_read"), false,
                                    () => linkAct("fedtail:readone/" + p.sid, p)); },
    open: () => { if (p.url) btn("↗", w("open_browser"), false,
                                 () => window.open(p.url, "_blank", "noopener")); },
  };
  for (const word of p.buttons || []) if (draw[word]) draw[word]();
  // ui.post_buttons lists "more": the ⋯; off, a right click on the card opens the menu
  if (!state.me || state.me.post_more !== false) {
    const more = btn("⋯", w("web_more"), false, null);
    more.onclick = (e) => { e.stopPropagation(); postMenu(p, more); };
  }
  return row.childElementCount ? row : null;
}

function redraw(p) {  // a post came back changed: every card of it, here and in the side
  const fresh = { mine: p.mine, counts: p.counts, poll: p.poll, dislikes: p.dislikes,
                  disliked: p.disliked, buttons: p.buttons };
  state.posts = state.posts.map((x) => (x.sid === p.sid ? Object.assign({}, x, fresh) : x));
  for (const card of document.querySelectorAll(".post")) {
    const old = card._post;
    if (!old || old.sid !== p.sid) continue;
    const next = renderPost(Object.assign({}, old, fresh), card._inThread);
    next.className = card.className;
    card.replaceWith(next);
  }
}

// ---- menus: a post's ⋯ and the window's ≡ (one at a time; items [label, fn] or "-") ----
function popup(anchor, items, host) {
  const pop = $("#pop");
  (host || document.body).append(pop);  // a modal dialog's own menu stands inside it
  pop.textContent = "";
  for (const it of items) {
    if (it === "-") { pop.append(el("hr")); continue; }
    const b = el("button", "", it[0]);
    b.type = "button";
    b.setAttribute("role", "menuitem");
    if (it[2]) b.title = it[2];
    if (it[3]) b.id = it[3];  // a tooltip, as the windows' menus have
    b.onclick = () => { closePopup(); it[1](); };
    pop.append(b);
  }
  pop.hidden = false;
  const r = anchor.getBoundingClientRect();
  const pw = pop.offsetWidth, ph = pop.offsetHeight;
  pop.style.left = Math.max(4, Math.min(r.right - pw, innerWidth - pw - 4)) + "px";
  pop.style.top = (r.bottom + ph + 4 < innerHeight ? r.bottom + 4
    : Math.max(4, r.top - ph - 4)) + "px";
  const first = pop.querySelector("button");
  if (first) first.focus();
}

function closePopup() { $("#pop").hidden = true; }

// one item of a post's menu, or a tool over it (common/actions.Item as the server says it)
function itemAct(it, p) {
  if (it.kind === "open") return () => window.open(it.url, "_blank", "noopener");
  if (it.kind === "copy") return () => copyText(it.text);
  if (it.kind === "quote_reply") return () => quoteReply(p);
  if (it.kind === "link" && p) {
    // what a lane's `buttons` took off the row: done as the row's own buttons do it
    const m = /^fedtail:(reply|fav|boost|thread)\//.exec(it.url);
    if (m) return { reply: () => compose(p), fav: () => act("like", p),
                    boost: () => act("share", p),
                    thread: () => openThread(p.sid, p.open_at) }[m[1]];
  }
  if (it.kind === "link") return () => linkAct(it.url, p);
  if (it.page) return () => openThing(it.page);
  return null;
}

function menuInfo(p) {
  const hover = state.me.hover_tools ? "&hover=1" : "";
  // Author ▸, Thread ▸, More ▸ (ui.menu_groups): the page draws submenus
  // row: the buttons under this card — what its lane took off them is in the menu
  return api("/api/post_menu?id=" + encodeURIComponent(p.sid) + hover + "&nested=1" +
             "&row=" + encodeURIComponent((p.buttons || []).join(",")));
}

// a post's menu lines as popup() takes them; a submenu — the same popup with its lines
// and "‹" back to where it came from
function menuLines(list, p, anchor, back) {
  const items = [];
  if (back) items.push(["‹ " + w("tui_back"), back]);
  for (const it of list) {
    if (it.kind === "separator") items.push("-");
    else if (it.kind === "submenu") {
      const again = () => popup(anchor, menuLines(list, p, anchor, back));
      items.push([it.label + " ›", () => popup(anchor, menuLines(it.items || [], p, anchor, again))]);
    } else if (it.kind === "quote_reply") items.push(["❝ " + it.label, itemAct(it, p)]);
    // all accounts in one: ★ ♻ ↩ as another of them — one item a choice
    else if (it.kind === "act_as") for (const c of it.choices || []) items.push([c.label, () => actAs(p, c)]);
    else if (it.page) items.push([it.label + " …", itemAct(it, p)]);
    else if (itemAct(it, p)) items.push([it.label, itemAct(it, p)]);
  }
  return items;
}

// the tools over a post (ui.hover_tools): open, copy the link, translate, quote, follow or
// mute the thread, read up to here, edit and delete mine — out of its ⋯ menu here
async function fillTools(p, box) {
  let info;
  try { info = await menuInfo(p); } catch (e) { return; }
  box.textContent = "";
  for (const t of info.tools || []) {
    const go = itemAct(t, p);
    if (!go) continue;
    const b = el("button", t.on ? "on" : "", t.glyph);
    b.type = "button";
    b.title = t.label;
    b.dataset.tool = t.tool;
    b.setAttribute("aria-label", t.label);
    b.onclick = (e) => { e.stopPropagation(); go(); };
    box.append(b);
  }
}

async function postMenu(p, anchor) {
  let info = { subscribed: false, muted: false, own: p.own };
  try { info = await menuInfo(p); }
  catch (e) { /* the rest of the menu still works */ }
  let items = [];
  if (info.items) {
    // the same items as the Qt and GTK windows' ⋯, in the same order (common/actions)
    items = menuLines(info.items, p, anchor, null);
    items.push("-");
  }
  items.push([w("tui_profile") + " @" + p.account.handle, () => openAccount(p.account.id)]);
  popup(anchor, items);
}

// one of a few answers, and maybe a box to tick (the server's choose(): how long a mute
// lasts…): resolves with {key, ticked}, or null when closed
function chooseDlg(c) {
  return new Promise((resolve) => {
    const d = el("dialog", "choose-dlg");
    const f = el("form");
    f.method = "dialog";
    f.append(el("h3", "", c.title));
    if (c.text) f.append(el("p", "", c.text));
    let tick = null;
    const list = el("div", "choose-options");
    let done = false;
    const finish = (v) => { if (done) return; done = true; d.close(); d.remove(); resolve(v); };
    for (const o of c.options) {
      const b = el("button", "", o.label);
      b.type = "button";
      b.onclick = () => finish({ key: o.key, ticked: !!(tick && tick.checked) });
      list.append(b);
    }
    f.append(list);
    if (c.check) {
      const lab = el("label", "choose-check");
      tick = el("input");
      tick.type = "checkbox";
      lab.append(tick, document.createTextNode(" " + c.check));
      f.append(lab);
    }
    const cancel = el("button", "", w("web_cancel"));
    cancel.type = "button";
    cancel.onclick = () => finish(null);
    f.append(cancel);
    d.append(f);
    d.addEventListener("close", () => finish(null));
    document.body.append(d);
    d.showModal();
    const first = list.querySelector("button");
    if (first) first.focus();
  });
}

// a fedtail: link from the ⋯ menu: the server does it as every window does, and says
// what is left for the page — a question first, a place to open, the editor, a copy
async function linkAct(url, p, confirmed, chosen) {
  let r;
  // the cards shown: "read up to here" is counted on the server, by the one rule
  const shown = state.posts.map((x) => x.id);
  try { r = await api("/api/link", { url, confirmed: !!confirmed, chosen: chosen || null, shown }); }
  catch (e) { toast(e.message); return; }
  if (r.confirm) {
    if (window.confirm(r.confirm)) await linkAct(url, p, true, chosen);
    return;
  }
  if (r.choose) {
    const got = await chooseDlg(r.choose);
    if (got) await linkAct(url, p, confirmed, got);
    return;
  }
  if (r.copy) copyText(r.copy);
  if (r.alias) { const c = cmdInput(); c.value = "#" + r.alias + " "; c.focus(); }
  if (r.open) openThing(r.open);
  if (r.compose) composeFrom(r.compose, p);
  if (r.read) paintRead(r.read);
  if (r.message) toast(r.message);
  if (r.refresh) await reload();
}

// ★ / ♻ / ↩ from another account of this page: the post found on its server
async function actAs(p, c) {
  toast(w("act_as_wait"));
  let r;
  try { r = await api("/api/act_as", { id: p.sid, tag: c.tag, action: c.action }); }
  catch (e) { toast(e.message); return; }
  if (r.compose) composeFrom(r.compose, r.post);
  if (r.message) toast(r.message);
}

function composeFrom(c, p) {  // the editor as the link asked: edit, quote, invite, redraft
  const parent = c.reply_to ? (state.posts.find((x) => x.sid === c.reply_to || x.id === c.reply_to)
                               || (p && p.sid === c.reply_to ? p : null)
                               || c.parent || null) : null;
  // the core has put another draft in the open editor's place (Drafts → Open, "write to")
  const key = c.edit ? "edit:" + c.edit : c.quote ? "quote:" + c.quote
    : c.reply_to ? (c.invite ? "invite:" : "reply:") + c.reply_to : "new";
  if ($("#compose").open && state.draftKey === key && state.sending !== state.turn) setAside();
  if (compose(parent) === false) return;  // the one open stays, as its reader said
  state.edit = c.edit || null;
  state.quote = c.quote || null;
  state.invite = !!c.invite;
  if (c.edit || c.quote) state.shelvable = false;
  if (c.edit) {  // an edit changes words: pictures and who sees it stay (as the windows say)
    $("#compose-title").textContent = w("edit");
    $("#attach").disabled = $("#vis").disabled = $("#poll-toggle").disabled = true;
    $("#attach").title = $("#vis").title = w("edit_media_kept");
    state.editNote = w("edit_media_kept");
    hint("");
    // its pictures stay; their descriptions and focus can change (the windows' editor)
    state.editMedia = (c.media || []).map((m) => ({ id: m.id, alt: m.alt || "", url: m.url,
                                                   kind: m.kind, focus: m.focus || null,
                                                   was: m.alt || "" }));
    drawAttached();
  }
  if (c.quote) {
    $("#compose-title").textContent = w("quote");
    const line = $("#reply-line");
    line.hidden = false;
    line.textContent = "❝ " + (c.quote_of || "");
  }
  // (a draft kept under "new": the core's answer to compose() brings it whole)
  if (c.text !== undefined && !c.draft) $("#text").value = c.text;
  if (c.cw) { $("#cw").value = c.cw; showCw(true); }
  if (c.visibility && !c.draft) setVis(c.visibility === "private" ? "followers" : c.visibility);
  if (c.lang) { $("#lang").value = c.lang; spellLang(); }
  state.opened = editorMark();
  if (c.edit || c.quote || c.invite) ownDraft(c, parent);
  counter();
}

// a correction's, a quote's and a call's own draft (a reply's and a new post's: compose): shown, or — words
// typed sooner than it came — set aside, never written over
function ownDraft(c, parent) {
  const turn = state.turn;
  draftCall("/api/draft_start", { edit: c.edit || "", quote: c.quote || "", invite: !!c.invite,
                            reply_to: c.invite && parent ? parent.sid : "" }).then((st) => {
    if (state.turn !== turn) return;
    state.draftKey = st.key;
    const typed = editorMark() !== state.opened;
    // (the reader's own pick stays; a draft set aside takes its own along)
    if (st.visibility && !c.edit && state.visPicked !== turn && !(typed && st.restored) &&
        (st.restored || state.visUnknown)) setVis(st.visibility, st.visibility_label);
    if (!st.restored) return;
    if (!typed) startFrom(st);
    else draftAside(st.key);
  }).catch(() => {}).then(() => { if (state.turn === turn) keepTyped(); });
}

// the draft kept came when other words were typed already: it goes to Drafts, and nothing
// is saved under its name before that (flushDraft waits)
function draftAside(key) {
  const turn = state.turn;
  return draftCall("/api/draft_aside", { key }).catch((e) => {
    state.asideFailed = turn;  // still there: this editor saves nothing over it
    if (state.turn === turn) state.draftKey = null;
    toast(e.message);
    return null;
  });
}

// the open editor's words to Drafts, under a name of their own: its place is taken
function setAside() {
  if (editorMark() !== state.opened) toDrafts(draftWords());
  state.opened = editorMark();
  clearTimeout(state.draftTimer);
  state.draftTimer = 0;
}

// the calls about drafts, one after another in the order they were made: a save on its way
// was overtaken by the sending, the discarding, the next editor's question
let draftQueue = Promise.resolve();
function draftCall(path, body, unless) {
  const got = draftQueue.then(keepUnsaved).then(() => (unless && unless() ? null : api(path, body)));
  draftQueue = got.catch(() => null);
  return got;
}

// the words of the open editor and whose they are: of — for the core to name their draft,
// where it hasn't yet
function draftWords() {
  return { key: state.draftKey || "", snap: draftSnap(),
           of: { edit: state.edit || "", quote: state.quote || "", invite: !!state.invite,
                 reply_to: state.replyTo ? state.replyTo.sid : "" } };
}

// words whose editor is gone, or its place taken: into Drafts, over nothing → were they kept
function toDrafts(words) {
  return draftCall("/api/draft_aside", words).then(() => true, (e) => {
    toast(e.message);
    tryLater("/api/draft_aside", words);
    return false;
  });
}

// an editor closed, its saves failing one after another: the last one's words go
const late = new Map();  // {state.turn: words}
function keepLate(turn, words) {
  const waits = late.has(turn);
  late.set(turn, words);
  if (waits) return;
  draftQueue.then(() => {
    const last = late.get(turn);
    late.delete(turn);
    toDrafts(last);
  });
}

// what could not be kept (or dropped), its editor closed already: tried again before any
// other call about drafts, and by itself
const unsaved = [], UNSAVED_MS = 10000;
let unsavedTimer = 0;
async function keepUnsaved() {
  while (unsaved.length) {
    try { await api(...unsaved[0]); }
    catch (e) { keepLater(); return; }
    unsaved.shift();
  }
}

function tryLater(path, body) {
  unsaved.push([path, body]);
  keepLater();
}

function keepLater() {
  clearTimeout(unsavedTimer);
  unsavedTimer = setTimeout(() => { draftQueue = draftQueue.then(keepUnsaved); }, UNSAVED_MS);
}

// typed before the core said the draft's name: nobody's timer waits to keep it yet
function keepTyped() {
  if (state.draftKey && editorMark() !== state.opened) saveDraftSoon();
}

// what the reader made of the editor: compared with how it was opened (state.opened)
function editorMark() {
  return JSON.stringify([$("#text").value, $("#cw").hidden ? "" : $("#cw").value,
    $("#post-title").hidden ? "" : $("#post-title").value,
    state.poll && !state.media.length ? state.poll.options : null,
    state.media.map((m) => [m.token, m.alt, m.focus || null, m.cover ? m.cover.token : null]),
    (state.editMedia || []).map((m) => [m.alt, m.focus || null])]);
}

// is there anything in it to lose: more than the names a reply starts with
function editorHolds() {
  return !!($("#text").value.replace(/^(\s*@\S+)+/, "").trim() ||
    (!$("#cw").hidden && $("#cw").value.trim()) || (!$("#post-title").hidden && $("#post-title").value.trim()) ||
    state.media.length || (state.editMedia || []).length ||
    (state.poll && state.poll.options.some((o) => String(o).trim())));
}

function paintRead(ids) {  // marked read on the server ("read up to here"): shown so
  const done = new Set(ids);
  for (const x of state.posts) {
    if (!x.unread || !(done.has(x.id) || done.has(x.sid))) continue;
    x.unread = false;
    const card = document.querySelector(`.post[data-id="${CSS.escape(x.id)}"]`);
    if (card) unmark(card);
  }
  countUnread();
}

async function threadAct(action, p) {
  try { toast((await api("/api/thread_act", { action, id: p.sid })).message); await reload(); }
  catch (e) { toast(e.message); }
}

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); toast(w("web_copied")); }
  catch (e) { window.prompt("", text); }  // no clipboard over plain http (the LAN): by hand
}

// ≡: a window over the page, as the windows' menu — the everyday things on top, the rest
// in groups (their submenus: lanes and lists, for the tender, whom to read, the account
// and the server, the look, debugging, help), a group's items beside it
const MENU_GROUPS = [
  ["web_menu_lanes", ["search", "lists", "tags", "scheduled", "drafts", "slow", "stats"]],
  ["tender_menu", ["silence", "filtered"]],
  ["menu_people", ["trends", "suggestions", "directory", "collections", "remote"]],
  ["accounts", ["accounts", "sync", "backup", "profile_edit", "server", "probe", "announcements", "merge"]],
  ["web_menu_look", ["settings", "theme", "notify", "push"]],
  ["debug_menu", ["report", "log", "federation", "notify_test", "sound_test", "issue"]],
  ["help_title", ["help", "news", "keys", "about"]],
];

function menuItems() {  // every item of the menu by its key: [label, do, tip]
  const items = {};
  for (const x of state.me.places || [])
    items[x.name] = [x.title.endsWith("…") ? x.title : x.title + " …", () => openPlace(x.name)];
  items.help = [w("help_title"), () => openPlace("help")];
  items.news = [w("help_news"), () => openPlace("news")];
  items.about = [w("about"), () => openPlace("about")];
  items.keys = [w("web_keys"), () => info(w("web_keys_text"))];
  items.theme = [w("try_theme") + " …", tryTheme, w("try_theme_tip")];
  if (canNotify() && Notification.permission !== "granted") items.notify = [w("web_notify"), askNotify];
  items.push = [w("web_push"), pushToggle, w("web_push_tip")];
  items.notify_test = [w("debug_notify"), testNotify];
  // the windows' two: the full snapshot (the server packs it, the browser saves it) and
  // the theme's sound played now, whatever is in front
  // the lists copied into a folder of the machine fedtail runs on; asked until it is done
  items.backup = [w("backup_menu") + " …", async () => {
    try {
      let r = await api("/api/backup", {});
      toast(r.message);
      while (!r.done) {
        await new Promise((ok) => setTimeout(ok, 2000));
        r = await api("/api/backup", { poll: true });
      }
      toast(r.message);
    } catch (e) { toast(e.message); }
  }, w("backup_menu_tip")];
  items.report = [w("debug_report"), () => {
    const a = el("a");
    a.href = "/api/bug_report";
    a.download = "";
    document.body.append(a);
    a.click();
    a.remove();
    toast(w("debug_report_done", { path: w("web_downloads") }));
  }];
  items.sound_test = [w("debug_sound"), async () => {
    try {
      const r = await api("/api/sound_test", {});
      if (r.sound) {
        if (r.sound.kind === "bell") beep();
        else new Audio("/sound/" + encodeURIComponent(r.sound.event)).play().catch(() => {});
      }
      toast(r.message);
    } catch (e) { toast(e.message); }
  }];
  if (!state.me.merge_pinned)  // ui.merge in the config decides then (as Qt greys it)
    items.merge = [(state.me.merged ? "☑ " : "☐ ") + w("accounts_merge"), toggleMerge,
                   w("accounts_merge_tip")];
  return items;
}

function mainMenu() {
  const win = $("#menuwin");
  if (!win.hidden) { closeMenu(); return; }
  closePopup();
  const items = menuItems();
  const used = new Set();
  const groups = [];
  for (const [key, names] of MENU_GROUPS) {
    const got = names.filter((n) => items[n]).map((n) => { used.add(n); return items[n]; });
    if (got.length) groups.push([w(key), got]);
  }
  // a place the server's menu has and no group names: in the first group, never lost
  const rest = Object.keys(items).filter((n) => !used.has(n)).map((n) => items[n]);
  if (rest.length && groups.length) groups[0][1].push(...rest);
  const quick = $("#menu-quick"), side = $("#menu-groups"), list = $("#menu-items");
  quick.textContent = side.textContent = list.textContent = "";
  for (const [label, fn, tip] of [
    ["✎ " + w("write"), () => compose(null)],
    [w("my_profile"), () => state.me.me && openAccount(state.me.me.id)],
    [w("refresh"), refresh], [w("web_mark_read"), markAllRead],
    ["❯ " + w("columns"), () => setColumns(!cols.on), w("columns_tip")]]) {
    if (label.startsWith("❯") && (narrow() || $("#cols-btn").hidden)) continue;
    quick.append(menuButton(label, fn, tip));
  }
  const show = (i) => {
    list.textContent = "";
    for (const [label, fn, tip] of groups[i][1]) list.append(menuButton(label, fn, tip));
    for (const [j, b] of [...side.children].entries()) b.classList.toggle("on", j === i);
  };
  groups.forEach(([title], i) => {
    const b = el("button", "group", title + " ›");
    b.type = "button";
    b.setAttribute("aria-haspopup", "menu");
    b.onclick = () => { show(i); const f = list.querySelector("button"); if (f) f.focus(); };
    b.onmouseenter = () => show(i);
    b.onfocus = () => show(i);
    side.append(b);
  });
  show(0);
  $("#menuwin-title").textContent = w("web_menu");
  win.hidden = false;
  const first = quick.querySelector("button") || side.querySelector("button");
  if (first) first.focus();
}

function menuButton(label, fn, tip) {
  const b = el("button", "", label);
  b.type = "button";
  b.setAttribute("role", "menuitem");
  if (tip) b.title = tip;
  b.onclick = () => { closeMenu(); fn(); };
  return b;
}

function closeMenu() { $("#menuwin").hidden = true; }

function menuKeys(e) {  // ↑ ↓ within a column of the menu, → into a group, ← back out
  const at = document.activeElement;
  const box = at && at.closest("#menu-quick, #menu-groups, #menu-items");
  if (!box) return;
  const btns = [...box.querySelectorAll("button")], i = btns.indexOf(at);
  let to = null;
  if (e.key === "ArrowDown") to = btns[(i + 1) % btns.length];
  else if (e.key === "ArrowUp") to = btns[(i - 1 + btns.length) % btns.length];
  else if (e.key === "ArrowRight" && box.id === "menu-groups") to = $("#menu-items button");
  else if (e.key === "ArrowLeft" && box.id === "menu-items") to = $("#menu-groups button.on");
  else if (e.key === "ArrowDown" || e.key === "Tab") return;
  if (to) { e.preventDefault(); to.focus(); }
}

// ≡ → Try a theme: the windows' themes (their colours and font), for this run of
// fedtail; appearance.theme in the config is what the next start brings
async function tryTheme() {
  let t;
  try { t = await api("/api/themes"); } catch (e) { toast(e.message); return; }
  // the themes, then the windows' two items: a theme out as a file, and in from one
  const got = await chooseDlg({ title: t.title, text: t.tip,
                                options: t.themes.map((x) => ({ key: x.name,
                                  label: (x.on ? "● " : "") + x.label }))
                                  .concat([{ key: "\u0000save", label: t.save },
                                           { key: "\u0000add", label: t.add }]) });
  if (!got || got.key === t.current) return;
  if (got.key === "\u0000save") { themeToFile(); return; }
  if (got.key === "\u0000add") { themeFromFile(); return; }
  try {
    const r = await api("/api/theme", { name: got.key });
    const link = $("#theme-css");
    if (link) link.href = "/theme.css?v=" + encodeURIComponent(got.key) + "." + Date.now();
    toast(r.message);
  } catch (e) { toast(e.message); }
}

function themeToFile() {  // the server packs it; the browser saves it where it does
  const a = el("a");
  a.href = "/api/theme_file";
  a.download = "";
  document.body.append(a);
  a.click();
  a.remove();
}

function themeFromFile() {  // a zip picked here, sent, unpacked there (themepack.add)
  const inp = el("input");
  inp.type = "file";
  inp.accept = ".zip,application/zip";
  inp.onchange = async () => {
    const file = inp.files && inp.files[0];
    if (!file) return;
    const send = async (replace) => {
      const r = await fetch("/api/theme_add", { method: "POST", body: file, headers: {
        "X-Fedtail": "1", "X-Replace": replace ? "1" : "0",
        "Content-Type": "application/octet-stream" } });
      const got = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(got.error || String(r.status));
      return got;
    };
    try {
      let got = await send(false);
      if (got.ask) {  // one of the same name is there: asked first
        if (!window.confirm(got.ask)) return;
        got = await send(true);
      }
      toast(got.error || got.message);
    } catch (e) { toast(e.message); }
  };
  inp.click();
}

async function textFile(p, i, m) {  // a text file attached: its words over the page
  info(w("image_loading"), [[w("web_original") + " ↗", m.url]], "file");
  let r;
  try { r = await api("/api/text_file?id=" + encodeURIComponent(p.sid) + "&i=" + i); }
  catch (err) { r = { error: err.message }; }
  $("#info-text").textContent = r.error || r.text;
}

function cmdInput() {  // the command line, shown (window.command_line off hides it)
  $("#cmdline").hidden = false;
  return $("#cmd");
}

function info(text, links, kind) {
  $("#info").className = kind || "";
  $("#info-text").textContent = text;
  const box = $("#info-links");
  box.textContent = "";
  for (const [label, url] of links || []) box.append(link(label, url));
  $("#info").showModal();
}

// ---- quoting: answer a post piece by piece ------------------------------------------------
const LEADING_MENTIONS = /^(?:@[\w.-]+(?:@[\w.-]+)?[\s,]*)+/u;

function quoteLines(text, whole) {  // the same as fedtail/model/text.py quote_lines
  const prefix = state.me.quote_prefix || "> ";
  text = (text || "").replace(/\r\n/g, "\n").trim();
  if (whole) text = text.replace(LEADING_MENTIONS, "").trim();
  if (!text) return "";
  const bare = prefix.trimEnd();
  return text.split("\n").map((l) => (l.trim() ? prefix + l : bare)).join("\n") + "\n\n";
}

function joinQuote(before) {  // fedtail/model/text.py join_quote
  const t = before.trim();
  if (!t) return "";
  if (!t.includes("\n") && (t + " ").replace(LEADING_MENTIONS, "") === "")
    return before.endsWith("\n") ? "" : "\n";
  const tail = before.length - before.replace(/\n+$/, "").length;
  return "\n".repeat(Math.max(0, 2 - tail));
}

function plainOf(p) {  // the post's text as the reader sees it
  // an inert document: nothing in it loads or runs, and it never joins the page
  const box = new DOMParser().parseFromString(p.html, "text/html").body;
  for (const br of box.querySelectorAll("br")) br.replaceWith("\n");
  for (const para of box.querySelectorAll("p")) para.append("\n\n");
  return box.textContent.replace(/\n{3,}/g, "\n\n").trim();
}

// put a quote into the reply at its cursor, the cursor after it
function insertQuote(text, whole) {
  const q = quoteLines(text, whole);
  if (!q) return;
  const t = $("#text");
  const at = t.selectionStart, end = t.selectionEnd;
  const before = t.value.slice(0, at);
  const ins = joinQuote(before) + q;
  t.value = before + ins + t.value.slice(end);
  t.focus();
  t.selectionStart = t.selectionEnd = at + ins.length;
  counter();
}

function quoteReply(p) {  // ⋯ → reply with quote: the whole post, or into the open reply
  if (!($("#compose").open && state.replyTo && state.replyTo.sid === p.sid) &&
      compose(p) === false) return;
  const t = $("#text");
  t.selectionStart = t.selectionEnd = t.value.length;
  insertQuote(plainOf(p), true);
}

// ---- lanes ------------------------------------------------------------------------------
async function loadSlow() {  // slow mode: when the next batch comes, by the title
  try {
    const s = $("#slow"), got = await api("/api/slow");
    s.textContent = got.text || "";
    s.hidden = !got.text;
  } catch (e) { /* an old server: no slow mode */ }
}

// The tab's title with the unread number in front — "(3) Home — FedTail" — and the same
// number on the installed page's icon: what the windows put on the tray and the taskbar
// (window.icon_count chooses the lanes; the server says which count).
const titled = { text: "FedTail", n: 0 };
function setTitle(text) {
  if (text !== undefined) titled.text = text;
  document.title = (titled.n ? "(" + titled.n + ") " : "") + titled.text;
  if (navigator.setAppBadge) {
    (titled.n ? navigator.setAppBadge(titled.n) : navigator.clearAppBadge()).catch(() => {});
  }
}

async function loadLanes() {
  loadSlow();
  const lanes = await api("/api/lanes");
  state.lanes = lanes;
  titled.n = lanes.reduce((sum, l) => sum + (l.counted ? l.unread || 0 : 0), 0);
  setTitle();
  const nav = $("#lanes");
  nav.textContent = "";
  let head = null;  // the section the lanes below belong to: its heading folds them
  for (const l of lanes) {
    if (l.group) {  // a section heading, as the windows': a click folds or unfolds it
      head = el("button", "group" + (l.folded ? " folded" : ""), (l.folded ? "▸ " : "▾ ") + l.group);
      head.type = "button";
      head.title = w("group_fold_tip");
      head.dataset.section = l.section || "";
      head._n = 0;
      const section = l.section;
      head.onclick = async () => {
        try { await api("/api/fold", { group: section }); } catch (e) { toast(e.message); }
        loadLanes();
      };
      nav.append(head);
    }
    const a = el("a", l.name === state.lane ? "on" : "");
    a.href = "#" + encodeURIComponent(l.name);
    a.dataset.lane = l.name;
    if (l.tip) a.title = l.tip;
    a.append(el("span", "lt", l.title));
    if (l.unread && sideOn("counts")) {
      const n = el("span", "n " + (l.badge || "normal"), String(l.unread));
      // "of them new": what the last update brought — a smaller "+56", the words on hover
      if (l.fresh) {
        n.append(el("small", "fresh", "+" + l.fresh));
        n.title = l.fresh_words;
      }
      a.append(n);
    }
    a.onclick = (e) => { e.preventDefault(); closeNav(); goLane(l.name); };
    // a folded section: its lanes hidden, their new posts a number on the heading
    // (the lane on screen stays, as the windows keep it)
    if (l.folded && l.name !== state.lane) {
      a.hidden = true;
      if (head) head._n += l.unread || 0;
    }
    nav.append(a);
  }
  for (const h of nav.querySelectorAll("button.group.folded"))
    if (h._n && sideOn("counts")) h.append(el("span", "n", String(h._n)));
  if (!state.lane && $("#posts .curtain")) showCurtain();  // what piles up, as it comes
  return lanes;
}

function laneBar(data) {  // the lane's choices, as the windows' header has them
  const bar = $("#lanebar");
  bar.textContent = "";
  const seg = (items, pick) => {
    const box = el("span", "seg");
    for (const [label, tip, on, fn] of items) {
      const b = el("button", on ? "on" : "", label);
      b.type = "button";
      b.title = tip || "";
      b.onclick = fn;
      box.append(b);
    }
    bar.append(box);
  };
  const set = async (body) => {
    await api("/api/lane_set", Object.assign({ name: data.name }, body)).catch((e) => toast(e.message));
    selectLane(data.name, false);
  };
  if (data.filters && data.filters.length)
    seg(data.filters.map(([f, label, tip]) => [label, tip, f === data.filter, () => set({ filter: f })]));
  const c = data.conversations;
  if (c && c.offered)
    seg([[c.words[0], c.tips[0], !c.on, () => set({ conversations: false })],
         [c.words[1], c.tips[1], c.on, () => set({ conversations: true })]]);
  const m = data.media;
  if (m) {
    const b = el("button", "tool" + (m.active ? " on" : ""), "▾ " + m.label);
    b.type = "button";
    b.title = m.tip;
    b.onclick = (e) => {
      e.stopPropagation();
      popup(b, m.kinds.map(([k, label, on]) => [(on ? "☑ " : "☐ ") + label,
                                                () => set({ media: k, on: !on })])
                 .concat(["-", [m.all, () => set({ media: "reset" })]]));
    };
    bar.append(b);
  }
  if (!toolOn("to_new")) { /* ui.lane_tools: no "to new" */ }
  else if (data.posts.some((x) => x.unread)) {
    const b = el("button", "tool", "↓ " + w("to_new"));
    b.type = "button";
    b.title = w("to_new_tip");
    b.onclick = () => setCursor(state.posts.findIndex((x) => x.unread), false, "start");
    bar.append(b);
  } else if (data.posts.length) {  // nothing new: the same button takes you to the freshest
    const b = el("button", "tool", "⤓");
    b.type = "button";
    b.title = w("to_end_tip");
    b.onclick = () => setCursor(state.me.order === "newest_first" ? 0 : state.posts.length - 1);
    bar.append(b);
  }
  if (data.clear) {  // a lane of events only: every notification gone, the server's too
    const b = el("button", "tool", data.clear.label);
    b.type = "button";
    b.title = data.clear.tip;
    b.onclick = () => laneClear(data.name);
    bar.append(b);
  }
  if (data.info && toolOn("info")) bar.append(el("span", "muted", data.info));
  bar.hidden = !bar.childElementCount;
}

async function laneClear(name, confirmed) {
  let r;
  try { r = await api("/api/lane_clear", { name, confirmed: !!confirmed }); }
  catch (e) { toast(e.message); return; }
  if (r.confirm) { if (window.confirm(r.confirm)) await laneClear(name, true); return; }
  await reload();
}

async function selectLane(name, keep) {
  const changed = state.lane !== name;
  const was = state.lane;
  // another lane: the find bar goes — unless it is looking in every lane, which leads here
  if (changed && $("#find") && !$("#find").hidden && !finder.hits) closeFind();
  state.lane = name;
  if (location.hash.slice(1) !== encodeURIComponent(name))
    history.replaceState(null, "", "#" + encodeURIComponent(name));
  for (const a of document.querySelectorAll("#lanes a"))
    a.classList.toggle("on", a.dataset.lane === name);
  let data;
  try {
    data = await api("/api/lane?name=" + encodeURIComponent(name) + (keep ? "&keep=1" : ""));
    if (changed) api("/api/active", { name: data.name }).catch(() => {});  // a POST: GET only reads
  } catch (e) {
    toast(w("web_load_error", { err: e.message }));
    // it didn't come: the lane on screen is still the one before — the keys, "older"
    // and the find went on to work on the lane named here, under the other's posts
    if (changed && state.lane === name && was) {
      state.lane = was;
      history.replaceState(null, "", "#" + encodeURIComponent(was));
      for (const a of document.querySelectorAll("#lanes a"))
        a.classList.toggle("on", a.dataset.lane === was);
    }
    return;
  }
  if (state.lane !== name) return;  // another lane was picked meanwhile
  const newestFirst = state.me.order === "newest_first";
  if (newestFirst) data.posts.reverse();
  const box = $("#posts");
  const holders = keep ? placeHolders() : [];
  const cursorId = keep && state.posts[state.cursor] ? state.posts[state.cursor].id : null;
  state.posts = data.posts;
  state.older = data.older;
  $("#title").textContent = data.title;
  setTitle(data.title + " — FedTail");
  box.textContent = "";
  const more = olderButton();
  if (data.waiting) box.append(loadingBox(w("loading")));  // a browse lane: its server asked
  else if (!data.posts.length && !(data.events || []).length) box.append(emptyBox(w("web_empty")));
  if (more && !newestFirst) box.append(more);
  box.append(...laneRows(data, newestFirst));
  if (more && newestFirst) box.append(more);
  laneBar(data);
  if (data.empty_browse && !data.posts.length) box.textContent = w("browse_empty");
  countUnread();
  watchRead(box);
  // the row on top held, or — gone (a follow request answered) — its nearest neighbour
  // that stays: the lane jumped to where reading starts (02.11)
  let again = null, oldTop = 0;
  for (const h of holders) {
    again = box.querySelector(`[data-id="${CSS.escape(h.id)}"]`);
    if (again) { oldTop = h.top; break; }
  }
  if (data.jump && data.posts.length) {  // feed.on_new = "jump_to_newest": the core's word
    setCursor(newestFirst ? 0 : data.posts.length - 1, false, "start");
  } else if (again) {
    box.scrollTop += again.getBoundingClientRect().top - oldTop;
    const ci = state.posts.findIndex((x) => x.id === cursorId);
    if (ci >= 0) markCursor(ci);
  } else if (!data.posts.length) {  // events only: the core's start row, else the newest end
    const first = data.start && box.querySelector(`.event[data-id="${CSS.escape(data.start)}"]`);
    if (first) first.scrollIntoView({ block: data.start_where === "bottom" ? "end" : "start" });
    else box.scrollTop = newestFirst ? 0 : box.scrollHeight;
  } else if (data.start && data.start.startsWith("event:") &&
             box.querySelector(`.event[data-id="${CSS.escape(data.start)}"]`)) {
    // the core's start is an event row among the posts
    box.querySelector(`.event[data-id="${CSS.escape(data.start)}"]`)
      .scrollIntoView({ block: data.start_where === "bottom" ? "end" : "start" });
  } else {  // where reading starts: the core's (LaneModel.start), else the newest end
    const at = data.start ? data.posts.findIndex((p) => p.id === data.start) : -1;
    state.startWhere = data.start_where;  // its card on top or at the bottom
    setCursor(at >= 0 ? at : (newestFirst ? 0 : data.posts.length - 1), false, "start");
  }
  // read.mark_read = "on_open": the core says what is read as the lane opens (the marks
  // stay on screen till next time)
  const ids = keep ? [] : data.read_on_open || [];
  if (ids.length) api("/api/read", { ids }).catch(() => {});
}

// a lane's rows in the order they stand: its posts and, among them, the events it takes
// (likes, follows, follow requests… — any lane of rules; a lane of events only has nothing
// else), each event before the post it came before (none: after the last); "new below"
// before the row it was fixed at — a post or an event. data.posts come oldest first.
function laneRows(data, newestFirst) {
  const eventsBefore = new Map();
  for (const ev of data.events || []) {
    const k = ev.before || "";
    if (!eventsBefore.has(k)) eventsBefore.set(k, []);
    eventsBefore.get(k).push(ev);
  }
  const rows = [];
  const put = (node, key) => {
    if (data.divider && data.divider.before === key)  // "new below", where reading stood
      rows.push(el("div", "divider", data.divider.text));
    rows.push(node);
  };
  const events = (k) => { for (const ev of eventsBefore.get(k) || []) put(renderEvent(ev), ev.key); };
  for (const p of data.posts) {
    events(p.id);
    put(renderPost(p, false), p.id);
  }
  events("");
  return newestFirst ? rows.reverse() : rows;
}

// an event's row (common/activity.EventParts — the windows' row, the phone's): who, what,
// when, the post it is about, × and a request's yes / no. Every action is a fedtail: link:
// a name, the post — the page opens them as any link; × and the answers — /api/link, the
// windows' way. Unread until seen on screen, as a post; its key ("event:<id>") goes to
// /api/read with the posts' ids.
function renderEvent(ev) {
  const x = ev.event;
  const row = el("article", "event" + (x.unread ? " unread" : ""));
  row.dataset.id = ev.key;
  row.dataset.kind = x.kind;
  const top = el("div", "ev-top");
  const who = el("span", "ev-who");
  if (x.notice) who.append(el("b", "", "⚠ " + x.notice));  // the server's own: no one did it
  else {
    x.people.forEach(([name, url], i) => {
      if (i) who.append(", ");
      const a = el("a", "ev-name");
      const html = (x.people_html || [])[i];
      if (html) a.innerHTML = html;  // escaped by the server, the emoji through /pic
      else a.textContent = name;
      a.href = url;
      who.append(a);
    });
    if (x.more) who.append(" " + x.more);
  }
  who.append(el("span", "muted", " — " + x.what + (x.when ? " · " + x.when : "")));
  if (x.tip) who.title = x.tip;
  const hide = el("button", "tool ev-hide", "×");
  hide.type = "button";
  hide.title = x.hide_tip;
  hide.onclick = () => linkAct(x.hide, null);
  top.append(who, hide);
  row.append(top);
  for (const pair of x.answers) {  // waiting for my yes: answered right here
    const line = el("div", "ev-answers");
    pair.forEach((url, i) => {
      const [words, tip] = x.answer_words[i] || ["", ""];
      const b = el("button", i === 0 ? "primary small" : "tool", words);
      b.type = "button";
      b.title = tip;
      b.onclick = () => linkAct(url, null);
      line.append(b);
    });
    row.append(line);
  }
  if (x.post) {
    const a = el("a", "ev-post", x.post);
    a.href = x.post_link;
    row.append(a);
  }
  return row;
}

function olderButton() {
  if (!state.older) return null;
  const shown = toolOn("older");
  if (!shown && !state.me.older_ahead) return null;  // no button, nothing to load by
  // the windows' words: "▼ earlier" at the end when newest first, "▲ earlier" on top
  const words = w(state.me.order === "newest_first" ? "older_down" : "older_up");
  const b = el("button", "older", words);
  b.type = "button";
  if (!shown) {  // ui.lane_tools without "older": not drawn, still in the observer's reach
    b.tabIndex = -1;
    b.setAttribute("aria-hidden", "true");
    b.style.cssText = "visibility:hidden;height:1px;padding:0;margin:0;border:0";
  }
  const fetch = async (ahead) => {
    b.disabled = true;
    try {
      const r = await api("/api/older", { name: state.lane, ahead });
      // the core didn't ask (one at a time, or the last page was empty): the button's
      // words back — it stayed "loading…" for good, and nothing older came (29.10)
      if (ahead && !r.asked) { b.disabled = false; b.textContent = words; return; }
      if (!r.n) { b.textContent = w("no_older"); return; }
      await selectLane(state.lane, true);
    } catch (e) { toast(e.message); b.disabled = false; b.textContent = words; }
  };
  b.onclick = () => fetch(false);
  // reading.older_ahead: the button a screen away — the core fetches a page itself
  // (core.older_ahead: one at a time, none after an empty page)
  if (state.me.older_ahead && "IntersectionObserver" in window) {
    const seen = new IntersectionObserver((got) => {
      if (got.some((x) => x.isIntersecting) && !b.disabled) {
        b.textContent = w("loading");
        fetch(true);
      }
    }, { rootMargin: "100% 0px" });
    seen.observe(b);
  }
  return b;
}

// ---- columns: lanes side by side (window.layout = "columns", ❯ — as the windows') ------------
// The lane in focus is the page's own (#main: its bar, keys, Ctrl+F, the command line);
// the others are columns beside it, each with its cards, its count and its read marks.
// A click in a column brings it into focus; a lane picked on the left that isn't a
// column yet becomes one, beside the focused. Which lanes, in what order — kept for every
// window (the core's state "columns"); on or off — this browser's (window.layout at first).
const cols = { on: false, names: [], panes: new Map() };

function narrow() { return window.matchMedia("(max-width: 760px)").matches; }

async function columnsStart() {
  let got;
  try { got = await api("/api/columns"); } catch (e) {  // a fedtail older than this page
    console.info("fedtail: no columns here (" + e.message + "): restart fedtail --ui web");
    return;
  }
  cols.names = got.names;
  document.documentElement.style.setProperty("--colw", got.width + "px");
  const btn = $("#cols-btn");
  btn.hidden = !sideOn("columns");
  btn.title = w("columns_tip");
  btn.setAttribute("aria-label", w("columns"));
  btn.onclick = () => setColumns(!cols.on);
  const said = store("columns");
  if ((said ? said === "1" : got.open_columns) && !narrow()) await setColumns(true, true);
  window.matchMedia("(max-width: 760px)").addEventListener("change", (e) => {
    if (e.matches && cols.on) setColumns(false, true);  // a phone's width: one lane
  });
}

// ↔ — the posts across the whole width, or in a column of ui.max_width: the windows'
// button, the same remembered state ("full_width") for every interface
function widthSetup(me) {
  const btn = $("#wide-btn");
  btn.hidden = !sideOn("wide");  // ui.sidebar_parts
  const column = me.max_width || 760;  // 0 in the config: the whole width, ↔ off
  let full = me.full_width || !me.max_width;
  const apply = () => {
    document.documentElement.style.setProperty("--postw", full ? "none" : column + "px");
    btn.classList.toggle("on", full);
  };
  btn.title = w("full_width_tip");
  btn.setAttribute("aria-label", w("full_width_tip"));
  btn.onclick = () => {
    full = !full;
    apply();
    api("/api/full_width", { on: full }).catch((e) => toast(e.message));
  };
  apply();
}

async function setColumns(on, quiet) {
  if ((on && narrow()) || on === cols.on) return;
  cols.on = on;
  if (!quiet) store("columns", on ? "1" : "0");
  $("#cols-btn").classList.toggle("on", on);
  $("#coltools").hidden = !on;
  const app = $("#app"), main = $("#main");
  if (on) {
    const box = el("div");
    box.id = "cols";
    app.insertBefore(box, main);
    box.append(main);
    if (!cols.names.includes(state.lane)) {
      await arrange(cols.names[0]);
      await selectLane(cols.names[0]);
    } else await arrange(state.lane);
    saveColumns();
  } else {
    const box = $("#cols");
    const top = $("#posts").scrollTop;
    app.insertBefore(main, box);
    $("#posts").scrollTop = top;
    box.remove();
    for (const p of cols.panes.values()) if (p.obs) p.obs.disconnect();
    cols.panes.clear();
    api("/api/columns", { on: false }).catch(() => {});
  }
}

function saveColumns() {
  api("/api/columns", { names: cols.names }).catch((e) => toast(e.message));
}

// the columns in their order, the focused lane's place taken by the page's own lane
async function arrange(focus) {
  const box = $("#cols");
  if (!box) return;
  const main = $("#main"), top = $("#posts").scrollTop;
  const was = state.lane;
  for (const [n, p] of cols.panes) {
    if (!cols.names.includes(n) || n === focus) {
      if (p.obs) p.obs.disconnect();
      p.el.remove();
      cols.panes.delete(n);
    }
  }
  const loads = [];
  cols.names.forEach((n, i) => {
    let node = main;
    if (n !== focus) {
      let p = cols.panes.get(n);
      if (!p) {
        p = makePane(n);
        cols.panes.set(n, p);
        loads.push(loadPane(p, n === was));  // the lane that was in focus keeps its place
      }
      node = p.el;
    }
    if (box.children[i] !== node) box.insertBefore(node, box.children[i] || null);
  });
  $("#posts").scrollTop = top;
  colTools(focus);
  await Promise.all(loads);
}

// a lane picked (the sidebar, a notification, the address): in columns, its column
async function goLane(name) {
  document.body.classList.remove("tiles-up");  // the lanes' list back (window.tiles)
  if (cols.on) {
    if (!cols.names.includes(name)) {
      cols.names.splice(cols.names.indexOf(state.lane) + 1, 0, name);
      saveColumns();
    }
    await arrange(name);
    await selectLane(name);
    const p = $("#main");
    p.scrollIntoView({ block: "nearest", inline: "nearest" });
    return;
  }
  await selectLane(name);
}

function colButtons(name) {
  const box = el("span", "colbtns");
  for (const [label, key, fn] of [["‹", "column_left", () => moveCol(name, -1)],
                                  ["›", "column_right", () => moveCol(name, 1)],
                                  ["✕", "column_close", () => closeCol(name)]]) {
    const b = el("button", "tool", label);
    b.type = "button";
    b.title = w(key);
    b.setAttribute("aria-label", w(key));
    b.onclick = (e) => { e.stopPropagation(); fn(); };
    box.append(b);
  }
  return box;
}

function colTools(focus) {  // ‹ › ✕ on the focused lane's bar
  const t = $("#coltools");
  t.textContent = "";
  if (cols.on && focus) t.append(colButtons(focus));
}

function moveCol(name, d) {
  const i = cols.names.indexOf(name), j = i + d;
  if (i < 0 || j < 0 || j >= cols.names.length) return;
  [cols.names[i], cols.names[j]] = [cols.names[j], cols.names[i]];
  saveColumns();
  arrange(state.lane);
}

function closeCol(name) {
  const i = cols.names.indexOf(name);
  if (i < 0 || cols.names.length <= 1) return;  // the last one stays: ❯ goes to one lane
  cols.names.splice(i, 1);
  saveColumns();
  if (name === state.lane) goLane(cols.names[Math.min(i, cols.names.length - 1)]);
  else arrange(state.lane);
}

function laneTitleOf(name) {
  const l = state.lanes.find((x) => x.name === name);
  return l ? l.title : name;
}

function makePane(name) {
  const sec = el("section", "col");
  sec.dataset.lane = name;
  const head = el("header", "colhead");
  const title = el("h2", "", laneTitleOf(name));
  const count = el("span", "colcount");
  head.append(title, count, colButtons(name));
  head.title = w("columns_tip");
  const body = el("div", "colposts");
  body.tabIndex = -1;
  sec.append(head, body);
  const p = { name, el: sec, head: title, body, count, posts: [], obs: null };
  head.onclick = (e) => { if (!e.target.closest("button")) goLane(name); };
  // a click on a card: the column comes into focus, the cursor on that card
  body.addEventListener("click", async (e) => {
    const card = e.target.closest(".post");
    if (!card || e.target.closest(
      "a, button, summary, img, video, audio, input, label, .alias, .ctx")) return;
    const id = card.dataset.id;
    await goLane(name);
    const i = state.posts.findIndex((x) => x.id === id);
    if (i >= 0) setCursor(i, true);
  }, true);
  return p;
}

async function loadPane(p, keep) {
  let data;
  try {
    data = await api("/api/lane?name=" + encodeURIComponent(p.name) + (keep ? "&keep=1" : ""));
  } catch (e) {
    if (cols.panes.get(p.name) === p) p.body.textContent = w("web_load_error", { err: e.message });
    return;
  }
  if (cols.panes.get(p.name) !== p) return;  // closed or focused meanwhile
  p.head.textContent = data.title;
  const newestFirst = state.me.order === "newest_first";
  if (newestFirst) data.posts.reverse();
  let anchor = null, oldTop = 0;
  if (keep) {
    const box = p.body.getBoundingClientRect();
    for (const c of p.body.querySelectorAll(".post, .event")) {
      if (c.getBoundingClientRect().bottom > box.top + 4) { anchor = c.dataset.id; break; }
    }
    if (anchor) oldTop = p.body.querySelector(`[data-id="${CSS.escape(anchor)}"]`)
      .getBoundingClientRect().top;
  }
  p.posts = data.posts;
  p.body.textContent = "";
  if (!data.posts.length && !(data.events || []).length)
    p.body.append(emptyBox(w(data.empty_browse ? "browse_empty" : "web_empty")));
  p.body.append(...laneRows(data, newestFirst));
  paneCount(p);
  paneRead(p);
  const again = anchor && p.body.querySelector(`[data-id="${CSS.escape(anchor)}"]`);
  if (data.jump) {  // feed.on_new = "jump_to_newest": the core's word
    p.body.scrollTop = newestFirst ? 0 : p.body.scrollHeight;
  } else if (again) {
    p.body.scrollTop += again.getBoundingClientRect().top - oldTop;
  } else if ((data.events || []).length && data.start && data.start.startsWith("event:")) {
    // the core's start is an event row (a lane of events, or the first unread one is)
    const row = p.body.querySelector(`.event[data-id="${CSS.escape(data.start)}"]`);
    if (row) p.body.scrollTop = row.offsetTop - p.body.offsetTop - 8;
  } else if (data.posts.length) {  // where the lane starts: the core's, else the newest end
    const found = data.start ? data.posts.findIndex((x) => x.id === data.start) : -1;
    const at = found >= 0 ? found : (newestFirst ? 0 : data.posts.length - 1);
    const card = p.body.querySelector(`.post[data-id="${CSS.escape(data.posts[at].id)}"]`);
    const bottom = data.start_where === "bottom";  // the card read last, at the bottom
    if (card && bottom) {
      p.body.scrollTop = card.offsetTop + card.offsetHeight - p.body.offsetTop - p.body.clientHeight + 8;
    } else if (card) p.body.scrollTop = card.offsetTop - p.body.offsetTop - 8;
    if (card) holdCard(p.body, card, bottom, 8);
  }
  const ids = keep ? [] : data.read_on_open || [];  // read.mark_read = "on_open": the core's
  if (ids.length) api("/api/read", { ids }).catch(() => {});
}

function unseenEvents(data) {  // the keys of a lane's event rows not seen yet ("event:<id>")
  return (data.events || []).filter((ev) => ev.event.unread).map((ev) => ev.key);
}

function paneCount(p) {
  const n = p.posts.filter((x) => x.unread).length + p.body.querySelectorAll(".event.unread").length;
  p.count.textContent = n ? "· " + n : "";
  navCount(p.name, n);
}

// the window back in focus: what the columns show is looked at again (readingNow said no)
window.addEventListener("focus", () => { for (const p of cols.panes.values()) paneRead(p); });

function paneRead(p) {  // reading.mark_read = on_scroll: a card seen whole in a column is read
  if (p.obs) p.obs.disconnect();
  p.obs = null;
  if (state.me.mark_read !== "on_scroll") return;
  if (!p.body.dataset.hand) {  // the reader's own hand on the column (readingNow)
    p.body.dataset.hand = "1";
    for (const k of ["wheel", "touchmove", "keydown"])
      p.body.addEventListener(k, () => { reading.touched = Date.now(); }, { passive: true });
  }
  // a card seen whole and staying so for read.dwell_ms (the lane's rule: common/lane
  // dwell_ms) — it was read the moment it showed, however fast the column went by
  const waiting = new Map();  // card → its timer
  p.obs = new IntersectionObserver((entries) => {
    for (const e of entries) {
      const card = e.target;
      if (!e.isIntersecting) { clearTimeout(waiting.get(card)); waiting.delete(card); continue; }
      if (!card.classList.contains("unread") || waiting.has(card)) continue;
      waiting.set(card, setTimeout(() => {
        waiting.delete(card);
        if (!card.isConnected || !card.classList.contains("unread") || !readingNow()) return;
        unmark(card);
        const x = p.posts.find((y) => y.id === card.dataset.id);
        if (x) x.unread = false;
        paneCount(p);
        p.obs && p.obs.unobserve(card);
      }, Number(state.me.dwell_ms ?? 350)));
    }
  }, { root: p.body, threshold: 0.9 });
  for (const c of p.body.querySelectorAll(".post.unread, .event.unread")) p.obs.observe(c);
}

// the windows' curtain: the opossum over an empty lane — swinging while a poll round is
// on, standing otherwise, so "nothing here" reads as nothing new, not a dead network
function emptyBox(text) {
  const box = el("div", "empty");
  const img = el("img", "possum");
  img.alt = "";
  img.src = state.swingSrc || "/possum.png";
  box.append(img, el("div", "", text));
  return box;
}

// every lane closed (ui.start_lane = "none"): the curtain — the opossum, what piles up
// behind it, how to open (common/sidebar.curtain, the windows' and the terminal's words);
// Enter opens the lane of last time
async function showCurtain() {
  let c;
  try { c = await api("/api/curtain"); } catch (e) { toast(e.message); return; }
  if (state.lane) return;  // a lane was picked meanwhile
  state.curtainLast = c.last;
  state.posts = [];
  $("#title").textContent = c.title;
  setTitle("FedTail");
  $("#lanebar").textContent = "";
  const box = $("#posts");
  box.textContent = "";
  const plate = emptyBox(c.title);
  plate.classList.add("curtain");
  plate.append(el("div", "", c.info), el("div", "muted", c.hint));
  // window.tiles: the lanes as tiles under the opossum, by the sidebar's sections; the
  // lanes' list steps aside meanwhile (a tile opens its lane, and it comes back)
  const tiles = c.tiles || [];
  document.body.classList.toggle("tiles-up", tiles.length > 0);
  const all = el("div", "tiles-all");  // every section on one left edge
  if (tiles.length) plate.append(all);
  for (const sec of tiles) {
    if (!sec.lanes.length) continue;
    const part = el("div", "tiles-sec");  // a section's title over its tiles, as one
    if (sec.title) part.append(el("div", "tiles-head", sec.title));
    const grid = el("div", sec.tiles ? "tiles" : "tiles chips");
    for (const l of sec.lanes) {
      const b = el("button", "tile" + (l.count ? " news" : ""));
      b.type = "button";
      if (sec.tiles && l.count) b.append(el("b", "", l.count), el("span", "", l.title));
      else b.textContent = l.count ? l.title + "  " + l.count : l.title;
      b.onclick = () => goLane(l.name);
      grid.append(b);
    }
    part.append(grid);
    all.append(part);
  }
  box.append(plate);
}

// "loading…" and the opossum swinging, whatever the poll does (a thread, a place)
function loadingBox(text) {
  const box = el("div", "empty loading");
  const img = el("img", "possum");
  img.alt = "";
  img.src = "/possum.gif?" + Date.now();
  box.append(img, el("div", "", text));
  return box;
}

// one swing of the sticker, ms (the GIF's frames all together): it comes back to where it
// stands still, so a round that ends lets the swing run out instead of cutting it off
const SWING_MS = 2610;

function swing(busy) {
  if (state.swinging === busy) return;  // (not state.busy: that is a post on its way)
  state.swinging = busy;
  clearTimeout(state.swingStop);
  if (busy) {
    if (!state.swingSrc) {  // a new swing from its first frame (a fresh address restarts it)
      state.swingFrom = Date.now();
      state.swingSrc = "/possum.gif?" + state.swingFrom;
      for (const img of document.querySelectorAll("img.possum")) img.src = state.swingSrc;
    }
    return;
  }
  if (!state.swingSrc) return;
  const left = SWING_MS - ((Date.now() - state.swingFrom) % SWING_MS);
  state.swingStop = setTimeout(() => {
    state.swingSrc = null;
    for (const img of document.querySelectorAll("img.possum")) img.src = "/possum.png";
  }, left);
}

function countUnread() {  // the lane's posts and its events' rows not seen yet
  const unread = state.posts.filter((p) => p.unread).length +
    document.querySelectorAll("#posts .event.unread").length;
  $("#count").textContent = unread && toolOn("info") ? "· " + unread : "";
  navCount(state.lane, unread);
}

function navCount(name, unread) {  // the lane's number in the sidebar, as read goes on
  const a = document.querySelector(`#lanes a[data-lane="${CSS.escape(name || "")}"] .n`);
  if (a) { if (unread) a.textContent = String(unread); else a.remove(); }
}

function placeHolders() {  // the row on top, then the ones below it, then above: {id, top}
  const rows = [...document.querySelectorAll("#posts .post, #posts .event")];
  const on = rows.indexOf(firstVisible());
  if (on < 0) return [];
  return rows.slice(on).concat(rows.slice(0, on).reverse())
    .map((c) => ({ id: c.dataset.id, top: c.getBoundingClientRect().top }));
}

function firstVisible() {  // the first card or event row in sight: where a redraw stays
  const box = $("#posts").getBoundingClientRect();
  for (const c of document.querySelectorAll("#posts .post, #posts .event")) {
    const r = c.getBoundingClientRect();
    if (r.bottom > box.top + 4) return c;
  }
  return null;
}

// ---- read marks: a post seen whole is read (reading.mark_read = on_scroll) ---------------
let observer = null;
// What is read: the windows' rule (common/lane.py seen()), not "90% of the card in view"
// — a card taller than the screen never got there and stayed unread for good, and the
// next opening started from it, days back (29.10). On screen whole; taller than the
// screen and its end come into view; the lane's end on screen with it; or the reader
// went on past it after seeing it.
function seenState(top, bottom, vtop, vbottom, atEnd, glimpsed, slack = 2) {
  const vh = vbottom - vtop;
  const onScreen = top < vbottom && bottom > vtop;
  const fully = top >= vtop - slack && bottom <= vbottom + slack;
  const tallAndDone = bottom - top > vh && vtop < bottom && bottom <= vbottom + slack;
  const tail = atEnd && onScreen;
  const passed = glimpsed && bottom <= vtop + slack;
  if (fully || tallAndDone || tail || passed) return "read";
  return onScreen ? "glimpsed" : null;
}

const reading = { box: null, glimpsed: new Set(), timer: 0 };

function watchRead(box) {
  if (observer) observer.disconnect();
  reading.glimpsed = new Set();
  if (reading.box !== box) {
    reading.box = box;
    reading.last = box.scrollTop;
    // the reader's own hand on it (a wheel, a finger, a key): what readingNow() counts
    for (const k of ["wheel", "touchmove", "keydown"])
      box.addEventListener(k, () => { reading.touched = Date.now(); }, { passive: true });
    box.addEventListener("scroll", () => {
      sweptRead(box);
      clearTimeout(reading.timer);
      // read.dwell_ms: the feed stood this long — what is on it counts (the windows' too)
      reading.timer = setTimeout(() => { stoodAt(box); lookRead(box); },
                                 Number(state.me.dwell_ms ?? 350));
    }, { passive: true });
  }
  setTimeout(() => { stoodAt(box); lookRead(box); }, 400);  // what the lane opened on
}

// the card on top of the screen, the scroll standing: where the lane opens next time,
// here or in any other interface (LaneModel.stood: the windows and the terminal say the
// same) — each opened it at its first unread before, and that was days back (29.10)
function stoodAt(box) {
  if (document.hidden || !state.lane) return;
  if (holding()) {  // the place still settling: said once it stands
    clearTimeout(stoodAt.later);
    stoodAt.later = setTimeout(() => stoodAt(box), 600);
    return;
  }
  const view = box.getBoundingClientRect();
  // the posts on screen: their numbers asked again in a while (core/counts.py)
  const shown = [];
  for (const c of box.querySelectorAll(".post")) {
    const r = c.getBoundingClientRect();
    if (r.height && r.bottom > view.top && r.top < view.bottom && c.dataset.id) shown.push(c.dataset.id);
  }
  const said = shown.join(",");
  if (shown.length && said !== stoodAt.shown) {
    stoodAt.shown = said;
    api("/api/on_screen", { ids: shown }).catch(() => {});
  }
  // the last card seen whole — what was read last (LaneModel.stood); one taller than
  // the screen, none whole: the one on top
  let whole = null, onTop = null;
  for (const c of box.querySelectorAll(".post, .event")) {
    const r = c.getBoundingClientRect();
    if (!r.height || r.bottom <= view.top + 2) continue;
    if (r.top >= view.bottom) break;
    if (!onTop) onTop = c;
    if (r.top >= view.top - 2 && r.bottom <= view.bottom + 2) whole = c;
  }
  const c = whole || onTop;
  if (!c) return;
  // at the lane's end (read to the last post): no place kept, it opens as ever
  const end = box.scrollTop + box.clientHeight >= box.scrollHeight - 40;  // or nearly
  const key = end ? "" : (c.dataset.key || c.dataset.id);
  if (key !== stoodAt.last) {
    stoodAt.last = key;
    api("/api/stood", { lane: state.lane, key, end }).catch(() => {});
  }
}

// what the screen went over on its way (the windows' rule, qt/feedview.py _scrolled):
// a card the screen passed whole in one step of less than a screen is read, though no
// look caught it standing — scrolling on, the look only came where the wheel stopped
// (29.10: 16 posts of Home stayed unread after reading it through); a jump (the bar
// dragged, End) counts nothing
// may what is on screen count as read now? (common/lane.reading_now, the windows' rule)
// a tab in front with the focus: yes; a window out of focus: for read.unfocused_seconds
// after the reader last scrolled it by hand; a hidden tab: never
function readingNow() {
  if (document.hidden) return false;
  if (document.hasFocus()) return true;
  const grace = Number(state.me.unfocused_seconds || 0);
  return grace > 0 && Date.now() - (reading.touched || 0) <= grace * 1000;
}

function sweptRead(box) {
  if (state.me.mark_read !== "on_scroll" || !readingNow()) return;
  const now = box.scrollTop, old = reading.last ?? now;
  reading.last = now;
  const vh = box.clientHeight;
  if (now === old || Math.abs(now - old) > vh) return;
  const view = box.getBoundingClientRect();
  // in the box's own coordinates: where the screen was, and where it is
  const lo = Math.min(old, now), hi = Math.max(old, now) + vh;
  for (const c of box.querySelectorAll(".post.unread, .event.unread")) {
    const r = c.getBoundingClientRect();
    if (!r.height) continue;
    const top = r.top - view.top + now, bottom = top + r.height;
    if (top > hi) break;
    if (top >= lo - 2 && bottom <= hi + 2) read(c);
  }
}

function lookRead(box) {
  if (state.me.mark_read !== "on_scroll" || !readingNow()) return;
  const view = box.getBoundingClientRect();
  const atEnd = box.scrollTop + box.clientHeight >= box.scrollHeight - 2;
  const glimpsed = new Set();
  for (const c of box.querySelectorAll(".post.unread, .event.unread")) {
    const r = c.getBoundingClientRect();
    if (!r.height) continue;
    const key = c.dataset.id || c.dataset.key;
    const got = seenState(r.top, r.bottom, view.top, view.bottom, atEnd,
                          reading.glimpsed.has(key));
    if (got === "read") read(c);
    else if (got === "glimpsed") glimpsed.add(key);
  }
  reading.glimpsed = glimpsed;
}

function unmark(card) {  // a card seen: no longer marked new; its id goes to the server
  card.classList.remove("unread");
  const dot = card.querySelector(".head .dot");
  if (dot) dot.remove();
  state.readQueue.add(card.dataset.id);
  clearTimeout(read.timer);
  read.timer = setTimeout(flushRead, 600);
}

function read(card) {
  if (!card.classList.contains("unread")) return;
  unmark(card);
  const p = state.posts.find((x) => x.id === card.dataset.id);
  if (p) p.unread = false;
  countUnread();
}

async function flushRead() {
  if (!state.readQueue.size) return;
  const ids = [...state.readQueue];
  state.readQueue.clear();
  try { await api("/api/read", { ids }); } catch (e) { /* the next look marks them */ }
}

async function markAllRead() {  // the lane's posts read, its events seen (all of them)
  const ids = state.posts.filter((p) => p.unread).map((p) => p.id);
  for (const c of document.querySelectorAll("#posts .post.unread, #posts .event.unread")) {
    c.classList.remove("unread");
    const dot = c.querySelector(".head .dot");
    if (dot) dot.remove();
  }
  for (const p of state.posts) p.unread = false;
  countUnread();
  await api("/api/read", { ids, lane: state.lane }).catch((e) => toast(e.message));
  loadLanes();
}

// ---- Ctrl+F: find in the lane (the server matches as the windows do) -------------------
const finder = { ids: [], at: -1, timer: null };
function findBar() {
  let bar = $("#find");
  if (bar) return bar;
  bar = el("form", "");
  bar.id = "find";
  const inp = el("input");
  inp.id = "find-q";
  inp.placeholder = w("find_placeholder");
  const count = el("span", "muted");
  count.id = "find-count";
  const b = (label, title, fn) => {
    const x = el("button", "tool", label);
    x.type = "button";
    x.title = title;
    x.onclick = fn;
    return x;
  };
  // "deeper": everything stored for the lane; "in every lane": all of them (the windows')
  const deeper = b(w("find_deeper"), w("find_deeper_tip"), findDeeper);
  deeper.id = "find-deeper";
  deeper.hidden = true;
  const every = el("label", "check");
  every.title = w("find_everywhere_tip");
  const box = el("input");
  box.type = "checkbox";
  box.id = "find-every";
  box.onchange = () => findNow();
  every.append(box, " ", w("find_everywhere"));
  bar.append(inp, count, deeper, every, b("↑", w("find_prev"), () => findStep(-1)),
             b("↓", w("find_next"), () => findStep(1)), b("×", w("find_close"), closeFind));
  bar.onsubmit = (e) => { e.preventDefault(); findStep(1); };
  inp.oninput = () => { clearTimeout(finder.timer); finder.timer = setTimeout(findNow, 250); };
  inp.onkeydown = (e) => {
    if (e.key === "Escape") { e.preventDefault(); closeFind(); }
    else if (e.key === "Enter" && e.shiftKey) { e.preventDefault(); findStep(-1); }
  };
  $("#posts").before(bar);
  return bar;
}

function openFind() { findBar().hidden = false; $("#find-q").focus(); $("#find-q").select(); }
function closeFind() {
  const bar = $("#find");
  if (bar) bar.hidden = true;
  for (const c of document.querySelectorAll("#posts .post.found")) c.classList.remove("found");
  finder.ids = [];
  finder.hits = null;
  $("#posts").focus();
}

async function findNow() {
  const q = $("#find-q").value;
  finder.hits = null;
  if ($("#find-every") && $("#find-every").checked) return findEverywhere(q);
  let r = { ids: [], text: "" };
  const lane = state.lane;
  const turn = finder.turn = (finder.turn || 0) + 1;
  try { if (q.trim()) r = await api("/api/find?" + new URLSearchParams({ lane, q })); }
  catch (e) { toast(e.message); }
  // an answer for the words typed before, or for the lane left meanwhile: not this one's
  if (turn !== finder.turn || lane !== state.lane) return;
  finder.ids = r.ids;
  finder.at = -1;
  for (const c of document.querySelectorAll("#posts .post"))
    c.classList.toggle("found", r.ids.includes(c.dataset.id));
  $("#find-count").textContent = r.text;
  $("#find-deeper").hidden = !q.trim();  // further back than the lane shows, on asking
  if (r.ids.length) findStep(1);
}

async function findDeeper() {
  const q = $("#find-q").value;
  const b = $("#find-deeper");
  b.disabled = true;
  $("#find-count").textContent = w("find_searching");
  try {
    const lane = state.lane;
    const r = await api("/api/find_deeper?" + new URLSearchParams({ lane, q }));
    if (lane !== state.lane) return;  // another lane by now: its own find, not this one's
    if (r.more) { await selectLane(lane, true); await findNow(); }
    else $("#find-count").textContent = r.text || w("find_count", { i: finder.at + 1, n: finder.ids.length });
  } catch (e) { toast(e.message); }
  finally { b.disabled = false; }
}

async function findEverywhere(q) {  // every lane's store, in the sidebar's order
  $("#find-deeper").hidden = true;
  if (!q.trim()) { $("#find-count").textContent = ""; finder.hits = []; return; }
  $("#find-count").textContent = w("find_searching");
  try {
    const r = await api("/api/find_everywhere?" + new URLSearchParams({ q }));
    finder.hits = r.hits;
    finder.at = -1;
    $("#find-count").textContent = r.text;
    if (r.hits.length) findStep(1);
  } catch (e) { toast(e.message); }
}

async function findStep(d) {
  if (finder.hits) {  // in every lane: to the match's lane, loaded down to it
    const n = finder.hits.length;
    if (!n) return;
    finder.at = finder.at < 0 ? (d > 0 ? 0 : n - 1) : (finder.at + d + n) % n;
    const h = finder.hits[finder.at];
    await api("/api/reveal", { lane: h.lane, index: h.index }).catch(() => {});
    if (state.lane === h.lane) await selectLane(h.lane, true); else await goLane(h.lane);
    const i = state.posts.findIndex((x) => x.item === h.item || x.id === h.id || x.sid === h.id);
    if (i >= 0) setCursor(i);
    for (const c of document.querySelectorAll("#posts .post"))
      c.classList.toggle("found", c.dataset.id === h.id || c.dataset.id === h.item);
    $("#find-count").textContent = w("find_count", { i: finder.at + 1, n }) + " · " + h.title;
    return;
  }
  const n = finder.ids.length;
  if (!n) return;
  finder.at = finder.at < 0 ? (d > 0 ? 0 : n - 1) : (finder.at + d + n) % n;
  const i = state.posts.findIndex((x) => x.id === finder.ids[finder.at]);
  if (i >= 0) setCursor(i);
  $("#find-count").textContent = w("find_count", { i: finder.at + 1, n });
}

// a column's card it opened on, held where it stands while pictures come in (the lane
// alone has holdPlace, its observer of every card): a server doesn't always say a
// picture's size, and emoji, link cards and avatars grow too. Till the reader moves
// (wheel, touch, a click, a key) or HOLD_MS pass; gap: its margin.
const HOLD_MS = 6000;
function holdCard(box, card, bottom, gap) {
  if (box._hold) box._hold();  // one hold a box: each column its own
  const put = () => {
    if (!card.isConnected) return stop();
    const b = box.getBoundingClientRect(), r = card.getBoundingClientRect();
    const by = bottom ? r.bottom - b.bottom + gap : r.top - b.top - gap;
    if (Math.abs(by) > 1) box.scrollTop += by;
  };
  const moves = ["wheel", "touchstart", "pointerdown"];
  const timer = setTimeout(() => stop(), HOLD_MS);
  function stop() {
    clearTimeout(timer);
    box.removeEventListener("load", put, true);  // a picture's load doesn't bubble
    box.removeEventListener("error", put, true);
    for (const k of moves) box.removeEventListener(k, stop);
    document.removeEventListener("keydown", stop);
    if (box._hold === stop) box._hold = null;
  }
  box.addEventListener("load", put, true);
  box.addEventListener("error", put, true);  // a broken picture's box has its own size
  for (const k of moves) box.addEventListener(k, stop, { passive: true });
  document.addEventListener("keydown", stop);
  box._hold = stop;
}

// ---- the cursor (j / k) ---------------------------------------------------------------
function markCursor(i) {
  const cards = document.querySelectorAll("#posts .post");
  for (const c of cards) c.classList.remove("cursor");
  state.cursor = i;
  if (cards[i]) cards[i].classList.add("cursor");
  return cards[i];
}

// the card a lane opened on held where it stands while the cards around it grow — the
// pictures above it coming in pushed it down, and the lane showed posts five back,
// older and read, every time (29.10). Till the reader moves (wheel, touch, a key, the
// bar) or 30 s; where it stood is said (stoodAt) only after that.
const held = { card: null, block: "start", until: 0, obs: null };
function holdPlace(card, block) {
  const box = $("#posts");
  held.card = card;
  held.block = block;
  held.until = Date.now() + 30000;  // the pictures of a slow server: seconds
  card.scrollIntoView({ block });
  if (!held.obs && window.ResizeObserver) {
    held.obs = new ResizeObserver(() => {
      if (!held.card) return;
      if (Date.now() > held.until || !held.card.isConnected) { held.card = null; return; }
      held.card.scrollIntoView({ block: held.block });
    });
    held.obs.observe(box);
    const letGo = () => { held.card = null; };
    for (const ev of ["wheel", "touchstart", "mousedown"]) {
      box.addEventListener(ev, letGo, { passive: true });
    }
    document.addEventListener("keydown", letGo, { capture: true, passive: true });
  }
  for (const c of box.children) held.obs && held.obs.observe(c);
}
function holding() { return held.card !== null && Date.now() <= held.until; }

function setCursor(i, quiet, how) {
  const cards = document.querySelectorAll("#posts .post");
  if (!cards.length) return;
  i = Math.max(0, Math.min(i, cards.length - 1));
  const card = markCursor(i);
  if (how !== "start") held.card = null;  // moved by hand: no place held any more
  if (how === "start") {
    const bottom = state.me.start_at === "newest" || state.startWhere === "bottom";
    holdPlace(card, bottom ? "end" : "start");  // a lane's own hold; columns: holdCard
  }
  else if (!quiet) card.scrollIntoView({ block: "nearest" });
}

function current() { return state.posts[state.cursor]; }

// ---- the side panel: a thread or a profile --------------------------------------------
// threads.thread_progress: "fetching replies: 3 of 12" while the author's server is
// asked — under "loading…" while the thread waits for it, in its head after
function watchThreadProgress(id, token, show) {
  let rounds = 0, saidDone = 0;
  const tick = async () => {
    if (state.side !== token || rounds++ > 120) return;
    let p = null;
    try { p = await api("/api/thread_progress?id=" + encodeURIComponent(id)); } catch (e) { return; }
    if (state.side !== token) return;
    show(p.text ? (p.bar ? p.bar + " " : "") + p.text : "");
    if (p.stage === "done" || p.stage === "failed") { if (++saidDone > 8) { show(""); return; } }
    else if (!p.stage && rounds > 5) return;  // nothing going on: stop asking
    setTimeout(tick, 1000);
  };
  setTimeout(tick, 300);
}

// at: where it stands once drawn — "post", or "first_unread" (common/links.py THREAD_AT:
// a card's open_at, a fedtail:threadnew/ link)
// grown: the thread on screen got an answer from elsewhere — drawn again where the reader
// stands, the branches they folded still folded (it went back to "loading…", jumped to
// the post it opened at and unfolded everything, every time someone answered).
// again: the open thread drawn again (grown, my answer sent, subscribed) — not opened anew
async function openThread(id, at, show, grown, again) {
  const keep = grown && state.thread && state.thread.id === id ? {
    top: $("#side-body").scrollTop,
    folded: [...$("#side-body").querySelectorAll(".post.folded")].map((c) => c.dataset.id),
    was: [...$("#side-body").childNodes],
  } : null;
  // the comments new as it opened (threads.highlight_new): lit while this thread is the
  // one open — through its redraws, whatever was read since. Opened again it is opened
  // anew, lit what is new now (the windows' threads.reopen_anew: the lights of the first
  // opening stayed, 04.12)
  const redrawn = (again || grown) && state.thread && state.thread.id === id;
  const fresh = redrawn && state.thread.fresh || new Set();
  const token = showSide(w("web_thread"));
  state.thread = { token, id, at, fresh };  // drawn again when my answer in it is sent
  // "loading…" with the opossum swinging beside it, as the windows have it
  const wait = loadingBox(w("thread_loading"));
  $("#side-body").textContent = "";
  if (keep) {  // what was there stays in sight until the new comes
    $("#side-body").append(...keep.was);
    $("#side-body").scrollTop = keep.top;
  } else $("#side-body").append(wait);
  let loading = true;
  watchThreadProgress(id, token, (text) => {
    if (loading) wait.lastChild.textContent = w("thread_loading") + (text ? " " + text : "");
  });
  try {
    const t = await api("/api/thread?id=" + encodeURIComponent(id) +
                        "&at=" + encodeURIComponent(at || "post"));
    loading = false;
    if (state.side !== token) return;  // something else was opened meanwhile
    const body = $("#side-body");
    body.textContent = "";
    if (t.head) body.append(threadHead(t.head, id));
    if (t.head && t.head.progress) {
      const line = el("div", "muted th-progress", "");
      body.querySelector(".thread-head").append(line);
      watchThreadProgress(id, token, (text) => { line.textContent = text; });
    }
    let focus = null;
    for (const p of t.posts) {
      const card = renderPost(p, true);
      // show: my answer just sent, the screen on it; else the post it opened at
      const here = show ? p.sid === show || p.id === show : p.sid === t.focus || p.id === t.focus;
      if (here) { card.classList.add("cursor"); focus = card; }
      if (t.highlight_new && p !== t.posts[0]) {
        if (p.unread || p.fresh) fresh.add(p.sid);  // fresh: come since last open
        if (fresh.has(p.sid)) card.classList.add("fresh");
      }
      if (p.branch && p.branch.length) card.append(foldButton(card, p.branch));
      body.append(card);
    }
    if (t.posts.length) $("#side-title").textContent = w("web_thread") + " · @" + t.posts[0].account.handle;
    // folded again: what the reader folded before it was drawn anew, or — the first
    // time, threads.remember_folded — what was folded the last time (but not over the
    // post it opens at); the page says back what it folds only with that switch on
    const again = keep ? keep.folded : (t.folded || []);
    state.thread.root = t.posts.length ? t.posts[0].id : "";
    state.thread.remember = false;
    for (const c of body.querySelectorAll(".post[data-id]")) {
      if (!again.includes(c.dataset.id) || !c.querySelector(".fold")) continue;
      if (!keep && focus && (c.foldedBranch || []).includes(focus.dataset.id)) continue;
      c.querySelector(".fold").click();
    }
    state.thread.remember = !!t.remember_folded;
    if (keep) body.scrollTop = keep.top;
    else if (focus) focus.scrollIntoView({ block: "center" });
    const ids = t.read_on_open || [];  // the core's: read as it opens, unless by hand
    if (ids.length) {
      api("/api/read", { ids }).catch(() => {});
      for (const card of document.querySelectorAll("#posts .post.unread"))
        if (ids.includes(card.dataset.id)) read(card);
    }
  } catch (e) {
    // (a thread only drawn anew stays as it was: an error isn't worth losing it)
    if (state.side === token && !keep) $("#side-body").textContent = w("web_load_error", { err: e.message });
  }
}

// A top comment's branch folded away and shown again — the windows' and the terminal's
// "-" (which comments are its branch, the server says: common/postkeys.branch). Here a
// click: a thread on the page has no cursor of keys.
function foldButton(card, branch) {
  const b = el("button", "tool fold", "− " + branch.length);
  b.type = "button";
  b.title = w("web_thread_fold_tip");
  let folded = false;
  card.foldedBranch = branch;
  b.onclick = (e) => {
    e.stopPropagation();
    folded = !folded;
    b.textContent = (folded ? "+ " : "− ") + branch.length;
    card.classList.toggle("folded", folded);
    for (const c of $("#side-body").querySelectorAll(".post[data-id]"))
      if (branch.includes(c.dataset.id)) c.hidden = folded;
    if (state.thread && state.thread.remember && state.thread.root)
      api("/api/thread_fold", {
        root: state.thread.root,
        folded: [...$("#side-body").querySelectorAll(".post.folded")].map((c) => c.dataset.id),
      }).catch(() => {});
  };
  return b;
}

// A comment of the open thread brought to the top of the panel, the cursor on it
// (unfolded if its branch was folded, as the windows': postkeys.unfold_for); false —
// not in this thread
function goToComment(to) {
  const side = $("#side-body");
  const card = [...side.querySelectorAll(".post[data-id]")].find((c) => c.dataset.id === to);
  if (!card) return false;
  for (const c of side.querySelectorAll(".post.folded"))
    if (c.foldedBranch && c.foldedBranch.includes(to)) c.querySelector(".fold").click();
  for (const c of side.querySelectorAll(".post.cursor")) c.classList.remove("cursor");
  card.classList.add("cursor");
  card.scrollIntoView({ block: "start" });
  return true;
}

// a thread's head, as the windows': its first words, how many answers and #id (and why
// it reaches me without following it), Follow, every warning opened or closed at once
function threadHead(h, openedFrom) {
  const box = el("div", "thread-head");
  box.append(el("div", "th-title", h.title));
  const info = el("div", "muted th-info", h.info + (h.via ? " · " + h.via : ""));
  if (h.via_tip) info.title = h.via_tip;
  box.append(info);
  const row = el("div", "row");
  const sub = el("button", "tool" + (h.subscribed ? " on" : ""), h.sub);
  sub.type = "button";
  sub.title = h.sub_tip;
  sub.onclick = async () => {
    sub.disabled = true;
    try {
      const r = await api("/api/thread_act", { action: h.subscribed ? "unsub" : "sub", id: h.sid });
      toast(r.message);
      openThread(openedFrom, state.thread && state.thread.at, undefined, false, true);
    } catch (e) { toast(e.message); sub.disabled = false; }
  };
  if (!h.tools || h.tools.subscribe) row.append(sub);
  if (h.cw && (!h.tools || h.tools.cw_all)) {
    let open = !!state.me.expand_cw;
    const cw = el("button", "tool", open ? h.cw_hide : h.cw_show);
    cw.type = "button";
    cw.title = h.cw_tip;
    cw.onclick = () => {
      open = !open;
      cw.textContent = open ? h.cw_hide : h.cw_show;
      for (const d of $("#side-body").querySelectorAll("details.cw")) d.open = open;
    };
    row.append(cw);
  }
  // "to the next new one": the core named the next new comment after every post; the
  // page finds the card on top of the panel (or the last one gone to, if further down)
  const nextMap = h.next_new || {};
  if (Object.keys(nextMap).length) {
    const nb = el("button", "tool", h.next_new_label);
    nb.type = "button";
    nb.title = h.next_new_tip;
    let went = null;
    nb.onclick = () => {
      const side = $("#side-body");
      const cards = [...side.querySelectorAll(".post[data-id]")];
      const top = side.getBoundingClientRect().top;
      const onTop = cards.find((c) => c.getBoundingClientRect().top >= top - 1);
      const idx = (id) => cards.findIndex((c) => c.dataset.id === id);
      let from = onTop ? onTop.dataset.id : null;
      if (went && (from === null || idx(went) > idx(from))) from = went;
      const to = from !== null ? nextMap[from] : Object.values(nextMap)[0];
      if (to && goToComment(to)) went = to;
    };
    row.append(nb);
  }
  box.append(row);
  return box;
}

// which of their posts the profile shows: posts, posts and replies, media (the server
// says which and in which words); a press shows the profile again with that
function profileShows(a, id) {
  const bar = el("div", "row profile-shows");
  bar.setAttribute("role", "group");
  if (a.show_tip) bar.title = a.show_tip;
  for (const s of a.shows || []) {
    const b = el("button", s.on ? "primary" : "tool", s.label);
    b.type = "button";
    b.setAttribute("aria-pressed", s.on ? "true" : "false");
    b.onclick = () => { if (!s.on) openAccount(id, s.key); };
    bar.append(b);
  }
  return bar;
}

async function openAccount(id, show) {
  if (!id) return;
  const token = showSide(w("tui_profile"));
  try {
    const a = await api("/api/account?id=" + encodeURIComponent(id)
                        + (show ? "&show=" + encodeURIComponent(show) : ""));
    if (state.side !== token) return;
    const on = (a.shows || []).find((s) => s.on);
    state.profileShow = on ? {id: id, show: on.key} : null;  // a button press keeps it
    const body = $("#side-body");
    body.textContent = "";
    const box = el("section", "profile");
    if (a.account.header) {
      const h = el("img", "header");
      h.src = a.account.header;
      h.alt = "";
      h.referrerPolicy = "no-referrer";
      h.onerror = () => h.remove();
      box.append(h);
    }
    const head = el("div", "head");
    head.append(avatar(a.account, "ava big"));
    const names = el("div", "names");
    names.append(nameEl("b", "", a.account), el("span", "acct", "@" + a.account.handle));
    head.append(names);
    box.append(head);
    const note = el("div", "body");
    note.innerHTML = a.account.note;  // cleaned on the server
    box.append(note);
    if (a.account.fields.length) {
      const fields = el("dl", "fields");
      for (const f of a.account.fields) {
        fields.append(el("dt", "", f.name));
        const v = el("dd", f.verified ? "verified" : "");
        v.innerHTML = f.value;  // cleaned on the server
        fields.append(v);
      }
      box.append(fields);
    }
    box.append(el("div", "muted", [a.account.counts].concat(a.meta || []).join(" · ")));
    profileExtras(a, box);
    const row = el("div", "row");
    if (a.actions) {
      // the same buttons as the windows' profile (common/profile.py)
      for (const act of a.actions) {
        const b = el("button", act.primary ? "primary" : "tool", act.label);
        b.type = "button";
        if (act.tip) b.title = act.tip;
        b.onclick = () => profileAct(id, act.key);
        row.append(b);
      }
      box.append(row);
      if (a.note_line) box.append(el("div", "muted", a.note_line));
      body.append(box);
      body.append(profileShows(a, id));
      profilePosts(body, a, id, on ? on.key : "");
      return;
    }
    if (!a.account.own) {
      const label = () => (a.relation.requested ? w("web_requested")
        : a.relation.following ? w("unfollow") : w("follow"));
      const f = el("button", "primary", label());
      f.type = "button";
      f.onclick = async () => {
        f.disabled = true;
        try {
          const r = await api("/api/follow", { id, on: !(a.relation.following || a.relation.requested) });
          a.relation.following = r.following && !r.requested;
          a.relation.requested = r.requested;
          f.textContent = label();
        } catch (e) { toast(e.message); }
        f.disabled = false;
      };
      row.append(f);
    }
    if (a.account.url) row.append(link(w("open_browser") + " ↗", a.account.url, "tool"));
    box.append(row);
    body.append(box);
    body.append(profileShows(a, id));
    profilePosts(body, a, id, on ? on.key : "");
  } catch (e) {
    if (state.side === token) $("#side-body").textContent = w("web_load_error", { err: e.message });
  }
}

// what the windows add under the name: a move, whom of mine they follow, what they put
// forward (featured tags, recommended people) — tags and people open here
function profileExtras(a, box) {
  if (a.moved) {
    const m = el("div", "row moved");
    m.append(el("span", "", "📦 " + a.moved.text));
    const b = el("button", "tool", a.moved.open);
    b.type = "button";
    b.onclick = () => openAccount(a.moved.account.id);
    m.append(b);
    box.append(m);
  }
  if (a.familiar) box.append(el("div", "muted", a.familiar));
  for (const f of a.featured || []) {
    const line = el("div", "featured");
    line.append(el("b", "", f.title + " "));
    const items = (f.tags || []).map((t) => ["#" + t, () => openThing({ page: "tag", arg: t })])
      .concat((f.people || []).map((p) => ["@" + p.handle, () => openAccount(p.id)]));
    items.forEach(([label, go], i) => {
      const x = el("a", "", label);
      x.href = "#";
      x.onclick = (ev) => { ev.preventDefault(); go(); };
      if (i) line.append(", ");
      line.append(x);
    });
    box.append(line);
  }
}

// the posts: pinned ones first (📌), then by time; "more" under them — my server's next
// page, then (remote_profiles) further back from their own server
function profilePosts(body, a, id, show) {
  for (const p of a.posts) {
    const card = renderPost(p, false);
    if (p.pinned) card.prepend(el("div", "muted pinned", "📌 " + w("pinned")));
    body.append(card);
  }
  if (!a.posts.length) body.append(el("div", "empty", w("web_empty")));
  let maxId = a.max_id || "";
  const more = (offer) => {
    if (!offer) return;
    const b = el("button", "tool more", offer.label);
    b.type = "button";
    if (offer.tip) b.title = offer.tip;
    b.onclick = async () => {
      b.disabled = true;
      if (offer.cursor) return fromOrigin(b, offer);
      try {
        const r = await api("/api/account_more?id=" + encodeURIComponent(id)
          + "&show=" + encodeURIComponent(show) + "&max_id=" + encodeURIComponent(maxId)
          + "&cursor=" + encodeURIComponent(offer.cursor || ""));
        b.remove();
        body.querySelector(".empty")?.remove();
        for (const p of r.posts) body.append(renderPost(p, false));
        maxId = r.max_id || maxId;
        if (r.older) more(r.older);
        else body.append(el("div", "muted", w("no_older")));
      } catch (e) { b.disabled = false; toast(e.message); }
    };
    body.append(b);
  };
  // their own server: the addresses first, then the posts a few at a time — the button
  // counts "n of N" meanwhile, as the windows' does (my server takes seconds a post)
  const fromOrigin = async (b, offer) => {
    try {
      b.textContent = offer.label + " …";
      const list = await api("/api/origin_list", { id, cursor: offer.cursor });
      const uris = list.uris || [];
      let done = 0, shown = 0;
      body.querySelector(".empty")?.remove();
      while (done < uris.length) {
        b.textContent = (list.words.fetching || "").replace("{n}", String(done));
        const batch = uris.slice(done, done + 4);
        const r = await api("/api/origin_fetch", { id, uris: batch, show });
        for (const p of r.posts) { b.before(renderPost(p, false)); shown += 1; }
        done += batch.length;
      }
      b.remove();
      if (shown) toast(list.words.got || "");
      if (list.older) more(list.older);
      else body.append(el("div", "muted", w("no_older")));
    } catch (e) { b.disabled = false; b.textContent = offer.label; toast(e.message); }
  };
  more(a.older);
}

async function profileAct(id, key, answer, confirmed, chosen) {
  let r;
  try { r = await api("/api/profile_act", { id, key, answer: answer === undefined ? null : answer,
                                             confirmed: !!confirmed, chosen: chosen || null }); }
  catch (e) { toast(e.message); return; }
  if (r.confirm) {
    if (window.confirm(r.confirm)) await profileAct(id, key, answer, true, chosen);
    return;
  }
  if (r.choose) {
    const got = await chooseDlg(r.choose);
    if (got) await profileAct(id, key, answer, confirmed, got);
    return;
  }
  if (r.ask) {
    const got = window.prompt(r.ask.title + "\n\n" + r.ask.question, r.ask.text || "");
    if (got !== null) await profileAct(id, key, got, confirmed);
    return;
  }
  if (r.copy) copyText(r.copy);
  if (r.compose) composeFrom(r.compose, null);
  if (r.message) toast(r.message);
  if (r.open) { openThing(r.open); return; }
  if (r.refresh) {
    const kept = state.profileShow && state.profileShow.id === id ? state.profileShow.show : "";
    await openAccount(id, kept);
  }
}

let sideN = 0;
function showSide(title, floating) {
  state.side = ++sideN;
  const side = $("#side");
  // a place (≡) is a window over the page, dragged by its title; a thread or a profile
  // stands docked at the right, beside the lanes
  side.classList.toggle("floating", !!floating);
  $("#back").textContent = floating ? "✕" : "← " + w("tui_back");
  $("#back").title = floating ? w("web_close") : w("tui_back");
  if (floating) placeFloating(side);
  side.hidden = false;
  $("#side-title").textContent = title;
  $("#side-body").textContent = "…";
  $("#side-body").scrollTop = 0;
  return state.side;
}

function placeFloating(win) {  // where it stood last, else the middle of the page
  if (win.dataset.placed) return;
  win.dataset.placed = "1";
  const wd = Math.min(780, innerWidth * 0.94), ht = Math.min(innerHeight * 0.84, 900);
  win.style.left = Math.max(8, (innerWidth - wd) / 2) + "px";
  win.style.top = Math.max(8, (innerHeight - ht) / 3) + "px";
}

function draggable(win, handle) {  // a pseudo-window moved by its title bar
  handle.addEventListener("pointerdown", (e) => {
    if (!win.classList.contains("floating") || e.target.closest("button, a, input")) return;
    const r = win.getBoundingClientRect(), dx = e.clientX - r.left, dy = e.clientY - r.top;
    handle.setPointerCapture(e.pointerId);
    const move = (m) => {
      win.style.left = Math.max(0, Math.min(innerWidth - 80, m.clientX - dx)) + "px";
      win.style.top = Math.max(0, Math.min(innerHeight - 40, m.clientY - dy)) + "px";
    };
    const up = () => { handle.removeEventListener("pointermove", move);
                       handle.removeEventListener("pointerup", up); };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", up);
  });
}

function closeSide() { $("#side").hidden = true; state.side = null; $("#posts").focus(); }

// ---- places: silence, lists, search, a tag, the help… as the server lays them out
// (common/places.py: the same place, the same buttons in the terminal) ------------------
function openThing(o) {  // where an action leads
  if (!o) return;
  if (o.thread) openThread(o.thread, o.at);
  else if (o.account) openAccount(o.account);
  else if (o.url) window.open(o.url, "_blank", "noopener");
  else if (o.file) copyText(o.file);  // on the machine fedtail runs on: its path
  else if (o.page) openPlace(o.page, o.arg, o.tab, o.cursor,
                             state.place && state.place.into === "main" && o.page === state.place.name
                               ? "main" : "side", o.anchor);
  else if (o.back) { if (state.place && state.place.into === "side") closeSide(); }
}

// the help's pages, as the windows' ← and →: where I was, where I came back from
const helpHist = { back: [], fwd: [] };

function helpGo(step) {
  const from = step < 0 ? helpHist.back : helpHist.fwd;
  const to = step < 0 ? helpHist.fwd : helpHist.back;
  if (!from.length || !state.place || state.place.name !== "help") return;
  to.push(state.place.arg);
  openPlace("help", from.pop(), "", "", state.place.into, "", true);
}

// a profile not logged in yet: the login place alone (server, the browser, the code);
// once it is in, the page starts anew as any
function loginOnly(me) {
  if (me.lang) document.documentElement.lang = me.lang;
  widthSetup(me);
  state.loginOnly = true;
  for (const id of ["#write", "#write2", "#allread", "#refresh", "#more", "#menu"]) {
    const b = $(id);
    if (b) b.hidden = true;
  }
  openPlace("login", me.login);
}

async function openPlace(name, arg, tab, cursor, into, anchor, byHistory) {
  into = into || "side";
  if (name === "help" && !byHistory) {
    if (state.place && state.place.name === "help" && state.place.arg !== (arg || "")) {
      helpHist.back.push(state.place.arg);
      helpHist.fwd.length = 0;
    } else if (!state.place || state.place.name !== "help") {
      helpHist.back.length = 0;
      helpHist.fwd.length = 0;
    }
  }
  const box = into === "side" ? $("#side-body") : $("#posts");
  const token = into === "side" ? showSide("…", true) : (state.side_main = (state.side_main || 0) + 1);
  const q = new URLSearchParams({ name, arg: arg || "", tab: tab || "", cursor: cursor || "" });
  let pg;
  try { pg = await api("/api/page?" + q); }
  catch (e) {
    // (a failure that comes after another panel opened isn't that panel's)
    if (into === "side" ? state.side === token : state.side_main === token)
      box.textContent = w("web_load_error", { err: e.message });
    return;
  }
  if (into === "side" ? state.side !== token : state.side_main !== token) return;
  if (into === "main" && state.lane && name !== state.lane) return;
  state.place = { name, arg: arg || "", tab: pg.tab, into };
  if (into === "side") $("#side-title").textContent = pg.title;
  renderPlace(pg, box);
  if (anchor) {
    const at = document.getElementById(anchor);
    if (at) at.scrollIntoView({ block: "start" });
  } else box.scrollTop = 0;
}

function renderPlace(pg, box, pane) {
  box.textContent = "";
  const page = el("section", "place place-" + pg.name);
  if (pg.name === "help") {
    const nav = el("div", "row help-nav");
    for (const [label, tip, step, list] of [["←", w("help_back"), -1, helpHist.back],
                                            ["→", w("help_forward"), 1, helpHist.fwd]]) {
      const b = el("button", "tool", label);
      b.type = "button";
      b.title = tip;
      b.setAttribute("aria-label", tip);
      b.disabled = !list.length;
      b.onclick = () => helpGo(step);
      nav.append(b);
    }
    page.append(nav);
  }
  if (pg.hint) page.append(el("div", "muted hint", pg.hint));
  if (pg.tabs.length) {
    const tabs = el("div", "tabs");
    for (const [key, label] of pg.tabs) {
      const b = el("button", key === pg.tab ? "on" : "", label);
      b.type = "button";
      b.onclick = () => openPlace(pg.name, pg.arg, key, "", state.place.into);
      tabs.append(b);
    }
    page.append(tabs);
  }
  const form = pg.form.length ? renderForm(pg.form) : null;
  if (form && pg.name === "search") page.append(form.box);  // the box first, then the finds
  for (const r of pg.rows) page.append(renderRow(r));
  if (!pg.rows.length && pg.empty) page.append(el("div", "empty", pg.empty));
  if (form && pg.name !== "search") page.append(form.box);
  if (pg.submit || pg.more) {
    const row = el("div", "row");
    if (pg.submit) row.append(placeButton(pg.submit, form && form.values));
    if (pg.more) row.append(placeButton(pg.more));
    (form ? form.box : page).append(row);
    if (form) form.box.onsubmit = (e) => { e.preventDefault(); placeAct(pg.submit.act, form.values()); };
  }
  box.append(page);
  if (!pane) watchRead(box);
}

function renderRow(r) {
  if (r.kind === "post") return renderPost(r.post, false);
  if (r.kind === "heading") return el("h3", "place-head", r.title);
  if (r.kind === "html") {
    const d = el("div", "body html");
    d.innerHTML = r.html;  // cleaned on the server (the help: made there from our Markdown)
    return d;
  }
  const row = el("div", "item" + (r.kind === "account" ? " person" : ""));
  if (r.account) {
    const a = avatar(r.account, "ava small");
    a.onclick = () => openAccount(r.account.id);
    row.append(a);
  }
  const t = el("div", "item-text");
  t.append(el("b", "", r.title));
  if (r.line) t.append(el("div", "muted", r.line));
  row.append(t);
  if (r.buttons.length) {
    const bs = el("div", "item-btns");
    for (const b of r.buttons) bs.append(placeButton(b));
    row.append(bs);
  }
  return row;
}

function placeButton(b, values) {
  const x = el("button", b.primary ? "primary small" : "tool small", b.label);
  x.type = "button";
  if (b.tip) x.title = b.tip;
  x.dataset.act = JSON.stringify(b.act);  // found again after a redraw (placeAct)
  x.onclick = () => placeAct(b.act, values ? values() : null);
  return x;
}

function renderForm(fields) {
  const box = el("form", "place-form");
  const get = {};
  for (const f of fields) {
    const lab = el("label", "field field-" + f.kind);
    if (f.kind === "check") {
      const c = el("input");
      c.type = "checkbox";
      c.checked = !!f.value;
      lab.append(c, " ", f.label);
      get[f.name] = () => c.checked;
    } else if (f.kind === "checks") {
      if (f.label) lab.append(el("span", "", f.label));
      const boxes = f.choices.map(([v, words]) => {
        const c = el("input");
        c.type = "checkbox";
        c.checked = (f.value || []).includes(v);
        const l = el("label", "check");
        l.append(c, " ", words);
        lab.append(l);
        return [v, c];
      });
      get[f.name] = () => boxes.filter(([, c]) => c.checked).map(([v]) => v);
    } else if (f.kind === "file") {  // a picture to upload: read here, sent as base64
      lab.append(el("span", "", f.label));
      const inp = el("input");
      inp.type = "file";
      inp.accept = "image/*";
      let picked = null;
      inp.onchange = async () => {  // uploaded as the editor's pictures are; its token goes
        const file = inp.files && inp.files[0];
        picked = null;
        if (!file) return;
        try {
          const r = await fetch("/api/upload", { method: "POST", body: file, headers: {
            "X-Fedtail": "1", "X-Name": encodeURIComponent(file.name),
            "Content-Type": "application/octet-stream" } });
          const got = await r.json().catch(() => ({}));
          if (!r.ok) throw new Error(got.error || String(r.status));
          picked = { upload: got.token };
        } catch (e) { toast(e.message); }
      };
      lab.append(inp);
      get[f.name] = () => picked;
    } else if (f.kind === "choice") {
      lab.append(el("span", "", f.label));
      const sel = el("select");
      for (const [v, words] of f.choices) {
        const o = el("option", "", words);
        o.value = v;
        sel.append(o);
      }
      sel.value = f.value;
      lab.append(sel);
      get[f.name] = () => sel.value;
    } else {
      lab.append(el("span", "", f.label));
      const inp = el(f.kind === "text" ? "textarea" : "input");
      inp.value = f.value || "";
      if (f.kind === "text") inp.rows = 4;
      if (f.kind === "secret") { inp.type = "password"; inp.autocomplete = "new-password"; }
      lab.append(inp);
      get[f.name] = () => inp.value;
    }
    if (f.tip) {  // the whole explanation on hover, its last line (the option's name) under it
      lab.title = f.tip;
      lab.append(el("small", "field-tip", f.tip.split("\n").slice(-1)[0]));
    }
    box.append(lab);
  }
  const values = () => Object.fromEntries(Object.entries(get).map(([k, f]) => [k, f()]));
  return { box, values };
}

async function placeAct(act, values, confirmed, answer) {
  let r;
  // Drafts → Open of a set-aside new post: the core sets aside what "new" holds in its
  // place — hand it the page's own new-post text first, so that isn't lost
  if (act[0] === "drafts" && act[1] === "open") await flushDraft();
  try {
    // (in the drafts' turn: a save on its way would come over the draft just opened)
    r = await (act[0] === "drafts" ? draftCall : api)("/api/place", {
      act, values: values || {}, confirmed: !!confirmed,
      answer: answer === undefined ? null : answer });
  } catch (e) { toast(e.message); return; }
  if (r.confirm) { if (window.confirm(r.confirm)) await placeAct(act, values, true, answer); return; }
  if (r.ask) {
    const got = window.prompt(r.ask.title + "\n\n" + r.ask.question, r.ask.text || "");
    if (got !== null) await placeAct(act, values, confirmed, got);
    return;
  }
  // logged in from the login-only page: the page anew, now as this account
  if (state.loginOnly && act[0] === "login" && act[1] === "finish" && r.message) r.reload = true;
  if (r.reload) {  // another account now: the page anew (the cookie stays good)
    try { if (r.message) sessionStorage.setItem("fedtail-toast", r.message); } catch (e) { /* none */ }
    location.reload();
    return;
  }
  if (r.copy) await copyText(r.copy);
  if (r.message) toast(r.message);
  if (r.compose) composeFrom(r.compose, null);
  if (r.open) { openThing(r.open); if (!r.refresh) return; }
  if (r.refresh && state.place) {
    const pl = state.place;
    // the page drawn again where it was, the same button of the same row focused (↓ in
    // the lane editor moves it): not back at the top (10.11)
    const box = pl.into === "side" ? $("#side-body") : $("#posts");
    const top = box.scrollTop;
    await openPlace(pl.name, pl.arg, pl.tab, "", pl.into);
    if (state.place && state.place.name === pl.name) {
      box.scrollTop = top;
      const key = JSON.stringify(act);
      const again = [...box.querySelectorAll("button[data-act]")]
        .find((b) => b.dataset.act === key);
      if (again) again.focus({ preventScroll: true });
    }
    if (pl.into === "main") loadLanes();
  }
}

// ---- doing things -----------------------------------------------------------------------
const acting = new Set();  // "like:ID" on its way: a second press waits for the answer
async function act(action, p) {
  // (like and boost toggle: a double click or a key held down sent it twice — on and off)
  const mark = action + ":" + p.sid;
  if (acting.has(mark)) return;
  acting.add(mark);
  try { redraw(await api("/api/act", { action, id: p.sid })); }
  catch (e) { toast(e.message); }
  finally { acting.delete(mark); }
}

// ---- writing ------------------------------------------------------------------------------
// who sees the post, in the chooser. A circle made since the page was opened isn't in its
// list: added, with the core's words for it (label) — or, with none, the narrowest, said:
// an empty chooser would send with the default, maybe public
function setVis(v, label) {
  const s = $("#vis");
  state.visUnknown = false;
  s.value = v;
  if (s.selectedIndex < 0 && label) {
    s.add(new Option(label, v));
    s.value = v;
  }
  if (s.selectedIndex < 0) {
    s.value = "direct";
    toast(w("draft_circle_gone"));
  }
}

// the editor's draft is the core's (post.drafts_autosave, post.autosave_ms), as the
// windows and the phone keep it: the whole editor, a moment after the typing stops — the
// page kept the text alone in the browser, whatever the settings said (21.11)
// who sees it, as the server is told: "" while a reply's isn't known yet (draft_start on
// its way, or it failed) — the core decides then; the chooser's own was maybe public
const visNow = () => (state.visUnknown ? "" : $("#vis").value);

function draftSnap() {
  return { text: $("#text").value, cw: $("#cw").hidden ? "" : $("#cw").value,
           visibility: visNow(), language: $("#lang").value || null,
           sensitive: state.sensitive, pictures: picsChoice(), title: $("#post-title").value,
           poll: state.poll && !state.media.length ? {
             options: state.poll.options, expires_in: state.poll.expires_in,
             multiple: state.poll.multiple } : null };
}

function saveDraftSoon() {
  clearTimeout(state.draftTimer);
  state.draftTimer = 0;
  if (!state.draftKey || state.sending === state.turn) return;  // (sent: the core has it)
  const ms = ((state.me && state.me.editor) || {}).autosave_ms || 700;
  state.draftTimer = setTimeout(flushDraft, ms);
}

async function flushDraft() {  // what waits to be kept, kept now (Esc, Drafts → Open)
  if (!state.draftTimer) return;
  clearTimeout(state.draftTimer);
  state.draftTimer = 0;
  if (!state.draftKey) return;
  const turn = state.turn, words = draftWords();  // (now: another editor's after a wait)
  let failed = null;
  try {
    if (await draftCall("/api/draft_save", { key: words.key, snap: words.snap },
                        () => state.asideFailed === turn)) {
      if (state.saveFailed === turn) state.saveFailed = 0;
      return;
    }
  } catch (e) { failed = e; }
  if (state.dropped.has(turn)) return;
  if (state.sending === turn) return;  // on its way: send() keeps them if it fails
  if (state.turn !== turn) { keepLate(turn, words); return; }  // closed: nobody else has them
  state.saveFailed = turn;  // closing asks now (closeCompose); tried again
  if (!failed) return;
  hint(failed.message, true);  // (a toast is under the editor)
  if (!state.draftTimer) state.draftTimer = setTimeout(flushDraft, UNSAVED_MS);
}

function startFrom(st) {  // the core's start: the draft kept, or a reply's names
  if (st.text !== undefined) $("#text").value = st.text;
  // a reply's cursor stands after the mention, before the copy (post.reply_mentions = "cc")
  if (st.text !== undefined && typeof st.cursor === "number")
    $("#text").setSelectionRange(st.cursor, st.cursor);
  if (st.cw) { $("#cw").value = st.cw; showCw(true); }
  else if (st.restored) { $("#cw").value = ""; showCw(cwAtStart(), true); }  // taken off: stays off
  $("#post-title").value = st.title || "";
  if (st.language) { $("#lang").value = st.language; spellLang(); }
  setPics(st.pictures || "", st.pictures_label);
  state.sensitive = !!st.sensitive;
  if (st.poll) { state.poll = st.poll; drawPoll(); }
  if (st.hint) hint(st.hint);
  state.opened = editorMark();
  counter(true);
}

function compose(replyTo) {  // → false: the editor open already stays
  const d = $("#compose");
  if (d.open && !closeCompose()) return false;  // its words kept, or asked about
  clearTimeout(state.draftTimer);
  state.draftTimer = 0;
  state.draftKey = null;
  state.replyTo = replyTo || null;
  state.turn = (state.turn || 0) + 1;  // this editor: an answer to the one before isn't its
  state.visUnknown = false;
  $("#text").readOnly = false;
  state.edit = state.quote = null;
  state.invite = false;
  state.media = [];
  state.editMedia = [];
  state.poll = null;
  state.sensitive = false;
  state.parts = 1;
  state.check = null;
  drawAttached();
  drawPoll();
  $("#schedbox").hidden = true;
  $("#sched-at").value = "";
  $("#lang").value = (state.me.editor || {}).language || "";
  spellLang();
  setPics("");
  fillFrom(replyTo);
  const t = $("#text"), turn = state.turn;
  let at = null;  // where the cursor starts: the end, but a reply's copy (cc) stands after it
  $("#compose-title").textContent = replyTo ? w("reply") : w("web_new_post");
  const line = $("#reply-line");
  line.hidden = !replyTo;
  line.textContent = "";
  if (replyTo) {
    line.append(el("b", "", w("web_reply_to", { who: "@" + replyTo.account.handle })));
    if (replyTo.warning) line.append(el("div", "muted", "⚠ " + replyTo.warning));
    // the whole post, to select a piece of it and quote it with ❝ (post.quote_prefix)
    if (replyTo.html) line.append(el("div", "whole", plainOf(replyTo)));
    t.value = replyTo.reply_prefix || "";
    at = typeof replyTo.reply_cursor === "number" ? replyTo.reply_cursor : t.value.length;
    // who sees it and its warning: the core's (post.reply_never_wider, reply_warning),
    // as the windows and the phone start a reply — not a rule of the page's own
    $("#vis").value = state.me.visibility;
    state.visUnknown = true;  // till the core says, or the reader picks
    $("#cw").value = "";
    showCw(cwAtStart(), true);
    draftCall("/api/draft_start", { reply_to: replyTo.sid }).then((st) => {
      // another editor meanwhile
      if (state.turn !== turn || state.edit || state.quote || state.invite) return;
      state.draftKey = st.key;
      const typed = editorMark() !== state.opened;
      // the reader's own pick while it was asked stays theirs; a draft set aside takes its
      // own along (the core decides then, as for any not picked)
      if (st.visibility && state.visPicked !== turn && !(typed && st.restored)) setVis(st.visibility, st.visibility_label);
      if (!typed) startFrom(st);
      else if (st.restored) draftAside(st.key);
      else if (!$("#cw").value && st.cw) { $("#cw").value = st.cw; showCw(true); }
      showDrafts(st);
      keepTyped();
    }).catch(() => {});
  } else {
    t.value = "";
    $("#vis").value = state.me.visibility;
    // "New draft": the core says whether this editor may (a new post's, Drafts on)
    draftCall("/api/draft_start", {}).then((st) => {
      if (state.turn !== turn || state.edit || state.quote || state.invite) return;
      state.draftKey = st.key;
      const typed = editorMark() !== state.opened;
      if (!typed && !t.value) {
        if (st.visibility && state.visPicked !== turn) setVis(st.visibility, st.visibility_label);
        startFrom(st);
      } else if (st.restored) {  // typed before the answer: the draft kept isn't written over
        draftAside(st.key).then((r) => { if (r) showDrafts(r); });
      }
      state.shelvable = !!st.shelvable;
      showDrafts(st);
      keepTyped();
    }).catch(() => {});
  }
  state.shelvable = false;
  showDrafts({});
  if (!replyTo) { $("#cw").value = ""; showCw(cwAtStart(), true); }
  state.opened = editorMark();
  $("#quote-sel").hidden = !(replyTo && replyTo.html && state.me.quote_prefix);
  $("#vis").disabled = false;  // an edit before locked these (composeFrom)
  $("#attach").title = w("attach");
  $("#vis").title = w("web_visibility");
  state.editNote = "";
  hint("");
  counter();
  if (!d.open) d.showModal();
  balanceBar();
  t.focus();
  if (at === null) at = t.value.length;
  t.setSelectionRange(at, at);
}

// "Drafts (N)": the ones set aside, right in the editor (they were in ≡ only); the core
// counts them, the page only shows the button it is told of
function showDrafts(st) {
  state.drafts = st.drafts_waiting > 0 ? { label: st.drafts_label || "", n: st.drafts_waiting }
                                       : null;
  $("#compose-more").textContent = state.drafts ? "⋯ " + state.drafts.n : "⋯";
}

// the ⋯ by the Send button: what is not the post's way out — a new draft, the drafts,
// discard, close (ids kept on the items: the buttons they were)
function composeMore() {
  const items = [];
  if (state.shelvable) items.push([w("draft_shelve"), shelveDraft, w("draft_shelve_tip"),
                                   "draft-shelve"]);
  if (state.drafts) items.push([state.drafts.label, () => { if (closeCompose()) openPlace("drafts"); },
                                w("drafts_waiting_tip"), "drafts-open"]);
  if (items.length) items.push("-");
  items.push([w("discard"), discard, null, "discard"]);
  items.push([w("close") + " (Esc)", closeCompose, w("close_tip"), "compose-close-item"]);
  popup($("#compose-more"), items, $("#compose"));
}

// "New draft": the draft kept (as the page keeps it), set aside by the core, the editor clean
async function shelveDraft() {
  if (state.sending === state.turn) return;  // (the core has it: nothing here to keep)
  const turn = state.turn, words = draftWords();
  $("#text").readOnly = true;  // what was typed now would be cleared unkept
  try {
    const r = await draftCall("/api/draft_shelve", { key: "new", snap: words.snap });
    if (state.turn !== turn) return;  // another editor stands there now
    showDrafts(r);
    if (!r.key && $("#text").value.trim()) return;  // (not kept: not cleared either)
  } catch (e) {
    if (state.turn === turn) hint(e.message, true);
    else if (!state.dropped.has(turn)) toDrafts(words);
    return;
  } finally {
    if (state.turn === turn) $("#text").readOnly = false;
  }
  clearTimeout(state.checkTimer);
  clearTimeout(state.draftTimer);
  state.draftTimer = 0;
  $("#text").value = "";
  $("#cw").value = "";
  showCw(cwAtStart(), true);
  state.media = [];
  state.poll = null;
  state.sensitive = false;
  drawAttached();
  drawPoll();
  counter();
  state.opened = editorMark();
  hint(w("draft_shelved"));
  $("#text").focus();
}

// the emoji picker: the standard ones by group, my server's by category (the core searches)
const emojiPick = { tab: "standard", data: null, timer: 0, seq: 0 };

function insertAtCursor(text) {
  const t = $("#text");
  const a = t.selectionStart === null ? t.value.length : t.selectionStart;
  const b = t.selectionEnd === null ? a : t.selectionEnd;
  t.setRangeText(text, a, b, "end");
  t.dispatchEvent(new Event("input", { bubbles: true }));  // the count, the draft
  t.focus();
}

async function openEmoji() {
  $("#emoji-search").value = "";
  emojiPick.tab = "standard";
  $("#emoji-dlg").showModal();
  await loadEmoji();
  $("#emoji-search").focus();
}

async function loadEmoji() {
  const seq = ++emojiPick.seq;
  let r;
  try { r = await api("/api/emoji?q=" + encodeURIComponent($("#emoji-search").value.trim())); }
  catch (e) { toast(e.message); return; }
  if (seq !== emojiPick.seq) return;
  emojiPick.data = r;
  drawEmoji();
}

function drawEmoji() {
  const r = emojiPick.data || { items: [], standard: [] };
  const hasStd = (r.standard || []).length > 0 || !!$("#emoji-search").value.trim();
  const tabs = $("#emoji-tabs");
  tabs.textContent = "";
  if (!hasStd) emojiPick.tab = "server";
  if (hasStd) {
    for (const [id, label] of [["standard", w("emoji_tab_standard")],
                               ["server", w("emoji_tab_server")]]) {
      const b = el("button", "tool" + (emojiPick.tab === id ? " on" : ""), label);
      b.type = "button";
      b.setAttribute("role", "tab");
      b.onclick = () => { emojiPick.tab = id; drawEmoji(); };
      tabs.append(b);
    }
  }
  const body = $("#emoji-body");
  body.textContent = "";
  const pick = (text) => { $("#emoji-dlg").close(); insertAtCursor(text); };
  if (emojiPick.tab === "standard") {
    for (const g of r.standard || []) {
      if (g.title) body.append(el("h3", "", g.title));
      const grid = el("div", "grid");
      for (const e of g.items) {
        const b = el("button", "em", e.char);
        b.type = "button";
        b.title = ":" + e.code + ":";
        b.onclick = () => pick(e.char);
        grid.append(b);
      }
      body.append(grid);
    }
    if (!body.children.length) body.append(el("div", "muted", w("emoji_none")));
    return;
  }
  const q = $("#emoji-search").value.trim().toLowerCase().replace(/^:|:$/g, "");
  const items = (r.items || []).filter((e) => !q || e.code.toLowerCase().includes(q));
  if (!(r.items || []).length) { body.append(el("div", "muted", w("emoji_server_none"))); return; }
  if (!items.length) { body.append(el("div", "muted", w("emoji_none"))); return; }
  const groups = new Map();
  for (const e of items) {
    if (!groups.has(e.category)) groups.set(e.category, []);
    groups.get(e.category).push(e);
  }
  for (const [cat, es] of groups) {
    if (cat) body.append(el("h3", "", cat));
    const grid = el("div", "grid");
    for (const e of es) {
      const b = el("button", "em");
      b.type = "button";
      b.title = ":" + e.code + ":";
      const img = el("img");
      img.src = e.url;
      img.alt = ":" + e.code + ":";
      img.loading = "lazy";
      b.append(img);
      b.onclick = () => pick(":" + e.code + ": ");
      grid.append(b);
    }
    body.append(grid);
  }
}

// all accounts in one window: whom it goes from — the account that got the post replied
// to (its id says: "work~…"), the main one for a new post; whole @name@server each
function fillFrom(replyTo) {
  const sel = $("#from");
  const accounts = (state.me.editor || {}).accounts || [];
  sel.hidden = accounts.length < 2 || !!state.edit;
  if (sel.hidden) return;
  sel.textContent = "";
  for (const [key, label] of accounts) {
    const o = el("option", "", label);
    o.value = key;
    sel.append(o);
  }
  const sid = replyTo ? String(replyTo.sid || "") : "";
  const tag = sid.includes("~") ? sid.split("~")[0] : "";
  sel.value = accounts.some(([k]) => k === tag) ? tag : "";
  sel.dataset.first = sel.value;
  sel.title = w("post_from_tip");
}

function showCw(on, quiet) {
  $("#cw").hidden = !on;
  $("#cw-toggle").classList.toggle("on", on);
  balanceBar();
  if (on && !quiet) $("#cw").focus();
}

// post.editor_parts: what is left out is hidden, and told apart for balanceBar; they stay
// in the page (the selects still hold the value that goes with the post)
function editorParts() {
  for (const [id, word] of [["#attach", "attach"], ["#emoji-pick", "emoji"],
                            ["#poll-toggle", "poll"], ["#cw-toggle", "cw"]]) {
    $(id).hidden = !editorOn(word);
    if (!editorOn(word)) $(id).dataset.out = "1";
  }
  $("#vis").hidden = !editorOn("visibility");
  $("#lang").hidden = !editorOn("language");
  $("#compose-form .dlg-head").hidden = !editorOn("title");
  $("#compose-more").hidden = !editorOn("more");
}

// post.cw_field: the warning's field shown in every new editor, as the windows'
const focusPoint = () => ((state.me || {}).editor || {}).focus_point !== false;
const cwAtStart = () => !!((state.me || {}).editor || {}).cw_field;

// post.editor_parts: is this control of the editor drawn (the core's list, as me() says)
const editorOn = (word) => {
  const parts = ((state.me || {}).editor || {}).parts;
  return !parts || parts.includes(word);  // no facts yet: everything is drawn
};

// the count by the text (post.char_counter): drawn as the core's last check said (counter,
// over_line: a chain's longest part counts, not the whole text); before the first answer
// only the plain length, and only for "always"
function showCount() {
  const ed = state.me.editor || {};
  const from = $("#from").hidden ? null : $("#from").value;
  const limit = (from !== null && ed.limits && ed.limits[from]) || ed.limit;
  const c = state.check;
  const n = [...$("#text").value].length + [...$("#cw").value].length;  // as typed
  const shown = c ? c.counter : (ed.char_counter || "always") === "always";
  const over = c ? c.over : !!limit && n > limit;  // the core: a chain is not over
  $("#chars").textContent = shown && n && limit ? n + " / " + limit : "";
  $("#chars").classList.toggle("over", over);
  // over the limit with no count: a line of its own, the server will not take the post
  state.overLine = c ? c.over_line : "";
  drawHint();
}

function counter(quiet) {
  showCount();
  // typed: kept a moment after (the core's draft); an input event isn't "quiet"
  if (quiet !== true) saveDraftSoon();
  clearTimeout(state.checkTimer);  // the chain and the #CamelCase hint, as the windows count
  state.checkTimer = setTimeout(checkText, 400);
}

// the line under the text: an edit's note, how many posts a chain makes, #CamelCase
// post.editor_parts without "hints": only what matters (a text over the limit, whom a private
// answer brings in, a chain's parts) stays; the tips (an edit's note, a draft kept) go
function hint(extra, matters) {
  state.hintExtra = extra || "";
  state.hintMatters = !!matters;
  drawHint();
}

function drawHint() {
  const tips = editorOn("hints");
  const line = [state.overLine, tips ? state.editNote : "",
                tips || state.hintMatters ? state.hintExtra : ""].filter(Boolean).join(" · ");
  $("#compose-hint").textContent = line;
  $("#compose-hint").hidden = !line;
}

async function checkText() {
  const text = $("#text").value;
  if (!$("#compose").open) return;
  if (!text.trim()) { state.parts = 1; state.check = null; hint(""); showCount(); return; }
  try {
    const r = await api("/api/compose_check", { text, cw: $("#cw").hidden ? "" : $("#cw").value,
      reply_to: state.replyTo ? state.replyTo.sid : "", visibility: $("#vis").value,
      account: $("#from").hidden ? null : $("#from").value });
    state.parts = r.parts;
    state.check = r;  // the core's count: n, over, counter, over_line
    hint([r.newcomers, r.chain, r.camel].filter(Boolean).join(" · "), true);
    $("#compose-hint").classList.toggle("newcomer", !!r.newcomers);
    showCount();
  } catch (e) { /* the local counter stands */ }
}

function closeCompose() {
  const facts = (state.me && state.me.editor) || {};
  // nothing is kept (post.drafts_autosave off, the core gave the draft no name or could not
  // be reached): what
  // was typed — a warning, a picture too, not only names put in — is asked about first
  if ((facts.autosave === false || !state.draftKey || state.saveFailed === state.turn) &&
      $("#compose").open &&
      state.sending !== state.turn && editorMark() !== state.opened && editorHolds()) {
    if (!window.confirm(w("discard_q"))) return false;
    dropDraft();
  }
  flushDraft();  // Esc or ×: what was typed is kept now, not lost to the timer
  state.turn = (state.turn || 0) + 1;  // closed: what comes late is no editor's
  $("#compose").close();
  state.replyTo = state.edit = state.quote = null;
  $("#posts").focus();
  return true;
}

function dropKept(key, turn) {
  draftCall("/api/draft_drop", { key }, () => state.asideFailed === turn)
    .catch((e) => { toast(e.message); tryLater("/api/draft_drop", { key }); });
}

// "Discard": the text and its draft gone, after a question (as the windows ask)
function dropDraft() {  // thrown away: the draft too (none known yet — none shown: it stays)
  clearTimeout(state.draftTimer);
  state.draftTimer = 0;
  const turn = state.turn;
  state.dropped.add(turn);  // nothing late brings it back
  if (state.draftKey)
    dropKept(state.draftKey, turn);
}

function discard() {
  if ($("#text").value.trim() && !window.confirm(w("discard_q"))) return;
  dropDraft();
  $("#text").value = "";
  $("#post-title").value = "";
  $("#cw").value = "";
  state.media = [];
  state.poll = null;
  state.opened = editorMark();  // asked already
  closeCompose();
}

function postBody(extra) {
  return Object.assign({
    text: $("#text").value.trim(), reply_to: state.replyTo ? state.replyTo.sid : null,
    visibility: visNow(), cw: $("#cw").hidden ? "" : $("#cw").value,
    title: $("#post-title").hidden ? "" : $("#post-title").value,
    lang: $("#lang").value, edit: state.edit, quote: state.quote,
    invite: state.invite, pictures: picsChoice(),
    media: state.media.map((m) => ({ token: m.token, alt: m.alt, focus: m.focus || null,
                                     cover: m.cover ? m.cover.token : null })),
    media_edit: state.edit ? (state.editMedia || []).map((m) => ({
      id: m.id, alt: m.alt, focus: m.focus || null })) : null,
    sensitive: state.sensitive && state.media.length > 0,
    poll: state.poll && !state.media.length ? {
      options: state.poll.options, expires_in: state.poll.expires_in,
      multiple: state.poll.multiple } : null,
    scheduled_at: $("#schedbox").hidden ? null : ($("#sched-at").value || null),
    account: $("#from").hidden ? null : $("#from").value }, extra || {});
}

async function send(e, extra) {
  if (e) e.preventDefault();
  const body = postBody(extra);
  if (state.busy) return;
  // pictures alone are a post (the server's rule); nothing at all: said, not silence
  if (!body.text && !body.media.length && !(body.media_edit || []).length) {
    hint(w("post_empty"), true);
    return;
  }
  const words = draftWords();
  clearTimeout(state.draftTimer);  // the core drops the draft once it is out
  state.draftTimer = 0;
  state.busy = true;
  $("#send").disabled = true;
  $("#text").readOnly = true;  // what was typed now would go with the editor
  const turn = state.sending = state.turn, open = () => state.turn === turn && $("#compose").open;
  try {
    // a save on its way first: after the post it would come back; and a draft found there
    // meanwhile is set aside first: the core keeps these words under its name
    for (let q = null; q !== draftQueue;) { q = draftQueue; await q; }
    if (state.turn === turn && state.draftKey) words.key = state.draftKey;
    if (!words.key) {  // it never said what is kept there: aside, unseen as it is, or not sent
      words.key = (await draftCall("/api/draft_aside", { of: words.of })).at;
      if (state.turn === turn) state.draftKey = words.key;
    }
    const r = await api("/api/post", body);
    if ((r.ask_alt || r.ask_lang) && !open()) {  // left meanwhile: nobody to ask, not sent
      if (!state.dropped.has(turn) && await toDrafts(words)) toast(w("draft_shelved"));
      return;
    }
    if (r.ask_alt) {  // a picture without a description: ask first (post.alt_reminder)
      state.busy = false;
      if (window.confirm(r.ask_alt.text + "\n\n" + r.ask_alt.send + "?")) {
        return await send(null, Object.assign({}, extra, { alt_ok: true }));
      }
      const bare = [...$("#attached").querySelectorAll("input")].find((i) => !i.value.trim());
      if (bare) bare.focus();
      return;
    }
    if (r.ask_lang) {  // the text reads as another language (post.lang_check)
      state.busy = false;
      const more = Object.assign({}, extra, { alt_ok: true, lang_ok: true });
      if (window.confirm(r.ask_lang.text + "\n\n" + r.ask_lang.switch + "?")) {
        const sel = $("#lang");
        if (![...sel.options].some((o) => o.value === r.ask_lang.lang)) {
          sel.add(new Option(r.ask_lang.lang, r.ask_lang.lang));
        }
        sel.value = r.ask_lang.lang;
        return await send(null, more);
      }
      if (window.confirm(r.ask_lang.send + "?")) return await send(null, more);
      return;
    }
    toast(r.message || w("sent"));
    if (open()) {  // closed meanwhile, another begun: that one stays
      $("#text").value = "";
      clearTimeout(state.draftTimer);  // (a warning left in it is no draft)
      state.draftTimer = 0;
      closeCompose();
    }
    // the thread open beside: drawn again with my answer (or my edit) in it — it showed
    // only after opening the thread anew (29.10)
    const th = state.thread;
    if (th && state.side === th.token) openThread(th.id, th.at, r.id || undefined, false, true);
  } catch (err) {
    toast(err.message);
    // still in its editor: the draft is the editor's again
    if (open() && err.draft) await draftCall("/api/draft_back", { at: err.draft }).catch(() => {});
    // left meanwhile, and the core may never have had it (kept already: it stays as it is)
    else if (!open() && !err.draft && !state.dropped.has(turn)) await toDrafts(words);
    if (open()) hint(err.message, true);  // (a toast is under the editor)
  } finally {
    state.busy = false;
    $("#send").disabled = false;
    state.sending = 0;
    if (state.turn === turn) $("#text").readOnly = false;
    if (open() && $("#text").value.trim()) saveDraftSoon();  // (a warning typed meanwhile)
  }
}

// "Preview": the post as it will read, Markdown or plain, a chain in its parts
async function preview() {
  const text = $("#text").value.trim();
  if (!text) return;
  const lang = $("#lang");
  try {
    const r = await api("/api/preview", {
      text, cw: $("#cw").hidden ? "" : $("#cw").value, media: state.media.length,
      visibility_words: $("#vis").selectedOptions[0] ? $("#vis").selectedOptions[0].textContent : "",
      lang_words: lang.value && lang.selectedOptions[0] ? lang.selectedOptions[0].textContent : "" });
    $("#preview-title").textContent = r.title;
    $("#preview-head").textContent = r.head;
    const body = $("#preview-body");
    body.textContent = "";
    if (r.cw) body.append(el("div", "warning", "⚠ " + r.cw));
    r.parts.forEach((html, i) => {
      const part = el("div", "pv-part");
      if (r.parts.length > 1) part.append(el("div", "muted", (i + 1) + "/" + r.parts.length));
      const inner = el("div", "content");
      inner.innerHTML = html;  // the server's own safe HTML (mdhtml / escaped)
      part.append(inner);
      body.append(part);
    });
    $("#preview-back").textContent = r.back;
    $("#preview-send").textContent = r.send;
    $("#preview-dlg").showModal();
  } catch (e) { toast(e.message); }
}

// this post's pictures (post.picture_presets): a preset, or one's own ("jpeg 70 480")
// asked for and checked by the core — the settings untouched (a tester, 100)
function picsChoice() {
  const v = $("#pics").value;
  return v && !v.startsWith("\x00") ? v : "";
}

function setPics(choice, label) {
  const sel = $("#pics");
  if (choice && ![...sel.options].some((o) => o.value === choice)) {
    const o = el("option", "", label || choice);
    o.value = choice;
    o.dataset.own = "1";
    sel.insertBefore(o, sel.lastElementChild);  // before "One's own…"
  }
  sel.value = choice;
  sel.dataset.was = sel.value;
}

async function ownPictures() {
  const sel = $("#pics");
  const text = window.prompt(w("pics_own_q"), sel.dataset.was || "");
  if (text === null) { sel.value = sel.dataset.was || ""; return; }
  try {
    const r = await api("/api/pictures_choice", { text });
    setPics(r.choice, r.label);
    saveDraftSoon();
  } catch (e) { toast(e.message); sel.value = sel.dataset.was || ""; }
}

// "Another language…": a code asked for, kept in the list from then on
async function otherLanguage() {
  const sel = $("#lang");
  const was = sel.dataset.was || "";
  const code = window.prompt(w("lang_other_title") + "\n" + w("lang_other_ask"), "");
  if (!code) { sel.value = was; return; }
  try {
    const r = await api("/api/add_language", { code });
    if (![...sel.options].some((o) => o.value === r.code)) {
      const o = el("option", "", r.label);
      o.value = r.code;
      sel.insertBefore(o, sel.lastElementChild);  // before "Another language…"
    }
    sel.value = r.code;
  } catch (e) { toast(e.message); sel.value = was; }
  sel.dataset.was = sel.value;
}

// a click on an attached picture: where the main thing is (focus, -1…1, y up)
function aimFocus(m, img, e) {
  const box = img.getBoundingClientRect();
  const x = ((e.clientX - box.left) / box.width) * 2 - 1;
  const y = 1 - ((e.clientY - box.top) / box.height) * 2;
  m.focus = [Math.round(x * 100) / 100, Math.round(y * 100) / 100];
  drawAttached();
}

function focusWords(m) {
  const sign = (v) => (v >= 0 ? "+" : "") + v.toFixed(2);
  return m.focus ? w("focus_at", { x: sign(m.focus[0]), y: sign(m.focus[1]) }) : w("focus_none");
}

// ---- the editor's extras: pictures with descriptions, a poll, later ---------------------
async function attachFiles(files) {
  // an edit sends no new pictures: shown, they went nowhere — it says so instead
  if (state.edit) { if (files.length) toast(w("edit_media_kept")); return; }
  const max = (state.me.editor || {}).max_media || 4;
  for (const f of files) {
    if (state.media.length >= max) { toast(w("media_limit", { n: max })); break; }
    try {
      const r = await fetch("/api/upload", { method: "POST", body: f, headers: {
        "X-Fedtail": "1", "X-Name": encodeURIComponent(f.name), "Content-Type": "application/octet-stream" } });
      const got = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(got.error || String(r.status));
      state.media.push({ token: got.token, alt: "", name: f.name, type: f.type || "",
                         url: f.type.startsWith("image/") ? URL.createObjectURL(f) : "" });
    } catch (e) { toast(e.message); }
  }
  if (state.media.length) { state.poll = null; drawPoll(); }
  drawAttached();
}

// a picture for a video's or a sound's cover: uploaded as attachments are, sent with it
async function pickCover(m) {
  const inp = el("input");
  inp.type = "file";
  inp.accept = "image/*";
  inp.onchange = async () => {
    const f = inp.files && inp.files[0];
    if (!f) return;
    try {
      const r = await fetch("/api/upload", { method: "POST", body: f, headers: {
        "X-Fedtail": "1", "X-Name": encodeURIComponent(f.name),
        "Content-Type": "application/octet-stream" } });
      const got = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(got.error || String(r.status));
      m.cover = { token: got.token, name: f.name };
      drawAttached();
    } catch (e) { toast(e.message); }
  };
  inp.click();
}

// my post's own pictures in the editor of an edit: their words and focus, nothing else
function drawEditMedia(box) {
  for (const m of state.editMedia || []) {
    const cell = el("div", "att");
    if (m.url && m.kind === "image") {
      const pic = el("div", "aim");
      const img = el("img");
      img.src = m.url;
      img.alt = m.alt;
      // post.focus_point: a click sets where the main thing is (off: the picture alone)
      img.title = focusPoint() ? w("focus_tip") : m.alt || "";
      img.referrerPolicy = "no-referrer";
      if (focusPoint()) img.onclick = (e) => aimFocus(m, img, e);
      pic.append(img);
      if (m.focus) {
        const dot = el("span", "focus-mark");
        dot.style.left = ((m.focus[0] + 1) * 50) + "%";
        dot.style.top = ((1 - m.focus[1]) * 50) + "%";
        pic.append(dot);
      }
      cell.append(pic, el("span", "muted small", focusWords(m)));
    } else cell.append(el("span", "muted", "▣ " + (m.kind || "")));
    const alt = el("input");
    alt.placeholder = w("alt_prompt");
    alt.title = w("alt_title");
    alt.value = m.alt;
    alt.oninput = () => { m.alt = alt.value; };
    cell.append(alt);
    box.append(cell);
  }
}

// the strip under the text: there only when something is attached (or being edited)
function syncStrip() {
  $("#strip").hidden = $("#attached").hidden;
  balanceBar();
}

function drawAttached() {
  const box = $("#attached");
  box.textContent = "";
  if (state.edit && (state.editMedia || []).length) {
    box.hidden = false;
    drawEditMedia(box);
    syncStrip();
    return;
  }
  box.hidden = !state.media.length;
  syncStrip();
  $("#sensitive").hidden = !state.media.length;
  $("#sensitive").classList.toggle("on", state.sensitive);
  $("#poll-toggle").disabled = state.media.length > 0;  // pictures or a poll
  state.media.forEach((m, i) => {
    const cell = el("div", "att");
    if (m.url) {
      const pic = el("div", "aim");
      const img = el("img");
      img.src = m.url;
      img.alt = m.alt;
      img.title = focusPoint() ? w("focus_tip") : m.alt || "";
      if (focusPoint()) img.onclick = (e) => aimFocus(m, img, e);
      pic.append(img);
      if (m.focus) {  // the mark where the crop will centre
        const dot = el("span", "focus-mark");
        dot.style.left = ((m.focus[0] + 1) * 50) + "%";
        dot.style.top = ((1 - m.focus[1]) * 50) + "%";
        pic.append(dot);
      }
      const where = el("button", "tool small", focusWords(m));
      where.type = "button";
      where.title = w("focus_centre");
      where.onclick = () => { m.focus = null; drawAttached(); };
      cell.append(pic, where);
      if (imageEditable(m)) {  // "Edit the picture…": crop, turn, lighter, marks (common/imageedit)
        const edit = el("button", "tool small img-edit", w("img_edit"));
        edit.type = "button";
        edit.title = w("img_edit_tip");
        edit.onclick = () => editPicture(m);
        cell.append(edit);
      }
    } else {
      cell.append(el("span", "muted", "▣ " + m.name));
      if (/^(video|audio)\//.test(m.type || "")) {  // a cover for it, as the windows offer
        const cov = el("button", "tool small",
                       m.cover ? w("media_cover_set", { name: m.cover.name }) : w("media_cover"));
        cov.type = "button";
        cov.title = w("media_cover_tip");
        cov.onclick = () => pickCover(m);
        cell.append(cov);
      }
    }
    const alt = el("input");
    alt.placeholder = w("alt_prompt");
    alt.value = m.alt;
    alt.oninput = () => { m.alt = alt.value; };
    const x = el("button", "tool", "✕");
    x.type = "button";
    x.title = w("detach");
    x.onclick = () => { state.media.splice(i, 1); drawAttached(); };
    cell.append(alt, x);
    box.append(cell);
  });
}

// ---- "Edit the picture…" (common/imageedit): the page only collects the edit — turned,
// cropped, lighter, marked — the core draws it (the preview shown here and the copy sent),
// the same as the windows' and the phone's editors (a tester, 102)
const IMG_TOOLS = ["crop", "rect", "ellipse", "line", "arrow", "pen", "text"];
const IMG_WIDTHS = [[0.003, "img_thin"], [0.006, "img_medium"], [0.012, "img_thick"]];

function imageEditable(m) {  // a still picture, the core can edit (Pillow), the button is on
  const ie = ((state.me || {}).editor || {}).image_edit;
  const low = String(m.token || "").toLowerCase();
  return !!(ie && ie.button !== false && low && (ie.exts || []).some((e) => low.endsWith(e)));
}

function editPicture(m) {
  const ed = { rotate: 0, marks: [], crop: null, brightness: 1, contrast: 1 };
  let undos = [];  // what each step was: "mark", "crop"
  let tool = "rect";
  let color = "#e02020";
  let width = 0.006;
  let drag = null;  // [tool, points]
  let asked = 0;  // the newest preview asked for: an older answer is dropped
  let timer = null;
  const d = el("dialog");
  d.id = "imgedit-dlg";
  const f = el("form");
  f.method = "dialog";
  f.append(el("h3", "", w("img_edit_title")));
  const tools = el("div", "imgedit-row");
  const toolBtns = [];
  for (const t of IMG_TOOLS) {
    const b = el("button", "tool", w("img_" + t));
    b.type = "button";
    b.dataset.tool = t;
    b.onclick = () => { tool = t; toolBtns.forEach((x) => x.classList.toggle("on", x === b)); };
    b.classList.toggle("on", t === tool);
    toolBtns.push(b);
    tools.append(b);
  }
  const pick = el("input");
  pick.type = "color";
  pick.value = color;
  pick.title = w("img_color");
  pick.setAttribute("aria-label", w("img_color"));
  pick.oninput = () => { color = pick.value; };
  const thick = el("select");
  for (const [v, key] of IMG_WIDTHS) {
    const o = el("option", "", w(key));
    o.value = String(v);
    thick.append(o);
  }
  thick.value = String(width);
  thick.onchange = () => { width = Number(thick.value); };
  tools.append(pick, thick);
  const stage = el("div", "imgedit-stage");
  const img = el("img");
  img.alt = "";
  const canvas = el("canvas");
  stage.append(img, canvas);
  const adjust = el("div", "imgedit-row");
  const turn = el("button", "tool", "↻ " + w("img_rotate"));
  turn.type = "button";
  turn.onclick = () => {  // what was marked or cut stands on the turned picture: turned too
    ed.rotate = (ed.rotate + 90) % 360;
    ed.marks = ed.marks.map((k) => Object.assign({}, k, { points: k.points.map(([x, y]) => [1 - y, x]) }));
    if (ed.crop) { const [x0, y0, x1, y1] = ed.crop; ed.crop = [1 - y1, x0, 1 - y0, x1]; }
    redraw();
  };
  const slider = (key, prop) => {
    const lab = el("label", "imgedit-slider", w(key) + " ");
    const s = el("input");
    s.type = "range";
    s.min = "25";
    s.max = "300";
    s.value = "100";
    s.dataset.prop = prop;
    s.oninput = () => { ed[prop] = Number(s.value) / 100; redrawSoon(); };
    lab.append(s);
    adjust.append(lab);
    return s;
  };
  adjust.append(turn);
  const bright = slider("img_bright", "brightness");
  const contrast = slider("img_contrast", "contrast");
  const undo = el("button", "tool", w("img_undo"));
  undo.type = "button";
  undo.onclick = () => {
    const what = undos.pop();
    if (what === "mark") ed.marks.pop();
    else if (what === "crop") ed.crop = null;
    else return;
    redraw();
  };
  const reset = el("button", "tool", w("img_reset"));
  reset.type = "button";
  reset.onclick = () => {
    Object.assign(ed, { rotate: 0, marks: [], crop: null, brightness: 1, contrast: 1 });
    undos = [];
    bright.value = contrast.value = "100";
    redraw();
  };
  adjust.append(undo, reset);
  const foot = el("div", "dlg-foot");
  const cancel = el("button", "tool", w("web_cancel"));
  cancel.type = "button";
  const ok = el("button", "primary", w("tui_submit"));
  ok.type = "button";
  foot.append(cancel, ok);
  f.append(tools, stage, adjust, foot);
  d.append(f);
  let closed = false;
  const finish = () => { if (closed) return; closed = true; clearTimeout(timer); d.close(); d.remove(); };
  cancel.onclick = finish;
  d.addEventListener("close", finish);
  ok.onclick = async () => {
    ok.disabled = true;
    try {
      const r = await api("/api/image_apply", { token: m.token, edit: ed });
      m.token = r.token;
      m.url = "data:image/png;base64," + r.png;
      m.focus = null;  // a crop moved what it pointed at: set anew
      finish();
      drawAttached();
    } catch (e) { toast(e.message); ok.disabled = false; }
  };

  // the picture as the core makes it, without the crop: that is drawn over it, dimmed
  async function redraw() {
    clearTimeout(timer);
    const n = ++asked;
    try {
      const r = await api("/api/image_preview", { token: m.token, edit: Object.assign({}, ed, { crop: null }),
                                                  side: 1024 });
      if (n !== asked || closed) return;
      img.src = "data:image/png;base64," + r.png;
    } catch (e) { if (n === asked) toast(e.message); }
  }
  function redrawSoon() { clearTimeout(timer); timer = setTimeout(redraw, 120); }
  function fit() {  // the overlay as big as the picture shown
    canvas.width = img.clientWidth;
    canvas.height = img.clientHeight;
    overlay();
  }
  img.onload = fit;
  function overlay() {
    const c = canvas.getContext("2d");
    const W = canvas.width;
    const H = canvas.height;
    c.clearRect(0, 0, W, H);
    if (ed.crop) {
      const [x0, y0, x1, y1] = ed.crop;
      c.fillStyle = "rgba(0,0,0,.55)";
      c.fillRect(0, 0, W, y0 * H);
      c.fillRect(0, y1 * H, W, H - y1 * H);
      c.fillRect(0, y0 * H, x0 * W, (y1 - y0) * H);
      c.fillRect(x1 * W, y0 * H, W - x1 * W, (y1 - y0) * H);
      c.strokeStyle = "#fff";
      c.setLineDash([5, 4]);
      c.lineWidth = 1;
      c.strokeRect(x0 * W, y0 * H, (x1 - x0) * W, (y1 - y0) * H);
    }
    if (!drag || drag[1].length < 2) return;
    const [t, pts] = drag;
    const p = pts.map(([x, y]) => [x * W, y * H]);
    c.strokeStyle = color;
    c.lineWidth = 2;
    c.setLineDash(t === "crop" ? [5, 4] : []);
    const [a, b] = [p[0], p[p.length - 1]];
    c.beginPath();
    if (t === "crop" || t === "rect") c.rect(Math.min(a[0], b[0]), Math.min(a[1], b[1]),
                                             Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1]));
    else if (t === "ellipse") c.ellipse((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, Math.abs(b[0] - a[0]) / 2,
                                        Math.abs(b[1] - a[1]) / 2, 0, 0, Math.PI * 2);
    else if (t === "pen") { c.moveTo(...p[0]); p.slice(1).forEach((q) => c.lineTo(...q)); }
    else { c.moveTo(...a); c.lineTo(...b); }
    c.stroke();
  }
  const frac = (e) => {
    const box = canvas.getBoundingClientRect();
    return [(e.clientX - box.left) / Math.max(1, box.width), (e.clientY - box.top) / Math.max(1, box.height)];
  };
  canvas.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    const at = frac(e);
    if (tool === "text") {
      const text = (window.prompt(w("img_text_q"), "") || "").trim();
      if (text) addMark({ kind: "text", points: [at], text, color, size: width * 8 });
      return;
    }
    canvas.setPointerCapture(e.pointerId);
    drag = [tool, [at]];
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const at = frac(e);
    if (drag[0] === "pen") drag[1].push(at);
    else drag[1][1] = at;
    overlay();
  });
  const release = (e) => {
    if (!drag) return;
    const [t, pts] = drag;
    drag = null;
    const all = t === "pen" ? pts : [pts[0], frac(e)];
    if (t === "crop") {
      const [[x0, y0], [x1, y1]] = all;
      const box = [Math.min(x0, x1), Math.min(y0, y1), Math.max(x0, x1), Math.max(y0, y1)]
        .map((v) => Math.min(1, Math.max(0, v)));
      if (box[2] - box[0] >= 0.01 && box[3] - box[1] >= 0.01) { ed.crop = box; undos.push("crop"); }
      overlay();
      return;
    }
    if (all.length < 2) { overlay(); return; }
    addMark({ kind: t, points: all, color, width });
  };
  canvas.addEventListener("pointerup", release);
  canvas.addEventListener("pointercancel", () => { drag = null; overlay(); });
  function addMark(mark) {
    ed.marks.push(mark);
    undos.push("mark");
    redraw();
  }
  const onResize = () => { if (closed) window.removeEventListener("resize", onResize); else fit(); };
  window.addEventListener("resize", onResize);
  document.body.append(d);
  d.showModal();
  redraw();
}

function drawPoll() {
  const box = $("#pollbox");
  box.textContent = "";
  box.hidden = !state.poll;
  $("#attach").disabled = !!state.poll;
  balanceBar();
  if (!state.poll) return;
  const ed = state.me.editor || {};
  state.poll.options.forEach((o, i) => {
    const inp = el("input");
    inp.placeholder = w("poll_option", { n: i + 1 });
    inp.value = o;
    inp.oninput = () => { state.poll.options[i] = inp.value; };
    box.append(inp);
  });
  const row = el("div", "row");
  if (state.poll.options.length < (ed.max_options || 4)) {
    const more = el("button", "tool", "+");
    more.type = "button";
    more.onclick = () => { state.poll.options.push(""); drawPoll(); };
    row.append(more);
  }
  const len = el("select");
  for (const [secs, label] of ed.poll_lengths || []) {
    const o = el("option", "", label);
    o.value = secs;
    len.append(o);
  }
  len.value = state.poll.expires_in;
  len.onchange = () => { state.poll.expires_in = Number(len.value); };
  const multi = el("label", "check");
  const c = el("input");
  c.type = "checkbox";
  c.checked = state.poll.multiple;
  c.onchange = () => { state.poll.multiple = c.checked; };
  multi.append(c, " ", w("poll_several"));
  row.append(len, multi);
  box.append(row);
}

// ---- the command line (Point) ----------------------------------------------------------
// ↑ ↓ in the command line: the lines run before, as the windows' (the server keeps
// them — common/commands.History; here only where in them the line stands)
const cmdHist = { lines: null, at: 0 };
async function cmdHistory(step) {
  if (!cmdHist.lines) {
    try { cmdHist.lines = (await api("/api/cmd_history")).lines || []; }
    catch (err) { cmdHist.lines = []; }
    cmdHist.at = cmdHist.lines.length;
  }
  if (!cmdHist.lines.length) return;
  cmdHist.at = Math.max(0, Math.min(cmdHist.lines.length, cmdHist.at + step));
  const c = $("#cmd");
  c.value = cmdHist.at < cmdHist.lines.length ? cmdHist.lines[cmdHist.at] : "";
  c.setSelectionRange(c.value.length, c.value.length);
}

async function runCommand(e) {
  e.preventDefault();
  const c = $("#cmd");
  const line = c.value.trim();
  if (!line) { $("#posts").focus(); return; }
  c.disabled = true;
  try {
    let r = await api("/api/command", { line });
    if (r.confirm) {  // D #id: deleted only when asked twice
      if (!window.confirm(r.confirm)) return;
      r = await api("/api/command", { line, confirm: true });
    }
    cmdHist.lines = null;  // one more line there: asked anew at the next ↑
    if (r.message) toast(r.message);
    if (!r.ok) return;
    c.value = "";
    if (r.open && r.open.thread) openThread(r.open.thread, r.open.at);
    if (r.open && r.open.account) openAccount(r.open.account);
  } catch (err) { toast(err.message); }
  finally { c.disabled = false; if (!c.value) $("#posts").focus(); else c.focus(); }
}

// ---- links inside posts: fedtail:account/ID, :thread/ID, :tag/x, :resolve/URL -----------
// a right click (a long press on a phone) on a #tag: the windows' menu of it
// (common/links.tag_menu) — as its author writes it, everywhere, muted
// a right click on a post card: its menu, as ⋯ opens it — with ⋯ or without (ui.post_buttons);
// links, pictures and the controls have their own, and a selection keeps the browser's (Copy)
document.addEventListener("contextmenu", (e) => {
  const card = e.target.closest(".post");
  if (!card || !card._post || e.defaultPrevented) return;
  if (e.target.closest("a, img, video, audio, input, textarea, select, button, summary")) return;
  if (String(window.getSelection())) return;
  e.preventDefault();
  const at = { getBoundingClientRect: () => ({ left: e.clientX, right: e.clientX,
                                              top: e.clientY, bottom: e.clientY }) };
  postMenu(card._post, at);
});

document.addEventListener("contextmenu", async (e) => {
  const a = e.target.closest('a[href^="fedtail:tag/"]');
  if (!a) return;
  e.preventDefault();
  let r;
  try { r = await api("/api/tag_menu?url=" + encodeURIComponent(a.getAttribute("href"))); }
  catch (err) { toast(err.message); return; }
  if (r.items && r.items.length) popup(a, r.items.map((it) => [it.label, () => linkAct(it.url, null)]));
});

document.addEventListener("click", async (e) => {
  const a = e.target.closest("a[href]");
  if (!a) return;
  const href = a.getAttribute("href");
  if (href.startsWith("fedtail:")) {
    e.preventDefault();
    const [kind, ...rest] = href.slice(8).split("/");
    const arg = decodeURIComponent(rest.join("/"));
    if (kind === "account") openAccount(arg);
    else if (kind === "thread") openThread(arg, "post");
    else if (kind === "threadnew") openThread(arg, "first_unread");
    else if (kind === "tag") {
      // reading.tag_click = "menu": a click gives the tag's menu (the server says whether;
      // no items — the tag opens as before)
      let r = null;
      try { r = await api("/api/tag_menu?click=1&url=" + encodeURIComponent(href)); }
      catch (err) { r = null; }
      if (r && r.items && r.items.length) {
        popup(a, r.items.map((it) => [it.label, () => linkAct(it.url, null)]));
      } else openPlace("tag", arg);
    } else if (kind === "help") {  // a page of the help, and a place on it
      const [page, anchor] = arg.split("#");
      openPlace("help", page, "", "", state.place && state.place.into === "main" ? "main" : "side",
                anchor);
    } else if (!["resolve"].includes(kind)) {  // history, a post action…: the windows' way
      linkAct(href, null);
    }
    if (kind === "resolve") {
      // not found here: to the browser — a web address only, never file:, javascript:…
      const web = /^https?:\/\//i.test(arg);
      try {
        const r = await api("/api/resolve", { url: arg });  // my server fetches it: a POST
        if (r.found === "thread") openThread(r.id);
        else if (r.found === "account") openAccount(r.id);
        else if (web) window.open(arg, "_blank", "noopener");
      } catch (err) { if (web) window.open(arg, "_blank", "noopener"); }
    }
    return;
  }
  if (/^https?:/.test(href) && !a.target) { a.target = "_blank"; a.rel = "noopener noreferrer"; }
});

// ---- keys --------------------------------------------------------------------------------
document.addEventListener("keydown", (e) => {
  if (e.isComposing || e.keyCode === 229) return;  // an input method's word going in
  if (e.key === "Enter" && !state.lane && state.curtainLast && $("#posts .curtain") &&
      !["INPUT", "TEXTAREA", "SELECT", "BUTTON", "A"].includes(document.activeElement?.tagName)) {
    e.preventDefault();
    goLane(state.curtainLast);
    return;
  }
  if (!$("#viewer").hidden) {
    if (e.key === "Escape") closeViewer();
    else if (e.key === "ArrowLeft") stepViewer(-1);
    else if (e.key === "ArrowRight") stepViewer(1);
    else if (e.key === "s" || e.key === "S") saveViewed();
    else if (e.key === "o" || e.key === "O") window.open($("#viewer-open").href, "_blank", "noopener");
    else if (e.key === "z" || e.key === "Z") $("#viewer").classList.toggle("full");
    else if ((e.key === "r" || e.key === "R") && state.viewer) {  // the original, asked again
      $("#viewer-img").removeAttribute("src");
      $("#viewer-note").textContent = w("viewer_keys");
      $("#viewer-img").src = state.viewer.url;
    }
    return;
  }
  // a dialog over the page (a choice, a text, the preview): its own keys — Enter its
  // button, Esc closes it; the lane's keys acted on the post behind it (21.11)
  if (document.querySelector("dialog[open]:not(#compose)")) return;
  if (!$("#pop").hidden && e.key === "Escape") { e.preventDefault(); closePopup(); return; }
  if (!$("#menuwin").hidden && e.key === "Escape") { e.preventDefault(); closeMenu(); return; }
  if (!$("#menuwin").hidden) { menuKeys(e); return; }
  if (e.target.closest("textarea, input, select")) {
    if ((e.key === "ArrowUp" || e.key === "ArrowDown") && e.target.id === "cmd") {
      e.preventDefault();
      cmdHistory(e.key === "ArrowUp" ? -1 : 1);
      return;
    }
    if (e.key === "Escape" && e.target.id === "cmd") {
      e.target.value = "";
      if (state.me && !state.me.command_line) $("#cmdline").hidden = true;  // back away
      $("#posts").focus();
    }
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && e.target.closest("#compose")) send(e);
    return;
  }
  if ((e.ctrlKey || e.metaKey) && e.key === "f" && !$("#compose").open) {
    e.preventDefault();
    openFind();
    return;
  }
  if ($("#compose").open) return;
  // Enter or Space on a button, a link: they press it (the thread under the cursor
  // opened instead)
  if ((e.key === "Enter" || e.key === " ") && e.target.closest && e.target.closest("button, a")) return;
  const p = current();
  // the posts' keys are the config's ([keys], core/keys.py): the server says what a key
  // means (none with window.post_keys off) — no letter of them is written here
  const means = postKey(e);
  const posts = {
    next_post: () => setCursor(state.cursor + 1), previous_post: () => setCursor(state.cursor - 1),
    reply: () => p && compose(p), like: () => p && act("like", p),
    boost: () => p && act("share", p), bookmark: () => p && act("bookmark", p),
    open_thread: () => p && openThread(p.sid, p.open_at),
    // the page's own (core/keys.py PAGE; web.keys sets any of them by name)
    new: () => compose(null), profile: () => p && openAccount(p.account.id),
    all_read: markAllRead, refresh, quote: () => p && quoteReply(p),
    search: () => openPlace("search"), command: () => cmdInput().focus(),
  };
  if (means && posts[means]) {
    e.preventDefault();
    // held down: walking the posts repeats; liking, boosting, opening don't
    if (!e.repeat || means === "next_post" || means === "previous_post") posts[means]();
    return;
  }
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const keys = {
    ArrowDown: () => setCursor(state.cursor + 1), ArrowUp: () => setCursor(state.cursor - 1),
    Escape: () => (isNavOpen() ? closeNav() : closeSide()),
  };
  if (keys[e.key]) { e.preventDefault(); keys[e.key](); }
});

// What a key pressed means among posts, by the server's table (/api/me "keys": [{action,
// key, ctrl, alt, shift}]); a character is itself whatever Shift did to get it.
function postKey(e) {
  const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  for (const k of (state.me && state.me.keys) || []) {
    if (k.key !== key || !!k.ctrl !== (e.ctrlKey || e.metaKey) || !!k.alt !== e.altKey) continue;
    const typed = k.key.length === 1 && !k.ctrl && !k.alt;
    // Shift+R is Shift and r; "?" or ":" is the character, however it is typed
    if (k.shift ? e.shiftKey : typed ? (e.key === k.key || !e.shiftKey) : !e.shiftKey) return k.action;
  }
  return null;
}

// ---- navigation on a phone -------------------------------------------------------------
function isNavOpen() { return $("#nav").classList.contains("open"); }
function openNav() { $("#nav").classList.add("open"); $("#scrim").hidden = false; }
function closeNav() { $("#nav").classList.remove("open"); $("#scrim").hidden = true; }

// What the page shows read anew from the core — nothing asked of the server: the lanes,
// the one open, the columns. For news the core says it has (the long poll), and after an
// action here.
async function reload() {
  await flushRead();
  await loadLanes().catch((e) => toast(e.message));
  if (state.lane) await selectLane(state.lane, true);
  if (cols.on) await Promise.all([...cols.panes.values()].map((p) => loadPane(p, true)));
}

// ⟳ pressed: a round now (answered when it's over); held new posts come in; how it went,
// said. Only by hand: the long poll called this for every change the core told of — a
// round of its own after every round, the held posts let in unasked, a toast each time
// (since 30.10; found 24.11).
async function refresh() {
  await flushRead();
  const r = await api("/api/refresh", {}).catch(() => null);
  if (r && r.message) toast(r.message);
  await reload();
}

// ---- sounds: the theme's, sent by the server with the news (fedtail sound.*) -----------
let audioCtx = null;
function beep() {
  try {
    audioCtx = audioCtx || new AudioContext();
    const o = audioCtx.createOscillator(), g = audioCtx.createGain();
    o.frequency.value = 880;
    g.gain.value = 0.12 * (state.me.sound.volume / 100);
    o.connect(g).connect(audioCtx.destination);
    o.start();
    o.stop(audioCtx.currentTime + 0.12);
  } catch (e) { /* no audio here: silence */ }
}

function playSound(snd) {
  const s = state.me && state.me.sound;
  if (!s || (!s.when_focused && document.hasFocus())) return;
  state.played.push(snd.event);
  if (snd.kind === "bell") return beep();
  const a = new Audio("/sound/" + encodeURIComponent(snd.event));
  a.volume = Math.max(0, Math.min(1, s.volume / 100));
  a.play().catch(() => { /* the browser wants a click on the page first */ });
}

// ---- notifications: the windows' words (notify.*), shown by the browser ----------------
function canNotify() { return "Notification" in window && window.isSecureContext; }

// ≡ → Send a test notification: the browser's, as the windows' test
async function testNotify() {
  if (!canNotify()) { toast(w("web_notify_off")); return; }
  if (Notification.permission !== "granted"
      && await Notification.requestPermission() !== "granted") {
    toast(w("web_notify_off"));
    return;
  }
  try {
    new Notification("fedtail", { body: w("notify_test_body"), tag: "fedtail-test" });
    toast(w("debug_notify_sent", { backend: "browser" }));
  } catch (e) { toast(w("notify_failed", { err: e.message })); }
}

// ≡ → Push notifications: the browser subscribes at the user's server itself (fedtail
// hands the subscription over); the server then sends even with this page closed
function b64bytes(s) {
  const pad = "=".repeat((4 - s.length % 4) % 4);
  const raw = atob((s + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

async function pushToggle() {
  let st;
  try { st = await api("/api/push"); } catch (e) { toast(e.message); return; }
  const pw = st.words;
  if (!window.isSecureContext || !("serviceWorker" in navigator) || !("PushManager" in window)) {
    toast(pw.web_push_insecure);
    return;
  }
  if (!st.key) { toast(pw.web_push_none); return; }
  try {
    const reg = await navigator.serviceWorker.register("/sw.js");
    let sub = await reg.pushManager.getSubscription();
    if (sub && st.endpoint === sub.endpoint) {  // on here: the question is to turn it off
      const got = await chooseDlg({ title: pw.web_push, text: pw.web_push_on,
                                    options: [{ key: "off", label: pw.web_push_turn_off }] });
      if (!got) return;
      await sub.unsubscribe();
      toast((await api("/api/push_off", {})).message);
      return;
    }
    if (await Notification.requestPermission() !== "granted") {
      toast(w("web_notify_off"));
      return;
    }
    if (sub) await sub.unsubscribe();  // made with another key or another server's: anew
    sub = await reg.pushManager.subscribe({ userVisibleOnly: true,
                                            applicationServerKey: b64bytes(st.key) });
    toast((await api("/api/push_on", sub.toJSON())).message);
  } catch (e) { toast(e.message); }
}

// ≡ → All accounts in one window: from the next start of fedtail, as in the windows
async function toggleMerge() {
  try {
    const r = await api("/api/merge", {});
    state.me.merged = r.merged;
    toast(r.message);
  } catch (e) { toast(e.message); }
}

async function askNotify() {
  if (!canNotify()) return;
  const got = await Notification.requestPermission();
  toast(w(got === "granted" ? "web_notify_on" : "web_notify_off"));
}

function showNote(note) {
  if (note.kind) { toast(note.body); return; }  // the core's error or word: said here
  state.shown.push(note.title);
  if (!canNotify() || Notification.permission !== "granted") return;
  // which to keep quiet the server decided (notifytext.quiet: the lane looked at)
  const n = new Notification(note.title, { body: note.body, tag: "fedtail-" + note.lane });
  n.onclick = () => {
    window.focus();
    if (note.thread) openThread(note.thread); else goLane(note.lane);
    n.close();
  };
}

// ---- live: the server answers when something changed ---------------------------------
async function follow() {
  for (;;) {
    try {
      const r = await api("/api/wait?v=" + state.version + "&s=" + state.soundSeq +
                          "&n=" + state.noteSeq + "&p=" + (state.pollSeq ?? -1) +
                          // the lane looked at: its notes stay quiet (notify.when_focused)
                          (document.hasFocus() && !document.hidden && state.lane
                            ? "&looking=" + encodeURIComponent(state.lane) : ""));
      state.soundSeq = r.s;
      state.noteSeq = r.n;
      // "⟳ updating the lanes…" / "updated at 14:32": a lane with nothing new reads
      // as nothing new, not as a broken network
      if (r.p !== undefined) {
        state.pollSeq = r.p;
        const s = $("#slow");
        s.textContent = r.status || "";
        s.hidden = !r.status;
        swing(!!r.busy);
      }
      // a thread grew (an answer came, mine from another place) or a post changed: the
      // thread open beside is drawn anew — it stayed as it was opened
      if (r.t !== undefined && r.t !== state.threadSeq) {
        const first = state.threadSeq === undefined;
        state.threadSeq = r.t;
        const th = state.thread;
        if (!first && th && state.side === th.token) openThread(th.id, th.at, undefined, true, true);
      }
      for (const snd of r.sounds || []) playSound(snd);
      for (const note of r.notes || []) showNote(note);
      if (r.ask && state.askSaid !== r.ask.n) {  // the core's own question (ask_first)
        state.askSaid = r.ask.n;
        const yes = window.confirm(r.ask.title + "\n\n" + r.ask.text + "\n\n" + r.ask.yes + "?");
        api("/api/ask_answer", { n: r.ask.n, yes })
          .then((got) => { if (got.said) toast(got.said); }, (e) => toast(e.message));
      }
      if (r.auth_failed && !state.authSaid) {  // the token refused: log in again there
        state.authSaid = true;
        window.alert(r.auth_failed.title + "\n\n" + r.auth_failed.text);
        openPlace("accounts");
      }
      if (!r.auth_failed) state.authSaid = false;  // logged in anew: said again if refused again
      if (r.v !== state.version) {
        const first = state.version < 0;
        state.version = r.v;
        if (!first && !$("#compose").open) await reload();
      }
    } catch (e) {
      await new Promise((ok) => setTimeout(ok, 5000));
    }
  }
}

// ---- the formatting buttons over the text (post.format_bar) -------------------------------
// what a button does is the windows' own (common/markup.py), asked of the server: the page
// keeps no second copy of the rules; the browser's undo keeps the step (execCommand)
async function formatText(name) {
  const box = $("#text");
  let got;
  try {
    got = await api("/api/format", { name, text: box.value,
                                     start: box.selectionStart, end: box.selectionEnd });
  } catch (e) { toast(e.message); return; }
  box.focus();
  box.setSelectionRange(0, box.value.length);
  if (!document.execCommand || !document.execCommand("insertText", false, got.text)) {
    box.value = got.text;  // no execCommand: the text all the same, undo without it
  }
  box.setSelectionRange(got.start, got.end);
  counter();
}

function formatBar(items, place) {
  const bar = $("#format-bar");
  // no marks (post.format_bar off, or no Markdown): the insert buttons alone, a row over the text
  const marks = !!(items && items.length);
  state.barPlace = marks ? (place || "top") : "top";
  $("#text-wrap").className = "fmt-" + state.barPlace;  // beside, above or below
  for (const b of bar.querySelectorAll(".fmt")) b.remove();
  const line = $("#bar-line");
  line.hidden = !marks;
  const keys = {};
  for (const f of items || []) {
    const b = el("button", "tool fmt fmt-" + f.name, f.face);
    b.type = "button";
    b.title = f.tip;
    b.setAttribute("aria-label", f.tip);
    b.addEventListener("mousedown", (e) => e.preventDefault());  // the text keeps its selection
    b.onclick = () => formatText(f.name);
    bar.insertBefore(b, line);
    if (f.keys) keys[f.keys.split("+").pop().toLowerCase()] = f.name;
  }
  for (const b of $("#compose").querySelectorAll(".ins")) {  // what is put in: icons only
    b.addEventListener("mousedown", (e) => e.preventDefault());
  }
  state.barMarks = marks;
  // neither marks nor anything to put in (post.editor_parts): no bar at all
  bar.hidden = !marks && !["attach", "emoji", "poll", "cw"].some(editorOn);
  if (window.ResizeObserver && !state.barWatch) {
    state.barWatch = new ResizeObserver(() => balanceBar());
    state.barWatch.observe($("#text"));
  }
  balanceBar();
  $("#text").addEventListener("keydown", (e) => {
    if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) return;
    const name = keys[(e.key || "").toLowerCase()];
    if (!name || !state.barMarks) return;
    e.preventDefault();
    formatText(name);
  });
}

// One column while it fits the text's height; when it doesn't (a low window, an attachment's
// strip, a poll), what is put in goes to a column on the other side of the text, and back
// when there is room again (the Qt editor's _balance). Beside the text only: a row above
// or below, or a phone's width, keeps them all in the bar.
function balanceBar() {
  const bar = $("#format-bar"), side = $("#bar2"), text = $("#text");
  if (!bar || !text || !$("#compose").open) return;
  const ins = [...$("#compose").querySelectorAll(".ins")].filter((b) => !b.dataset.out);
  if (!ins.length) return;  // post.editor_parts left them all out
  const beside = state.barMarks && /^(left|right)$/.test(state.barPlace) &&
                 !matchMedia("(max-width: 600px)").matches;
  const put = (split) => {
    if (split === (ins[0].parentNode === side)) return;
    for (const b of ins) (split ? side : bar).append(b);
    $("#bar-line").hidden = split || !state.barMarks;
    side.hidden = !split;
  };
  put(false);  // measured with them in the bar
  if (!beside) return;
  const kids = [...bar.children].filter((k) => !k.hidden);
  const need = kids.reduce((n, k) => n + k.offsetHeight, 0) + 2 * (kids.length - 1);
  if (need > text.offsetHeight) put(true);
}

// ---- start --------------------------------------------------------------------------------
// spell checking in the editor: the browser's own checker (its red underline and its
// suggestions on a right click), in the post's language, or the page's when none is
// picked; off with post.spellcheck = false
function spellLang() {
  const on = (state.me.editor || {}).spellcheck !== false;
  const lang = ($("#lang").value || "").startsWith("\x00") ? "" : $("#lang").value;
  for (const id of ["#text", "#cw"]) {
    const box = $(id);
    if (!box) continue;
    box.spellcheck = on;
    box.setAttribute("spellcheck", on ? "true" : "false");
    if (lang) box.lang = lang; else box.removeAttribute("lang");
  }
}

async function start() {
  const me = await api("/api/me");
  if (me.down) {  // the server not answering: said, asked again (common/connecting)
    let box = $("#starting-note");
    if (!box) { box = el("p", "starting-note"); box.id = "starting-note"; document.body.prepend(box); }
    box.textContent = me.down;
    setTimeout(start, (me.again || 20) * 1000);
    return;
  }
  $("#starting-note")?.remove();
  state.me = me;
  $("#cmdline").hidden = !me.command_line;  // window.command_line: off — ":" brings it
  document.body.classList.toggle("lit", !!me.highlight);  // ui.additional_highlight
  state.words = me.words;
  if (me.login) { if (me.said) toast(me.said); return loginOnly(me); }  // a token refused
  try { me.places = await api("/api/places"); } catch (e) { me.places = []; }
  // dates and times as fedtail's language writes them, not the browser's (a Russian
  // window said "10:25 PM")
  if (me.lang) document.documentElement.lang = me.lang;
  const who = $("#who");
  who.append(avatar(me.me, "ava small"), el("span", "", "@" + me.handle));
  who.title = me.server || "";
  who.onclick = () => openAccount(me.me.id);
  who.hidden = !sideOn("account");  // ui.sidebar_parts; ≡ stays
  // the tools over the lane (ui.lane_tools) and Write (ui.sidebar_parts): hidden, not gone
  $("#write").hidden = !sideOn("write");
  $("#write2").hidden = !sideOn("write");
  $("#allread").hidden = !toolOn("read_all");
  $("#refresh").hidden = !toolOn("refresh");
  // what the switch to another account said, shown on the page it led to
  try {
    const said = sessionStorage.getItem("fedtail-toast");
    if (said) { sessionStorage.removeItem("fedtail-toast"); toast(said); }
  } catch (e) { /* no storage: nothing said */ }
  $("#write").textContent = "✎ " + w("write");
  $("#write").onclick = () => { closeNav(); compose(null); };
  $("#write2").onclick = () => compose(null);
  $("#write2").title = w("write");
  $("#allread").textContent = "✓";
  $("#allread").title = w("web_mark_read");
  $("#allread").onclick = markAllRead;
  $("#refresh").title = w("refresh");
  $("#refresh").onclick = refresh;
  widthSetup(me);  // ↔ (ui.sidebar_parts "wide")
  $("#back").textContent = "← " + w("tui_back");
  $("#back").onclick = closeSide;
  $("#menu").onclick = () => (isNavOpen() ? closeNav() : openNav());
  $("#menu").title = w("web_lanes");
  $("#scrim").onclick = closeNav;
  $("#cmd").placeholder = ": " + w("web_cmd");
  $("#cmdline").addEventListener("submit", runCommand);
  $("#send").textContent = w("send");
  $("#compose-close").onclick = closeCompose;
  $("#compose-close").title = w("close_tip");
  $("#compose-more").title = w("compose_more_tip");
  $("#compose-more").onclick = (e) => { e.stopPropagation(); composeMore(); };
  $("#preview").textContent = "👁";
  $("#preview").title = w("preview") + ": " + w("preview_tip");
  $("#preview").hidden = (me.editor || {}).preview === false;
  $("#preview").onclick = preview;
  formatBar((me.editor || {}).format_bar, (me.editor || {}).format_place);
  $("#preview-back").onclick = () => $("#preview-dlg").close();
  $("#preview-send").onclick = () => { $("#preview-dlg").close(); send(null); };
  $("#pics").addEventListener("change", () => {
    if ($("#pics").value.startsWith("\x00")) ownPictures();
    else { $("#pics").dataset.was = $("#pics").value; saveDraftSoon(); }
  });
  $("#lang").addEventListener("change", () => {
    if ($("#lang").value === "\x00other") otherLanguage();
    else $("#lang").dataset.was = $("#lang").value;
    spellLang();
  });
  $("#compose").addEventListener("cancel", (e) => { e.preventDefault(); closeCompose(); });
  $("#compose-form").addEventListener("submit", send);
  $("#text").addEventListener("input", counter);
  $("#text").addEventListener("input", completeSoon);
  $("#text").addEventListener("keydown", completeKeys, true);
  $("#text").addEventListener("blur", () => setTimeout(completeHide, 200));
  // a tap anywhere but the list and the text closes it: a phone's tap doesn't always blur
  document.addEventListener("pointerdown", (e) => {
    const box = $("#complete");
    if (box && !box.hidden && !box.contains(e.target) && e.target !== $("#text")) completeHide();
  });
  $("#cw").addEventListener("input", counter);
  $("#vis").addEventListener("change", () => {
    state.visUnknown = false;
    state.visPicked = state.turn;  // the reader's own: no late answer changes it
  });
  window.addEventListener("beforeunload", (e) => {
    if (unsaved.length || ($("#compose").open && state.saveFailed === state.turn &&
                           editorMark() !== state.opened && editorHolds())) e.preventDefault();
  });
  $("#vis").addEventListener("change", counter);  // made private: whom it adds (checkText)
  $("#from").addEventListener("change", counter);  // another account: its server's limit
  $("#cw").placeholder = w("cw_placeholder");
  $("#cw-toggle").textContent = "⚠";
  $("#cw-toggle").title = w("cw_add_tip");
  $("#cw-toggle").onclick = () => showCw($("#cw").hidden);
  $("#emoji-pick").textContent = "☺";
  $("#emoji-pick").title = w("emoji_pick_tip");
  $("#emoji-title").textContent = w("emoji_title");
  $("#emoji-search").placeholder = w("emoji_search");
  $("#emoji-close").textContent = w("web_close");
  $("#emoji-close").onclick = () => $("#emoji-dlg").close();
  // the emoji's options, at hand where emoji are picked (none found them, 19.11)
  $("#emoji-settings").textContent = w("emoji_settings");
  $("#emoji-settings").title = w("emoji_settings_tip");
  $("#emoji-settings").onclick = () => {
    $("#emoji-dlg").close(); if (closeCompose()) openPlace("settings", "emoji");
  };
  $("#emoji-pick").onclick = openEmoji;
  $("#emoji-search").addEventListener("input", () => {
    clearTimeout(emojiPick.timer);
    emojiPick.timer = setTimeout(loadEmoji, 250);  // the core searches; asked again on a pause
  });
  $("#lang").title = w("lang_tip");
  for (const [code, label] of (me.editor || {}).languages || [["", ""]]) {
    const o = el("option", "", label);
    o.value = code;
    $("#lang").append(o);
  }
  $("#pics").title = w("pics_tip");
  const pics = (me.editor || {}).pictures || [];
  $("#pics").hidden = !pics.length;  // post.picture_choice off: no chooser
  for (const [choice, label] of pics) {
    // "Pictures: as set" on the closed list, each choice by its own words when open
    const o = el("option", "", choice === "" ? w("pics_choice").replace("{name}", label) : label);
    o.value = choice;
    $("#pics").append(o);
  }
  $("#attach").title = w("attach");
  $("#attach").onclick = () => $("#files").click();
  $("#files").onchange = () => { attachFiles([...$("#files").files]); $("#files").value = ""; };
  $("#text").addEventListener("paste", (e) => {  // a screenshot pasted: a picture of the post
    const files = [...(e.clipboardData || {}).files || []];
    if (files.length) { e.preventDefault(); attachFiles(files); }
  });
  // a file dropped anywhere on the page: attached (the editor opens for it), as the
  // windows do — the browser opened the file in place of the page (21.11)
  const carriesFiles = (e) => [...((e.dataTransfer || {}).types || [])].includes("Files");
  document.addEventListener("dragover", (e) => {
    if (carriesFiles(e)) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; }
  });
  document.addEventListener("drop", (e) => {
    if (!carriesFiles(e)) return;
    e.preventDefault();
    const files = [...e.dataTransfer.files];
    if (!files.length || !state.me) return;
    if (!$("#compose").open) compose(null);
    attachFiles(files);
  });
  $("#poll-toggle").title = w("poll_add_tip");
  $("#poll-toggle").onclick = () => {
    state.poll = state.poll ? null : { options: ["", ""], expires_in: 86400, multiple: false };
    drawPoll();
  };
  $("#sensitive").title = w("sensitive_mark_tip");
  $("#sensitive").onclick = () => { state.sensitive = !state.sensitive; drawAttached(); };
  $("#sched-toggle").title = w("schedule_tip");
  $("#sched-label").textContent = w("schedule_when");
  $("#sched-toggle").onclick = () => { $("#schedbox").hidden = !$("#schedbox").hidden; };
  $("#sched-toggle").hidden = (me.editor || {}).schedule === false;  // post.schedule
  editorParts();
  $("#text").placeholder = w("write");
  const vis = $("#vis");
  for (const v of ["public", "unlisted", "followers", "direct"]) {
    const o = el("option", "", w(VIS[v]));  // the words carry their own mark
    o.value = v;
    vis.append(o);
  }
  for (const [v, label] of (me.editor || {}).circles || []) {  // Friendica: my circles
    const o = el("option", "", label);
    o.value = v;
    vis.append(o);
  }
  vis.value = me.visibility;
  vis.title = w("web_visibility");
  $("#post-title").hidden = !(me.editor || {}).title;  // Friendica: the post's title
  $("#post-title").placeholder = w("compose_title");
  $("#post-title").title = w("compose_title_tip");
  $("#viewer").onclick = (e) => {
    if (e.target.id !== "viewer-open" && e.target.id !== "viewer-save" &&
        e.target.id !== "viewer-img" && !e.target.closest(".nav-btn")) closeViewer();
  };
  $("#viewer-img").ondblclick = (e) => { e.stopPropagation(); $("#viewer").classList.toggle("full"); };
  $("#viewer").addEventListener("wheel", (e) => {  // the wheel leafs through, as the windows'
    if ($("#viewer").classList.contains("full")) return;
    e.preventDefault();
    stepViewer(e.deltaY > 0 ? 1 : -1);
  }, { passive: false });
  $("#viewer-save").textContent = "⤓ " + w("viewer_save");
  $("#viewer-save").title = w("viewer_save_tip");
  $("#viewer-save").onclick = (e) => { e.stopPropagation(); saveViewed(); };
  $("#viewer-prev").onclick = () => stepViewer(-1);
  $("#viewer-next").onclick = () => stepViewer(1);
  $("#more").title = w("web_menu");
  $("#more").onclick = (e) => { e.stopPropagation(); mainMenu(); };
  $("#menuwin-close").onclick = closeMenu;
  $("#menuwin-close").title = w("web_close");
  draggable($("#menuwin"), $("#menuwin .pwin-head"));
  draggable($("#side"), $("#side .side-head"));
  document.addEventListener("mousedown", (e) => {
    if (!$("#pop").hidden && !e.target.closest("#pop")) closePopup();
    if (!$("#menuwin").hidden && !e.target.closest("#menuwin, #more")) closeMenu();
  });
  $("#info-close").textContent = w("web_close");
  const qs = $("#quote-sel");
  qs.textContent = "❝ " + w("quote_in_reply");
  qs.onmousedown = (e) => e.preventDefault();  // keep the selection in the post
  qs.onclick = () => {
    const sel = window.getSelection();
    const whole = $("#reply-line .whole");
    const picked = sel && !sel.isCollapsed && whole && whole.contains(sel.anchorNode)
      ? sel.toString() : "";
    insertQuote(picked || (whole ? whole.textContent : ""), !picked);
  };
  const lanes = await loadLanes();
  const want = decodeURIComponent(location.hash.slice(1));
  const names = lanes.map((l) => l.name);
  const first = lanes.find((l) => l.start);
  if (names.includes(want)) await selectLane(want);
  else if (first) await selectLane(first.name);
  else await showCurtain();  // ui.start_lane = "none": every lane closed, as the windows
  await columnsStart();
  follow();
  window.addEventListener("hashchange", () => {
    const name = decodeURIComponent(location.hash.slice(1));
    if (name && name !== state.lane && names.includes(name)) goLane(name);
  });
  // a push pressed while the page is open: its service worker says the lane (sw.js)
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.addEventListener("message", (e) => {
      const name = e.data && e.data.lane;
      if (name && name !== state.lane && names.includes(name)) goLane(name);
    });
  }
  document.addEventListener("visibilitychange", () => { if (document.hidden) flushRead(); });
}

start().catch((e) => toast(e.message));

// ---- completion: #tags, @names, :emoji: as they are typed (the windows' own lists) ----
let completeTimer = null;
const completeState = { items: [], at: 0, word: "" };

function completeSoon() {
  clearTimeout(completeTimer);
  completeTimer = setTimeout(completeAsk, 180);
}

async function completeAsk() {
  const t = $("#text");
  const before = t.value.slice(0, t.selectionStart);
  const line = before.slice(before.lastIndexOf("\n") + 1);
  let r;
  try { r = await api("/api/complete", { before: line }); } catch (e) { return completeHide(); }
  const now = t.value.slice(0, t.selectionStart);
  if (now !== before) return;  // typed on meanwhile: the next answer will come
  completeState.items = r.items || [];
  completeState.word = r.word || "";
  completeState.at = 0;
  completeDraw();
}

function completeDraw() {
  let box = $("#complete");
  if (!completeState.items.length) return completeHide();
  if (!box) {
    box = el("div", "complete");
    box.id = "complete";
    box.setAttribute("role", "listbox");
    // under the text and its buttons, not beside the text: inside #text-wrap a column
    // of buttons made it a third flex item, and the text shrank to a letter (31.10)
    $("#text-wrap").after(box);
  }
  box.textContent = "";
  completeState.items.forEach((it, i) => {
    const b = el("button", "tool" + (i === completeState.at ? " on" : ""), it.label);
    b.type = "button";
    b.setAttribute("role", "option");
    // pointerdown keeps the text's focus (a tap would blur it first); click puts it in —
    // a finger's tap gives no mousedown on some phones, and the list stayed open (31.10)
    b.onpointerdown = (e) => e.preventDefault();
    b.onmousedown = (e) => e.preventDefault();
    b.onclick = () => completePut(i);
    box.append(b);
  });
  box.hidden = false;
}

function completeHide() {
  const box = $("#complete");
  if (box) box.hidden = true;
  completeState.items = [];
}

function completePut(i) {
  const it = completeState.items[i];
  if (!it) return;
  const t = $("#text");
  const end = t.selectionStart;
  const start = end - completeState.word.length;
  t.setRangeText(it.insert + " ", start, end, "end");
  completeHide();
  t.focus();
  counter();
}

function completeKeys(e) {
  // the Enter that ends an input method's word is the word's, not a pick (Firefox)
  if (e.isComposing || e.keyCode === 229) return;
  if (!completeState.items.length) return;
  const n = completeState.items.length;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    completeState.at = (completeState.at + (e.key === "ArrowDown" ? 1 : n - 1)) % n;
    completeDraw();
  } else if (e.key === "Enter" || e.key === "Tab") {
    completePut(completeState.at);
  } else if (e.key === "Escape") {
    completeHide();
  } else return;
  e.preventDefault();
  e.stopPropagation();
}
