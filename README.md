# MolecularDockingKit-App: Phase 1 demo

A research-only compound-comparison demo with a FastAPI endpoint and a small
web interface. It shows the experimental BMX kinase structure 3SXR and
calculates molecular descriptors using MolecularDockingKit and RDKit.

**No docking, QSAR model, biological activity prediction, accounts, or
persistent projects are implemented.** The 3D ligand is the experimental
co-crystallized ligand, not a predicted pose of the submitted compounds.
This demo is not for clinical use and must not be used for confidential data.

## Run locally

Requirements: Python 3.10–3.12, Git, and an internet connection to install
dependencies. From this directory:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Interactive API documentation is at
http://127.0.0.1:8000/docs. Run tests with `pytest`.

The 3Dmol.js viewer and fonts load from external providers, so the interactive
viewer requires internet access. If the viewer cannot load, the descriptor
analysis remains usable.

## How to use

The example set is populated automatically. Edit the input using one
`name<TAB>SMILES` or `name,SMILES` per line and select **Run comparison**.
The first compound is the similarity reference. Export JSON to save the inputs,
results, calculation settings, and software versions; results are not stored
on the server. Inputs are limited to eight molecules and 150 atoms each.

## Scientific provenance and limitations

- The bundled experimental PDB file is [RCSB PDB 3SXR](https://www.rcsb.org/structure/3SXR),
  downloaded from https://files.rcsb.org/download/3SXR.pdb; SHA-256:
  `dd979956769cf5c5013c0a2c68f1ed698e4eaf35dd3c9a7ba4f6bb4c59a7ea3c23`.
  The orange sticks show residue 1N1 (dasatinib).
- Example compound SMILES come from MolecularDockingKit's `drugs.txt`. The
  compounds are illustrative, not claims that they bind the target.
- Descriptors and rule-of-five checks come from MolecularDockingKit's
  `calculate_drug_properties`. A pass means at most one violation. Similarity
  uses radius-2, 2048-bit Morgan fingerprints and Tanimoto similarity.
- Descriptor and similarity values are screening aids, not predictions of
  binding, toxicity, efficacy, or clinical outcomes.

## Deployment

The app is not yet a secure multi-user application. It has no authentication,
rate limiting, private storage, durable jobs, or upload isolation. Deploy it
publicly only as an explicitly public demo with appropriate host-level
protections; never submit proprietary structures. Configure the web service
to install this project, then run `uvicorn app.main:app --host 0.0.0.0 --port
$PORT`. A free host's resource limits may prevent installation or execution;
test the chosen host before sharing. Docking requires separate tools, parameter
files, job isolation, and scientific validation, none of which are included.
