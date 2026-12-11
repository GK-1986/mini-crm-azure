"""Mini CRM de démo : point d'entrée de l'application."""
from fastapi import Depends, FastAPI, HTTPException

from app.auth import Principal, Roles, get_principal, require_roles
from app.db import check_database

app = FastAPI(
    title="Mini CRM",
    version="0.1.0",
    description="API du mini CRM de démo (Entra ID, Luware Nimbus, Power Automate).",
)


@app.get("/health", tags=["Supervision"])
def health() -> dict:
    """Public : indique que l'application tourne."""
    return {"status": "ok"}


@app.get("/api/me", tags=["Identité"])
def me(principal: Principal = Depends(get_principal)) -> dict:
    """Renvoie l'identité et les droits lus dans le jeton. Utile pour tester Postman."""
    return {
        "object_id": principal.object_id,
        "name": principal.name,
        "type": "application" if principal.is_application else "utilisateur",
        "roles": sorted(principal.roles),
        "scopes": sorted(principal.scopes),
    }


@app.get("/api/ping", tags=["Identité"])
def ping(principal: Principal = Depends(require_roles(*Roles.ALL))) -> dict:
    """Exige un rôle CRM quel qu'il soit."""
    return {"pong": True, "roles": sorted(principal.roles)}


@app.get("/api/admin/health/db", tags=["Supervision"])
def health_db(_: Principal = Depends(require_roles(Roles.ADMIN))) -> dict:
    """Réservé aux administrateurs : vérifie la connexion à PostgreSQL."""
    try:
        return {"database": check_database()}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(503, f"Base de données injoignable : {exc.__class__.__name__}") from exc
