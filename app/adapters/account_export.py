from app import account_export


class AccountExportAdapter:
    def create(self):
        return account_export.AccountExport()
