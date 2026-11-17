from threading import Event
from collections.abc import Iterator
import pytest
from app.stream import DeadlineStream, StreamDeadlineExceeded


def test_deadline_interrupts_a_silent_upstream_and_closes_it() -> None:
    release, closed = Event(), Event()

    class Source:
        def __iter__(self) -> Iterator[dict]:
            release.wait(timeout=2)
            yield {'late': True}

        def close(self) -> None:
            closed.set()

    stream = DeadlineStream(Source(), 0.03)
    try:
        with pytest.raises(StreamDeadlineExceeded):
            list(stream)
        assert stream.stopped.is_set()
    finally:
        release.set()
    assert closed.wait(timeout=1)


def test_stream_preserves_events_and_propagates_errors() -> None:
    closed = Event()

    class Source:
        def __iter__(self) -> Iterator[dict]:
            yield {'messageStart': {'role': 'assistant'}}
            raise ValueError('upstream failure')

        def close(self) -> None:
            closed.set()

    stream = iter(DeadlineStream(Source(), 1))
    assert next(stream) == {'messageStart': {'role': 'assistant'}}
    with pytest.raises(ValueError, match='upstream failure'):
        next(stream)
    assert closed.wait(timeout=1)


def test_cancellation_check_runs_without_upstream_events() -> None:
    release, closed = Event(), Event()

    class Source:
        def __iter__(self) -> Iterator[dict]:
            release.wait(timeout=2)
            yield {'late': True}

        def close(self) -> None:
            closed.set()

    def check() -> None:
        raise InterruptedError('cancelled')

    try:
        with pytest.raises(InterruptedError, match='cancelled'):
            list(DeadlineStream(Source(), 1, check))
    finally:
        release.set()
    assert closed.wait(timeout=1)
