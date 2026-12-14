"""Brain context quality regressions.

Found in a live Swarm trace ("open YouTube" took 7 orchestrator steps):
- second_brain.context_for fell back to the LATEST facts when no fact
  matched a prompt, injecting irrelevant memory into trivial tasks.
- knowledge_graph.context_for recalled entities on substring token hits
  ("open" -> "OpenClaw"), poisoning prompts with unrelated relations.
"""

import pytest

from app import brain_vector, knowledge_graph, second_brain


@pytest.fixture(autouse=True)
def _restore_tenant():
    # use_tenant() sets a contextvar that other test modules rely on being
    # "local" (their DB isolation only applies to the default tenant).
    yield
    knowledge_graph.use_tenant("local")


def test_context_for_no_latest_facts_fallback_for_real_prompt(monkeypatch):
    def fake_list_facts(q="", limit=6, tenant_id=None):
        if q:
            return []
        return [{"kind": "fact", "text": "LATEST FACT TEXT"}]

    monkeypatch.setattr(second_brain, "list_facts", fake_list_facts)
    monkeypatch.setattr(second_brain, "list_notes", lambda *a, **k: [])
    monkeypatch.setattr(knowledge_graph, "context_for", lambda *a, **k: [])

    assert second_brain.context_for("open youtube", tenant_id="t1") == ""
    # Empty query = general context request: latest facts are intended.
    assert "LATEST FACT TEXT" in second_brain.context_for("", tenant_id="t1")


def test_knowledge_graph_strong_word_match_gate(monkeypatch):
    def fake_search_entities(query, limit=8):
        return [
            {"name": "OpenClaw", "entity_key": "openclaw"},
            {"name": "YouTube", "entity_key": "youtube"},
        ]

    def fake_neighbors(entity_key, depth=2):
        return [{"id": 1, "fact": "f", "from_name": "A", "relation": "r", "to_name": "B"}]

    monkeypatch.setattr(knowledge_graph, "search_entities", fake_search_entities)
    monkeypatch.setattr(knowledge_graph, "neighbors", fake_neighbors)

    items = knowledge_graph.context_for("open youtube")
    assert [i["entity"] for i in items] == ["YouTube"]

    items = knowledge_graph.context_for("openclaw")
    assert [i["entity"] for i in items] == ["OpenClaw"]


def test_reuse_block_empty_when_no_strong_graph_or_vector_hits(monkeypatch):
    monkeypatch.setattr(knowledge_graph, "context_for", lambda *a, **k: [])
    monkeypatch.setattr(brain_vector, "search", lambda *a, **k: [])
    assert brain_vector.reuse_block("open youtube", tenant="t1") == ""


def test_opencode_system_note_capability_manifest_and_browser_workflow():
    from types import SimpleNamespace

    from app.main import _opencode_system_note

    note = _opencode_system_note(SimpleNamespace(id="task-42"), "ticket-xyz")
    # Direct-first behaviour is stated before delegation machinery.
    assert "do NOT list agents" in note
    # Stable capability manifest so agents stop catalog-searching known tools.
    assert "Capabilities you already have" in note
    assert "hivedeck_music_play" in note
    assert "windows_mcp_task" in note
    # Dead T3 browser tools are called out, with the deck-browser workflow
    # (inspect → click/type → verify) instead of stop-at-opened.
    assert "[browser.not_attached]" in note
    assert "/browser/session/start" in note
    assert "/inspect" in note
    assert "/click" in note
    assert "KEEP GOING" in note
    # Delegation linkage mechanics preserved.
    assert "task-42" in note
    assert "ticket-xyz" in note
    assert "parent_task_id" in note
