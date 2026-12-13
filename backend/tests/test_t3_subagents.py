import sqlite3

import pytest

from app import agents as agents_mod


@pytest.fixture()
def t3db(tmp_path, monkeypatch):
    db = tmp_path / "statev2.sqlite"
    con = sqlite3.connect(db)
    con.executescript(
        """
        CREATE TABLE orchestration_v2_projection_subagents (
            thread_id TEXT, child_thread_id TEXT, status TEXT
        );
        CREATE TABLE orchestration_v2_projection_threads (
            thread_id TEXT, title TEXT
        );
        INSERT INTO orchestration_v2_projection_threads VALUES
            ('child1', 'Research 2nd Brain'),
            ('child2', 'Write social copy'),
            ('grandchild', 'Deep dive');
        INSERT INTO orchestration_v2_projection_subagents VALUES
            ('parent', 'child1', 'running'),
            ('parent', 'child2', 'completed'),
            ('child1', 'grandchild', 'pending');
        """
    )
    con.commit()
    con.close()
    monkeypatch.setenv("COMMAND_CENTRE_T3_DB", str(db))
    return db


def test_active_subagents_includes_running_descendants_only(t3db):
    active = agents_mod._t3_active_subagents("parent")
    got = {(a["child_thread_id"], a["title"], a["status"]) for a in active}
    assert got == {
        ("child1", "Research 2nd Brain", "running"),
        ("grandchild", "Deep dive", "pending"),
    }


def test_no_active_subagents_when_all_terminal(t3db):
    con = sqlite3.connect(str(t3db))
    con.execute("UPDATE orchestration_v2_projection_subagents SET status = 'completed'")
    con.commit()
    con.close()
    assert agents_mod._t3_active_subagents("parent") == []


def test_unknown_thread_has_no_active_subagents(t3db):
    assert agents_mod._t3_active_subagents("no-such-thread") == []
    assert agents_mod._t3_active_subagents("") == []
