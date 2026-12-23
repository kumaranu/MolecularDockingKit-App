"""Research-only QSAR metric utilities."""

from __future__ import annotations

import math


def mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def regression_metrics(actual: list[float], predicted: list[float]) -> dict:
    if len(actual) != len(predicted) or not actual:
        raise ValueError("Actual and predicted values must be non-empty and equal length.")
    residuals = [truth - estimate for truth, estimate in zip(actual, predicted)]
    mean_actual = mean(actual)
    if mean_actual is None:
        raise ValueError("Actual values are unavailable.")
    mse = mean([residual * residual for residual in residuals])
    rmse = math.sqrt(mse) if mse is not None else None
    mae = mean([abs(residual) for residual in residuals])
    total = sum((truth - mean_actual) ** 2 for truth in actual)
    residual_sum = sum(residual * residual for residual in residuals)
    r2 = 1.0 - residual_sum / total if total else None
    return {
        "rmse": rmse,
        "mae": mae,
        "r2": r2,
        "n": len(actual),
    }


def binary_classification_metrics(
    actual: list[int],
    predicted_probability: list[float],
    threshold: float = 0.5,
) -> dict:
    if len(actual) != len(predicted_probability) or not actual:
        raise ValueError("Labels and probabilities must be non-empty and equal length.")
    if not 0.0 <= threshold <= 1.0:
        raise ValueError("threshold must be between 0 and 1.")
    tp = tn = fp = fn = 0
    positives = sum(actual)
    negatives = len(actual) - positives
    for truth, probability in zip(actual, predicted_probability):
        predicted = int(probability >= threshold)
        if truth == 1 and predicted == 1:
            tp += 1
        elif truth == 0 and predicted == 0:
            tn += 1
        elif truth == 1:
            fn += 1
        else:
            fp += 1
    sensitivity = tp / positives if positives else None
    specificity = tn / negatives if negatives else None
    precision = tp / (tp + fp) if tp + fp else None
    accuracy = (tp + tn) / len(actual)
    return {
        "accuracy": accuracy,
        "precision": precision,
        "sensitivity_recall": sensitivity,
        "specificity": specificity,
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "n": len(actual),
        "threshold": threshold,
    }
