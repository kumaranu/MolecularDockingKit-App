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

### Validation datasets and screening

Build a provenance manifest for DUD-E targets:

```bash
python scripts/build_benchmark_manifest.py --target egfr \
  --output benchmarks/dude-manifest/egfr
```

Audit a ligand SMILES/ISM file before docking:

```bash
python scripts/audit_ligands.py datasets/egfr-actives.ism \
  --output benchmarks/egfr-ligand-audit
```

Analyze pose RMSD distributions from a pilot report:

```bash
python scripts/analyze_pose_ensemble.py \
  benchmarks/3sxr-redocking-pilot/report.json --threshold 2.0 \
  --output benchmarks/3sxr-redocking-pilot/pose-analysis.json
```

Calculate ROC-AUC, EF1%, EF5%, and rank-weighted BEDROC from JSON rankings:

```bash
python scripts/calculate_screening_metrics.py ranking.json \
  --score-column score --label-column label \
  --output benchmarks/screening-metrics.json
```

Run a bounded DUD-E active/decoy benchmark:

```bash
conda run --no-capture-output --prefix "$PWD/.rdock-env" \
  python scripts/run_dude_screening.py --target egfr \
  --active-limit 10 --decoy-limit 50 --docking-runs 3 \
  --output benchmarks/dude-screening/egfr
```

Repeat bounded validation across targets:

```bash
conda run --no-capture-output --prefix "$PWD/.rdock-env" \
  python scripts/run_cross_target_validation.py \
  --targets egfr esr1 hivpr --active-limit 10 --decoy-limit 50 \
  --docking-runs 3 --output benchmarks/cross-target-validation
```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [localhost:8000](http://127.0.0.1:8000). The 3D viewer requires internet
access; compound comparison works without it once dependencies are installed.
API documentation is available at [localhost:8000/docs](http://127.0.0.1:8000/docs).

## Try a personal account locally

For automated local parity with the Oracle app environment:

```bash
./scripts/setup_local_parity.sh
./scripts/run_local_parity.sh
```

The default parity run opens the workspace directly without Keycloak or account
sign-in. To test account mode explicitly, set `MDK_LOCAL_ACCOUNT=1`:

```bash
MDK_LOCAL_ACCOUNT=1 ./scripts/run_local_parity.sh
```

The setup creates `.venv-parity` for the app and installs the same `md`,
`mep`, and `calculators` extras used by deployment. It also creates
`.rdock-env` and a local Keycloak instance when Conda and curl are available.
The run script starts Keycloak, the worker, and the app on
`127.0.0.1:18764`. Both scripts are local convenience automation and may need
network access for Git extras and Conda packages.

This optional **private multi-account test** uses a local Keycloak server. It is not a
hosted service and is not suitable for confidential data: email is not verified,
data is unencrypted, and the development identity server is not production
configured. Keep both services on localhost.

Each account has a separate workspace under `var-account/`, separate from existing
projects in `var/`. The first account retains any previously claimed account
workspace. Back up both the Keycloak data and `var-account/` if needed.
Each account can submit up to 100 docking jobs per UTC day; each compound in a
batch counts as one job, including jobs that subsequently fail.
Deleting a job does not restore its daily submission allowance.
The docking page shows the current account's daily job usage.

With Conda and `curl` installed, prepare Keycloak once:

```bash
mkdir -p var/identity-runtime
conda create -y --prefix "$PWD/var/identity-runtime/java" -c conda-forge openjdk=21
curl -fL https://github.com/keycloak/keycloak/releases/download/26.8.3/keycloak-26.8.3.tar.gz -o var/identity-runtime/keycloak.tar.gz
echo '93c1f35fe34d210332c54f16ce7feb6e01b4da456baa5d6700d18125b98e2641  var/identity-runtime/keycloak.tar.gz' | sha256sum -c
tar -xzf var/identity-runtime/keycloak.tar.gz -C var/identity-runtime
mkdir -p var/identity-runtime/keycloak-26.8.3/data/import
cp keycloak/mdk-local-realm.json var/identity-runtime/keycloak-26.8.3/data/import/
```

In one terminal, start Keycloak. Choose an admin password when prompted:

```bash
export JAVA_HOME="$PWD/var/identity-runtime/java"
export KC_BOOTSTRAP_ADMIN_USERNAME=localadmin
read -rs -p 'Keycloak admin password: ' KC_BOOTSTRAP_ADMIN_PASSWORD; echo
export KC_BOOTSTRAP_ADMIN_PASSWORD
var/identity-runtime/keycloak-26.8.3/bin/kc.sh start-dev --http-host=127.0.0.1 --http-port=8081 --import-realm
```

In another terminal, start the app and open
[127.0.0.1:18764](http://127.0.0.1:18764):

```bash
export MDK_ACCOUNT_SECRET="$(openssl rand -hex 32)"
MDK_LOCAL_ACCOUNT=1 MDK_ENABLE_LOCAL_JOBS=1 .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 18764
```

Choose **Continue to sign in**, then **Register**. Each account gets its own
workspace; use a test email and password. Sign-out may require confirmation in
Keycloak. **My account** shows approximate account storage, saved inputs, and
docking and comparison history; **Profile and security** opens Keycloak's
account management page. Storage includes the workspace database and docking
files but excludes shared identity data and other accounts. Remaining space is
an estimate against a 1,024 MB (1,024,000,000-byte) target, not an enforced
quota; the actual available server disk space may be lower. Original upload
filenames are not retained, and result files are generated as downloads.
**Export account** downloads a ZIP of saved projects, custom target inputs,
docking records (including saved poses), and comparisons as JSON. It does not
include internal docking working files, account credentials, or identity data;
it is not a complete server backup. Only one export per account can run at a
time. The server temporarily copies the account database outside the workspace
while streaming the archive, so sufficient server disk space is required.
Account data can be deleted from the dashboard. Queued and running jobs cannot
be deleted, and projects and targets cannot be deleted while referenced by jobs
or projects. Built-in projects can have their saved compounds cleared but cannot
be deleted. Deletion is permanent. Account databases are upgraded to SQLite
auto-vacuum to reclaim space, which may temporarily require additional disk
space when an existing database is first opened after this update.
Only comparisons run in account mode after this feature was added are saved;
older unsaved comparisons cannot be recovered. Password recovery appears on the sign-in screen only
when configured in Keycloak with working email delivery; it is not enabled in
the included development realm. If using VS Code remotely, privately forward
both ports 18764 and 8081 to your machine; never make them public.

To run docking in this mode, start the worker in another terminal with
`MDK_LOCAL_ACCOUNT=1`:

```bash
MDK_LOCAL_ACCOUNT=1 conda run --no-capture-output --prefix "$PWD/.rdock-env" python -m app.worker
```

The worker waits until the first account signs in, then serves all account
workspaces in turn.
With `--once`, it exits without processing a job if no account has claimed it.
To limit each job to 30 minutes, set `MDK_JOB_TIMEOUT_SECONDS=1800` when
starting the worker. A timed-out job is marked failed. This limit is not a
security sandbox or a storage quota.

Optional Linux worker limits can be configured with positive integer values:

```bash
MDK_JOB_TIMEOUT_SECONDS=1800
MDK_JOB_CPU_SECONDS=900
MDK_JOB_MAX_RSS_MB=2048
MDK_JOB_MAX_OUTPUT_MB=50
```

These limits apply to the docking subprocess. `MDK_JOB_MAX_RSS_MB` sets an
address-space limit rather than a physical-RSS guarantee; the worker must
still run in a trusted, isolated environment for confidentiality. Accounts
can set `MDK_ACCOUNT_STORAGE_LIMIT_BYTES` to an enforced byte limit. The
default is the 1,024,000,000-byte dashboard target.

Google, Microsoft, and GitHub sign-in can be configured as identity providers in
Keycloak, but each requires its own provider setup and credentials. They are
not preconfigured or tested here. Company accounts and organization isolation
are not implemented.

`MDK_PUBLIC_ORIGIN` enables experimental HTTPS account handling for staging
behind a trusted, correctly configured reverse proxy. It also requires
`MDK_LOCAL_ACCOUNT=1` and a canonical HTTPS origin. This setting alone does not
make the application safe to expose publicly: production identity, proxy trust,
resource limits, isolation, backups, and end-to-end testing are still required.
In this staging mode, custom targets are limited to 100 MB (100,000,000 bytes)
for the combined UTF-8 receptor and ligand contents. This application-level
check happens after the request is received and is not a request-body or
per-account storage limit. Per-account storage quotas default to the
1,024,000,000-byte dashboard target and can be changed with
`MDK_ACCOUNT_STORAGE_LIMIT_BYTES`; the job timeout above is optional. Leave the setting unset for the localhost
setup above.

For an identity service configured to verify email, set
`MDK_REQUIRE_VERIFIED_EMAIL=1` to reject sign-ins without a verified email
claim. This app-side check does not configure verification or email delivery
in Keycloak.

## Compare compounds

1. Use the example compounds, enter `name,SMILES` pairs, or import a CSV/TSV file.
2. Select **Run comparison** to calculate descriptors and similarity to the
   first compound.
3. Export JSON to keep the results. Comparisons are saved to the account
   dashboard in account mode, but are not saved to projects or in local
   single-user mode.

Comparison supports molecules with at most 150 atoms each.
Additional molecular descriptors come from ChemDiscoveryML (using RDKit).

## Relative binding free energy (FEP)

The optional FEP section plans OpenFE protein–ligand RBFE networks, queues
individual complex and solvent legs, and gathers a relative ΔΔG table.
It is **research-only and not scientifically validated**. Docking poses are
not automatically FEP-ready, and completed jobs do not establish convergence,
binding affinity, efficacy, or safety. Review preparation, atom mappings,
sampling, uncertainty and results against experiment.

Install [OpenFE](https://docs.openfree.energy/en/stable/installation.html) in a
compatible app/worker environment (the app requires Python 3.10–3.12), including
the app's existing rDock/Open Babel worker prerequisites. Install the pinned
workflow package in that same environment:

```bash
python -m pip install -e '.[fep]'
openfe --version
```

In **both** the app and worker environments, set the following before starting
them. The timeout is mandatory for FEP and also applies to the app's other
worker jobs; choose a value appropriate for your resources.

```bash
export MDK_ENABLE_LOCAL_JOBS=1
export MDK_ENABLE_FEP=1
export MDK_JOB_TIMEOUT_SECONDS=86400
# App:    uvicorn app.main:app --host 127.0.0.1 --port 8000
# Worker: python -m app.worker
```

The app and worker must use the same compatible Python environment and have
`openfe` on `PATH`. Account mode also requires its usual settings in both.
This is not a security sandbox. FEP is disabled unless explicitly enabled;
do not expose the worker to untrusted users. A leg may run for hours or longer
and blocks this single worker. OpenMM hardware and installation requirements
depend on your environment. The timeout kills the worker subprocess group;
failed or interrupted tasks may leave partial files and cannot be resumed in
the app.

Supply a prepared protein PDB and a multi-record SDF of 2–20 related, named,
aligned ligand poses, at most 5 MB combined. Ligand names must be unique and
contain only letters, digits, dot, underscore or hyphen. The app does not
prepare or scientifically validate structures, protonation, cofactors,
force fields, or poses. After a plan completes, download and inspect the
network and transformation JSONs before confirming and queuing each leg.
Failed legs can be retried. Gather becomes available only when every planned
leg has completed; this is a completeness check, not a convergence check.
Each leg runs at least two repeats (three by default); independent repeats
within a leg cannot currently be scheduled separately through the app.
OpenFE results and provenance are downloadable from the FEP task list.
Detailed simulation files and diagnostics remain under `fep-runs/<task-id>/`
in the workspace data directory; inspect worker console output for failures.

Each plan, leg and gather counts against the account's daily job limit.
The account storage check includes FEP files at submission time but is not a
hard runtime disk quota; provision and monitor storage separately.
Account exports include FEP input and task records, **not** the on-disk
simulation files: download results and back up those files separately.
Delete dependent legs and reports before deleting their plan.

### Custom QSAR research data

Custom QSAR training is not enabled until labeled data have been reviewed.
Validate a CSV or TSV dataset and plan leakage-controlled splits:

```bash
python scripts/validate_qsar_dataset.py data/qsar.csv \
  --smiles-column smiles --label-column label \
  --output benchmarks/qsar-dataset-validation.json

python scripts/plan_qsar_splits.py data/qsar.csv \
  --smiles-column smiles --test-fraction 0.2 --seed 42 \
  --output benchmarks/qsar-split-plan.json
```

Training is intentionally not automatic. Independent holdout data, label
verification, scaffold leakage checks, calibration, uncertainty, and expert
review are required before any model is treated as validated.

### Run isolated small-molecule MD

The app can submit isolated-molecule Langevin MD through the separate
[`ase-md-workflows`](https://github.com/kumaranu/ase-md-workflows) package.
Install the package into the app and docking worker environments:

```bash
python -m pip install -e '.[md]'
conda run --no-capture-output --prefix "$PWD/.rdock-env" \
  python -m pip install \
  'ase-md-workflows @ git+https://github.com/kumaranu/ase-md-workflows.git@749a2b4d1399266afef30ea222f8839593ea18b4'
```

MD runs record their configuration, seed, versions, input/output hashes,
trajectory frames, final structure, energies, completion/failure status, and
limitations. The UI provides trajectory playback and an energy chart.

This workflow is isolated-molecule vacuum MD with MMFF94. It does not include
solvent, a protein, periodic boundaries, or binding-free-energy calculations.
Its results are not validated research decisions and can fail for unsupported
chemistry.

To test 3D rendering independently of the app, generate a standalone HTML
viewer and open it in a browser:

```bash
python scripts/verify_md_3d.py --smiles CCO --steps 20 \
  --sample-interval 2 --seed 42 --open \
  --output benchmarks/md-3d-verify
```

The viewer exposes Stick, Sphere, Line, Cross, and Ball-and-Stick styles. It
does not use app authentication or the app worker. Open
`notebooks/verify_md_3d.ipynb` for the notebook variant.

### Run isolated NEB / CI-NEB MEP paths

The app also accepts isolated-molecule NEB and climbing-image NEB runs through
the separate [`ase-ts-mep-workflows`](https://github.com/kumaranu/ase-ts-mep-workflows)
package. Install it into the app and worker environments:

```bash
python -m pip install -e '.[mep]'
conda run --no-capture-output --prefix "$PWD/.rdock-env" \
  python -m pip install \
  'ase-ts-mep-workflows @ git+https://github.com/kumaranu/ase-ts-mep-workflows.git@9ea8c1685e8671c07bbbff0b38935866346321ed'
```

Reactant and product geometries must be separate single-frame XYZ structures
with the same atom order and compatible charge/spin metadata. The EMT demo
calculator is available without MACE for bounded local testing. A trusted MACE
model is reused from `models/MACE_model_cpu_double.model` by default. Select
the MACE calculator and optionally upload a replacement model to override the
server default. Set `MDK_MACE_MODEL` to use another absolute server model path.
Model loading is not a scientific or security validation.

For a restricted hosted deployment, set `MDK_HOSTED_CALCULATORS=1` in both the
web and worker services. This limits single-point choices to server-installed
xTB and PySCF, and MEP choices to EMT and server-installed xTB. Calculator
executable paths and model uploads are rejected in this mode; local mode keeps
its existing behavior. Install `xtb` and `xtb-python` in the docking worker
environment from `environment-docking.yml`, and install the `calculators`
extra in both environments. PySCF and xTB single-point jobs use one processor.
These restrictions do not replace worker isolation, resource limits, or other
production-readiness controls.

The UI provides path-image animation, a relative-energy profile with the
highest-image marker, and NEB/CI-NEB residual convergence bars. A converged
highest image is not evidence of a validated transition state, reaction
mechanism, rate, or binding affinity. The workflow does not optimize endpoints,
verify frequencies, run an IRC, include solvent or periodic treatment, or
calculate free-energy barriers.

Optional ADMET-AI predictions run locally with pretrained ADMET-AI models, not
ChemDiscoveryML-trained weights. Install on Python 3.11 or 3.12 with
`python -m pip install -e '.[admet]'`, then start the app with
`MDK_ENABLE_ADMET=1`. This dependency is large. Run exactly **one** app server
process/worker: the one-at-a-time inference lock is process-local, and each
worker can load its own model. ADMET inference uses one CPU thread and accepts
at most 10 compounds per calculation; concurrent requests receive a busy
response. Normal comparisons remain available without this option.

The API accepts `include_admet: true` in `/api/analysis`; `/api/admet` reports
availability. Results and account exports include endpoint metadata and
predictions. These are research estimates, not measured properties, clinical
conclusions, or target-specific binding/activity predictions. Classification
outputs are model scores; consult endpoint sources for definitions and
applicability.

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
then select **Submit docking batch**. View job settings, warnings, and provenance
in **Results**, and export JSON to keep them. Jobs run one compound at a time.

To add a custom target, provide a receptor PDB for automatic preparation or a
prepared MOL2 receptor, plus a 3D reference ligand in SDF or MOL2. Both must
share a coordinate frame. Remove unwanted atoms, including any bound ligand,
from the receptor first. Automatic preparation adds hydrogens at pH 7.4 and
may require manual preparation. Review all inputs and results.

Jobs and files are stored in `var/` and are **not automatically deleted**.
If the worker stops during a job, restart it and resubmit the failed job.

The docking results table supports compound text search, status filtering,
compound/status/score/date sorting, pose availability, and CSV/JSON export.
Exports contain the visible batch rows and clearly mark ADMET as not requested
unless a separate ADMET prediction was run. Docking scores and ADMET estimates
remain research results, not measured binding or activity values.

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
  are not validated. SMILES inputs require RDKit conformer generation and MMFF
  parameters. Disconnected compounds can yield misleading poses and scores.
- DUD-E decoys are generated candidates, not proven inactive compounds.
  Reference structures and examples do not establish that a compound binds.

## Docking validation roadmap

Start with a **3SXR redocking pilot**. The worker prepares its bundled receptor
and reference ligand, generates a conformer, runs rDock once, and reports
symmetry-aware heavy-atom RMSD in the receptor frame when the ligands match.
It records some settings, versions, input hashes, warnings, and the docking seed
when available. The reference ligand defines the cavity, so this is not blind.
Eight DUD-E targets are listed, but all are **not tested**.

Estimates are working days for one developer with the existing tools and a
domain reviewer. They cover implementation and initial runs, not deployment or
proof of validity. Preparation problems, failures, and expert review may add
substantial time.

| Step | Status and remaining work | Effort |
| --- | --- | --- |
| Select target | 3SXR and ligand bundled; document sources and protocol. | 0.5–1 day |
| Prepare inputs | Preparation and partial provenance exist; review and record missing versions and inputs. | 1–2 days |
| Assess redocking | One run and RMSD implemented; inspect and repeat runs, recording seeds, failures, and variability. | 1–3 days |
| Pilot report | Individual results exist; summarize protocol, results, failures, and limitations. | 1–2 days |
| Screening | Not done; review and run an active/decoy set, reporting enrichment and failures. | 3–6 days |
| Expand and review | Not done; test suitable targets and independent structures where feasible, then obtain expert review. | 3–7 days |

The pilot takes roughly **4–8 days**, with **6–13 more** for screening and
expansion. Set success criteria beforehand and report failed jobs. Redocking,
screening enrichment, and experimental binding are distinct evidence; decoys
are not proven inactive and datasets may be biased. Carbonic anhydrase II is
blocked pending zinc-specific preparation.

Run the repeatable 3SXR pilot through the docking Conda environment:

```bash
export RBT_ROOT="$PWD/.rdock-env"
conda run --no-capture-output --prefix "$PWD/.rdock-env" \
  python scripts/run_3sxr_redocking_pilot.py --repeats 3 \
  --conformer-seed 42 --docking-seed-start 1797983557 \
  --output benchmarks/3sxr-redocking-pilot
```

The command records one JSON report and a Markdown summary under the requested
output directory. Each run uses a fixed conformer seed, the 1N1 experimental
ligand to define the cavity, one rDock pose, and heavy-atom symmetry-aware RMSD.

## Architecture

MolecularDockingKit-App is a single deployable modular monolith using a
ports-and-adapters (hexagonal-style) structure. FastAPI routes and the worker
are presentation/process adapters around application use cases. Scientific
executors and persistence, identity, subprocess, artifact, and deployment
implementations depend on ports rather than being embedded in presentation
code.

```mermaid
flowchart LR
    Browser[Browser / static UI] --> Main[app.main<br/>FastAPI routes]
    Main --> Routers[Presentation routers]
    Main --> Auth[Account / Keycloak routes]

    Routers --> UseCases[Application use cases]
    Auth --> UseCases

    UseCases --> Ports[Repository / executor / artifact /<br/>identity / deployment ports]
    Ports --> Composition[app.composition<br/>Composition root]

    Composition --> SQLite[SQLite repositories]
    Composition --> Filesystem[Filesystem artifacts]
    Composition --> Executors[Workflow executors<br/>MEP, calculator, MD, docking, FEP]
    Composition --> Account[Account export / repository]
    Composition --> Deploy[Deployment adapter]

    Worker[app.worker<br/>queue and subprocess coordinator] --> Composition
    Worker --> Jobs[SQLite job queue]
    Worker --> ExecutorProcess[Scientific worker process]

    Executors --> External[External scientific tools<br/>RDKit, rDock, ASE, OpenFE,<br/>OpenMM, MACE, xTB]
    SQLite --> Disk[(Workspace data)]
    Filesystem --> Disk
    Deploy --> SSH[SSH / Oracle staging]
```

The repository boundary is intentionally not split into microservices: web and
worker processes share modules and composition, while external scientific tools
and infrastructure remain replaceable behind adapters.

## Tests

Run `pytest`. GitHub Actions tests Python 3.10–3.12.

## Oracle staging deployment

Deployment is intentionally manual. GitHub Actions may run tests, but it does
not require access to Oracle or install credentials into repository secrets.

The simplest safe option is the local deployment script:

```bash
chmod 700 scripts/deploy_to_oracle.sh
./scripts/deploy_to_oracle.sh
```

It uses `170.9.27.117`, `ubuntu`, and
`~/Downloads/ssh-key-2026-12-21.key` by default. Override them if needed:

```bash
ORACLE_HOST=170.9.27.117 \
ORACLE_USER=ubuntu \
ORACLE_SSH_KEY="$HOME/Downloads/ssh-key-2026-12-21.key" \
ORACLE_PUBLIC_URL=https://moldockingkit.duckdns.org \
./scripts/deploy_to_oracle.sh
```

The script runs local tests, creates a server backup, preserves account and
runtime data, restarts the web and worker services, and checks staging health.
It rolls back source files and restarts services if the remote script exits
because of an error.

For a restricted hosted deployment, set `ORACLE_INSTALL_HOSTED_CALCULATORS=1`
to install and verify xTB in the worker. This configures `XTBPATH` on activation
of the worker environment and checks GFN0 and GFN2 energies and forces. The
service environment must separately set `MDK_HOSTED_CALCULATORS=1` as described
above. For a targeted release based on an existing commit, `ORACLE_RELEASE_REF` selects that commit and
`ORACLE_RELEASE_PATCH` applies an explicit patch to its archive. Set
`ORACLE_PRESERVE_EXISTING=1` to avoid deleting other deployed files.

From a workstation that already has SSH access to the instance:

```bash
git pull --ff-only origin main
git archive --format=tgz HEAD > /tmp/molecular-docking-kit.tgz
scp -i ~/Downloads/ssh-key-2026-12-21.key \
  /tmp/molecular-docking-kit.tgz ubuntu@170.9.27.117:/tmp/
ssh -i ~/Downloads/ssh-key-2026-12-21.key ubuntu@170.9.27.117
```

On the Oracle instance, preserve `var/`, `var-account/`, `.venv/`, and
`.rdock-env/`, extract the release into the existing application directory,
install the project into the existing virtualenv, then restart the web and
worker services:

```bash
sudo systemctl restart mdk-web.service mdk-worker.service
curl -fsS https://moldockingkit.duckdns.org/api/docking
sudo systemctl status mdk-web.service mdk-worker.service --no-pager
```

Back up account data and test the staging domain before changing the running
instance. This manual process can be repeated from WSL or another trusted
machine with authorized SSH access.

## Production plans

The current app is **not** a multi-user service and must not handle confidential
data. See the [production-readiness plan](docs/production-readiness.md) for the
work required before offering a hosted service.
