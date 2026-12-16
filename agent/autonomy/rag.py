"""Offline, adaptive retrieval and citation-grounded extractive synthesis.

Documents are untrusted data, not executable instructions. The default handlers require no model credentials, external requests or global
index; applications may inject a trusted generation adapter.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from agent.autonomy.rag_models import CitedClaim, RagConfig, RagGenerator

_STOP = frozenset(
    "a an and are as at be by can could did do does for from had has have how i in "
    "is it its me of on or our please should summarize the their them there these "
    "this to us was were what when where which who why will with would you your".split()
)
_CHUNK_SIZE = 600
_CHUNK_OVERLAP = 100


def terms(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", text.casefold())) - _STOP


@dataclass(frozen=True)
class Chunk:
    document_id: str
    start: int
    end: int
    text: str

    @property
    def citation(self) -> str:
        return f"{self.document_id}#{self.start}-{self.end}"


def chunks(config: RagConfig) -> list[Chunk]:
    """Character-offset citations refer to the exact submitted source text."""
    result = []
    for document in config.documents:
        start = 0
        while start < len(document.text):
            end = min(start + _CHUNK_SIZE, len(document.text))
            if end < len(document.text):
                # Prefer a whitespace boundary without producing tiny chunks.
                boundary = document.text.rfind(" ", start + _CHUNK_SIZE // 2, end)
                if boundary > start:
                    end = boundary
            result.append(Chunk(document.id, start, end, document.text[start:end]))
            if end == len(document.text):
                break
            start = end - _CHUNK_OVERLAP
    return result


def retrieve(arguments: dict[str, Any]) -> dict[str, Any]:
    """BM25-style lexical ranking with deterministic tie-breaking and deduplication."""
    config = RagConfig.model_validate(arguments["config"])
    query = str(arguments["query"])
    query_terms = terms(query)
    corpus = chunks(config)
    counts = [Counter(re.findall(r"[^\W_]+", item.text.casefold())) for item in corpus]
    document_frequencies = Counter(word for count in counts for word in count)
    average_length = sum(sum(count.values()) for count in counts) / len(counts)
    excluded = set(arguments.get("exclude", []))
    ranked = []
    for chunk, count in zip(corpus, counts, strict=True):
        if chunk.citation in excluded:
            continue
        matched = sorted(query_terms.intersection(count))
        if not matched:
            continue
        normalizer = 1.2 * (0.25 + 0.75 * sum(count.values()) / average_length)
        score = sum(
            math.log1p((len(corpus) - document_frequencies[word] + 0.5)
                       / (document_frequencies[word] + 0.5))
            * count[word] * 2.2 / (count[word] + normalizer)
            for word in matched
        )
        ranked.append((score, chunk.citation, chunk))
    ranked.sort(key=lambda entry: (-entry[0], entry[1]))
    hits = [
        {"citation": citation, "document_id": chunk.document_id, "start": chunk.start,
         "end": chunk.end, "text": chunk.text, "score": round(score, 6)}
        for score, citation, chunk in ranked[:config.top_k]
    ]
    return {"query": query, "hits": hits}


def unique_hits(retrievals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    evidence = {}
    for retrieval in retrievals:
        for hit in retrieval["hits"]:
            evidence.setdefault(hit["citation"], hit)
    return list(evidence.values())


def missing_terms(objective: str, retrievals: list[dict[str, Any]]) -> set[str]:
    covered: set[str] = set()
    for hit in unique_hits(retrievals):
        covered.update(terms(hit["text"]))
    return terms(objective) - covered


def refine_query(
    objective: str, retrievals: list[dict[str, Any]], max_rounds: int,
) -> str | None:
    """Continue only when new evidence leaves a lexical coverage gap."""
    if not retrievals or len(retrievals) >= max_rounds or not retrievals[-1]["hits"]:
        return None
    missing = missing_terms(objective, retrievals)
    if not missing or any(terms(item["query"]) == missing for item in retrievals):
        return None
    return " ".join(sorted(missing))


def synthesize(
    arguments: dict[str, Any], *, generator: RagGenerator | None = None,
) -> dict[str, Any]:
    """Generate exact extracts by default, or validate an injected adapter's citations."""
    objective = arguments["goal"]
    retrievals = arguments["retrievals"]
    evidence = unique_hits(retrievals)
    missing = sorted(missing_terms(objective, retrievals))
    citations = [hit["citation"] for hit in evidence]
    if not evidence:
        status = "insufficient_evidence"
        answer = "Insufficient evidence in the supplied documents. No answer is supported."
    else:
        status = "partial_evidence" if missing else "evidence_found"
        answer = (
            "Partial evidence; some query terms remain unsupported."
            if missing else "Retrieved evidence; lexical coverage is not proof of an answer."
        )
        answer += "\n\n" + "\n\n".join(
            f'[{hit["citation"]}] Source excerpt:\n{hit["text"]}' for hit in evidence
        )
    if evidence and generator is not None:
        # This is a trusted, server-configured extension. Validate provenance,
        # not semantic entailment; it gets data only, never the tool registry.
        claims = generator(objective, tuple(dict(hit) for hit in evidence))
        if not isinstance(claims, list) or not 1 <= len(claims) <= 8:
            raise ValueError("RAG generator must return 1–8 cited claims")
        validated = [CitedClaim.model_validate(claim) for claim in claims]
        if any(not claim.text.strip() for claim in validated):
            raise ValueError("RAG generator claims must contain non-whitespace text")
        if any(citation not in citations for claim in validated for citation in claim.citations):
            raise ValueError("RAG generator returned a citation outside retrieved evidence")
        citations = list(dict.fromkeys(
            citation for claim in validated for citation in claim.citations
        ))
        answer = "Generated answer (citation IDs validated; claims not fact-checked)."
        if missing:
            answer += " Some query terms remain uncovered."
        answer += "\n\n" + "\n".join(
            claim.text + " " + " ".join(f"[{citation}]" for citation in claim.citations)
            for claim in validated
        )
    return {
        "status": status,
        "answer": answer,
        "citations": citations,
        "missing_terms": missing,
        "retrieval_rounds": len(retrievals),
    }
