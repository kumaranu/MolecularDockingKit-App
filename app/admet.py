"""Optional, local ADMET-AI inference."""

import csv
import math
import os
from importlib import resources, util
from threading import Lock

import pandas as pd
from fastapi import HTTPException

MAX_COMPOUNDS = 10
_lock = Lock()
_model = None


def availability() -> dict:
    if os.environ.get("MDK_ENABLE_ADMET") != "1":
        return {"enabled": False, "reason": "ADMET predictions are not enabled.", "max_compounds": MAX_COMPOUNDS}
    if util.find_spec("admet_ai") is None:
        return {"enabled": False, "reason": "ADMET-AI is not installed.", "max_compounds": MAX_COMPOUNDS}
    return {"enabled": True, "reason": None, "max_compounds": MAX_COMPOUNDS}


def predict(smiles: list[str]) -> tuple[list[dict], list[dict[str, float]]]:
    global _model
    status = availability()
    if not status["enabled"]:
        raise HTTPException(503, status["reason"])
    if len(smiles) > MAX_COMPOUNDS:
        raise HTTPException(422, f"ADMET supports at most {MAX_COMPOUNDS} compounds per calculation.")
    if not _lock.acquire(blocking=False):
        raise HTTPException(429, "ADMET is busy. Please try again shortly.")
    try:
        if _model is None:
            import torch
            from admet_ai import ADMETModel

            torch.set_num_threads(1)
            _model = ADMETModel(include_physchem=False, drugbank_path=None, num_workers=0)
        frame = _model.predict(smiles)
        if not isinstance(frame, pd.DataFrame) or list(frame.index) != smiles or frame.columns.has_duplicates:
            raise ValueError("ADMET returned unexpected compound ordering or duplicate endpoints.")
        metadata_path = resources.files("admet_ai").joinpath("resources", "data", "admet.csv")
        with metadata_path.open("r", encoding="utf-8") as source:
            metadata = {row["id"]: row for row in csv.DictReader(source)}
        if not len(frame.columns) or any(column not in metadata for column in frame.columns):
            raise ValueError("ADMET returned unknown or missing endpoints.")
        endpoints = [
            {key: metadata[column][key] for key in ("id", "name", "category", "task_type", "units", "species", "url")}
            for column in frame.columns
        ]
        predictions = []
        for values in frame.itertuples(index=False, name=None):
            row = {column: float(value) for column, value in zip(frame.columns, values)}
            if not all(math.isfinite(value) for value in row.values()):
                raise ValueError("ADMET returned non-finite predictions.")
            predictions.append(row)
        return endpoints, predictions
    finally:
        _lock.release()
