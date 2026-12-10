"""Deterministic, reviewable knowledge-graph candidates from memory text.

No model call and no writes: extraction only *proposes*. A candidate becomes
an entity or relation when a person approves it (see knowledge_graph's
candidate queue). Capitalized phrases propose entities; a small verb map
proposes relations between entities mentioned in the same sentence.
"""

from __future__ import annotations

import re

_PROPER = re.compile(r"\b([A-Z][A-Za-z0-9]*(?:[ .-][A-Z][A-Za-z0-9]*){0,2})\b")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")

# Generic words that start sentences (or phrases) far more often than they
# name an entity. Individual tokens are trimmed from the ends of a phrase.
_STOP_WORDS = {
    "the", "this", "that", "these", "those", "it", "its", "if", "when", "then",
    "else", "but", "and", "or", "for", "with", "from", "into", "please",
    "remember", "note", "use", "do", "does", "did", "can", "could", "should",
    "would", "will", "we", "you", "your", "they", "their", "our", "my", "i",
    "a", "an", "in", "on", "at", "to", "of", "as", "is", "are", "was", "were",
    "be", "been", "being", "also", "however", "while", "after", "before",
    "because", "so", "not", "no", "yes", "new", "task", "completed",
    "outcome", "voice", "command", "request", "activity", "source", "wiki",
    "give", "focus", "change", "yeah", "wake", "turn", "make", "just", "bro",
    "man", "doing", "thing", "things", "stuff", "way", "ways", "lot", "bit",
}

# (pattern, canonical relation label)
_RELATIONS = (
    (re.compile(r"\b(?:uses|use|using|utilizes|relies on)\b", re.I), "uses"),
    (re.compile(r"\b(?:depends on|requires)\b", re.I), "depends_on"),
    (re.compile(r"\b(?:runs on|hosted on|deployed on)\b", re.I), "runs_on"),
    (re.compile(r"\b(?:created|built|made|generated)\b", re.I), "created"),
    (re.compile(r"\b(?:owns|owned by)\b", re.I), "owns"),
    (re.compile(r"\b(?:prefers|likes|wants)\b", re.I), "prefers"),
    (re.compile(r"\b(?:works at|employed by)\b", re.I), "works_at"),
    (re.compile(r"\b(?:is part of|belongs to)\b", re.I), "part_of"),
    (re.compile(r"\b(?:connects to|talks to|integrates with)\b", re.I), "connects_to"),
)


def _clean_phrase(phrase: str) -> str:
    tokens = re.split(r"\s+", phrase.strip(" .,:;!?()[]{}\"'"))
    while tokens and tokens[0].lower() in _STOP_WORDS:
        tokens.pop(0)
    while tokens and tokens[-1].lower() in _STOP_WORDS:
        tokens.pop()
    cleaned = " ".join(tokens).strip(" .,:;!?-")
    if len(cleaned) < 2 or cleaned.isdigit():
        return ""
    return cleaned


def _known_spans(sentence: str, known: list[str]) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    for name in known:
        for match in re.finditer(r"(?<![\w])" + re.escape(name) + r"(?![\w])", sentence, re.I):
            spans.append((match.start(), match.end(), name))
    return spans


def _spans(sentence: str, known: list[str]) -> list[tuple[int, int, str]]:
    spans = _known_spans(sentence, known)
    occupied = [(span[0], span[1]) for span in spans]
    for match in _PROPER.finditer(sentence):
        if any(match.start() < end and match.end() > start for start, end in occupied):
            continue
        raw = match.group(1)
        cleaned = _clean_phrase(raw)
        if not cleaned:
            continue
        spans.append((match.start(), match.end(), cleaned))
    unique = {(start, end): (start, end, name) for start, end, name in spans}
    return sorted(unique.values())


def extract_candidates(content: str, known_entities: list[str] | tuple[str, ...] = ()) -> list[dict]:
    """Propose entity and relation candidates from one memory's text.

    The result is deterministic and side-effect free. Nothing here is trusted
    as knowledge until it is reviewed and approved.
    """
    text = str(content or "")[:8000]
    if not text.strip() or text.lstrip().startswith("{"):
        # Structured blobs (task outcomes) are not prose and produce noise.
        return []
    known = sorted({str(n).strip() for n in known_entities if str(n).strip()}, key=len, reverse=True)
    entities: dict[str, dict] = {}
    relations: dict[tuple[str, str, str], dict] = {}

    for sentence in _SENTENCE_SPLIT.split(text):
        sentence = re.sub(r"\s+", " ", sentence).strip()
        if len(sentence) < 3:
            continue
        spans = _spans(sentence, known)
        if not spans:
            continue
        for _, _, name in spans:
            entities.setdefault(name.lower(), {
                "kind": "entity",
                "name": name,
                "entity_type": "concept",
                "evidence": sentence[:240],
            })
        for pattern, relation in _RELATIONS:
            for verb in pattern.finditer(sentence):
                left = [span for span in spans if span[1] <= verb.start()]
                right = [span for span in spans if span[0] >= verb.end()]
                if not left or not right:
                    continue
                source = max(left, key=lambda span: span[1])[2]
                target = min(right, key=lambda span: span[0])[2]
                if source.lower() == target.lower():
                    continue
                relations.setdefault((source.lower(), relation, target.lower()), {
                    "kind": "relation",
                    "from": source,
                    "to": target,
                    "relation": relation,
                    "fact": sentence[:300],
                    "evidence": sentence[:240],
                })

    return [*relations.values(), *entities.values()]
