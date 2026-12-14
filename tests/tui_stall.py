"""What a Textual app stood at when a test's wait ran out: its queue, its pending
next-callbacks and every asyncio task's stack (a terminal test stalled on CI with no
trace of where; the report says which await held the app)."""
import asyncio
import io
import os
import sys
import threading
import time
import traceback


def report(app):
    out = io.StringIO()
    try:
        out.write(f"app queue {app._message_queue.qsize()}, "
                  f"next callbacks {len(app._next_callbacks)}: "
                  f"{[getattr(c.callback, 'func', c.callback) for c in app._next_callbacks]}\n")
        out.write(f"screen {app.screen!r} queue {app.screen._message_queue.qsize()}\n")
    except Exception as e:  # noqa: BLE001 — a report, never a second failure
        out.write(f"(app: {e})\n")
    core = getattr(app, "core", None)
    for name in ("pool", "bg", "reads", "sends"):
        pool = getattr(getattr(core, "primary", core), name, None)
        if pool is not None:
            out.write(f"core.{name}: queued {pool._work_queue.qsize()}, "
                      f"threads {len(pool._threads)}\n")
    for t in asyncio.all_tasks():
        out.write(f"--- task {t.get_name()}\n")
        t.print_stack(limit=8, file=out)
    names = {t.ident: t.name for t in threading.enumerate()}
    for ident, frame in sys._current_frames().items():
        if ident == threading.get_ident():
            continue
        out.write(f"--- thread {names.get(ident, ident)}\n")
        out.write("".join(traceback.format_stack(frame, limit=8)))
    text = out.getvalue()
    where = os.environ.get("FEDTAIL_STALL_DIR")
    if where:
        with open(os.path.join(where, f"stall-{time.time():.3f}.txt"), "w") as f:
            f.write(text)
    return text
