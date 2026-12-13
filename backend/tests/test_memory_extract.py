from app.brain_vector import _outcome_topic
from app.memory_extract import extract_candidates, is_plausible_entity


def test_extracts_entities_and_relations_from_prose():
    items = extract_candidates("Hivedeck uses Postgres for account memory. FalkorDB was evaluated earlier.")
    relations = [item for item in items if item["kind"] == "relation"]
    entities = {item["name"] for item in items if item["kind"] == "entity"}
    assert any(r["from"] == "Hivedeck" and r["relation"] == "uses" and r["to"] == "Postgres" for r in relations)
    assert {"Hivedeck", "Postgres", "FalkorDB"} <= entities


def test_known_entities_match_case_insensitively():
    items = extract_candidates("the hivedeck deployment runs on windows", known_entities=["Hivedeck", "Windows"])
    relations = [item for item in items if item["kind"] == "relation"]
    assert any(r["from"] == "Hivedeck" and r["relation"] == "runs_on" and r["to"] == "Windows" for r in relations)


def test_structured_json_is_ignored():
    assert extract_candidates('{"request": "Deploy Hivedeck", "result": "done"}') == []


def test_duplicate_mentions_are_merged():
    items = extract_candidates("Hivedeck uses Postgres. Hivedeck uses Postgres again.")
    relations = [item for item in items if item["kind"] == "relation"]
    assert len(relations) == 1


def test_transcript_fragments_are_not_entities():
    # Regression: agent descriptions/results minted junk graph nodes such as
    # "Creates Markdown" and "Bearer" from raw transcripts.
    items = extract_candidates(
        "Creates Markdown notes and polished HTML reports. "
        "Authorization: Bearer abcdef0123456789abcdef. Hivedeck uses Postgres."
    )
    names = {item["name"] for item in items if item["kind"] == "entity"}
    assert "Bearer" not in names
    assert not any(name.startswith("Creates") for name in names)
    assert "Postgres" in names
    assert not is_plausible_entity("Creates Markdown")
    assert not is_plausible_entity("Bearer")
    assert not is_plausible_entity("voice command: Can you tell me more")
    assert is_plausible_entity("Hivedeck")
    assert is_plausible_entity("Note & Report Maker")
    assert is_plausible_entity("Sentinel (Security)")
    assert is_plausible_entity("OpenCode (T3 Code)")


def test_outcome_topic_is_a_short_clean_slug():
    assert _outcome_topic("can u tell me how many agents are there?") == "agents"
    assert _outcome_topic("voice command: Can you tell me more about Kubernetes?") == "kubernetes"
    assert _outcome_topic("Reply with exactly: CHILD OK") == "child"
    assert _outcome_topic("can u tell sentinal to inspect the docker container and tell if there is any issues") == "docker container issues"
    assert _outcome_topic("Delegation verification test (do exactly these steps, keep it short)") == "delegation verification"
