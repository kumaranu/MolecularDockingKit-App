"""Public benchmark case catalog, not a record of completed evaluations."""

CASES = [
    {"id": "egfr", "name": "EGFR", "category": "Kinase", "pdb": "2RGP"},
    {"id": "aa2ar", "name": "Adenosine A2A receptor", "category": "GPCR", "pdb": "3EML"},
    {"id": "esr1", "name": "Estrogen receptor alpha", "category": "Nuclear receptor", "pdb": "1SJ0"},
    {"id": "hivpr", "name": "HIV-1 protease", "category": "Viral protease", "pdb": "1XL2"},
    {"id": "nram", "name": "Neuraminidase", "category": "Viral enzyme", "pdb": "1B9V"},
    {"id": "ampc", "name": "Beta-lactamase", "category": "Bacterial enzyme", "pdb": "1L2S"},
    {"id": "cah2", "name": "Carbonic anhydrase II", "category": "Metal-dependent enzyme", "pdb": "1BCD"},
    {"id": "hs90a", "name": "HSP90-alpha", "category": "Chaperone", "pdb": "1UYG"},
]


def list_cases() -> list[dict[str, str]]:
    return [
        {
            **case,
            "status": "not_tested",
            "dataset_url": f"https://dude.docking.org/targets/{case['id']}/",
            "active_compounds_url": f"https://dude.docking.org/targets/{case['id']}/actives_final.ism",
            "decoys_url": f"https://dude.docking.org/targets/{case['id']}/decoys_final.ism",
            "structure_url": f"https://www.rcsb.org/structure/{case['pdb']}",
        }
        for case in CASES
    ]
