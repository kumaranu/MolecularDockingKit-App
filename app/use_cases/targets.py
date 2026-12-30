from app.ports import TargetRepository


def create_target(repository: TargetRepository, name: str, receptor: str,
                  receptor_format: str, ligand: str, ligand_format: str,
                  preparation: str, chain: str | None) -> str:
    return repository.create(
        name, receptor, receptor_format, ligand, ligand_format, preparation, chain
    )


def get_target(repository: TargetRepository, target_id: str) -> dict | None:
    return repository.get(target_id)


def list_targets(repository: TargetRepository) -> list[dict]:
    return repository.list()
