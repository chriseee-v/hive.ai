from app.memory_extract import extract_candidates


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
