"""Lanes are rules (docs/en/dev/feeds.md): the sets fedtail comes with (core/presets.py,
lanes.preset) and the lanes of `[[lanes.custom]]` in config.toml, which take a set's lane of
the same name or add new ones — one kind of lane either way.

A lane of one source is a view of that source's stream: its rule filters what the stream
holds (Home, Bots, To me…), and the rest of fedtail treats it as it always did. A lane of
several sources has a stream of its own, `custom:<name>`, filled by the core after each poll:
the new items of its sources go through its rule (`route`); a new lane, or one whose rule
changed, is filled from what is stored already (`backfill`). A lane's conditions of events
(`event = …`) take likes, follows, follow requests… — Activity and Requests are such lanes,
of events only, and any other lane may take events among its posts. The server's lists and
the saved tag lanes are slots (slot = "lists" / "tags"): where the lanes the server or the
tag groups make stand among the others."""

import hashlib
import json
import logging
import time
from typing import Any

from . import atoms, lanes, presets
from .model import real
from .store import Store

log = logging.getLogger(__name__)

PREFIX = "custom:"  # the stream of a lane of several sources
# the streams a lane can be fed from in this version
FEEDS = {"home", "local", "federated", "mentions", "mine", "bookmarks", "favourites", "subs",
         "watched", "trends", "direct", "bubble", "server_bubble"}
FEED_PREFIXES = ("list:", "tags:", "account:", "link:", "quotes:", "remote:", "search:",
                 "rss:", "bookmarks:", "channel:")
DEFAULT_FEED = "home"
BACKFILL_ROWS = 3000  # per feed, the newest: what a new lane starts with
SLOTS = {"lists", "tags"}  # not a lane: where the lists' and tag groups' own lanes stand


def is_custom(name):
    """Is this the stream of a lane of several sources?"""
    return isinstance(name, str) and name.startswith(PREFIX)


def _feedable(source):
    return source in FEEDS or source.startswith(FEED_PREFIXES)


def infer_sources(cond):
    """Where a condition's posts can come from, when it doesn't say (`source`)."""
    s = cond.sets
    if "source" in s:
        return set(s["source"])
    out = set()
    if s.get("me"):
        # a thread I wrote in: its followed checks, and Home — followed or not (§10)
        out |= {"subs", "home"} if s["me"] == {"in_my_thread"} else {"mentions"}
    who = s.get("author", set())
    if "me" in who:
        out.add("mine")
    if "local" in who:
        out.add("local")
    if s.get("state", set()) & {"bookmarked"}:
        out.add("bookmarks")
    if s.get("state", set()) & {"liked"}:
        out.add("favourites")
    if not out and cond.inner:  # an inner `any`: where any of its tables come from
        for i in cond.inner:
            out |= infer_sources(i)
    return out or {DEFAULT_FEED}


class Custom:
    """One lane of rules: its rule, the sources that feed it, the stream it is read from."""

    def __init__(self, rule, warnings=(), title=None, tip=None):
        self.rule = rule
        self.name = rule.name
        # its words: its table's own, else the config's for its name ([lanes.words.<name>]),
        # else the name — a string, or one per language ({"ru": …, "en": …})
        self._title = title or rule.name
        self._tip = tip
        self.warnings = list(warnings)
        # conditions of events (likes, follows… — `event = …`): the lane shows those rows
        # of Activity too; they ask no stream of posts
        self.event_conds = [c for c in rule.any if "event" in c.sets]
        # a lane of events only (Activity, Requests): no stream of posts at all
        self.events_only = bool(self.event_conds) and len(self.event_conds) == len(rule.any)
        feeds = set()
        for cond in rule.any:
            if cond not in self.event_conds:
                feeds |= rule.source or infer_sources(cond)
        bad = sorted(f for f in feeds if not _feedable(f))
        if bad:
            self.warnings.append(f"sources not in this version: {', '.join(bad)}")
        self.feeds = set() if self.events_only else \
            ({f for f in feeds if _feedable(f)} or {DEFAULT_FEED})
        # one source: the lane is a view of its stream; several: a stream of its own
        self.routed = len(self.feeds) > 1
        self.stream = None if self.events_only else \
            PREFIX + self.name if self.routed else next(iter(self.feeds))
        self.needs = rule.needs  # every axis, chips' too (for the quick filters)
        # what deciding "in the lane or not" needs: a condition of `any` that asks nothing
        # (`{}`) takes every post, so then only `none` matters — Home's chips cost nothing
        # until one is chosen
        takes_all = any(not c.sets and not c.counts and not c.text and c.age is None
                        and not c.switch and not c.inner for c in rule.any)
        self.take_needs = set().union(*(c.needs for c in rule.none)) if takes_all \
            else rule.needs
        key = rule_key(rule)
        self.digest = _digest(key)
        # the same rule's before LATE_WORDS were known: its stream is put right, not begun anew
        self.digest_before = _digest({k: v for k, v in key.items() if k != "words"})

    @property
    def title(self):
        """The lane's title (written per language: { ru = …, en = … } — the
        interface's, else English, else the first one)."""
        return presets.in_language(self._title) or self.name

    @property
    def tip(self):
        """What the lane is, in a line (its `tip`, per language as the title); "" — none."""
        return presets.in_language(self._tip)

    def wants_event(self, word):
        """Can this lane show events of this word (atoms.EVENTS: "follow_request"…)? Its
        `none` aside: whether the server is asked for them at all hangs on this."""
        if any(set(n.sets) == {"event"} and word in n.sets["event"] and not n.counts
               and not n.text and n.age is None and not n.inner for n in self.rule.none):
            return False  # kept out whole (`none = [{ event = "…" }]`)
        return any(word in c.sets["event"] for c in self.event_conds)

    def _switches(self):
        """The rule's own switches, or None when it names none (the usual ones then)."""
        return None if self.rule.switches is None else tuple(self.rule.switches)

    def lane(self):
        if self.events_only:  # no posts: its rows are the events it takes
            return lanes.Lane(self.name, None, lanes._all, chips=self.chips(),
                              group=self.rule.group, events=True, open_at=self.rule.open_at,
                              buttons=self.rule.buttons,
                              marks=frozenset(self.rule.marks or ()),
                              start=self.rule.start,
                              hide_empty=self.rule.hide_empty, badge=self.rule.badge,
                              switches=self._switches())
        if self.routed:
            keep = lanes._all  # its stream holds what the rule took
        else:
            def keep(st, ctx, c=self):
                return c.takes(st, ctx.world, c.stream)
        return lanes.Lane(self.name, self.stream, keep,
                          by_status_time=self.rule.sort == "post_time",
                          lazy=self.rule.read == "browse",
                          feeds=tuple(sorted(self.feeds)) if self.routed else (),
                          chips=self.chips(),
                          group=self.rule.group,
                          sort=self.rule.sort,
                          window=self.rule.window.total_seconds() if self.rule.window else 0.0,
                          filter_context=self.rule.filter_context,
                          per_author=self.rule.per_author, bundle=self.rule.bundle,
                          view=self.rule.view, threads_shown=self.rule.threads_shown,
                          open_at=self.rule.open_at, buttons=self.rule.buttons,
                          marks=frozenset(self.rule.marks or ()),
                          events=bool(self.event_conds), start=self.rule.start,
                          hide_empty=self.rule.hide_empty, badge=self.rule.badge,
                          switches=self._switches())

    def still_takes(self, status, world, sources=()):
        """Was a post the lane holds taken rightly, by what the rules know now? The rule
        decided when the post came, so what passes by itself since (its age, likes, read
        or not: _lasting) isn't asked again, nor where it came from, which its sources
        may have forgotten. sources: those that hold it still."""
        facts = atoms.post_facts(status, world, list(sources) or None, self.needs)
        kept_out = [c for c in self.rule.none if _lasts(c)]
        return not any(c.matches(facts, world.now) for c in kept_out) and \
            any(_lasting(c).matches(facts, world.now) for c in self.rule.any)

    def takes(self, status, world, source):
        world = world or atoms.World()
        return self.rule.takes(atoms.post_facts(status, world, source, self.take_needs),
                               world.now)

    def takes_event(self, notification, world=None, which="all"):
        """Does this lane show this event (a row of Activity: a like, a follow…)? One of
        its conditions of events matches it and none of `none` does; with a quick filter
        (`which`: "main", "chip:<n>") — as it shows posts. A mention is a post, not an
        event: the lane takes it as a post or not at all."""
        if not self.event_conds:
            return False
        world = world or atoms.World()
        facts = atoms.event_facts(notification, world, self.needs)
        if not facts.event or any(c.matches(facts, world.now) for c in self.rule.none):
            return False
        hits = [i for i, c in enumerate(self.rule.any)
                if c in self.event_conds and c.matches(facts, world.now)]
        if not hits:
            return False
        if which == "main":
            return any(self.rule.any[i].shown for i in hits)
        if which.startswith("chip:"):
            return which[5:].isdigit() and int(which[5:]) in hits
        return True

    # ---- quick filters: a condition with `switch` is one, `shown = false` hides it --------
    def chips(self):
        """((key, words)…) of the lane's quick filters: "main" first when a condition is
        hidden by default, then one per condition with a `switch`; () — no switches."""
        out = [(f"chip:{i}", c.switch) for i, c in enumerate(self.rule.any) if c.switch]
        if any(not c.shown for c in self.rule.any):
            out.insert(0, ("main", ""))
        return tuple(out)

    def default_filter(self):
        return "main" if any(not c.shown for c in self.rule.any) else "all"

    def shows(self, status, world, which):
        """Does the quick filter `which` ("all", "main", "chip:<n>") show this post of the
        lane? The post's own source isn't kept, so a condition's `source` is left out here:
        the post is in the lane already."""
        if which == "all" or not which:
            return True
        facts = atoms.post_facts(status, world, None, self.needs)
        now = world.now
        hits = [i for i, c in enumerate(self.rule.any) if _unsourced(c).matches(facts, now)]
        if which == "main":
            return not hits or any(self.rule.any[i].shown for i in hits)
        if which.startswith("chip:"):
            try:
                return int(which[5:]) in hits
            except ValueError:
                return True
        return True


def explain(custom, status, world, sources):
    """Why a post is in a lane of rules or not ("Why is it here?", --explain-lane):
    {"taken": bool, "by": index of `any` that took it or None, "out": index of `none`
    that kept it out or None, "conds": [(part, index, line, reason)]} — reason "" where
    the condition matched, else the first key that didn't."""
    world = world or atoms.World()
    feeds = set(sources) & (custom.feeds | {custom.stream}) or set(sources) or {None}
    facts = atoms.post_facts(status, world, feeds - {None} or None, None)
    now = world.now
    verdicts = custom.rule.explain(facts, now)
    out: dict[str, Any] = {"taken": False, "by": None, "out": None, "conds": [],
                           "source_ok": True}
    for where, i, reason in verdicts:
        if where == "source":
            out["source_ok"] = False
            continue
        cond = (custom.rule.none if where == "none" else custom.rule.any)[i]
        out["conds"].append((where, i, cond.raw, reason))
        if where == "none" and not reason and out["out"] is None:
            out["out"] = i
    if out["source_ok"] and out["out"] is None:
        took = custom.rule.taken_by(facts, now)
        if took is not None:
            out["taken"] = True
            out["by"] = custom.rule.any.index(took)
    return out


# what a post may stop being by itself, or by my reading on
_PASSING = {"author": {"new_follower", "new"}, "target": {"read"},
            "state": set(atoms.STATE) - {"replied", "in_list", "muted_thread", "filtered_warn"}}


def _lasts(cond):
    """Does the condition ask only for what doesn't pass by itself?"""
    return not (cond.age or cond.counts or cond.until) and \
        not any(cond.sets.get(k, set()) & words for k, words in _PASSING.items()) and \
        all(map(_lasts, cond.inner))


def _lasting(cond):
    """The condition without what passes by itself, and without the source."""
    sets = {k: v for k, v in cond.sets.items()
            if k != "source" and not v & _PASSING.get(k, set())}
    return atoms.Condition(**{**cond.__dict__, "sets": sets, "age": None, "counts": {},
                              "until": None, "inner": [_lasting(c) for c in cond.inner]})


def _unsourced(cond):
    if "source" not in cond.sets:
        return cond
    c = atoms.Condition(**{**cond.__dict__, "sets": {k: v for k, v in cond.sets.items()
                                                     if k != "source"}})
    return c


def _digest(key):
    return hashlib.sha1(json.dumps(key, sort_keys=True, default=str).encode()).hexdigest()[:12]


LATE_WORDS = {"author": {"follower", "not_follower", "mutual", "new_follower", "bell",
                         "boosts_off", "in_list"},
              "state": {"in_list", "replied", "muted_thread", "filtered_warn"},
              "via": {"list"}, "target": {"seen"}}


def rule_key(rule):
    """What decides a lane's contents: when it changes, the lane is filled anew."""
    key = {"any": [c.raw for c in rule.any], "none": [c.raw for c in rule.none],
           "source": sorted(rule.source)}
    # words that matched nothing (or everybody) before the core knew them (26.12): a lane
    # that asks for one is filled anew, once; the others keep their digests
    if any(rule.asks(k, words) for k, words in LATE_WORDS.items()):
        key["words"] = [2]
    if rule.carry:  # only when said: the other lanes keep their digests (no refill)
        key["carry"] = sorted(rule.carry)
    return key


# ---- the lanes of a config: the set's, with config.toml's own over them ----------------
def slot_of(table):
    """"lists" / "tags" when the table is a slot (`slot = …`; `kind = …` before 0.22),
    else None."""
    if not isinstance(table, dict):
        return None
    got = table.get("slot", table.get("kind"))
    return got if got in SLOTS else None


LEGACY_EVENT_KINDS = {"activity", "requests"}  # `kind = …` lanes before 0.22: rules now


def _name(table):
    n = table.get("name") if isinstance(table, dict) else None
    return lanes.canonical(n) if isinstance(n, str) else n


def definitions(cfg):
    """[(name, table, own)] every lane a config can show, in the set's order — its own
    [[lanes.custom]] in the place of a set's lane of that name, new ones after; then the
    lanes of "extra" (shown only when lanes.enabled names them). own: from config.toml."""
    out = [(_name(t), t, False) for t in presets.lanes_of(cfg["lanes"].get("preset"), cfg)]
    names = [n for n, _t, _o in out]
    own = set()
    for t in cfg["lanes"].get("custom") or []:
        n = _name(t)
        if not isinstance(t, dict) or not n or n in own:  # the first of a name wins
            continue
        if t.get("kind") in LEGACY_EVENT_KINDS and "any" not in t:
            continue  # `kind = "activity"` of before 0.22: the set's rule of that name stands
        own.add(n)
        t = dict(t, name=n)
        if n in names:
            out[names.index(n)] = (n, t, True)
        else:
            out.append((n, t, True))
            names.append(n)
    for t in presets.extra(cfg):
        if _name(t) not in names:
            out.append((_name(t), t, False))
    return out


def shown_names(cfg):
    """The names lanes.enabled shows (or the set's own order), lists and tags among them;
    one's own lanes even when it doesn't name them — but those in lanes.hidden."""
    defs = definitions(cfg)
    order = [lanes.canonical(n) for n in cfg["lanes"].get("enabled") or []]
    if not order:  # the set's own lanes and one's own; "extra" only when named
        theirs = {_name(t) for t in presets.lanes_of(cfg["lanes"].get("preset"), cfg)}
        order = [n for n, _t, own in defs if own or n in theirs]
    else:
        order += [n for n, _t, own in defs if own and n not in order]
    if cfg["lists"]["enabled"] and "lists" not in order:
        order.append("lists")
    if "tags" not in order:
        order.append("tags")
    hidden = {lanes.canonical(n) for n in cfg["lanes"].get("hidden") or []}
    return [n for n in dict.fromkeys(order) if n not in hidden]


def load(cfg):
    """[Custom] of every lane of rules a config has (the set's and its own), and the
    warnings about its own ("lanes.custom[2] feed: …"). A `none` condition "apart" from a
    lane that isn't shown is left out: without Direct, the private ones stay where they are."""
    shown = set(shown_names(cfg))
    out, warnings, seen = [], [], set()
    own_index = {}
    for i, t in enumerate(cfg["lanes"].get("custom") or []):
        n = _name(t)
        if n in own_index:
            warnings.append(f"lanes.custom[{i}] {n}: the name is taken by another lane")
        elif n:
            own_index[n] = i
        else:
            rule = atoms.Rule.parse(t)
            warnings += [f"lanes.custom[{i}] ?: {w}" for w in rule.warnings]
    for n, t, own in definitions(cfg):
        if n in seen or slot_of(t):
            continue
        seen.add(n)
        rule = atoms.Rule.parse({k: v for k, v in t.items() if k not in ("kind", "slot")})
        rule.none = [c for c in rule.none if not c.apart or c.apart in shown]
        if not (cfg.get("activity") or {}).get("requests", True) and _activity_like(rule):
            # activity.requests = false: the follow requests stay out of Activity — of
            # every lane of events that takes others too, whatever it's called (a lane
            # of requests alone is asked for: it keeps them)
            rule.none.append(atoms.Condition.parse({"event": "follow_request"}))
        # its words: the table's own, else the file's for a lane of this name
        # (the config's [lanes.words.<name>]: one's own lane named as a set's keeps its words)
        words = presets.words(n, cfg)
        title = t.get("title")
        if isinstance(title, dict):
            title = {k: v for k, v in title.items() if v} or None
        if not rule.icon and words.get("icon") in atoms.LANE_ICONS:
            rule.icon = words["icon"]
        if rule.marks is None:  # not said: what the sets mark a lane of this name for
            rule.marks = tuple(w for w in atoms.MARKS if w in (words.get("marks") or ()))
        c = Custom(rule, rule.warnings if own else (), title=title or words.get("title"),
                   tip=t.get("tip") or words.get("tip"))
        if own:
            where = f"lanes.custom[{own_index.get(n, '?')}] {n}"
            warnings += [f"{where}: {w}" for w in c.warnings]
        out.append(c)
    return out, warnings


def build(cfg, lists=(), tag_groups=()):
    """The lanes to show, in order: lanes.enabled's (a name of the set's, "extra"'s or
    one's own; "lists" and "tags" — where those stand), or — empty — the set's own order;
    one's own lanes lanes.enabled doesn't name come after; the lists and the tag lanes
    where their kind stands (else at the end); Unsorted where lanes.enabled names it,
    else at the very end."""
    rules = {c.name: c for c in load(cfg)[0]}
    kinds = {n: slot_of(t) for n, t, _o in definitions(cfg) if slot_of(t)}
    order = shown_names(cfg)
    unsorted_on = cfg["lanes"].get("unsorted", True)  # shown only while it holds something
    out, seen = [], set()
    for n in order:
        if n in seen:
            continue
        seen.add(n)
        kind = kinds.get(n) or (n if n in ("lists", "tags") else None)
        if kind == "lists":
            if cfg["lists"]["enabled"]:
                out += [lanes.list_lane(x["id"]) for x in lists]
        elif kind == "tags":
            done = set()
            for g in tag_groups:
                lane = lanes.tag_lane(g)
                if lane.name not in done:
                    done.add(lane.name)
                    out.append(lane)
        elif n in rules:
            out.append(rules[n].lane())
        elif n == lanes.UNSORTED and unsorted_on:  # named: it stands here
            out.append(_unsorted_lane(cfg))
    if unsorted_on and lanes.UNSORTED not in seen:
        out.append(_unsorted_lane(cfg))
    return out


def _unsorted_lane(cfg):
    """The lane of what came and no lane took (lanes.unsorted): its section is the
    config's word for it ([lanes.words.unsorted] group)."""
    return lanes.Lane(lanes.UNSORTED, lanes.UNSORTED, lanes._all,
                      group=presets.words(lanes.UNSORTED, cfg).get("group", ""))


def _activity_like(rule):
    """A rule of events only that takes follow requests among other events."""
    if not rule.any or not all("event" in c.sets for c in rule.any):
        return False
    words = {w for c in rule.any for w in c.sets["event"]}
    return "follow_request" in words and bool(words - {"follow_request", "pending"})


def _entry(status):
    return status["id"], status, status.get("created_at", "")


def _light(status):
    """An entry for store.link_items: a stored post, by its ids only."""
    return status["id"], Store.light_status(status), status.get("created_at", "")


def route(store, customs, new_by_source, world):
    """Put the new items of the real sources into the free lanes that take them.
    new_by_source: {source: [item ids]} as the poll got them. Returns {stream: [new ids]}."""
    out = {}
    customs = [c for c in customs if c.routed]
    wanted = {f for c in customs for f in c.feeds}
    for source, ids in new_by_source.items():
        if source not in wanted or not ids:
            continue
        idset = set(ids)
        rows = [st for _item_id, st in store.items_by_id(source, idset)]
        for c in customs:
            if source not in c.feeds:
                continue
            taken = [_light(st) for st in rows if c.takes(st, world, source)]
            if taken:  # stored already, the feed's: only linked into the lane
                out.setdefault(c.stream, []).extend(store.link_items(c.stream, taken))
    return {k: v for k, v in out.items() if v}  # by stream, as new_by_source is


CARRIED = "mine:"  # an item fedtail put in itself: no place in the server's list (store)


def carry(store, customs, new_by_source, world, at_end=True):
    """A lane of one stream whose rule says `carry`: the new posts of those streams it
    takes go into its own stream too — Home, a view of the server's home timeline, gets
    the answers in my threads from people I don't follow, which that timeline never
    brings (report 111). Each is an item of fedtail's own ("mine:" + the post's id): the
    server's markers and paging leave it alone (store.LOCAL_ITEM). One older than the
    stream's newest goes where the lane ends (feed.late_at_end, as a late post does).
    A post already in the stream isn't put twice; one the server brings after it takes
    the carried one's place (drop_twins). → {stream: [new item ids]}"""
    out = {}
    for c in customs:
        if c.routed or not c.stream or not c.rule.carry:
            continue
        twins = store.drop_twins(c.stream, [st["id"] for _i, st in store.items_by_id(
            c.stream, set(new_by_source.get(c.stream) or ()))])
        rows = []
        for source in sorted(c.rule.carry):
            ids = set(new_by_source.get(source) or ())
            if ids and source != c.stream:
                rows += [st for _i, st in store.items_by_id(source, ids)
                         if c.takes(st, world, source)]
        new = _carry_rows(store, c.stream, rows, at_end)
        if new or twins:
            out[c.stream] = new
    return out


def carry_stored(store, c, world, limit=400):
    """A lane that carries, for the first time since its rule said so (or changed): what
    its streams hold now, by the posts' own time — history, not news."""
    key = f"carried:{c.name}"
    if store.kv_get(key) == c.digest:
        return []
    rows = []
    for source in sorted(c.rule.carry):
        if source != c.stream:
            rows += [st for _i, st in store.items(source, limit)
                     if c.takes(st, world, source)]
    new = _carry_rows(store, c.stream, rows, at_end=False)
    store.kv_set(key, c.digest)
    return new


def _carry_rows(store, stream, rows, at_end):
    seen, fresh = store.in_stream(stream, [st["id"] for st in rows]), []
    for st in rows:
        if st["id"] not in seen:
            seen.add(st["id"])
            fresh.append(st)
    if not fresh:
        return []
    entries = [(CARRIED + st["id"], st, st.get("created_at", "")) for st in fresh]
    top = store.newest_sort(stream) if at_end else None
    if top is None:
        return store.link_items(stream, entries)
    from .store import now_iso, sort_key
    end = store.last_sort(stream)
    return store.link_items(stream, [e for e in entries if sort_key(e[2], e[0]) >= top]) + \
        store.link_items(stream, [e for e in entries if sort_key(e[2], e[0]) < top],
                         arrived=now_iso(), end=end)


def take(store, custom, statuses, world, source):
    """Put into a lane what of `statuses` (come from `source`) its rule takes. Returns
    the statuses taken."""
    taken = [st for st in statuses if custom.takes(st, world, source)]
    store.put_items(custom.stream, [_entry(st) for st in taken])
    return taken


def unsorted(store, lanes_now, new_by_source, ctx, taken):
    """What came from the read-through sources and no lane took — into "Unsorted".
    taken: status ids the free lanes took this round. Browse sources (federated, local
    while lazy) don't go there: they'd drown it. Returns the new item ids."""
    browse = {lane.source for lane in lanes_now if lane.lazy} - \
        {f for lane in lanes_now if lane.feeds and not lane.lazy for f in lane.feeds}
    put = []
    for source, ids in new_by_source.items():
        if not ids or source in browse or is_custom(source) or source == lanes.UNSORTED:
            continue
        idset = set(ids)
        own = [x for x in lanes_now if x.source == source and not x.feeds]
        rows = [st for _item_id, st in store.items_by_id(source, idset)]
        # held by another lane already: a lane of several sources, a list, a tag lane…
        others = {x.source for x in lanes_now if x.source and x.source != source}
        held = store.held_by(PREFIX, [st["id"] for st in rows]) | \
            store.held_in(others, [st["id"] for st in rows])
        for st in rows:
            if st["id"] in taken or st["id"] in held:
                continue
            # someone put in a list: read in the list's lane (lists.hide_in took them out)
            if st["account"]["id"] in ctx.hidden or real(st)["account"]["id"] in ctx.hidden:
                continue
            if any(lanes.keeps(x, st, ctx) for x in own):
                continue
            put.append(_light(st))
    return store.link_items(lanes.UNSORTED, put)


# what stands in the digest's place when a lane waits for refill(): the rule it was filled
# by — it keeps what it holds — or ANEW, when that was another rule
AGAIN, ANEW = "again:", "anew:"


def backfill(store, custom, world, rows=BACKFILL_ROWS):
    """Fill a lane anew from what is stored for its feeds. Returns how many it took.
    world: what the rules know, or a function that says it — asked after the lane's mark
    is read, so a refill() asked for meanwhile isn't taken for done. The same rule that
    only knows more now keeps what it holds and would take still: its feeds hold less."""
    key = f"custom_rule:{custom.stream}"
    mark = store.kv_get(key)
    if callable(world):
        world = world()
    if _same_rule(custom, mark):
        held = store.held_ids(custom.stream)
        there = {f: store.in_stream(f, held) for f in custom.feeds}
        store.drop_items(custom.stream, [
            i for i, st in store.iter_items(custom.stream)
            if not custom.still_takes(st, world, [f for f in there if st["id"] in there[f]])])
    else:
        store.prune(custom.stream, 0)
    taken = []
    for source in sorted(custom.feeds):
        for _item_id, st in store.iter_items(source, max_rows=rows):
            if custom.takes(st, world, source):  # ids only: the posts may go meanwhile
                taken.append(_light(st))
    store.link_items(custom.stream, taken)
    with store.lock:
        if store.kv_get(key) == mark:
            store.kv_set(key, custom.digest)
    log.info("lane %s: %d posts from %s", custom.name, len(taken),
             ", ".join(sorted(custom.feeds)))
    return len(taken)


def _same_rule(custom, mark):
    """Was the lane filled by this very rule, which only knows more now?"""
    return isinstance(mark, str) and (mark == custom.digest_before
                                      or mark.startswith(f"{AGAIN}{custom.digest}:"))


def refill(store, custom):
    """Have the lane put right at the next round: what its rule asks about is known now."""
    key = f"custom_rule:{custom.stream}"
    with store.lock:
        mark = store.kv_get(key)
        what = f"{AGAIN}{custom.digest}:" if mark == custom.digest or \
            _same_rule(custom, mark) else ANEW
        store.kv_set(key, f"{what}{time.time_ns()}")


def stale(store, custom):
    """Is the lane's stream not what its rule would make (new lane, changed rule)?"""
    return store.kv_get(f"custom_rule:{custom.stream}") != custom.digest
