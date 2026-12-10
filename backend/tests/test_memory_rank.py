import numpy as np

from app import memory_rank


def test_lexical_fallback_orders_by_overlap(monkeypatch):
    monkeypatch.setattr(memory_rank.brain_vector, "embed", lambda texts: None)
    rows = [
        {"memory_key": "music", "content": "favorite album"},
        {"memory_key": "db", "content": "postgres backup plan"},
    ]
    ranked = memory_rank.rank_memories("postgres backup", rows)
    assert ranked[0]["memory_key"] == "db"


def test_semantic_ranking_wins_when_embeddings_available(monkeypatch):
    def fake_embed(texts):
        out = []
        for text in texts:
            if "database" in text.lower() or "data stored" in text.lower():
                out.append([1.0, 0.0])
            else:
                out.append([0.0, 1.0])
        return np.array(out, dtype=np.float32)

    monkeypatch.setattr(memory_rank.brain_vector, "embed", fake_embed)
    rows = [
        {"memory_key": "music", "content": "the user likes jazz"},
        {"memory_key": "infra", "content": "the database is postgres"},
    ]
    ranked = memory_rank.rank_memories("where is data stored", rows)
    assert ranked[0]["memory_key"] == "infra"


def test_empty_query_keeps_input_order():
    rows = [{"memory_key": "a"}, {"memory_key": "b"}]
    assert [row["memory_key"] for row in memory_rank.rank_memories("", rows)] == ["a", "b"]
