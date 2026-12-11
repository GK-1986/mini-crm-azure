"""Mini CRM support : point d'entrée de l'application."""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from app.auth import Principal, Roles, get_principal, require_roles
from app.db import init_db
from app.routers import admin, interactions, societes, tickets


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Mini CRM support",
    version="0.2.0",
    description=(
        "API du mini CRM de démo : sociétés clientes, contrats, tickets, interactions et rappels. "
        "Authentification par jeton Microsoft Entra ID."
    ),
    lifespan=lifespan,
)

app.include_router(societes.router)
app.include_router(tickets.router)
app.include_router(interactions.router)
app.include_router(admin.router)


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
