import time

from tests.conftest import OTHER_KEY, bearer, make_token


def test_health_is_public(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_missing_token_is_rejected(client):
    assert client.get("/api/me").status_code == 401


def test_valid_user_token(client):
    r = client.get("/api/me", headers=bearer(make_token()))
    assert r.status_code == 200
    assert r.json()["type"] == "utilisateur"
    assert r.json()["roles"] == ["CRM.Commercial"]


def test_app_id_uri_audience_accepted(client):
    assert client.get("/api/me", headers=bearer(make_token(aud="api://crm-api"))).status_code == 200


def test_wrong_signature_rejected(client):
    assert client.get("/api/me", headers=bearer(make_token(key=OTHER_KEY))).status_code == 401


def test_expired_token_rejected(client):
    past = int(time.time()) - 7200
    assert client.get("/api/me", headers=bearer(make_token(iat=past, nbf=past, exp=past + 60))).status_code == 401


def test_wrong_audience_rejected(client):
    assert client.get("/api/me", headers=bearer(make_token(aud="api://autre"))).status_code == 401


def test_wrong_tenant_rejected(client):
    other = "33333333-3333-3333-3333-333333333333"
    token = make_token(tid=other, iss=f"https://login.microsoftonline.com/{other}/v2.0")
    assert client.get("/api/me", headers=bearer(token)).status_code == 401


def test_user_without_scope_forbidden(client):
    assert client.get("/api/me", headers=bearer(make_token(scp="User.Read", idtyp="user"))).status_code == 403


def test_app_token_keeps_only_app_roles(client):
    token = make_token(scp=None, idtyp="app", roles=["CRM.ScreenPop.Read", "CRM.Admin"], name=None, azp="screenpop")
    r = client.get("/api/me", headers=bearer(token))
    assert r.status_code == 200
    assert r.json()["type"] == "application"
    assert r.json()["roles"] == ["CRM.ScreenPop.Read"]


def test_ping_requires_a_crm_role(client):
    assert client.get("/api/ping", headers=bearer(make_token(roles=[]))).status_code == 403
    assert client.get("/api/ping", headers=bearer(make_token())).status_code == 200


def test_db_health_admin_only(client):
    assert client.get("/api/admin/health/db", headers=bearer(make_token())).status_code == 403
    r = client.get("/api/admin/health/db", headers=bearer(make_token(roles=["CRM.Admin"])))
    assert r.status_code == 200
    assert r.json()["database"].startswith("SQLite")
