import time
from collections.abc import Callable, Iterator
from queue import Empty, Full, Queue
from threading import Event, Thread
from botocore.eventstream import EventStream


class StreamDeadlineExceeded(TimeoutError):
    """The allotted stream processing time elapsed."""


class DeadlineStream:
    """Bound stream waits even when an upstream tool stops emitting events."""

    def __init__(self, source: EventStream, timeout_seconds: float, check: Callable[[], None] | None = None) -> None:
        self.source = source
        self.timeout_seconds = timeout_seconds
        self.stopped = Event()
        self.queue = Queue(maxsize=16)
        self.check = check

    def _put(self, item: tuple) -> None:
        while not self.stopped.is_set():
            try:
                self.queue.put(item, timeout=0.1)
                return
            except Full:
                continue

    def _read(self) -> None:
        try:
            for event in self.source:
                if self.stopped.is_set():
                    break
                self._put(('event', event))
        except Exception as exc:
            self._put(('error', exc))
        finally:
            self.source.close()
            self._put(('end', None))

    def __iter__(self) -> Iterator[dict]:
        deadline = time.monotonic() + self.timeout_seconds
        Thread(target=self._read, daemon=True, name='harness-stream').start()
        try:
            while not self.stopped.is_set():
                if self.check is not None:
                    self.check()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise StreamDeadlineExceeded('The agent stream exceeded its allotted time.')
                try:
                    kind, value = self.queue.get(timeout=min(remaining, 0.5))
                except Empty:
                    continue
                if kind == 'error':
                    raise value
                if kind == 'end':
                    return
                yield value
        finally:
            self.close()

    def close(self) -> None:
        self.stopped.set()
