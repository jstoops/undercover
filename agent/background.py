"""The agent's work in the background, and its word to the app while it goes on."""

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import Event, Thread

EVERY = 60  # Seconds. The app counts work as stopped after five minutes' silence.

logger = logging.getLogger(__name__)


@contextmanager
def telling(still_going: Callable[[], None]) -> Iterator[None]:
    """Tell the app every minute that some work is still going, until it ends."""
    ended = Event()

    def keep_telling() -> None:
        while not ended.wait(EVERY):
            try:
                still_going()
            except Exception as error:  # The next minute's word may get through.
                logger.warning("The app couldn't be told of the work: %r", error)

    Thread(target=keep_telling, daemon=True).start()
    try:
        yield
    finally:
        ended.set()
