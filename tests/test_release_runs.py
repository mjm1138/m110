"""`tools/release.py` watches the run it started, never an older one (#245).

The smoke phase used to sleep 12 s and take the newest `workflow_dispatch` run,
falling back to a completed one. With an older green dispatch run in the list and
a slow new one, it reported "smoke build green" having tested nothing. These
tests stub `gh run list` and the clock: the script must wait for the new run, or
fail closed when it never appears.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging" / "common"))
sys.path.insert(0, str(ROOT / "tools"))
import release  # noqa: E402

OLD_GREEN = {"databaseId": 100, "event": "workflow_dispatch",
             "headBranch": "deps/artifact-actions", "status": "completed",
             "createdAt": "2026-11-01T10:00:00Z"}
OLD_MAIN = {"databaseId": 101, "event": "workflow_dispatch", "headBranch": "main",
            "status": "completed", "createdAt": "2026-11-20T10:00:00Z"}
NEW_MAIN = {"databaseId": 200, "event": "workflow_dispatch", "headBranch": "main",
            "status": "queued", "createdAt": "2026-12-08T21:00:00Z"}


class FakeGh:
    """Stands in for `release.run`: each `gh run list` returns the next listing
    (the last one repeats); other commands are recorded and return ""."""

    def __init__(self, listings):
        self.listings = list(listings)
        self.calls = []
        self.lists = 0

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        if cmd[:3] == ["gh", "run", "list"]:
            i = min(self.lists, len(self.listings) - 1)
            self.lists += 1
            return json.dumps(self.listings[i])
        return ""


@pytest.fixture
def clock(monkeypatch):
    """A fake monotonic clock that `time.sleep` advances, so polling is instant."""
    now = [0.0]
    monkeypatch.setattr(release.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(release.time, "sleep",
                        lambda s: now.__setitem__(0, now[0] + s))
    return now


def _smoke(monkeypatch, gh):
    monkeypatch.setattr(release, "run", gh)
    watched = []
    monkeypatch.setattr(release, "_watch", lambda rid, what: watched.append(rid))
    args = type("A", (), {"dry_run": False})()
    release.smoke(release.versions("1.0.0rc1"), args)
    return watched


def test_smoke_waits_for_the_new_run_past_an_old_green_one(monkeypatch, clock):
    old = [OLD_GREEN, OLD_MAIN]
    # snapshot, then three polls where the dispatch hasn't registered yet
    gh = FakeGh([old, old, old, old, [NEW_MAIN, *old]])
    watched = _smoke(monkeypatch, gh)
    assert watched == ["200"]
    dispatch = gh.calls.index(["gh", "workflow", "run", release.WORKFLOW,
                               "--ref", "main"])
    assert dispatch == 1          # snapshot first, then the dispatch
    assert clock[0] > 0           # it actually waited


def test_smoke_fails_closed_when_the_new_run_never_appears(monkeypatch, clock):
    gh = FakeGh([[OLD_GREEN, OLD_MAIN]])
    with pytest.raises(release.Fail, match="no new"):
        _smoke(monkeypatch, gh)
    assert clock[0] >= release.RUN_APPEAR_TIMEOUT


def test_smoke_never_takes_a_run_on_another_branch(monkeypatch, clock):
    other = dict(OLD_GREEN, databaseId=300, status="queued",
                 createdAt="2026-12-08T21:00:01Z")
    gh = FakeGh([[OLD_GREEN], [other, OLD_GREEN]])
    with pytest.raises(release.Fail):
        _smoke(monkeypatch, gh)


def test_await_run_picks_the_newest_unseen_run(monkeypatch, clock):
    newer = dict(NEW_MAIN, databaseId=201, createdAt="2026-12-08T21:00:05Z")
    monkeypatch.setattr(release, "run", FakeGh([[newer, NEW_MAIN, OLD_MAIN]]))
    assert release._await_run("workflow_dispatch", "main",
                              exclude={"101"}) == "201"


def test_wait_watches_the_tags_own_push_run(monkeypatch, clock):
    tag = release.versions("1.0.0rc1")["tag"]
    old_push = {"databaseId": 50, "event": "push", "headBranch": "v1.0.0-beta.2",
                "status": "completed", "createdAt": "2026-12-04T10:00:00Z"}
    new_push = {"databaseId": 60, "event": "push", "headBranch": tag,
                "status": "in_progress", "createdAt": "2026-12-08T21:10:00Z"}
    monkeypatch.setattr(release, "run", FakeGh([[old_push], [new_push, old_push]]))
    watched = []
    monkeypatch.setattr(release, "_watch", lambda rid, what: watched.append(rid))
    monkeypatch.setattr(release, "_assets", lambda t: ["M110.AppImage"])
    release.wait(release.versions("1.0.0rc1"), type("A", (), {"dry_run": False})())
    assert watched == ["60"]


def test_wait_fails_closed_without_the_tags_run(monkeypatch, clock):
    old_push = {"databaseId": 50, "event": "push", "headBranch": "v1.0.0-beta.2",
                "status": "completed", "createdAt": "2026-12-04T10:00:00Z"}
    monkeypatch.setattr(release, "run", FakeGh([[old_push]]))
    monkeypatch.setattr(release, "_watch", lambda rid, what: pytest.fail("watched"))
    with pytest.raises(release.Fail):
        release.wait(release.versions("1.0.0rc1"), type("A", (), {"dry_run": False})())
