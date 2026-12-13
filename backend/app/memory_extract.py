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
    "again", "now", "today", "tonight", "please", "really", "very",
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
    (re.compile(r"\b(?:connects to|connected to|talks to|integrates with)\b", re.I), "connects_to"),
    (re.compile(r"\b(?:is located in|located in|stored in|kept in)\b", re.I), "located_in"),
    (re.compile(r"\b(?:is a|is an)\b", re.I), "is_a"),
)

# Lowercase fallback: "the kitchen light is connected to the Hue hub" — capture
# short noun phrases around a relation verb even when neither side is a
# proper noun or a previously known entity.
_LOWER_RELATION = re.compile(
    r"(?P<left>(?:the\s+|a\s+|an\s+)?[a-z][a-z0-9_-]*(?:\s+[a-z][a-z0-9_-]*){0,3})"
    r"\s+(?:is\s+)?(?:connected to|uses|located in|stored in|depends on|requires|runs on|belongs to|is part of)\s+"
    r"(?:the\s+|a\s+|an\s+)?(?P<right>[A-Za-z][A-Za-z0-9_-]*(?:\s+[A-Za-z][A-Za-z0-9_-]*){0,3})",
    re.I,
)
_LOWER_RELATION_LABEL = {
    "connected to": "connects_to", "uses": "uses", "located in": "located_in",
    "stored in": "located_in", "depends on": "depends_on", "requires": "depends_on",
    "runs on": "runs_on", "belongs to": "part_of", "is part of": "part_of",
}


# Leading tokens that mark a verb phrase / sentence fragment, not an entity
# ("Creates Markdown notes...", "Reply exactly..."). Junk tokens anywhere in
# a phrase (auth artefacts from transcripts) also disqualify it.
_VERB_LEAD = {
    "creates", "create", "created", "makes", "make", "lists", "list", "shows",
    "show", "tells", "tell", "explains", "explain", "describes", "describe",
    "writes", "write", "checks", "check", "inspects", "inspect", "replies",
    "reply", "uses", "using", "runs", "run", "gives", "give", "calls", "call",
    "sends", "send", "gets", "get", "sees", "see", "looks", "look",
}
_JUNK_TOKENS = {"bearer", "authorization", "token", "exactly", "completed"}


def is_plausible_entity(name: str) -> bool:
    """True when a name looks like a knowledge entity, not a transcript fragment.

    Rejects verb phrases ("Creates Markdown"), auth artefacts ("Bearer ..."),
    log-line fragments (containing ':' or '->'), markdown/URL/hex noise, and
    over-long phrases. Used by extraction and as a storage-layer guard.
    """
    cleaned = _clean_phrase(str(name or ""))
    if not cleaned or len(cleaned) < 2 or len(cleaned) > 60:
        return False
    if any(ch in cleaned for ch in "*#<>[]{}()=\\/|`~^:"):
        return False
    if "->" in cleaned or "http" in cleaned.lower():
        return False
    if re.search(r"[0-9a-f]{16,}", cleaned.lower()):
        return False
    tokens = re.findall(r"[a-z0-9]+", cleaned.lower())
    if not tokens or len(tokens) > 6:
        return False
    if tokens[0] in _VERB_LEAD or tokens[0] in _JUNK_TOKENS:
        return False
    if any(tok in _JUNK_TOKENS for tok in tokens):
        return False
    if all(tok in _STOP_WORDS for tok in tokens):
        return False
    return True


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
        # A junk name already in the graph must not legitimise itself by matching.
        if not is_plausible_entity(name):
            continue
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
        if not cleaned or not is_plausible_entity(cleaned):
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
        for match in _LOWER_RELATION.finditer(sentence):
            left = _clean_phrase(match.group("left"))
            right = _clean_phrase(match.group("right"))
            if not left or not right or left.lower() == right.lower():
                continue
            if not is_plausible_entity(left) or not is_plausible_entity(right):
                continue
            verb_text = re.sub(r"\s+", " ", match.group(0).lower())
            label = next((v for k, v in _LOWER_RELATION_LABEL.items() if k in verb_text), "related_to")
            relations.setdefault((left.lower(), label, right.lower()), {
                "kind": "relation",
                "from": left,
                "to": right,
                "relation": label,
                "fact": sentence[:300],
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
