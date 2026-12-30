from app import jobs


class SQLiteTargetRepository:
    def create(
        self,
        name: str,
        receptor: str,
        receptor_format: str,
        ligand: str,
        ligand_format: str,
        preparation: str,
        chain: str | None,
    ) -> str:
        return jobs.create_custom_target(
            name,
            receptor,
            receptor_format,
            ligand,
            ligand_format,
            preparation,
            chain,
        )

    def get(self, target_id: str) -> dict | None:
        return jobs.get_custom_target(target_id)

    def list(self) -> list[dict]:
        return jobs.list_custom_targets()
