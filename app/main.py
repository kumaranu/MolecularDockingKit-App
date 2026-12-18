from __future__ import annotations

import base64
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from rdkit import Chem, rdBase
from rdkit.Chem import AllChem, DataStructs, Draw

from MolecularDockingKit.drug_properties import calculate_drug_properties

ROOT = Path(__file__).resolve().parent.parent
app = FastAPI(title="Molecular Investigation Demo", version="0.1.0")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

EXAMPLE = [
    {"name": "Dasatinib", "smiles": "CC1=NC(NC2=NC=C(S2)C(=O)NC2=C(C)C=CC=C2Cl)=CC(=N1)N1CCN(CCO)CC1"},
    {"name": "Erlotinib", "smiles": "COCCOC1=C(OCCOC)C=C2C(NC3=CC=CC(=C3)C#C)=NC=NC2=C1"},
    {"name": "Imatinib", "smiles": "CN1CCN(CC2=CC=C(C=C2)C(=O)NC2=CC(NC3=NC=CC(=N3)C3=CN=CC=C3)=C(C)C=C2)CC1"},
    {"name": "Acetaminophen", "smiles": "CC(=O)NC1=CC=C(O)C=C1"},
]


class Compound(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    smiles: str = Field(min_length=1, max_length=500)


class AnalysisRequest(BaseModel):
    compounds: Annotated[list[Compound], Field(min_length=1, max_length=8)]
    similarity: bool = True


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/example")
def example() -> dict:
    return {
        "target": "BMX kinase, PDB 3SXR",
        "target_url": "https://www.rcsb.org/structure/3SXR",
        "compounds": EXAMPLE,
    }


@app.post("/api/analysis")
def analyze(request: AnalysisRequest) -> dict:
    molecules = []
    for index, compound in enumerate(request.compounds, start=1):
        if not compound.name.strip() or not compound.smiles.strip():
            raise HTTPException(422, f"Compound {index}: name and SMILES are required.")
        mol = Chem.MolFromSmiles(compound.smiles.strip())
        if mol is None:
            raise HTTPException(422, f"Compound {index} ({compound.name}): invalid SMILES.")
        if mol.GetNumAtoms() > 150:
            raise HTTPException(422, f"Compound {index}: maximum 150 atoms.")
        molecules.append(mol)

    generator = AllChem.GetMorganGenerator(radius=2, fpSize=2048)
    reference = generator.GetFingerprint(molecules[0]) if request.similarity else None
    results = []
    for compound, mol in zip(request.compounds, molecules):
        props = calculate_drug_properties(compound.smiles.strip())
        drawing = Draw.MolDraw2DSVG(320, 200)
        drawing.DrawMolecule(mol)
        drawing.FinishDrawing()
        svg = base64.b64encode(drawing.GetDrawingText().encode()).decode()
        result = {
            "name": compound.name.strip(),
            "smiles": compound.smiles.strip(),
            "canonical_smiles": Chem.MolToSmiles(mol),
            "molecular_weight": round(props.molecular_weight, 2),
            "logp": round(props.logp, 2),
            "hbd": props.hbd,
            "hba": props.hba,
            "tpsa": round(props.tpsa, 2),
            "rotatable_bonds": props.rotatable_bonds,
            "lipinski_violations": props.lipinski_violations,
            "passes_lipinski": props.passes_lipinski,
            "structure_svg_base64": svg,
        }
        if reference is not None:
            result["similarity_to_first"] = round(
                DataStructs.TanimotoSimilarity(reference, generator.GetFingerprint(mol)), 3
            )
        results.append(result)

    return {
        "status": "completed",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "target": "BMX kinase, PDB 3SXR (reference only; no docking performed)",
        "settings": {
            "descriptors": "RDKit / MolecularDockingKit",
            "lipinski_pass": "at most one violation",
            "similarity": "Morgan radius 2, 2048 bits; Tanimoto to first compound"
            if request.similarity else None,
        },
        "versions": {
            "rdkit": rdBase.rdkitVersion,
            "MolecularDockingKit": version("MolecularDockingKit"),
            "MolecularDockingKit_required_revision": "8d423b6647e3bd3a65bc7ba4f6bb4c59a7ea3c23",
            "app": app.version,
        },
        "limitations": [
            "Descriptors and similarity are not docking scores or biological activity predictions.",
            "The experimental reference structure is not a docked pose for these compounds.",
            "No QSAR model or docking calculation is run.",
        ],
        "results": results,
    }
