# MolecularDockingKit-App: research demo

A research-only compound-comparison demo with a FastAPI endpoint and a small
web interface. It calculates molecular descriptors using MolecularDockingKit
and RDKit and displays structures for a selection of research targets. BMX
kinase (3SXR) is the default example, not the only target.

An optional local worker can run **experimental, unvalidated** docking jobs
for up to eight compounds against 3SXR or registered public benchmark targets,
subject to preparation limitations below. Custom receptors and binding sites
are not currently supported. The reference viewer shows the
reference ligand; the separate docking result viewer shows the predicted pose.
Named projects, saved compound lists, and job history are stored locally.
There is no QSAR model, authentication, or access control. This demo is not for
clinical use and must not be used for confidential data.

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
http://127.0.0.1:8000/docs. Run tests with `pytest`. GitHub Actions runs the
test suite on pushes and pull requests using Python 3.10, 3.11, and 3.12.

The 3Dmol.js viewer and fonts load from external providers, so the interactive
viewer requires internet access. If the viewer cannot load, the descriptor
analysis remains usable.

## Optional: run a real local docking job

This mode is for **single-user local testing only**. It has no authentication,
encryption, or per-user access controls. Never enable it on a public server or
expose its port to other users. On Linux, install Conda and create the worker
environment once:

```bash
conda env create --prefix ./.rdock-env --file environment-docking.yml
```

In one terminal, start the API bound to localhost:

```bash
MDK_ENABLE_LOCAL_JOBS=1 .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, in this directory, start the local worker:

```bash
conda run --no-capture-output --prefix "$PWD/.rdock-env" python -m app.worker
```

Open the app and select a benchmark project, or create a project and select
one of the registered targets. Select **Load target examples** to download the
first four compounds from that target's DUD-E actives list, or enter your own
compounds. Select **Submit docking batch**. Each
compound becomes a separate job; the worker processes them one at a time.
The worker must stay running until the jobs finish. Jobs, logs, prepared structures, and output
poses are stored in the local `var/` directory, which is not committed to
Git. Existing jobs are automatically assigned to the default **Example
investigation** project. The job history shows the latest 100 jobs in the
selected project; select **View** to inspect a pose or error and export JSON.
The browser URL retains the selected project and job ID so reloading restores
them while the database is available. Job files are **not
automatically deleted**. If the worker stops during a job,
restarting it marks that job failed; submit it again. The queue is limited to
eight pending or running compound jobs in total. A batch is accepted only if
all compounds fit; individual jobs can later succeed or fail independently.
This SQLite queue is local to one machine; it
is not the secure remote-worker architecture planned for a hosted service.

The worker selects chain A from 3SXR and uses PDBFixer to add hydrogens at pH
7.4. For DUD-E targets it uses the supplied receptor, normalizes PDB formatting
with OpenMM and adds hydrogens with Open Babel, except for A2A, where PDBFixer
adds hydrogens at pH 7.4. Open Babel converts receptors to MOL2. It defines
the cavity around the reference ligand with a 6 Å radius, generates one
MMFF-optimized input conformer, and runs rDock's standard `dock.prm` protocol
once per compound. Jobs in the same batch share the prepared receptor and
reference ligand; SHA-256 hashes of those inputs and the downloaded source
inputs are included in results. Preparation fails on Open Babel warnings,
changed receptor heavy-atom composition, disconnected hydrogens, and
unsupported rDock atom types. Other rDock warnings are included in the job
result and displayed in the interface. Read the job error and local log files
when preparation fails. These
choices and the single stochastic run are **not validated** and
must be reviewed by a computational chemist. A score or pose is not a
measured affinity or evidence of binding, efficacy, or safety. If the submitted
molecule matches the reference ligand, the result also reports symmetry-aware
heavy-atom RMSD to the reference pose in the receptor coordinate frame, without
aligning the ligands. The reference ligand defines the cavity, so this is not
a blind test. One run cannot establish docking reliability.

## Benchmark projects

The app lists eight diverse, sourced [DUD-E](https://dude.docking.org/) cases
and links to their reference structures, active compounds, and decoys. The
catalog is available even when local docking is disabled. Local mode creates
one initially empty project per case. Receptors, reference ligands and example
active lists are downloaded on demand from DUD-E, bounded to 5 MiB per file,
and cached under `var/target-inputs/` (or `$MDK_DATA_DIR/target-inputs/`).
They are not checked into Git or automatically refreshed. For A2A, the reference
ligand is downloaded from RCSB 3EML ZMA, chain A residue 401, because the DUD-E
ligand file has a problematic chemical representation. Download access to
these external sources is required on first use.

**These are exploratory projects, not validated benchmarks.** Carbonic
anhydrase II is currently blocked: its receptor contains zinc and this rDock
setup does not recognize the tested zinc atom type or model metal coordination.
The beta-lactamase and neuraminidase cavity-generation runs have reported
reference-ligand atom warnings; inspect those warnings before interpreting
results. Other target-specific preparation, cofactors and biological assemblies
also require expert review. DUD-E decoys are generated candidates, not proven
inactive compounds; dataset biases and assay differences limit results.
Reproducible multi-run redocking, screening against actives and suitable
comparison compounds, failure reporting, and validation across targets remain
needed. Do not interpret the projects as evidence of docking performance.

## How to use

The default project starts with an example set. Create a project using the
project controls; enter compounds as one `name<TAB>SMILES` or `name,SMILES`
per line, then select **Save to project**. You can also import a UTF-8 CSV,
TSV, or text file of up to 64 KB with two columns, optionally headed
`name,smiles` (or tab-separated). Quote CSV fields containing commas; multiline
fields are not supported. Importing changes the editor; save the project to
keep the list. Submitting a docking batch also saves its compound list.

Select **Run comparison** for descriptors. The first compound is the similarity
reference. Comparison results are not stored in the project; export JSON to
keep them. The editor supports up to eight molecules and 150 atoms each;
docking additionally limits each molecule to 100 atoms and excludes salts and
mixtures. Only registered targets are supported; uploading arbitrary receptors,
specifying a custom binding site, and running full active/decoy datasets are not
yet implemented.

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
rate limiting, private storage, or upload isolation. Deploy it
publicly only as an explicitly public demo with appropriate host-level
protections; leave local docking disabled and never submit proprietary structures. Configure the web service
to install this project, then run `uvicorn app.main:app --host 0.0.0.0 --port
$PORT`. A free host's resource limits may prevent installation or execution;
test the chosen host before sharing. Real hosted jobs require a separately
designed authenticated worker, durable shared storage, isolation, and validation.
