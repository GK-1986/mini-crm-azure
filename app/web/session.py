"""Connexion des utilisateurs à l'interface web via Microsoft Entra ID (MSAL, flux authorization code + PKCE)."""
import secrets
from datetime import timedelta, timezone
from dataclasses import dataclass

import msal
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.auth import Principal, principal_from_token
from app.config import Settings, get_settings
from app.db import get_db

COOKIE = "crm_session"


class LoginRequired(Exception):
    """Levée quand l'utilisateur doit (re)passer par la page de connexion Microsoft."""


@dataclass
class WebUser:
    principal: Principal
    session_id: str


def _msal_app(settings: Settings, cache: msal.SerializableTokenCache | None = None):
    return msal.ConfidentialClientApplication(
        settings.web_client_id,
        authority=f"https://login.microsoftonline.com/{settings.azure_tenant_id}",
        client_credential=settings.web_client_secret,
        token_cache=cache,
    )


def redirect_uri(request: Request, settings: Settings) -> str:
    base = settings.public_base_url.rstrip("/") or str(request.base_url).rstrip("/")
    return f"{base}/app/auth/callback"


def load_session(db: Session, request: Request) -> m.WebSession | None:
    sid = request.cookies.get(COOKIE)
    return db.get(m.WebSession, sid) if sid else None


def start_login(db: Session, request: Request, settings: Settings, next_url: str) -> tuple[str, str]:
    """Renvoie (URL Microsoft de connexion, identifiant de session à poser en cookie)."""
    flow = _msal_app(settings).initiate_auth_code_flow(settings.web_scopes, redirect_uri=redirect_uri(request, settings))
    ws = load_session(db, request) or m.WebSession(id=secrets.token_urlsafe(32))
    ws.data = {"flow": flow, "next": next_url}
    db.merge(ws)
    db.commit()
    return flow["auth_uri"], ws.id


def finish_login(db: Session, request: Request, settings: Settings) -> str:
    """Échange le code contre des jetons ; renvoie l'URL où retourner."""
    ws = load_session(db, request)
    if ws is None or "flow" not in (ws.data or {}):
        raise LoginRequired()
    cache = msal.SerializableTokenCache()
    result = _msal_app(settings, cache).acquire_token_by_auth_code_flow(ws.data["flow"], dict(request.query_params))
    if "access_token" not in result:
        raise HTTPException(401, f"Connexion refusée : {result.get('error_description') or result.get('error')}")
    principal_from_token(result["access_token"], settings)  # vérifie le jeton tout de suite
    next_url = ws.data.get("next") or "/app"
    ws.data = {"cache": cache.serialize()}
    db.commit()
    return next_url if next_url.startswith("/app") else "/app"


def logout(db: Session, request: Request) -> None:
    ws = load_session(db, request)
    if ws is not None:
        db.delete(ws)
        db.commit()


def get_web_user(request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)) -> WebUser:
    """Dépendance des pages : utilisateur connecté, jeton rafraîchi si besoin."""
    if not settings.web_enabled:
        raise HTTPException(503, "Interface web non configurée (app registration CRM-Web)")
    ws = load_session(db, request)
    if ws is None or "cache" not in (ws.data or {}):
        raise LoginRequired()
    cache = msal.SerializableTokenCache()
    cache.deserialize(ws.data["cache"])
    app = _msal_app(settings, cache)
    accounts = app.get_accounts()
    result = app.acquire_token_silent(settings.web_scopes, account=accounts[0]) if accounts else None
    if not result or "access_token" not in result:
        raise LoginRequired()
    if cache.has_state_changed:
        ws.data = {**ws.data, "cache": cache.serialize()}
        db.commit()
    principal = principal_from_token(result["access_token"], settings)
    if principal.is_application or not principal.roles:
        raise HTTPException(403, "Aucun rôle CRM ne vous est attribué. Demandez à un administrateur.")
    enregistrer_utilisateur(db, principal)
    return WebUser(principal=principal, session_id=ws.id)


def enregistrer_utilisateur(db: Session, p: Principal) -> None:
    """Mémorise l'utilisateur, ses rôles et ses équipes (au plus une écriture toutes les 5 minutes)."""
    u = db.get(m.Utilisateur, p.object_id)
    maintenant = m.maintenant()
    roles, groupes = sorted(p.roles), sorted(p.groups)
    if u is None:
        # Un ingénieur ajouté à la main par un admin est remplacé par son vrai compte à sa première connexion
        manuel = db.scalars(select(m.Utilisateur).where(m.Utilisateur.nom == p.name,
                                                         m.Utilisateur.object_id.startswith("manuel-"))).first()
        if manuel is not None:
            db.delete(manuel)
        u = m.Utilisateur(object_id=p.object_id, nom=p.name, premiere_connexion=maintenant)
        db.add(u)
    else:
        derniere = u.derniere_connexion if u.derniere_connexion.tzinfo else u.derniere_connexion.replace(tzinfo=timezone.utc)
        if (u.roles, u.groupes, u.nom) == (roles, groupes, p.name) and maintenant - derniere < timedelta(minutes=5):
            return
    u.nom, u.roles, u.groupes, u.derniere_connexion = p.name, roles, groupes, maintenant
    u.email = p.claims.get("preferred_username") or p.claims.get("upn") or u.email
    db.commit()
