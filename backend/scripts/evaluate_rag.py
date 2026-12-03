"""Evaluate baseline retrieval and BGE reranking against the seeded policy documents.

Run from backend/: python scripts/evaluate_rag.py
"""
import json
import math
import sys
from pathlib import Path
from typing import Iterable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.seed import DOCS
from app.config import settings
from app.services.rag import _bge_scores, _lexical_scores

CASES = [
    ("Who approves purchase orders above $25,000?", {"procurement-policy.md"}),
    ("How many quotes are needed for a very expensive order?", {"procurement-policy.md"}),
    ("How long does standard supplier delivery take?", {"procurement-policy.md"}),
    ("How many units should we reorder to replenish stock?", {"inventory-reorder-playbook.md"}),
    ("When should we consider a product low stock?", {"inventory-reorder-playbook.md"}),
    ("What is the maximum infrastructure restock without manager review?", {"inventory-reorder-playbook.md"}),
    ("How quickly must support respond to urgent incidents?", {"customer-support-sla.md"}),
    ("Are enterprise support customers treated differently?", {"customer-support-sla.md"}),
    ("Who should be told when a support target is missed?", {"customer-support-sla.md"}),
    ("Is there a charge for opened items that are not faulty?", {"refund-and-returns-policy.md"}),
    ("Who approves a refund of more than $2,000?", {"refund-and-returns-policy.md"}),
    ("What must be included in an email to a customer?", {"communication-guidelines.md"}),
    ("Who should be copied on executive escalations?", {"communication-guidelines.md"}),
]


def _metrics(rankings: Iterable[list[str]], cases=CASES) -> dict[str, float]:
    rankings = list(rankings)
    reciprocal_ranks = []
    recalls = {1: [], 3: [], 5: []}
    ndcgs = {3: [], 5: []}

    for ranking, (_, relevant) in zip(rankings, cases):
        ranks = [index + 1 for index, source in enumerate(ranking) if source in relevant]
        reciprocal_ranks.append(1 / min(ranks) if ranks else 0.0)
        for cutoff in recalls:
            recalls[cutoff].append(float(bool(set(ranking[:cutoff]) & relevant)))
        for cutoff in ndcgs:
            dcg = sum(
                1 / math.log2(index + 2)
                for index, source in enumerate(ranking[:cutoff])
                if source in relevant
            )
            ideal = sum(1 / math.log2(index + 2) for index in range(min(cutoff, len(relevant))))
            ndcgs[cutoff].append(dcg / ideal if ideal else 0.0)

    mean = lambda values: sum(values) / len(values) if values else 0.0
    result = {"mrr": mean(reciprocal_ranks)}
    result.update({f"recall@{k}": mean(v) for k, v in recalls.items()})
    result.update({f"ndcg@{k}": mean(v) for k, v in ndcgs.items()})
    return {name: round(value, 4) for name, value in result.items()}


def evaluate() -> dict:
    sources = list(DOCS)
    documents = [f"{source}\n{content}" for source, content in DOCS.items()]
    baseline_rankings = []
    reranked_rankings = []

    for query, _ in CASES:
        baseline_scores = _lexical_scores(query, documents)
        baseline_order = sorted(range(len(sources)), key=baseline_scores.__getitem__, reverse=True)
        baseline_rankings.append([sources[index] for index in baseline_order])

        reranker_scores = _bge_scores(query, documents)
        reranker_order = sorted(range(len(sources)), key=reranker_scores.__getitem__, reverse=True)
        reranked_rankings.append([sources[index] for index in reranker_order])

    return {
        "model": settings.rag_reranker_model,
        "cases": len(CASES),
        "candidate_scope": "All five seeded policy documents (reranker-only comparison)",
        "baseline_bm25": _metrics(baseline_rankings),
        "bge_reranked": _metrics(reranked_rankings),
        "per_query": [
            {
                "query": query,
                "relevant": sorted(relevant),
                "baseline_top1": baseline[0],
                "bge_top1": reranked[0],
            }
            for (query, relevant), baseline, reranked in zip(
                CASES, baseline_rankings, reranked_rankings
            )
        ],
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
