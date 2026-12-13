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
            thread_id TEXT, title TEXT, created_at TEXT
        );
        INSERT INTO orchestration_v2_projection_threads VALUES
            ('child1', 'Research 2nd Brain', '2026-12-13T01:22:33.809Z'),
            ('child2', 'Write social copy', '2026-12-13T01:36:13.546Z'),
            ('grandchild', 'Deep dive', '2026-12-13T01:30:00.000Z'),
            ('mcp:parent1', 'Social Media Postmaker', '2026-12-13T01:19:55.239Z');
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


def test_final_reply_picks_last_long_assistant_message(t3db):
    import json as _json

    con = sqlite3.connect(str(t3db))
    con.executescript(
        """
        CREATE TABLE orchestration_v2_projection_turn_items (
            thread_id TEXT, type TEXT, ordinal INTEGER, payload_json TEXT
        );
        """
    )
    long_reply = "## Instagram Carousel (ready to paste)\n" + ("slide copy " * 60)
    rows = [
        ("mcp:thread1", 1000014, "Step 1/4 delegated. Waiting."),
        ("mcp:thread1", 2000006, "Step 2/4 delegated. Waiting."),
        ("mcp:thread1", 4000005, long_reply),
        ("mcp:thread1", 5000011, "Added the verified public link. " + ("updated file notes " * 40)),
    ]
    for tid, ordinal, text in rows:
        con.execute(
            "INSERT INTO orchestration_v2_projection_turn_items VALUES (?, 'assistant_message', ?, ?)",
            (tid, ordinal, _json.dumps({"text": text})),
        )
    con.commit()
    con.close()
    recovered = agents_mod._t3_final_reply("mcp:thread1")
    assert recovered.startswith("## Instagram Carousel")
    assert agents_mod._t3_final_reply("no-such-thread") == ""


def test_threads_by_title_fallback_lookup(t3db):
    rows = agents_mod._t3_threads_by_title("Social Media Postmaker")
    assert rows == [("mcp:parent1", "2026-12-13T01:19:55.239Z")]
    assert agents_mod._t3_threads_by_title("No Such Agent") == []
