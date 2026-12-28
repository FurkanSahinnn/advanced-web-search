"""
Background runs: who drives them and how clients follow them.

A run belongs to one asyncio task that nobody's connection can end. Everything
it reports goes through its ``EventLog`` into the database, and a client reads
the database from the last event it has. Live and replayed events are therefore
the same thing: no gap or duplicate is possible where one becomes the other, and
a slow client only falls behind, it cannot hold up the run or fill up memory.

``graph/runner.py`` (research) and ``graph/repo/runner.py`` (repo searches)
supply what a run does; the states a run can be in are their business.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
from typing import IO, Any, AsyncIterator, Awaitable, Callable, Literal, NamedTuple, Optional

from ..config import get_settings
from ..db import repositories

log = logging.getLogger("advanced_web_search.runs")

StopReason = Literal["cancel", "shutdown", "delete"]
Key = tuple[str, int]  # ("run", run id) or ("repo", search id)

# Report text arrives token by token; it is stored and sent in pieces this long.
_TOKEN_WINDOW = 0.1
_READ_BATCH = 500
# A step in a worker thread cannot be interrupted, so stopping does not wait forever.
_STOP_TIMEOUT = 10.0


class RunStateError(Exception):
    """The run is not in a state that allows this (HTTP 409)."""


class RunNotFoundError(Exception):
    """There is no such run or search (HTTP 404)."""


class Driver(NamedTuple):
    kind: str
    # Do the work, including the final status and event.
    drive: Callable[["Job"], Awaitable[None]]
    # The task was stopped (``job.stop_reason``): record that.
    stopped: Callable[["Job"], Awaitable[None]]
    # The frame describing the stored state of a run nobody is driving, or None
    # when the run does not exist.
    state_frame: Callable[[int], Awaitable[Optional[dict]]]
    # Work with its own slots, which does not report that it waits for one.
    pool: Optional[str] = None


class EventLog:
    """Writes one run's events to the database, in order and in batches."""

    def __init__(self, kind: str, owner_id: int) -> None:
        self._kind, self._id = kind, owner_id
        self._pending: list[dict] = []
        self._urgent = asyncio.Event()
        self._writer: Optional[asyncio.Task] = None
        self.tick = asyncio.Event()  # set (and replaced) whenever there is something to read

    def publish(self, frame: dict) -> None:
        last = self._pending[-1] if self._pending else None
        if frame["type"] != "token":
            self._urgent.set()
        elif last and last["type"] == "token" and _same_text(last, frame):
            data = last["data"]
            last["data"] = {**data, "text": data["text"] + frame["data"]["text"]}
            return
        self._pending.append(dict(frame))
        if self._writer is None or self._writer.done():
            self._writer = asyncio.create_task(self._write())

    async def _write(self) -> None:
        while self._pending:
            if all(f["type"] == "token" for f in self._pending):
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self._urgent.wait(), _TOKEN_WINDOW)
            self._urgent.clear()
            batch, self._pending = self._pending, []
            try:
                await asyncio.to_thread(repositories.append_events, self._kind, self._id, batch)
            except Exception:
                # The results themselves are stored elsewhere; the run goes on.
                log.exception("could not store %d events of %s %s", len(batch), self._kind, self._id)
            self.notify()

    async def flush(self) -> None:
        self._urgent.set()
        if self._writer is not None:
            await asyncio.wait({self._writer})

    def notify(self) -> None:
        tick, self.tick = self.tick, asyncio.Event()
        tick.set()


def queued_frame(owner_id: int) -> dict:
    return {"type": "status", "run_id": owner_id, "data": {"status": "queued"}}


def _same_text(a: dict, b: dict) -> bool:
    """Whether two token frames continue the same text (only ``text`` differs)."""
    def rest(frame: dict) -> dict:
        return {**frame, "data": {k: v for k, v in frame["data"].items() if k != "text"}}

    return "text" in a["data"] and "text" in b["data"] and rest(a) == rest(b)


class Job:
    """One run being worked on in this process."""

    def __init__(self, driver: Driver, owner_id: int) -> None:
        self.driver, self.id = driver, owner_id
        self.log = EventLog(driver.kind, owner_id)
        self.publish = self.log.publish
        self.stop_reason: Optional[StopReason] = None
        self.ending = False  # only its last events are left to store
        self.task: asyncio.Task

    @property
    def key(self) -> Key:
        return self.driver.kind, self.id


class RunManager:
    def __init__(self) -> None:
        self._reset(None)
        self._lock_file: Optional[IO] = None

    def _reset(self, loop: Optional[asyncio.AbstractEventLoop]) -> None:
        self._loop = loop
        self._jobs: dict[Key, Job] = {}
        self._slots: dict[str, asyncio.Semaphore] = {}
        self._stopping = False

    def _bind(self) -> None:
        # Tasks and semaphores belong to one event loop; tests use several.
        loop = asyncio.get_running_loop()
        if self._loop is not loop:
            self._reset(loop)

    # ------------------------------------------------------------------ #
    # Working on runs
    # ------------------------------------------------------------------ #

    def submit(self, driver: Driver, owner_id: int) -> Job:
        """Start working on a run, or queue it when all slots are taken.

        The caller has moved the run to ``created``, which only one request can
        do. If a previous task is still winding down, the new one waits for it.
        """
        self._bind()
        if self._stopping:
            raise RunStateError("The server is shutting down.")
        job = Job(driver, owner_id)
        previous = self._jobs.get(job.key)
        self._jobs[job.key] = job
        job.task = asyncio.create_task(self._work(job, previous), name=f"{driver.kind}-{owner_id}")
        # Not in _work(): a task that is stopped before its first step never enters it.
        job.task.add_done_callback(lambda _: self._forget(job))
        return job

    def _forget(self, job: Job) -> None:
        if self._jobs.get(job.key) is job:
            del self._jobs[job.key]
        job.log.notify()

    async def _work(self, job: Job, previous: Optional[Job]) -> None:
        try:
            try:
                if previous is not None:
                    await asyncio.wait({previous.task})
                slot = self._slots.setdefault(
                    job.driver.pool or job.driver.kind,
                    asyncio.Semaphore(get_settings().max_concurrent_runs),
                )
                if slot.locked() and job.driver.pool is None:
                    job.publish(queued_frame(job.id))
                async with slot:
                    await job.driver.drive(job)
            except asyncio.CancelledError:
                if job.stop_reason is None:
                    job.stop_reason = "shutdown"  # the event loop is going away
                await job.driver.stopped(job)
        except Exception:
            log.exception("%s %s ended unexpectedly", *job.key)
        finally:
            job.ending = True  # interrupting this would leave the job behind for good
            await job.log.flush()

    async def submit_again(self, driver: Driver, owner_id: int) -> None:
        """Like ``submit``, for a run that had stopped."""
        if (job := self.job(driver.kind, owner_id)) is not None:
            await asyncio.wait({job.task})
        # At once, so that nobody who opens the run now takes its old ending for
        # the current state.
        await self.record(driver.kind, owner_id, queued_frame(owner_id))
        self.submit(driver, owner_id)

    def job(self, kind: str, owner_id: int) -> Optional[Job]:
        return self._jobs.get((kind, owner_id)) if self._loop is not None else None

    async def stop(self, kind: str, owner_id: int, reason: StopReason) -> None:
        """Stop the run's task, if there is one, and wait until it has ended."""
        job = self.job(kind, owner_id)
        if job is None:
            return
        self._cancel(job, reason)
        _, pending = await asyncio.wait({job.task}, timeout=_STOP_TIMEOUT)
        if pending:
            log.warning("%s %s is still stopping", kind, owner_id)

    @staticmethod
    def _cancel(job: Job, reason: StopReason) -> None:
        if job.stop_reason is None and not job.ending:
            job.stop_reason = reason
            job.task.cancel()

    # ------------------------------------------------------------------ #
    # Following runs
    # ------------------------------------------------------------------ #

    async def follow(self, driver: Driver, owner_id: int, after: int = 0) -> AsyncIterator[dict]:
        """Yield ``{seq, type, payload}`` after ``after`` until the run settles.

        Ends with a frame that tells the run's state. Usually that is the last
        stored event; when it is not (a run from before the event log, or nothing
        new since ``after``), one with seq 0 is made up from the stored state.
        """
        key = (driver.kind, owner_id)
        self._bind()
        last_type = None
        while True:
            # Taken before reading, so what is written meanwhile sets this tick.
            job = self._jobs.get(key)
            tick = job.log.tick if job else None
            rows = await asyncio.to_thread(
                repositories.read_events, *key, after, _READ_BATCH
            )
            for row in rows:
                after, last_type = row["seq"], row["type"]
                yield row
            if rows:
                continue
            if tick is None:
                break
            await tick.wait()

        frame = await driver.state_frame(owner_id)
        if frame is not None and frame["type"] != last_type:
            yield {"seq": 0, "type": frame["type"],
                   "payload": json.dumps({**frame, "seq": 0}, ensure_ascii=False, default=str)}

    async def record(self, kind: str, owner_id: int, frame: dict) -> None:
        """Store an event of a run that has no task."""
        await asyncio.to_thread(repositories.append_events, kind, owner_id, [frame])

    # ------------------------------------------------------------------ #
    # Process lifecycle
    # ------------------------------------------------------------------ #

    def lock_data_dir(self) -> bool:
        """Whether this is the only server on the data directory.

        A second one (another port, a container on the same volume) must not
        treat the runs of the first as left over from a crash.
        """
        if self._lock_file is None:
            self._lock_file = _try_lock(str(get_settings().data_path / ".runs.lock"))
        return self._lock_file is not None

    async def shutdown(self) -> None:
        """Stop all runs; they are stored as interrupted and can be resumed."""
        if self._loop is asyncio.get_running_loop():
            self._stopping = True
            jobs = list(self._jobs.values())
            for job in jobs:
                self._cancel(job, "shutdown")
            if jobs:
                await asyncio.wait({j.task for j in jobs}, timeout=_STOP_TIMEOUT)
        self._reset(None)
        if self._lock_file is not None:
            self._lock_file.close()
            self._lock_file = None


def _try_lock(path: str) -> Optional[IO]:
    """An open file that is locked until it is closed or the process ends."""
    try:
        handle = open(path, "a+b")
    except OSError as exc:
        log.warning("cannot open %s: %s", path, exc)
        return None
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return handle
    except BlockingIOError:
        handle.close()
        return None
    except PermissionError:  # how Windows reports a held lock
        handle.close()
        return None
    except (OSError, ImportError) as exc:
        # Some network file systems cannot lock. Being alone is the normal case.
        log.warning("cannot lock %s: %s", path, exc)
        return handle


manager = RunManager()


# --------------------------------------------------------------------------- #
# Shared by the two runners
# --------------------------------------------------------------------------- #

class CostMeter:
    """Moves a run's LLM usage into the database while it works.

    After every step rather than at the end, so that a crash loses at most one
    step and the UI can show the running total.
    """

    def __init__(self, acc: dict, save: Callable[[dict], Any], total: Callable[[], Optional[dict]],
                 publish: Callable[[dict], None], owner_id: int) -> None:
        self._acc, self._save, self._total = acc, save, total
        self._publish, self._id = publish, owner_id
        self._saved: dict[str, float] = {}

    async def save(self) -> None:
        keys = ("prompt_tokens", "completion_tokens", "cost_usd", "calls")
        now = {k: self._acc.get(k) or 0 for k in keys}
        if now["calls"] == self._saved.get("calls", 0):
            return
        delta = {k: now[k] - self._saved.get(k, 0) for k in keys}
        self._saved = now
        try:
            await asyncio.to_thread(self._save, delta)
            row = await asyncio.to_thread(self._total) or {}
        except Exception:
            log.warning("could not store the cost of %s", self._id, exc_info=True)
            return
        tokens_in, tokens_out = int(row.get("tokens_in") or 0), int(row.get("tokens_out") or 0)
        self._publish({
            "type": "run_cost", "run_id": self._id, "node": "finalizer",
            "data": {"cost": {
                "prompt_tokens": tokens_in,
                "completion_tokens": tokens_out,
                "total_tokens": tokens_in + tokens_out,
                "cost_usd": round(float(row.get("cost_usd") or 0.0), 6),
                "calls": int(row.get("llm_calls") or 0),
            }},
        })


def load_json(value: Any) -> dict:
    """A JSON object column as a dict ({} for NULL or anything else)."""
    try:
        data = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}
