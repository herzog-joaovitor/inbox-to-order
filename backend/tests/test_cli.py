import sys

import pytest

from inbox_to_order import cli


@pytest.fixture
def run(monkeypatch):
    def run(*args):
        monkeypatch.setattr(sys, "argv", ["inbox-to-order", *args])
        cli.main()

    return run


def test_serve(run, monkeypatch):
    calls = []
    monkeypatch.setattr("uvicorn.run", lambda app, **options: calls.append((app, options)))
    run("serve", "--host", "0.0.0.0")  # as in the Dockerfile
    options = {"factory": True, "host": "0.0.0.0", "port": 8000}
    assert calls == [("inbox_to_order.api:create_app", options)]


def test_work(run, monkeypatch):
    calls = []
    monkeypatch.setattr("inbox_to_order.worker.run_forever", lambda: calls.append("working"))
    run("work")
    assert calls == ["working"]


def test_unknown_commands_are_refused(run):
    with pytest.raises(SystemExit):
        run("dance")
