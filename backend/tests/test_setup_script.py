"""deploy/setup.sh, with Docker and the website replaced."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "deploy/setup.sh"
SETTINGS = {
    "CLOUDFLARE_ACCOUNT_ID": "account",
    "CLOUDFLARE_API_TOKEN": "ai-token",
    "TUNNEL_TOKEN": "tunnel-token",
}

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="a script for Linux servers")


@pytest.fixture
def server(tmp_path):
    (tmp_path / "bin").mkdir()
    commands = {
        "docker": 'echo "$* ${TUNNEL_TOKEN:-}" >> "$ROOT/docker.log"; [ ! -e "$ROOT/no-docker" ]',
        "curl": '[ ! -e "$ROOT/unreachable" ]',
        "sleep": "",
    }
    for name, body in commands.items():
        path = tmp_path / "bin" / name
        path.write_text(f"#!/usr/bin/env bash\n{body}\n")
        path.chmod(0o755)
    (tmp_path / "deploy").mkdir()
    shutil.copy(SCRIPT, tmp_path / "deploy")
    return tmp_path


def run(server, settings=None, typed=None):
    env = {"PATH": f"{server}/bin:/usr/bin:/bin", "ROOT": str(server), "TERM": "dumb"}
    command = [str(server / "deploy/setup.sh")]
    if typed is not None:  # `script` gives it a terminal to ask questions on
        command = ["script", "-qec", command[0], "/dev/null"]
    return subprocess.run(
        command,
        env=env | (settings or {}),
        input=typed,
        capture_output=True,
        text=True,
        timeout=20,
        start_new_session=True,  # without a terminal, a question is an error instead of a wait
    )


def saved(server):
    lines = (server / "deploy/.env").read_text().splitlines()
    return dict(line.split("=", 1) for line in lines)


def test_runs_without_questions(server):
    result = run(server, SETTINGS)
    assert result.returncode == 0, result.stderr
    env = saved(server)
    assert len(env.pop("DB_PASSWORD")) == 48
    assert env == SETTINGS
    assert (server / "deploy/.env").stat().st_mode & 0o777 == 0o600
    assert "compose up -d --build" in (server / "docker.log").read_text()
    assert not any(secret in result.stdout + result.stderr for secret in SETTINGS.values())


def test_running_again_keeps_everything_but_what_is_given(server):
    run(server, SETTINGS)
    before = saved(server)
    assert run(server).returncode == 0
    assert saved(server) == before
    assert run(server, {"TUNNEL_TOKEN": "new"}).returncode == 0
    assert saved(server) == before | {"TUNNEL_TOKEN": "new"}


def test_asks_until_it_gets_an_answer_and_hides_it(server):
    typed = "\naccount\nai-token\ncloudflared service install tunnel-token\n"
    result = run(server, typed=typed)
    assert result.returncode == 0, result.stdout
    assert result.stdout.count("Cloudflare account ID") == 2
    env = saved(server)
    del env["DB_PASSWORD"]
    assert env == SETTINGS


def test_says_when_the_website_cannot_reach_it(server):
    (server / "unreachable").touch()
    result = run(server, SETTINGS)
    assert result.returncode == 1
    assert "It didn't answer" in result.stdout
    assert "compose logs --tail 15 tunnel api" in (server / "docker.log").read_text()


def test_says_when_docker_is_missing(server):
    (server / "no-docker").touch()
    result = run(server, SETTINGS)
    assert result.returncode == 1
    assert "Install Docker" in result.stderr
    assert not (server / "deploy/.env").exists()
