"""The agent's work in the background: one piece on a thread of its own, to its end.

AgentCore keeps a session for as long as its work is registered as a task, and the app
hears every minute that a claim is still being worked.
"""

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Event, Thread

from bedrock_agentcore import BedrockAgentCoreApp

from agent import api, harness, improver_api

EVERY = 60  # Seconds. The app counts work as stopped after five minutes' silence.

logger = logging.getLogger(__name__)


def nothing(*_: object) -> None:
    """Do nothing, where a piece of work has nothing to say or to let go of."""


@dataclass(frozen=True)
class Work:
    """A piece of work: what to do, how to say it goes on, and how to say it failed."""

    name: str
    do: Callable[[], object]
    keep: Callable[[], None] | None = None
    fail: Callable[[str], None] = nothing
    ended: Callable[[], None] = nothing


def stop_everything(why: str) -> None:
    """Mark a run and a round that broke off as stopped."""
    api.stop_runs(why)
    improver_api.stop_rounds(why)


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


def work_to_its_end(work: Work) -> None:
    """Do some work, and record why if it breaks off."""
    try:
        if work.keep:
            with telling(work.keep):
                work.do()
        else:
            work.do()
    except (api.Refused, harness.OutOfCredit, harness.ReplyTooLong) as known:
        # Such as a round that a handler stopped meanwhile.
        logger.warning("%s ended early: %s", work.name, known)
        work.fail(str(known))
    except Exception as error:
        logger.exception("%s broke off", work.name)
        work.fail(f"The work broke off: {type(error).__name__}")


def start(app: BedrockAgentCoreApp, work: Work) -> None:
    """Do some work on a thread of its own, registered with AgentCore until it ends."""
    task = app.add_async_task(work.name)

    def run() -> None:
        try:
            work_to_its_end(work)
        except Exception as error:
            logger.warning("The app couldn't be told that it ended: %r", error)
        finally:
            work.ended()
            app.complete_async_task(task)

    Thread(target=run, name=work.name, daemon=True).start()
