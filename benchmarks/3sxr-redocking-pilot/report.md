# 3SXR/1N1 Redocking Pilot

Experimental report: this is a redocking pilot, not validation of screening accuracy.

## Protocol

- Target: BMX kinase (RCSB 3SXR), chain A
- Experimental ligand: dasatinib (1N1)
- Conformer seed: 42
- One rDock pose per run
- RMSD: symmetry-aware heavy-atom RDKit `CalcRMS` in the receptor frame, no alignment
- The 1N1 ligand defined the cavity, so this was not blind

## Outcome

- Completed: 3/3
- RMSD available: 3
- Mean heavy-atom RMSD: 7.56 Å

## Runs

- Run 1: heavy-atom RMSD 10.97 Å, rDock score -20.6150
- Run 2: heavy-atom RMSD 5.76 Å, rDock score -10.2904
- Run 3: heavy-atom RMSD 5.95 Å, rDock score -14.4229

## Limitations

- One- and three-run poses do not establish screening accuracy.
- RMSD depends on ligand preparation and graph matching.
- Preparation and docking warnings need scientific review.
- Reported rDock seeds, tool versions, and input hashes are in `report.json`.
