import base64
import logging
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version

from fastapi import APIRouter, HTTPException
from rdkit import Chem, rdBase
from rdkit.Chem import AllChem, DataStructs, Draw

from MolecularDockingKit.drug_properties import calculate_drug_properties
from qsar_models.descriptors import DescriptorCalculator
from app import admet, auth, targets
from app.adapters.sqlite_account_repository import SQLiteAccountRepository
from app.config import RuntimeSettings
from app.presentation.schemas import AnalysisRequest
from app.use_cases import account as account_use_cases


def package_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "not-installed"


def configure_analysis_routes(router: APIRouter, root, app_version: str) -> None:
    def require_local_jobs() -> None:
        if not RuntimeSettings.from_environment(root).enable_local_jobs:
            raise HTTPException(503, "Local docking is disabled. See the README for setup.")

    @router.post("/analysis")
    def analyze(request: AnalysisRequest) -> dict:
        if request.include_admet and len(request.compounds) > admet.MAX_COMPOUNDS:
            raise HTTPException(
                422,
                f"ADMET supports at most {admet.MAX_COMPOUNDS} compounds per calculation.",
            )
        if request.target_id.startswith("custom-"):
            require_local_jobs()
        target = targets.get_target(request.target_id)
        if target is None:
            raise HTTPException(422, "Select a known target.")
        molecules = []
        for index, compound in enumerate(request.compounds, start=1):
            if not compound.name.strip() or not compound.smiles.strip():
                raise HTTPException(
                    422, f"Compound {index}: name and SMILES are required."
                )
            mol = Chem.MolFromSmiles(compound.smiles.strip())
            if mol is None:
                raise HTTPException(
                    422, f"Compound {index} ({compound.name}): invalid SMILES."
                )
            if mol.GetNumAtoms() > 150:
                raise HTTPException(422, f"Compound {index}: maximum 150 atoms.")
            molecules.append(mol)

        descriptors = DescriptorCalculator.calculate_descriptors(molecules)
        if len(descriptors) != len(molecules):
            raise RuntimeError(
                "ChemDiscoveryML returned an unexpected number of descriptors."
            )
        admet_endpoints = None
        predictions = None
        if request.include_admet:
            try:
                admet_endpoints, predictions = admet.predict([
                    compound.smiles.strip() for compound in request.compounds
                ])
            except HTTPException:
                raise
            except Exception as exc:
                logging.getLogger(__name__).exception("ADMET prediction failed")
                raise HTTPException(
                    503, "ADMET prediction failed. Please try again later."
                ) from exc

        generator = AllChem.GetMorganGenerator(radius=2, fpSize=2048)
        reference = generator.GetFingerprint(molecules[0]) if request.similarity else None
        results = []
        for index, (compound, mol) in enumerate(zip(request.compounds, molecules)):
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
                "chemdiscovery_descriptors": {
                    "molecular_formula": str(descriptors.iloc[index]["MolFormula"]),
                    "heavy_atoms": int(descriptors.iloc[index]["NumHeavyAtoms"]),
                    "ring_count": int(descriptors.iloc[index]["RingCount"]),
                    "aromatic_rings": int(descriptors.iloc[index]["AromaticRings"]),
                    "saturated_rings": int(descriptors.iloc[index]["NumSaturatedRings"]),
                    "fraction_csp3": float(descriptors.iloc[index]["FractionCsp3"]),
                    "bertz_complexity": float(descriptors.iloc[index]["BertzCT"]),
                },
            }
            if predictions is not None:
                result["admet_predictions"] = predictions[index]
            if reference is not None:
                result["similarity_to_first"] = round(
                    DataStructs.TanimotoSimilarity(
                        reference, generator.GetFingerprint(mol)
                    ),
                    3,
                )
            results.append(result)

        result = {
            "status": "completed",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "target": (
                f"{target['name']} (reference only; no docking performed)"
                if target.get("kind") == "custom"
                else f"{target['name']}, PDB {target['pdb']} (reference only; no docking performed)"
            ),
            "settings": {
                "descriptors": "RDKit / MolecularDockingKit",
                "lipinski_pass": "at most one violation",
                "similarity": "Morgan radius 2, 2048 bits; Tanimoto to first compound"
                if request.similarity else None,
            },
            "versions": {
                "rdkit": rdBase.rdkitVersion,
                "MolecularDockingKit": package_version("MolecularDockingKit"),
                "MolecularDockingKit_required_revision": "8d423b6647e3bd3a65bc7ba4f6bb4c59a7ea3c23",
                "ChemDiscoveryML": package_version("ChemDiscoveryML"),
                "ChemDiscoveryML_required_revision": "c5ebbefb54f120fad822e084eaca9e89ffad9c2d",
                "app": app_version,
            },
            "limitations": [
                "Descriptors and similarity are not docking scores or biological activity predictions.",
                "The experimental reference structure is not a docked pose for these compounds.",
                "No docking calculation is run.",
            ],
            "results": results,
        }
        if admet_endpoints is not None:
            result["admet"] = {
                "model": "ADMET-AI",
                "version": package_version("admet-ai"),
                "endpoints": admet_endpoints,
            }
            result["limitations"].append(
                "ADMET-AI predictions are research estimates, not measured properties, clinical conclusions, "
                "or target-specific binding predictions. Classification outputs are model scores."
            )
        else:
            result["limitations"].append("No predictive ADMET model is run.")
        if auth.account_mode():
            account_use_cases.save_comparison(SQLiteAccountRepository(), result)
        return result
