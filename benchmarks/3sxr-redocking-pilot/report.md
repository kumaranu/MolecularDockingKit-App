# 3SXR/1N1 Redocking Pilot

Experimental report: this is a redocking pilot, not validation of screening accuracy.

## Protocol

- Target: BMX kinase (RCSB 3SXR), chain A
- Experimental ligand: dasatinib (1N1)
- Conformer seed: 42
- Docking seeds: 1797983557-1797983559
- One rDock pose per run
- RMSD: symmetry-aware heavy-atom RDKit `CalcRMS` in the receptor frame, no alignment
- The 1N1 ligand defined the cavity, so this was not blind
- Success threshold: heavy-atom RMSD <= 2.0 Å

## Outcome

- Completed: 3/3
- RMSD available: 3
- Mean heavy-atom RMSD: 4.08 Å
- Median heavy-atom RMSD: 4.29 Å
- Successes at <= 2.0 Å: 0/3

## Runs

- Run 1: heavy-atom RMSD 4.90 Å, rDock score -13.7596
- Run 2: heavy-atom RMSD 4.29 Å, rDock score -13.0125
- Run 3: heavy-atom RMSD 3.04 Å, rDock score -17.1212

## Limitations

- One- and three-run poses do not establish screening accuracy.
- RMSD depends on ligand preparation and graph matching.
- Preparation and docking warnings need scientific review.
- Reported rDock seeds, tool versions, and input hashes are in `report.json`.
