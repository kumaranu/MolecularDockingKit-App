# MolecularDockingKit-App

Explore molecular properties and experimental docking in a small research
workspace. Compare compounds, inspect reference structures, and save local
projects and docking results.

**Research only:** docking is unvalidated. Scores and poses are not evidence of
binding, efficacy, or safety. Do not use this app for clinical decisions or
confidential data.

## Get started

Requires Python 3.10–3.12, Git, and internet access.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [localhost:8000](http://127.0.0.1:8000). The 3D viewer requires internet
access; compound comparison works without it once dependencies are installed.
API documentation is available at [localhost:8000/docs](http://127.0.0.1:8000/docs).

## Compare compounds

1. Use the example compounds, enter `name,SMILES` pairs, or import a CSV/TSV file.
2. Select **Run comparison** to calculate descriptors and similarity to the
   first compound.
3. Export JSON to keep the results. Comparison results are not saved to projects.

Comparison supports molecules with at most 150 atoms each.

## Run local docking

**Local, single-user testing only.** There is no authentication or access control.
Do not expose local docking to other users or the public internet.

On Linux, install Conda and create the worker environment once:

```bash
conda env create --prefix ./.rdock-env --file environment-docking.yml
```

Start the API with docking enabled:

```bash
MDK_ENABLE_LOCAL_JOBS=1 .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In another terminal, start the worker and keep it running:

```bash
conda run --no-capture-output --prefix "$PWD/.rdock-env" python -m app.worker
```

Select or create a project, choose **Load target examples** or enter compounds,
then select **Submit docking batch**. View jobs and export results from project
history. Larger batches run one compound at a time and may take a long time.

To use your own target, select **Add a custom target** and provide:

- A receptor PDB for automatic preparation, optionally selecting one chain, or
  an already prepared MOL2 receptor with chains selected beforehand.
- One 3D reference ligand in SDF or MOL2 format, in the same coordinate frame
  as the receptor. It defines the docking site.

Add the target, create a project for it, and enter or import compounds.
Remove unwanted atoms, including any bound ligand, from the receptor before
uploading. Automatic preparation adds hydrogens at pH 7.4 and may fail if the
structure needs manual preparation; review prepared structures and results.

Jobs and files are stored in `var/` and are **not automatically deleted**.
If the worker stops during a job, restart it and resubmit the failed job.

## Targets and limitations

- BMX kinase ([3SXR](https://www.rcsb.org/structure/3SXR)) is the default;
  eight [DUD-E](https://dude.docking.org/) benchmark targets are also listed.
  Custom targets use a supplied reference ligand to define the binding site.
- Benchmark inputs and examples download on first use and are cached locally.
  Carbonic anhydrase II is blocked pending zinc-specific preparation; other
  targets may also require expert preparation.
- Each compound gets one rDock run using a reference-ligand-defined cavity.
  Reference-pose RMSD, when available, is **not a blind test**. Inspect job
  preparation and docking warnings and logs; the setup and benchmark projects
  are not validated.
- Disconnected compounds, such as salts or mixtures, may yield misleading poses
  and scores. The docking tools may reject unsupported structures or atom types.
- SMILES inputs require RDKit conformer generation and MMFF parameters.
- DUD-E decoys are generated candidates, not proven inactive compounds.
  Reference structures and examples do not establish that a compound binds.

## Tests

Run `pytest`. GitHub Actions tests Python 3.10–3.12.
