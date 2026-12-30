from typing import Annotated, Literal

from pydantic import BaseModel, Field


class Compound(BaseModel):
    name: str = Field(min_length=1)
    smiles: str = Field(min_length=1)


class AnalysisRequest(BaseModel):
    compounds: Annotated[list[Compound], Field(min_length=1)]
    similarity: bool = True
    include_admet: bool = False
    target_id: str = "3sxr"


class DockingRequest(BaseModel):
    compound: Compound


class ProjectRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    target_id: str = "3sxr"


class ProjectCompounds(BaseModel):
    compounds: list[Compound]


class DockingBatch(BaseModel):
    compounds: Annotated[list[Compound], Field(min_length=1)]


class MDRunRequest(BaseModel):
    compound: Compound
    steps: int = Field(default=1000, ge=1, le=10000)
    timestep_fs: float = Field(default=0.5, gt=0, le=5)
    temperature_k: float = Field(default=300, gt=0, le=2000)
    friction_per_fs: float = Field(default=0.01, gt=0, le=10)
    sample_interval: int = Field(default=10, ge=1, le=100)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)


class MEPRunRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    reactant_xyz: str = Field(min_length=1)
    product_xyz: str = Field(min_length=1)
    images: int = Field(default=7, ge=3, le=31)
    fmax: float = Field(default=0.05, gt=0, le=10)
    steps: int = Field(default=500, ge=1, le=5000)
    spring: float = Field(default=0.1, gt=0, le=10)
    interpolation: Literal["linear", "idpp"] = "linear"
    climb: bool = True
    calculator: Literal[
        "emt", "mace", "xtb", "gaussian", "orca", "nwchem", "psi4", "pyscf",
        "cp2k", "vasp", "gpaw", "espresso", "dftb", "qchem", "lammps",
        "turbomole", "gamess_us", "abinit", "aims", "castep", "mopac",
        "openmolcas", "dalton", "cfour", "siesta", "adf", "terachem",
        "jaguar", "quantumatk", "mace_off", "torchani", "mace_mp",
        "chgnet", "openmm", "uma", "matgl", "mattersim", "matlantis",
        "orb", "nequip", "deepmd", "aimnet2", "aceff", "mlip",
        "lightaimd", "ferminet", "molpro", "gromacs", "amber",
    ] = "emt"
    model_b64: str | None = None
    model_filename: str | None = Field(default=None, max_length=255)
    xtb_method: Literal["GFN0-xTB", "GFN1-xTB", "GFN2-xTB", "GFN-FF"] = "GFN2-xTB"
    calculator_executable: str = Field(default="", max_length=500)
    calculator_method: str = Field(default="PBE", max_length=100)
    calculator_basis: str = Field(default="none", max_length=100)
    calculator_charge: int = Field(default=0, ge=-100, le=100)
    calculator_multiplicity: int = Field(default=1, ge=1, le=20)
    calculator_nprocs: int = Field(default=1, ge=1, le=64)
    calculator_options: dict[str, str | int | float | bool] = Field(default_factory=dict)


class CalculatorRunRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    geometry_xyz: str = Field(min_length=1)
    engine: Literal[
        "gaussian", "orca", "nwchem", "psi4", "pyscf", "xtb", "cp2k", "vasp",
        "gpaw", "espresso", "dftb", "qchem", "lammps", "turbomole", "gamess_us",
        "abinit", "aims", "castep", "mopac", "openmolcas", "dalton", "cfour",
        "siesta", "adf", "terachem", "jaguar", "quantumatk", "mace_off",
        "torchani", "mace_mp", "chgnet", "openmm", "uma", "matgl", "mattersim",
        "matlantis", "orb", "nequip", "deepmd", "aimnet2", "aceff", "mlip",
        "lightaimd", "ferminet", "molpro", "gromacs", "amber",
    ]
    executable: str = Field(min_length=1, max_length=500)
    method: str = Field(min_length=1, max_length=100)
    basis: str = Field(min_length=1, max_length=100)
    charge: int = Field(default=0, ge=-100, le=100)
    multiplicity: int = Field(default=1, ge=1, le=20)
    nprocs: int = Field(default=1, ge=1, le=64)
    model_b64: str | None = None
    model_filename: str | None = Field(default=None, max_length=255)
    options: dict[str, str | int | float | bool] = Field(default_factory=dict)


class FEPPlanRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    protein: str = Field(min_length=1, max_length=5_000_000)
    ligands: str = Field(min_length=1, max_length=5_000_000)
    repeats: int = Field(default=3, ge=2, le=10)


class FEPLegRequest(BaseModel):
    index: int = Field(ge=0, le=199)
    reviewed: Literal[True]


class CustomTargetRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    receptor: str = Field(min_length=1)
    receptor_format: Literal["pdb", "mol2"]
    ligand: str = Field(min_length=1)
    ligand_format: Literal["sdf", "mol2"]
    preparation: Literal["automatic", "prepared"]
    chain: str | None = Field(default=None, max_length=1)
