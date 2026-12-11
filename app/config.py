"""Configuration lue depuis les variables d'environnement (App Service > Configuration)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Entra ID
    azure_tenant_id: str = ""
    # ID d'application (client) de l'app registration CRM-API
    api_client_id: str = ""
    # URI d'ID d'application de CRM-API, par exemple api://<client-id>
    api_app_id_uri: str = ""
    # Scope délégué exigé pour les jetons d'utilisateurs
    required_scope: str = "CRM.Access"

    # Noms lisibles des applications clientes : "client-id=CRM-MCP;client-id=CRM-ScreenPop"
    app_names: str = ""

    @property
    def app_name_map(self) -> dict[str, str]:
        pairs = (p.split("=", 1) for p in self.app_names.split(";") if "=" in p)
        return {k.strip().lower(): v.strip() for k, v in pairs}

    # Interface web (app registration CRM-Web)
    web_client_id: str = ""
    web_client_secret: str = ""
    public_base_url: str = ""  # https://crm-web-xxx.azurewebsites.net

    @property
    def web_enabled(self) -> bool:
        return bool(self.web_client_id and self.web_client_secret and self.api_app_id_uri)

    @property
    def web_scopes(self) -> list[str]:
        return [f"{self.api_app_id_uri}/{self.required_scope}"]

    # Région par défaut pour interpréter les numéros saisis sans indicatif
    default_phone_region: str = "FR"

    # Base de données : DATABASE_URL (tests, local) ou variables PG* (Azure)
    database_url_override: str = ""
    pghost: str = ""
    pgdatabase: str = "crm"
    pguser: str = ""
    pgpassword: str = ""
    pgport: int = 5432

    @property
    def audiences(self) -> list[str]:
        return [a for a in (self.api_client_id, self.api_app_id_uri) if a]

    @property
    def issuers(self) -> list[str]:
        tid = self.azure_tenant_id
        return [
            f"https://login.microsoftonline.com/{tid}/v2.0",
            f"https://sts.windows.net/{tid}/",
        ]

    @property
    def jwks_url(self) -> str:
        return f"https://login.microsoftonline.com/{self.azure_tenant_id}/discovery/v2.0/keys"

    @property
    def database_url(self) -> str | None:
        if self.database_url_override:
            return self.database_url_override
        if not self.pghost:
            return None
        return (
            f"postgresql+psycopg://{self.pguser}:{self.pgpassword}@{self.pghost}:"
            f"{self.pgport}/{self.pgdatabase}?sslmode=require"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
