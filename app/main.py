"""Mini CRM support : point d'entrée de l'application."""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.auth import Principal, Roles, get_principal, require_roles
from app.db import init_db
from app.routers import admin, interactions, societes, tickets
from app.web import pages
from app.web.session import LoginRequired


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Mini CRM support",
    version="0.3.0",
    description=(
        "API du mini CRM de démo : sociétés clientes, contrats, tickets, interactions et rappels. "
        "Authentification par jeton Microsoft Entra ID."
    ),
    lifespan=lifespan,
)

app.include_router(societes.router)
app.include_router(societes.contacts_router)
app.include_router(societes.contrats_router)
app.include_router(societes.produits_router)
app.include_router(tickets.router)
app.include_router(interactions.router)
app.include_router(interactions.appels_router)
app.include_router(admin.router)
app.include_router(pages.router)


@app.exception_handler(LoginRequired)
async def vers_connexion(request: Request, _: LoginRequired):
    cible = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    if request.headers.get("HX-Request"):
        return RedirectResponse("/app/login", status_code=303, headers={"HX-Redirect": "/app/login"})
    return RedirectResponse(f"/app/login?next={cible}", status_code=303)


@app.exception_handler(StarletteHTTPException)
async def erreurs(request: Request, exc: StarletteHTTPException):
    """Les pages /app affichent une page d'erreur lisible ; l'API garde ses réponses JSON."""
    if request.url.path.startswith("/app") and not request.headers.get("HX-Request"):
        resp = pages.page(request, "erreur.html", None, titre=f"Erreur {exc.status_code}", message=exc.detail)
        resp.status_code = exc.status_code
        return resp
    return await http_exception_handler(request, exc)


@app.get("/", include_in_schema=False)
def racine():
    return RedirectResponse("/app")


@app.get("/health", tags=["Supervision"])
def health() -> dict:
    """Public : indique que l'application tourne, avec les horloges (diagnostic des fuseaux horaires)."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    from sqlalchemy import text

    from app.db import get_engine

    from pathlib import Path

    fichier = Path(__file__).with_name("VERSION")
    infos = {"status": "ok", "version": fichier.read_text().strip() if fichier.exists() else "dev", "heure_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "heure_paris": datetime.now(ZoneInfo("Europe/Paris")).isoformat(timespec="seconds")}
    try:
        engine = get_engine()
        if engine is not None and engine.dialect.name == "postgresql":
            with engine.connect() as conn:
                infos["base_timezone"] = conn.execute(text("show timezone")).scalar_one()
                infos["base_now"] = conn.execute(text("select now()")).scalar_one().isoformat(timespec="seconds")
    except Exception as exc:  # noqa: BLE001  le diagnostic ne doit jamais faire tomber /health
        infos["base_erreur"] = type(exc).__name__
    return infos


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
