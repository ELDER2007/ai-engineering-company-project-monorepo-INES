"""Run a lookup with a time limit, so a service that does not answer never leaves the graph waiting."""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable


class ToolTimeout(Exception):
    pass


def within(seconds: float, call: Callable):
    """``call()``, or ``ToolTimeout`` after ``seconds``. The lookup runs in its own thread, which is left to finish on its own (it only reads)."""
    done: queue.Queue = queue.Queue(maxsize=1)

    def run() -> None:
        try:
            done.put((True, call()))
        except BaseException as problem:  # noqa: BLE001 - handed to the caller
            done.put((False, problem))

    threading.Thread(target=run, daemon=True).start()
    try:
        ok, value = done.get(timeout=seconds)
    except queue.Empty:
        raise ToolTimeout(f"no answer in {seconds} s") from None
    if not ok:
        raise value
    return value
