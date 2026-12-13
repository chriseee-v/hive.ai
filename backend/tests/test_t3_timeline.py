import json
import sqlite3

import pytest

from app import agents as agents_mod
from app import browser_control
from app.errors import WorkerError


@pytest.fixture()
def t3db(tmp_path, monkeypatch):
    db = tmp_path / "statev2.sqlite"
    con = sqlite3.connect(db)
    con.executescript(
        """
        CREATE TABLE orchestration_v2_projection_threads (
            thread_id TEXT, title TEXT, created_at TEXT, updated_at TEXT, project_id TEXT
        );
        CREATE TABLE projection_projects (
            project_id TEXT, workspace_root TEXT
        );
        CREATE TABLE orchestration_v2_projection_runs (
            run_id TEXT, thread_id TEXT, ordinal INTEGER, status TEXT,
            requested_at TEXT, completed_at TEXT
        );
        CREATE TABLE orchestration_v2_projection_messages (
            thread_id TEXT
        );
        CREATE TABLE orchestration_v2_projection_turn_items (
            thread_id TEXT, type TEXT, status TEXT, ordinal INTEGER, payload_json TEXT
        );
        CREATE TABLE orchestration_v2_projection_subagents (
            thread_id TEXT, child_thread_id TEXT, status TEXT, run_id TEXT, started_at TEXT
        );
        INSERT INTO projection_projects VALUES ('p1', '/ws/tenant/shared');
        INSERT INTO orchestration_v2_projection_threads VALUES
            ('mcp:t1', 'Social Media Postmaker', '2026-12-13T01:19:55Z', '2026-12-13T02:01:53Z', 'p1'),
            ('thread:child1', 'Research 2nd Brain', '2026-12-13T01:22:33Z', '2026-12-13T01:35:16Z', 'p1');
        INSERT INTO orchestration_v2_projection_runs VALUES
            ('run:thread:mcp%3At1:ordinal:1', 'mcp:t1', 1, 'completed', '2026-12-13T01:19:55Z', '2026-12-13T01:23:24Z'),
            ('run:thread:mcp%3At1:ordinal:2', 'mcp:t1', 2, 'interrupted', '2026-12-13T01:54:47Z', '2026-12-13T01:55:47Z'),
            ('run:thread:mcp%3At1:ordinal:3', 'mcp:t1', 3, 'running', '2026-12-13T02:01:53Z', '');
        INSERT INTO orchestration_v2_projection_messages VALUES ('mcp:t1');
        INSERT INTO orchestration_v2_projection_messages VALUES ('thread:child1');
        """
    )
    items = [
        ("mcp:t1", "user_message", "completed", 1000001,
         {"text": "You are Social Media Postmaker. Follow these instructions:\n\nTask:\nMake a carousel\n\n[system] Your Hivedeck task id is abc. Authorization: Bearer deadbeefdeadbeefdeadbeefdeadbeef\n\nSecond Brain reusable outcomes:\n- injected stuff", "createdBy": "agent"}),
        ("mcp:t1", "reasoning", "completed", 1000002, {"text": "planning"}),
        ("mcp:t1", "command_execution", "completed", 1000003, {"input": "ls outputs", "output": "carousel.html"}),
        ("mcp:t1", "assistant_message", "completed", 1000004, {"text": "## Instagram Carousel\nSlide 1..."}),
        ("mcp:t1", "user_message", "completed", 2000001, {"text": "see why is output not shown", "createdBy": "user"}),
        ("mcp:t1", "run_interrupt_result", "interrupted", 2000002, {"message": "Stopped by user"}),
        ("mcp:t1", "user_message", "completed", 3000001, {"text": "make the design better", "createdBy": "user"}),
        ("thread:child1", "assistant_message", "completed", 1000002, {"text": "Research findings: " + "x" * 500}),
    ]
    for tid, typ, status, ordinal, payload in items:
        con.execute(
            "INSERT INTO orchestration_v2_projection_turn_items VALUES (?, ?, ?, ?, ?)",
            (tid, typ, status, ordinal, json.dumps(payload)),
        )
    con.execute(
        "INSERT INTO orchestration_v2_projection_subagents VALUES (?, ?, ?, ?, ?)",
        ("mcp:t1", "thread:child1", "completed", "run:thread:mcp%3At1:ordinal:1", "2026-12-13T01:22:33Z"),
    )
    con.commit()
    con.close()
    monkeypatch.setenv("COMMAND_CENTRE_T3_DB", str(db))
    return db


def test_timeline_groups_runs_messages_activity_and_subagents(t3db):
    timeline = agents_mod._t3_thread_timeline("mcp:t1", limit_turns=8)
    assert timeline["exists"] is True
    assert timeline["active"] is True  # run 3 still running
    turns = {t["ordinal"]: t for t in timeline["turns"]}
    assert set(turns) == {1, 2, 3}
    # Run 1 seed user text is unwrapped to the actual task.
    assert turns[1]["messages"][0] == {"role": "user", "text": "Make a carousel"}
    assert turns[1]["messages"][1]["role"] == "assistant"
    assert turns[1]["activity"]["commands"] >= 1
    assert turns[1]["trace"], "trace nodes expected"
    assert turns[1]["subagents"][0]["title"] == "Research 2nd Brain"
    assert turns[1]["subagents"][0]["status"] == "completed"
    assert turns[2]["interrupted"] is True
    assert turns[2]["messages"][0]["text"] == "see why is output not shown"
    assert turns[3]["status"] == "running"


def test_timeline_for_agent_fills_subagent_final_text(t3db, monkeypatch):
    monkeypatch.setenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", "/ws")
    monkeypatch.setattr(
        agents_mod.store, "read_json",
        lambda name, default=None: {"tenant@example.com|tenant@example.com|built-1": "mcp:t1"},
    )
    timeline = agents_mod._t3_thread_timeline_for_agent(
        "built-1", "Social Media Postmaker", "tenant@example.com", "tenant@example.com", 8,
    )
    assert timeline["exists"] is True
    subs = timeline["turns"][0]["subagents"]
    assert subs and subs[0]["final_text"].startswith("Research findings:")


def test_rotation_marker_hides_previous_thread(t3db, monkeypatch):
    monkeypatch.setenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", "/ws")
    data = {
        "t3_agent_threads.json": {},
        "t3_agent_threads_rotated.json": {"tenant@example.com|built-1": "2026-12-13T02:00:00+00:00"},
    }
    monkeypatch.setattr(
        agents_mod.store, "read_json",
        lambda name, default=None: data.get(name, default if default is not None else {}),
    )
    # Legacy timestamp marker: thread created 01:19:55 < marker 02:00, but its
    # latest run is RUNNING, so it must never be hidden mid-flight.
    assert agents_mod._t3_thread_for_agent(
        "built-1", "Social Media Postmaker", "tenant@example.com", "tenant@example.com") == "mcp:t1"
    # Structured marker hiding this exact thread: hidden (previous conversation).
    data["t3_agent_threads_rotated.json"]["tenant@example.com|built-1"] = {
        "at": "2026-12-13T02:00:00+00:00", "hide": ["mcp:t1"],
    }
    assert agents_mod._t3_thread_for_agent(
        "built-1", "Social Media Postmaker", "tenant@example.com", "tenant@example.com") == ""


def test_rotate_t3_thread_deletes_mapping_and_stamps_marker(monkeypatch):
    backing = {
        "t3_agent_threads.json": {
            "tenant@example.com|tenant@example.com|built-1": "mcp:old",
            "tenant@example.com|shared|built-1": "mcp:old2",
            "tenant@example.com|tenant@example.com|built-2": "mcp:keep",
            "other@example.com|shared|built-1": "mcp:other-tenant",
        },
        "t3_agent_thread_runs.json": {"tenant@example.com|shared|built-1": 7},
        "t3_agent_threads_rotated.json": {},
    }
    monkeypatch.setattr(
        agents_mod.store, "read_json",
        lambda name, default=None: dict(backing.get(name) or {}),
    )
    monkeypatch.setattr(
        agents_mod.store, "write_json",
        lambda name, value: backing.__setitem__(name, dict(value)),
    )
    monkeypatch.setattr(agents_mod, "_t3_thread_for_agent", lambda *a, **k: "mcp:old")
    deleted = agents_mod._rotate_t3_thread("built-1", "tenant@example.com")
    assert deleted == 2
    assert backing["t3_agent_threads.json"] == {
        "tenant@example.com|tenant@example.com|built-2": "mcp:keep",
        "other@example.com|shared|built-1": "mcp:other-tenant",
    }
    assert backing["t3_agent_thread_runs.json"] == {}
    marker = backing["t3_agent_threads_rotated.json"]["tenant@example.com|built-1"]
    assert marker["hide"] == ["mcp:old"]


def test_threads_list_active_first_and_tenant_scoped(t3db, monkeypatch):
    monkeypatch.setenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", "/ws")
    owner_view = agents_mod._t3_threads_list("anyone@example.com", True)
    ids = [t["thread_id"] for t in owner_view["threads"]]
    assert ids[0] == "mcp:t1"  # running run -> active first
    assert "thread:child1" in ids
    tenant_view = agents_mod._t3_threads_list("tenant", False)
    assert {t["thread_id"] for t in tenant_view["threads"]} >= {"mcp:t1", "thread:child1"}
    other_view = agents_mod._t3_threads_list("other@example.com", False)
    assert other_view["threads"] == []


def test_artifact_ticket_mint_consume_one_use(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    html = ws / "tenant@example.com" / "shared" / "out" / "carousel.html"
    html.parent.mkdir(parents=True)
    html.write_text("<html>hi</html>", encoding="utf-8")
    monkeypatch.setenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", str(ws))
    monkeypatch.setenv("HIVEDECK_PUBLIC_URL", "https://deck.example.test")

    minted = browser_control.mint_file_ticket("tenant@example.com", False, str(html))
    assert minted["url"].startswith("https://deck.example.test/api/artifacts/file?ticket=")
    ticket = minted["url"].rsplit("ticket=", 1)[1]
    consumed = browser_control.consume_file_ticket(ticket)
    assert consumed is not None and consumed.name == "carousel.html"
    assert browser_control.consume_file_ticket(ticket) is None  # one-use


def test_artifact_path_rejects_other_tenant_and_non_html(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    other = ws / "other@example.com" / "shared" / "x.html"
    other.parent.mkdir(parents=True)
    other.write_text("<html/>", encoding="utf-8")
    notes = ws / "tenant@example.com" / "notes.txt"
    notes.parent.mkdir(parents=True, exist_ok=True)
    notes.write_text("hi", encoding="utf-8")
    monkeypatch.setenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", str(ws))
    with pytest.raises(WorkerError):
        browser_control.validate_artifact_path("tenant@example.com", False, str(other))
    with pytest.raises(WorkerError):
        browser_control.validate_artifact_path("tenant@example.com", False, str(notes))
    with pytest.raises(WorkerError):
        browser_control.validate_artifact_path("tenant@example.com", False, "relative/path.html")
    # Owner may preview any tenant workspace (existing owner-bypass pattern).
    assert browser_control.validate_artifact_path("owner@example.com", True, str(other)).name == "x.html"


def test_skills_list_workspace_shadows_global_and_loads_body(tmp_path, monkeypatch):
    ws = tmp_path / "ws"
    home = tmp_path / "home"
    alpha_ws = ws / "tenant" / "shared" / ".opencode" / "skills" / "alpha"
    alpha_ws.mkdir(parents=True)
    (alpha_ws / "SKILL.md").write_text(
        "---\nname: alpha\ndescription: Workspace alpha skill\n---\n\nAlpha body instructions.\n", encoding="utf-8")
    alpha_global = home / ".config" / "opencode" / "skills" / "alpha"
    alpha_global.mkdir(parents=True)
    (alpha_global / "SKILL.md").write_text(
        "---\nname: alpha\ndescription: Global alpha skill\n---\n\nGlobal body.\n", encoding="utf-8")
    beta_global = home / ".config" / "opencode" / "skills" / "beta"
    beta_global.mkdir(parents=True)
    (beta_global / "SKILL.md").write_text(
        "---\nname: beta\ndescription: Global beta skill\n---\n\nBeta body.\n", encoding="utf-8")
    monkeypatch.setenv("COMMAND_CENTRE_OPENCODE_WORKSPACE", str(ws))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))

    skills = agents_mod._t3_skills_list("tenant", "shared")
    by_name = {s["name"]: s for s in skills}
    assert by_name["alpha"]["scope"] == "workspace"
    assert by_name["alpha"]["description"] == "Workspace alpha skill"
    assert by_name["beta"]["scope"] == "global"
    body = agents_mod._load_skill_content("alpha", "tenant", "shared")
    assert "Alpha body instructions." in body
    assert "Global body." not in body
    assert agents_mod._load_skill_content("does-not-exist", "tenant", "shared") == ""


def test_thread_lineage_ancestors_and_descendants(t3db):
    root = agents_mod._t3_thread_lineage("mcp:t1")
    assert root["exists"] is True
    assert root["ancestors"] == []
    assert [(d["thread_id"], d["depth"]) for d in root["descendants"]] == [("thread:child1", 1)]

    child = agents_mod._t3_thread_lineage("thread:child1")
    assert child["exists"] is True
    assert [a["thread_id"] for a in child["ancestors"]] == ["mcp:t1"]
    assert child["descendants"] == []


def test_canonical_thread_id_rebuilds_encoded_separators(t3db):
    # Delegated-task thread ids store literal %3A separators; through the
    # browser/proxy they can arrive with separators decoded to ':'.
    import sqlite3 as _sq

    stored = "thread:delegated-task:command%3Amcp%3Au1%3Adelegate-task%3Au2"
    con = _sq.connect(str(t3db))
    con.execute(
        "INSERT INTO orchestration_v2_projection_threads VALUES (?, 'Design carousel HTML', '2026-12-13T01:45:52Z', '2026-12-13T01:45:52Z', 'p1')",
        (stored,),
    )
    con.commit()
    con.close()
    decoded = "thread:delegated-task:command:mcp:u1:delegate-task:u2"
    assert agents_mod._t3_canonical_thread_id(decoded) == stored
    assert agents_mod._t3_canonical_thread_id(stored) == stored
    assert agents_mod._t3_canonical_thread_id("mcp:t1") == "mcp:t1"
