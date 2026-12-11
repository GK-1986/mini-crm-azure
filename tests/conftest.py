import os
import time

# Configuration de test, posée avant tout import de l'application
TENANT = "11111111-1111-1111-1111-111111111111"
API_CLIENT_ID = "22222222-2222-2222-2222-222222222222"
os.environ.update(
    AZURE_TENANT_ID=TENANT,
    API_CLIENT_ID=API_CLIENT_ID,
    API_APP_ID_URI="api://crm-api",
    DATABASE_URL_OVERRIDE="sqlite+pysqlite:///:memory:",
    WEB_CLIENT_ID="web-client",
    WEB_CLIENT_SECRET="web-secret",
    APP_NAMES="aaaa-mcp=CRM-MCP;aaaa-screenpop=CRM-ScreenPop;aaaa-calllogger=CRM-CallLogger",
)

import jwt  # noqa: E402
import pytest  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth  # noqa: E402
from app.db import Base, get_engine  # noqa: E402
from app.main import app  # noqa: E402

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
EQUIPE_A = "aaaaaaaa-0000-0000-0000-000000000000"


def make_token(key=PRIVATE_KEY, **overrides):
    now = int(time.time())
    claims = {
        "aud": API_CLIENT_ID,
        "iss": f"https://login.microsoftonline.com/{TENANT}/v2.0",
        "tid": TENANT,
        "iat": now,
        "nbf": now,
        "exp": now + 3600,
        "oid": "user-oid",
        "name": "Alice Test",
        "scp": "CRM.Access",
        "roles": ["CRM.Commercial"],
    }
    claims.update(overrides)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm="RS256")


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def user(*roles, groups=None, name="Alice Test"):
    extra = {"groups": groups} if groups is not None else {}
    return bearer(make_token(roles=list(roles), name=name, **extra))


def application(*roles, name="CRM-MCP"):
    azp = "AAAA-" + name.removeprefix("CRM-").upper()  # ID client fictif, casse ignorée
    return bearer(make_token(scp=None, idtyp="app", roles=list(roles), name=None, azp=azp))


ADMIN = user("CRM.Admin", name="Admin Test")
MCP = application("CRM.Ticket.ReadWrite")
SCREENPOP = application("CRM.ScreenPop.Read", name="CRM-ScreenPop")
CALLLOGGER = application("CRM.CallLog.ReadWrite", name="CRM-CallLogger")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "get_signing_key", lambda token, s: PRIVATE_KEY.public_key())
    engine = get_engine()
    Base.metadata.drop_all(engine)
    with TestClient(app) as c:  # le lifespan crée les tables
        yield c


@pytest.fixture
def demo(client):
    r = client.post("/api/admin/donnees-demo", headers=ADMIN)
    assert r.status_code == 200, r.text
    return client
