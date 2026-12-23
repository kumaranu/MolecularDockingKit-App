# EGFR DUD-E Bounded Screening Benchmark

Experimental benchmark: these results do not establish clinical or experimental binding validity.

## Protocol

- Target: EGFR (DUD-E)
- Active compounds: 10
- Decoy compounds: 50
- rDock poses per compound: 1
- Conformer seed: 42
- Lower rDock scores are ranked first

## Outcome

- Successfully ranked: 60/60
- Failed compounds: 0
- ROC-AUC: 0.558
- EF1%: 0.000
- EF5%: 0.000
- BEDROC: 0.014
- Actives among top 10: 3/10

## Top 10

- C06058181: score -55.5872, decoy
- C05149615: score -51.5141, decoy
- C66398819: score -49.6921, decoy
- CHEMBL417478: score -49.4827, active
- C16774869: score -45.5951, decoy
- C11591727: score -45.3495, decoy
- CHEMBL66031: score -45.0737, active
- CHEMBL55729: score -44.2177, active
- C06058179: score -44.1355, decoy
- C16790805: score -43.9358, decoy

## Limitations

- The sample is small: 10 actives and 50 decoys.
- One pose per compound is not a statistically robust screening run.
- DUD-E decoys are generated candidates, not proven inactive compounds.
- Receptor and ligand preparation require expert scientific review.
- These metrics are retrospective and do not establish binding or clinical efficacy.
