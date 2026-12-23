#!/usr/bin/env python3
"""Calculate retrospective docking screening metrics."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def roc_auc(labels: list[int], scores: list[float], higher_is_better: bool = False) -> float:
    positives = sum(labels)
    negatives = len(labels) - positives
    if positives == 0 or negatives == 0:
        return float("nan")
    concordant = 0.0
    for positive_score, positive_label in zip(scores, labels):
        if not positive_label:
            continue
        for negative_score, negative_label in zip(scores, labels):
            if negative_label:
                continue
            positive_better = (
                positive_score > negative_score
                if higher_is_better
                else positive_score < negative_score
            )
            if positive_better:
                concordant += 1.0
            elif positive_score == negative_score:
                concordant += 0.5
    return concordant / (positives * negatives)


def enrichment_factor(
    labels: list[int],
    scores: list[float],
    fraction: float,
    higher_is_better: bool = False,
) -> float | None:
    if not 0.0 < fraction <= 1.0:
        raise ValueError("fraction must be between 0 and 1")
    pairs = sorted(
        zip(scores, labels),
        key=lambda pair: pair[0],
        reverse=higher_is_better,
    )
    cutoff = max(1, math.ceil(len(pairs) * fraction))
    selected_positives = sum(label for _, label in pairs[:cutoff])
    expected = sum(labels) * (cutoff / len(pairs))
    return selected_positives / expected if expected else None


def bedroc(
    labels: list[int],
    scores: list[float],
    alpha: float = 20.0,
    higher_is_better: bool = False,
) -> float | None:
    if alpha <= 0:
        raise ValueError("alpha must be positive")
    pairs = sorted(
        zip(scores, labels),
        key=lambda pair: pair[0],
        reverse=higher_is_better,
    )
    n = len(pairs)
    positives = sum(labels)
    if positives == 0 or positives == n:
        return None
    weights = [math.exp(-alpha * index / n) for index in range(n)]
    weight_sum = sum(weights)
    actual = sum(
        weight
        for weight, (_, label) in zip(weights, pairs)
        if label
    ) / weight_sum
    random = positives / n
    perfect = sum(weights[:positives]) / weight_sum
    if perfect == random:
        return None
    return max(0.0, min(1.0, (actual - random) / (perfect - random)))


def calculate(
    labels: list[int],
    scores: list[float],
    alpha: float = 20.0,
    higher_is_better: bool = False,
) -> dict:
    if len(labels) != len(scores):
        raise ValueError("labels and scores must have equal length")
    return {
        "roc_auc": roc_auc(labels, scores, higher_is_better),
        "bedroc": bedroc(labels, scores, alpha, higher_is_better),
        "enrichment_factor_1pct": enrichment_factor(labels, scores, 0.01, higher_is_better),
        "enrichment_factor_5pct": enrichment_factor(labels, scores, 0.05, higher_is_better),
        "active_count": sum(labels),
        "decoy_count": len(labels) - sum(labels),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ranking", type=Path)
    parser.add_argument("--score-column", default="score")
    parser.add_argument("--label-column", default="label")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--bedroc-alpha", type=float, default=20.0)
    parser.add_argument("--higher-is-better", action="store_true")
    args = parser.parse_args()
    rows = json.loads(args.ranking.read_text(encoding="utf-8"))
    if isinstance(rows, dict) and "ranking" in rows:
        rows = rows["ranking"]
    labels = [int(row[args.label_column]) for row in rows]
    scores = [float(row[args.score_column]) for row in rows]
    report = calculate(
        labels,
        scores,
        args.bedroc_alpha,
        args.higher_is_better,
    )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
