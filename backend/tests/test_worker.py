import threading

from app.worker.__main__ import run


def test_worker_loop_stops_when_signalled():
    stop = threading.Event()
    stop.set()
    assert run(stop, poll_seconds=0.01) == 0


def test_worker_loop_iterates_until_stopped():
    stop = threading.Event()
    threading.Timer(0.05, stop.set).start()
    assert run(stop, poll_seconds=0.01) >= 1
