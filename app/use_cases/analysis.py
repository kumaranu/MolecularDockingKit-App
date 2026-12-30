from app.ports import MolecularAnalysisService


def analyze_compounds(service: MolecularAnalysisService, compounds: list[dict],
                      target: dict, *, include_admet: bool, similarity: bool,
                      app_version: str) -> dict:
    return service.analyze(
        compounds,
        target,
        include_admet=include_admet,
        similarity=similarity,
        app_version=app_version,
    )
