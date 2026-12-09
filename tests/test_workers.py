import threading

from tests.conftest import wait_for


def test_callbacks_run_on_gui_thread(qapp):
    from film_scanner.gui.workers import run_task

    main = threading.get_ident()
    seen = {}

    def work(x, progress):
        seen["worker"] = threading.get_ident()
        progress("step", 1, 2)
        return x * 2

    run_task(
        work,
        21,
        on_done=lambda r: seen.update(result=r, done=threading.get_ident()),
        on_failed=lambda m: seen.update(error=m),
        on_progress=lambda *a: seen.update(progress=threading.get_ident()),
    )
    wait_for(qapp, lambda: "result" in seen)
    assert seen["result"] == 42
    assert seen["worker"] != main
    assert seen["done"] == main and seen["progress"] == main


def test_failure_is_reported(qapp):
    from film_scanner.gui.workers import run_task

    errors = []

    def boom():
        raise ValueError("bad scan")

    run_task(boom, on_done=print, on_failed=errors.append)
    wait_for(qapp, lambda: errors)
    assert errors == ["bad scan"]
