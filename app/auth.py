"""Validation des jetons OAuth 2.0 émis par Microsoft Entra ID et contrôle des rôles."""
from dataclasses import dataclass, field
from functools import lru_cache

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings


class Roles:
    """Rôles d'application définis dans l'app registration CRM-API."""

    ADMIN = "CRM.Admin"
    MANAGER = "CRM.Manager"
    COMMERCIAL = "CRM.Commercial"
    LECTURE = "CRM.Lecture"
    SUPPORT = "CRM.Support"  # ingénieur support : traite les tickets
    SCREENPOP_READ = "CRM.ScreenPop.Read"
    CALLLOG_READWRITE = "CRM.CallLog.ReadWrite"
    TICKET_READWRITE = "CRM.Ticket.ReadWrite"

    USER_ROLES = {ADMIN, MANAGER, COMMERCIAL, LECTURE, SUPPORT}
    APP_ROLES = {SCREENPOP_READ, CALLLOG_READWRITE, TICKET_READWRITE}
    ALL = USER_ROLES | APP_ROLES

    # Qui peut faire quoi
    READERS = ALL
    REFERENTIAL_WRITERS = {ADMIN, MANAGER}  # sociétés, contacts, contrats
    TICKET_WRITERS = {ADMIN, MANAGER, COMMERCIAL, SUPPORT, TICKET_READWRITE}
    ASSIGNABLE = {SUPPORT, MANAGER, ADMIN}  # peuvent être techniciens d'un ticket
    INTERACTION_WRITERS = TICKET_WRITERS | {CALLLOG_READWRITE}


@dataclass
class Principal:
    """L'appelant authentifié : un utilisateur ou une application."""

    object_id: str
    name: str
    is_application: bool
    roles: set[str] = field(default_factory=set)
    scopes: set[str] = field(default_factory=set)
    groups: set[str] = field(default_factory=set)
    claims: dict = field(default_factory=dict, repr=False)

    def has_any_role(self, *roles: str) -> bool:
        return bool(self.roles & set(roles))


bearer = HTTPBearer(auto_error=False)


@lru_cache
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600)


def get_signing_key(token: str, settings: Settings):
    return _jwks_client(settings.jwks_url).get_signing_key_from_jwt(token).key


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def decode_token(token: str, settings: Settings) -> dict:
    if not settings.azure_tenant_id or not settings.audiences:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Authentification non configurée")
    try:
        key = get_signing_key(token, settings)
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=settings.audiences,
            options={"require": ["exp", "iat", "aud", "iss"]},
        )
    except jwt.PyJWTError as exc:
        raise _unauthorized(f"Jeton invalide : {exc}") from exc
    if claims.get("iss") not in settings.issuers:
        raise _unauthorized("Émetteur du jeton non reconnu")
    if claims.get("tid") != settings.azure_tenant_id:
        raise _unauthorized("Tenant non autorisé")
    return claims


def get_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("Jeton Bearer manquant")
    return principal_from_token(credentials.credentials, settings)


def principal_from_token(token: str, settings: Settings) -> Principal:
    """Valide un jeton d'accès CRM-API et en déduit l'appelant (API et interface web)."""
    claims = decode_token(token, settings)

    scopes = set(claims.get("scp", "").split()) if claims.get("scp") else set()
    # Jeton d'application (client credentials) : pas de scp, idtyp=app
    is_app = not scopes or claims.get("idtyp") == "app"
    roles = set(claims.get("roles", [])) & Roles.ALL

    if not is_app and settings.required_scope not in scopes:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Scope {settings.required_scope} requis")
    if is_app:
        # Une application ne peut porter que des rôles d'application
        roles &= Roles.APP_ROLES

    return Principal(
        object_id=claims.get("oid", ""),
        name=_display_name(claims, is_app, settings),
        is_application=is_app,
        roles=roles,
        scopes=scopes,
        groups=set(claims.get("groups", [])),
        claims=claims,
    )


def _display_name(claims: dict, is_app: bool, settings: Settings) -> str:
    if not is_app:
        return claims.get("name") or claims.get("preferred_username") or claims.get("oid", "")
    # Les jetons v2 d'application ne portent pas le nom de l'application, seulement son ID client.
    client_id = (claims.get("azp") or claims.get("appid") or "").lower()
    return settings.app_name_map.get(client_id) or claims.get("app_displayname") or client_id


def require_roles(*roles: str):
    """Dépendance FastAPI : exige au moins un des rôles donnés."""

    def checker(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.has_any_role(*roles):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Rôle requis : {', '.join(sorted(roles))}",
            )
        return principal

    return checker
