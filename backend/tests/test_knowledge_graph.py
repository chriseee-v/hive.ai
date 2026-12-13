import asyncio

import pytest

from app import knowledge_graph, memory


@pytest.fixture(autouse=True)
def isolated_stores(tmp_path, monkeypatch):
    monkeypatch.setattr(knowledge_graph, "DB_PATH", tmp_path / "graph.sqlite3")
    monkeypatch.setattr(memory, "DB_PATH", tmp_path / "memory.sqlite3")
    monkeypatch.setenv("COMMAND_CENTRE_MEMORY_ENABLED", "true")


def test_entity_upsert_merges_properties_and_keeps_specific_type():
    first = knowledge_graph.upsert_entity("Hive Deck", "product", {"domain": "hivedeck.ai"})
    second = knowledge_graph.upsert_entity("hive deck", properties={"stage": "beta"})
    assert first["id"] == second["id"]
    assert second["entity_type"] == "product"
    assert second["properties"] == {"domain": "hivedeck.ai", "stage": "beta"}


def test_same_fact_is_not_duplicated():
    first = knowledge_graph.upsert_relation("Agent A", "Agent B", "knows", "same fact")
    second = knowledge_graph.upsert_relation("Agent A", "Agent B", "knows", "same fact")
    assert first["id"] == second["id"]


def test_changed_fact_supersedes_instead_of_deleting():
    old = knowledge_graph.upsert_relation("FalkorDB", "SSPL license", "licensed_under", "SSPL")
    new = knowledge_graph.upsert_relation("FalkorDB", "SSPL license", "licensed_under", "verify current terms")
    assert old["id"] != new["id"]
    current = knowledge_graph.relations_for(["falkordb"])
    assert [relation["id"] for relation in current] == [new["id"]]
    history = knowledge_graph.relations_for(["falkordb"], include_expired=True)
    assert {relation["id"] for relation in history} == {old["id"], new["id"]}
    assert history[-1]["current"] is False


def test_as_of_returns_the_historical_fact(monkeypatch):
    clock = {"now": "2026-01-01T00:00:00+00:00"}
    monkeypatch.setattr(knowledge_graph, "_now", lambda: clock["now"])
    knowledge_graph.upsert_relation("X", "Y", "status", "old")
    clock["now"] = "2026-02-01T00:00:00+00:00"
    knowledge_graph.upsert_relation("X", "Y", "status", "new")
    historical = knowledge_graph.neighbors("X", as_of="2026-01-15T00:00:00+00:00")
    assert [relation["fact"] for relation in historical] == ["old"]
    assert [relation["fact"] for relation in knowledge_graph.neighbors("X")] == ["new"]


def test_neighbors_walk_multiple_hops():
    knowledge_graph.upsert_relation("Agent A", "Agent B", "created")
    knowledge_graph.upsert_relation("Agent B", "Agent C", "created")
    one_hop = knowledge_graph.neighbors("Agent A", depth=1)
    two_hops = knowledge_graph.neighbors("Agent A", depth=2)
    assert {relation["to_name"] for relation in one_hop} == {"Agent B"}
    assert {"Agent B", "Agent C"} <= {relation["to_name"] for relation in two_hops}


def test_invalidate_closes_only_the_current_edge():
    knowledge_graph.upsert_relation("A", "B", "depends_on")
    assert knowledge_graph.invalidate("A", "depends_on", "B") == 1
    assert knowledge_graph.relations_for(["A"]) == []
    expired = knowledge_graph.relations_for(["A"], include_expired=True)
    assert expired and expired[0]["current"] is False


def test_context_for_mentions_entity_facts():
    knowledge_graph.upsert_relation("Hivedeck", "Postgres", "stores_memory_in", "account memory uses RLS")
    items = knowledge_graph.context_for("where does Hivedeck store memory?")
    assert any("Hivedeck" in item["content"] and "Postgres" in item["content"] for item in items)


def test_blank_graph_entries_are_ignored():
    result = knowledge_graph.remember_knowledge(None, entities=[{"name": "  "}, "bad"], relations=[{"from": "A"}])
    assert result == {"entities": 0, "relations": 0}


def test_remember_with_relations_is_recalled_from_graph():
    result = asyncio.run(
        memory.remember(
            "The staging graph runs on FalkorDB.",
            kind="architecture",
            entities=[{"name": "Hivedeck", "type": "product"}, {"name": "FalkorDB", "type": "database"}],
            relations=[{"from": "Hivedeck", "relation": "uses", "to": "FalkorDB", "fact": "staging graph database"}],
        )
    )
    assert result["stored"] is True
    assert result["graph"] == {"entities": 2, "relations": 1}
    items = asyncio.run(memory.recall("what does Hivedeck use?"))
    assert any(item["source"] == "knowledge_graph" and "FalkorDB" in item["content"] for item in items)


def test_inspect_includes_relation_endpoints():
    knowledge_graph.upsert_relation("Alpha", "Beta", "knows")
    view = knowledge_graph.inspect(limit=1)
    names = {entity["name"] for entity in view["entities"]}
    assert {"Alpha", "Beta"} <= names
    assert view["relations"]


def test_candidates_are_proposed_but_not_applied_until_approved():
    asyncio.run(memory.remember("Hivedeck uses Postgres for account memory."))
    pending = knowledge_graph.list_candidates()
    assert pending
    relation = next(candidate for candidate in pending if candidate["kind"] == "relation")
    assert knowledge_graph.relations_for(["Hivedeck"]) == []
    decided = knowledge_graph.decide_candidate(relation["id"], True)
    assert decided["applied"] is True
    edges = knowledge_graph.relations_for(["Hivedeck"])
    assert any(edge["relation"] == "uses" and edge["to_name"] == "Postgres" for edge in edges)


def test_rejected_candidate_never_reaches_the_graph():
    asyncio.run(memory.remember("Memgraph depends on Redis."))
    candidate = next(c for c in knowledge_graph.list_candidates() if c["kind"] == "relation")
    assert knowledge_graph.decide_candidate(candidate["id"], False)["applied"] is False
    assert knowledge_graph.relations_for(["Memgraph"]) == []
    assert knowledge_graph.decide_candidate(candidate["id"], True) is None


def test_repeated_extraction_does_not_duplicate_pending_candidates():
    asyncio.run(memory.remember("Alpha uses Beta."))
    first = len(knowledge_graph.list_candidates())
    asyncio.run(memory.remember("Alpha uses Beta."))
    assert len(knowledge_graph.list_candidates()) == first


def test_status_reports_graph_counts():
    knowledge_graph.upsert_relation("A", "B", "knows")
    status = memory.status()
    assert status["graph"]["entities"] == 2
    assert status["graph"]["relations"] == 1
    assert "cognee" not in str(status).lower()


def test_outcome_capture_mints_one_clean_topic_edge():
    # Regression (brain graph polluted by transcript fragments): outcome
    # capture must not extract entities from the raw prompt/result. It mints
    # exactly one short agent --completed_task--> topic edge with a clean fact.
    from app import brain_vector

    brain_vector._kg_outcome_capture(
        "can u tell me how many agents are there?",
        "**Brain (first):** Queried hivedeck_brain_query ... Authorization: Bearer abcdef0123456789",
        "Orchestrator",
        None,
    )
    brain_vector._kg_outcome_capture(
        "Reply with exactly: CHILD OK",
        "CHILD OK",
        "Note & Report Maker",
        None,
    )
    view = knowledge_graph.inspect(limit=50)
    names = {entity["name"] for entity in view["entities"]}
    assert "Bearer" not in names
    assert not any(name.startswith("Creates") for name in names)
    edges = [r for r in view["relations"] if r["relation"] == "completed_task"]
    assert {(r["from_name"], r["to_name"]) for r in edges} == {
        ("Orchestrator", "agents"),
        ("Note & Report Maker", "child"),
    }
    assert all(len(r["fact"]) < 80 and "Bearer" not in r["fact"] for r in edges)
