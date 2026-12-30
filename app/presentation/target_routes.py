import io
import math
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse, Response
from rdkit import Chem

from app import jobs, targets
from app.config import RuntimeSettings
from app.presentation.schemas import CustomTargetRequest


def configure_target_routes(
    router: APIRouter,
    root: Path,
    target_repository,
    example_compounds: list[dict],
    max_public_target_bytes: int,
) -> None:
    def require_local_jobs() -> None:
        if not RuntimeSettings.from_environment(root).enable_local_jobs:
            raise HTTPException(503, "Local docking is disabled. See the README for setup.")

    @router.get("/targets")
    def target_catalog() -> list[dict[str, str]]:
        return targets.list_targets(
            include_custom=os.environ.get("MDK_ENABLE_LOCAL_JOBS") == "1"
        )

    @router.post("/targets/custom", status_code=201)
    def create_custom_target(request: CustomTargetRequest) -> dict:
        require_local_jobs()
        limit = (
            max_public_target_bytes()
            if callable(max_public_target_bytes)
            else max_public_target_bytes
        )
        if "MDK_PUBLIC_ORIGIN" in os.environ and (
            len(request.receptor) + len(request.ligand) > limit
            or len(request.receptor.encode("utf-8"))
            + len(request.ligand.encode("utf-8")) > limit
        ):
            raise HTTPException(413, "The combined receptor and ligand must not exceed 100 MB.")
        name = request.name.strip()
        if not name or not name.isprintable():
            raise HTTPException(422, "A printable target name is required.")
        if request.preparation == "automatic":
            if request.receptor_format != "pdb":
                raise HTTPException(422, "Automatic preparation requires a PDB receptor.")
            atoms = [
                line for line in request.receptor.splitlines()
                if line.startswith(("ATOM  ", "HETATM"))
            ]
            if not atoms:
                raise HTTPException(422, "The receptor PDB contains no atoms.")
            if request.chain and not any(line[21:22] == request.chain for line in atoms):
                raise HTTPException(422, "The selected chain was not found in the receptor.")
        else:
            if request.receptor_format != "mol2" or request.chain:
                raise HTTPException(422, "Prepared receptors must be MOL2 files with chains selected beforehand.")
            if "@<TRIPOS>MOLECULE" not in request.receptor or "@<TRIPOS>ATOM" not in request.receptor:
                raise HTTPException(422, "The prepared receptor is not a MOL2 file.")
        if request.ligand_format == "sdf":
            supplier = Chem.ForwardSDMolSupplier(
                io.BytesIO(request.ligand.encode()), removeHs=False
            )
            molecules = list(supplier)
        else:
            molecules = [
                Chem.MolFromMol2Block(request.ligand, sanitize=False, removeHs=False)
            ]
        if (
            len(molecules) != 1
            or molecules[0] is None
            or molecules[0].GetNumConformers() != 1
        ):
            raise HTTPException(422, "Provide one reference ligand with 3D coordinates in SDF or MOL2 format.")
        conformer = molecules[0].GetConformer()
        if not conformer.Is3D() or not all(
            math.isfinite(value)
            for position in conformer.GetPositions()
            for value in position
        ):
            raise HTTPException(422, "The reference ligand must have finite 3D coordinates.")
        target_id = target_repository.create(
            name,
            request.receptor,
            request.receptor_format,
            request.ligand,
            request.ligand_format,
            request.preparation,
            request.chain or None,
        )
        target = targets.get_target(target_id)
        if target is None:
            raise RuntimeError("The newly created target could not be read.")
        return target

    @router.get("/targets/{target_id}/input/{kind}")
    def target_input(target_id: str, kind: str) -> Response:
        require_local_jobs()
        target = targets.get_target(target_id)
        if target is None:
            raise HTTPException(404, "Target not found.")
        if target.get("kind") == "custom":
            if kind not in {"receptor", "ligand"}:
                raise HTTPException(404, "Target input not available.")
            custom = target_repository.get(target_id)
            if custom is None:
                raise HTTPException(404, "Target not found.")
            return PlainTextResponse(custom[kind])
        if target_id == targets.DEFAULT_TARGET and kind == "receptor":
            return FileResponse(
                root / "static" / "3sxr.pdb", media_type="text/plain"
            )
        filenames = {
            "receptor": "receptor.pdb",
            "ligand": "reference.sdf" if target_id == "aa2ar" else "crystal_ligand.mol2",
        }
        if target_id == targets.DEFAULT_TARGET or kind not in filenames:
            raise HTTPException(404, "Target input not available.")
        try:
            path = targets.benchmark_input(target_id, filenames[kind])
        except (OSError, ValueError) as exc:
            raise HTTPException(502, f"Could not load benchmark input: {exc}") from exc
        return FileResponse(path, media_type="text/plain")

    @router.get("/targets/{target_id}/example-compounds")
    def target_example_compounds(target_id: str) -> dict:
        require_local_jobs()
        if target_id == targets.DEFAULT_TARGET:
            return {"compounds": example_compounds, "source": "Bundled example compounds"}
        if targets.get_target(target_id) is None:
            raise HTTPException(404, "Target not found.")
        if target_id.startswith("custom-"):
            raise HTTPException(404, "Custom targets have no example compounds.")
        try:
            text = targets.benchmark_input(
                target_id, "actives_final.ism"
            ).read_text(encoding="utf-8")
        except (OSError, ValueError, UnicodeError) as exc:
            raise HTTPException(
                502, f"Could not load benchmark compounds: {exc}"
            ) from exc
        compounds = []
        for line in text.splitlines()[:4]:
            fields = line.split()
            if len(fields) < 2:
                raise HTTPException(
                    502, "Benchmark compound list contains a malformed row."
                )
            smiles = fields[0]
            name = fields[2] if len(fields) > 2 else f"DUD-E {fields[1]}"
            if Chem.MolFromSmiles(smiles) is None:
                raise HTTPException(
                    502, "Benchmark compound list contains an invalid SMILES."
                )
            compounds.append({"name": name, "smiles": smiles})
        if not compounds:
            raise HTTPException(502, "Benchmark compound list is empty.")
        return {
            "compounds": compounds,
            "source": f"DUD-E {target_id} actives; first four rows",
        }
