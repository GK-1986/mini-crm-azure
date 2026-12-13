"""Interface web : pages rendues pour un utilisateur connecté (la connexion Microsoft est simulée)."""
import pytest

from app.auth import Principal
from app.main import app
from app.web.session import WebUser, get_web_user
from tests.conftest import ADMIN


def connecte(*roles, groups=()):
    user = WebUser(Principal(object_id="u1", name="Quang Test", is_application=False,
                             roles=set(roles), groups=set(groups)), session_id="s1")
    app.dependency_overrides[get_web_user] = lambda: user


@pytest.fixture
def web(demo):
    connecte("CRM.Admin")
    yield demo
    app.dependency_overrides.pop(get_web_user, None)


def test_non_connecte_redirige_vers_login(client):
    r = client.get("/app/tickets/TCK-1?x=1", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/app/login?next=/app/tickets/TCK-1?x=1"


def test_racine_redirige_vers_app(client):
    assert client.get("/", follow_redirects=False).headers["location"] == "/app"


def test_accueil(web):
    r = web.get("/app")
    assert r.status_code == 200
    assert "Tickets ouverts (2)" in r.text
    assert "Rappels à faire (1)" in r.text
    assert "Quang Test" in r.text


def test_recherche_par_nom_et_par_numero(web):
    assert "Banque Horizon" in web.get("/app/societes", params={"q": "banque"}).text
    r = web.get("/app/societes", params={"q": "06 39 98 01 01"}, headers={"HX-Request": "true"})
    assert "Acme Industries" in r.text and "<html" not in r.text


def test_remontee_de_fiche(web):
    r = web.get("/app/fiche", params={"telephone": "+33639980101"}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"].startswith("/app/contacts/")
    page = web.get(r.headers["location"])
    assert "Marie" in page.text and "Acme Industries" in page.text and "Journal d'appels" in page.text
    assert "Agent IA Nimbus" in page.text and "Demandeur" in page.text


def test_remontee_de_fiche_inconnue(web):
    assert "Appelant inconnu" in web.get("/app/fiche", params={"telephone": "+33639989999"}).text


def test_creer_commenter_modifier_ticket(web):
    sid = web.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
    r = web.post("/app/tickets", data={"societe_id": sid, "solution": "Teams", "categorie": "Panne",
                                        "description": "Écran noir", "priorite": "P2"}, follow_redirects=False)
    assert r.status_code == 303
    url = r.headers["location"]
    assert "Écran noir" in web.get(url).text
    numero = url.rsplit("/", 1)[1]
    h = web.post(f"/app/tickets/{numero}/commentaires", data={"texte": "Rappel client", "visible_client": "1"})
    assert "Rappel client" in h.text and "<html" not in h.text
    r = web.post(f"/app/tickets/{numero}/modifier", data={"statut": "en_cours", "technicien": "Karim"})
    assert "En cours" in r.text and "Karim" in r.text


def test_creation_refusee_affiche_le_motif(web):
    sid = web.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
    r = web.post("/app/tickets", data={"societe_id": sid, "solution": "Zoom", "categorie": "Panne",
                                        "description": "x"})
    assert "Création impossible" in r.text and "Zoom" in r.text


def test_lecture_seule_sans_bouton_ni_ecriture(demo):
    connecte("CRM.Lecture")
    try:
        sid = demo.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
        assert "Créer un ticket" not in demo.get(f"/app/societes/{sid}").text
        r = demo.post("/app/tickets", data={"societe_id": sid, "solution": "Teams", "categorie": "Panne",
                                             "description": "x"})
        assert "Création impossible" in r.text
    finally:
        app.dependency_overrides.pop(get_web_user, None)


def test_page_inexistante_lisible(web):
    r = web.get("/app/tickets/TCK-2099-999999")
    assert r.status_code == 404 and "Ticket introuvable" in r.text


class FauxMsal:
    """Simule MSAL : connexion Microsoft réussie, jeton CRM-API signé par la clé de test."""

    def __init__(self, token):
        self.token = token

    def initiate_auth_code_flow(self, scopes, redirect_uri):
        assert scopes == ["api://crm-api/CRM.Access"]
        return {"auth_uri": "https://login.microsoftonline.com/fake", "state": "s", "redirect_uri": redirect_uri}

    def acquire_token_by_auth_code_flow(self, flow, params):
        return {"access_token": self.token} if params.get("code") == "ok" else {"error": "invalid_grant"}

    def get_accounts(self):
        return [{"home_account_id": "x"}]

    def acquire_token_silent(self, scopes, account):
        return {"access_token": self.token}


def test_parcours_de_connexion_complet(demo, monkeypatch):
    from app.web import session
    from tests.conftest import make_token

    monkeypatch.setattr(session, "_msal_app", lambda settings, cache=None: FauxMsal(make_token(roles=["CRM.Admin"])))
    r = demo.get("/app/login", params={"next": "/app/societes"}, follow_redirects=False)
    assert r.headers["location"] == "https://login.microsoftonline.com/fake"
    assert "crm_session" in r.cookies
    r = demo.get("/app/auth/callback", params={"code": "ok", "state": "s"}, follow_redirects=False)
    assert r.headers["location"] == "/app/societes"
    page = demo.get("/app/societes")
    assert page.status_code == 200 and "Acme Industries" in page.text and "Alice Test" in page.text
    demo.get("/app/logout", follow_redirects=False)
    assert demo.get("/app", follow_redirects=False).status_code == 303


def test_utilisateur_sans_role_refuse(demo, monkeypatch):
    from app.web import session
    from tests.conftest import make_token

    monkeypatch.setattr(session, "_msal_app", lambda settings, cache=None: FauxMsal(make_token(roles=[])))
    demo.get("/app/login", follow_redirects=False)
    demo.get("/app/auth/callback", params={"code": "ok", "state": "s"}, follow_redirects=False)
    r = demo.get("/app")
    assert r.status_code == 403 and "Aucun rôle CRM" in r.text


def test_onglet_tickets_et_filtres(web):
    page = web.get("/app/tickets")
    assert page.status_code == 200 and "2 ticket(s)" in page.text and "Nouveau ticket" in page.text
    assert "3 ticket(s)" in web.get("/app/tickets", params={"statut": "tous"}).text
    r = web.get("/app/tickets", params={"statut": "tous", "priorite": "P2"}, headers={"HX-Request": "true"})
    assert "1 ticket(s)" in r.text and "<html" not in r.text
    assert "1 ticket(s)" in web.get("/app/tickets", params={"statut": "tous", "technicien": "karim"}).text
    sid = web.get("/api/societes", params={"nom": "horizon"}, headers=ADMIN).json()[0]["id"]
    assert "1 ticket(s)" in web.get("/app/tickets", params={"statut": "tous", "societe_id": sid}).text


def test_nouveau_ticket_sans_societe_propose_le_choix(web):
    r = web.get("/app/tickets/nouveau")
    assert "Société cliente" in r.text and "Acme Industries" in r.text


def test_onglet_utilisateurs(demo, monkeypatch):
    from app.web import session
    from tests.conftest import make_token

    monkeypatch.setattr(session, "_msal_app",
                        lambda settings, cache=None: FauxMsal(make_token(roles=["CRM.Admin"], groups=["g-1"],
                                                                         preferred_username="alice@contoso.test")))
    demo.get("/app/login", follow_redirects=False)
    demo.get("/app/auth/callback", params={"code": "ok", "state": "s"}, follow_redirects=False)
    r = demo.get("/app/utilisateurs")
    assert r.status_code == 200
    assert "alice@contoso.test" in r.text and "Admin" in r.text and "g-1" not in r.text


def test_utilisateurs_reserve_aux_admins(demo):
    connecte("CRM.Manager")
    try:
        assert demo.get("/app/utilisateurs").status_code == 403
        assert "Utilisateurs</a>" not in demo.get("/app").text
    finally:
        app.dependency_overrides.pop(get_web_user, None)


def test_ingenieur_support_traite_un_ticket(demo):
    from app import models as m
    from app.db import _session_factory, get_engine

    # Un ingénieur déjà connecté apparaît dans la liste des techniciens
    with _session_factory(get_engine())() as db:
        db.add(m.Utilisateur(object_id="ing-1", nom="Nadia (support)", roles=["CRM.Support"], groupes=[]))
        db.add(m.Utilisateur(object_id="lec-1", nom="Léo (lecture)", roles=["CRM.Lecture"], groupes=[]))
        db.commit()
    user = WebUser(Principal(object_id="ing-1", name="Nadia (support)", is_application=False,
                             roles={"CRM.Support"}), session_id="s")
    app.dependency_overrides[get_web_user] = lambda: user
    try:
        liste = demo.get("/app/tickets").text
        numero = liste.split('href="/app/tickets/TCK-')[1].split('"')[0]
        page = demo.get(f"/app/tickets/TCK-{numero}").text
        assert '<option value="Nadia (support)">' in page and "Léo (lecture)" not in page
        assert "Prendre en charge" in page
        r = demo.post(f"/app/tickets/TCK-{numero}/modifier", data={"statut": "en_cours", "technicien": "Nadia (support)"})
        assert "Assigné à Nadia (support)" in r.text
        mes = demo.get("/app/tickets", params={"technicien": "moi"}).text
        assert "1 ticket(s)" in mes
        c = demo.post(f"/app/tickets/TCK-{numero}/commentaires", data={"texte": "Diagnostic en cours"})
        assert "Diagnostic en cours" in c.text
        assert demo.get("/app/utilisateurs").status_code == 403
    finally:
        app.dependency_overrides.pop(get_web_user, None)


def test_role_support_via_api(demo):
    from tests.conftest import user
    sid = demo.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
    support = user("CRM.Support", name="Nadia")
    tid = demo.get(f"/api/societes/{sid}/tickets", headers=support).json()[0]["id"]
    r = demo.patch(f"/api/tickets/{tid}", headers=support, json={"statut": "en_attente_client", "technicien": "Nadia"})
    assert r.status_code == 200
    assert demo.post("/api/societes", headers=support, json={"nom": "x"}).status_code == 403


def test_gerer_societe_et_contacts(web):
    r = web.post("/app/societes/nouvelle", data={"nom": "Nouvelle SARL", "telephones": "01 99 00 05 00 ; Standard"},
                 follow_redirects=False)
    assert r.status_code == 303
    url = r.headers["location"]
    sid = url.rsplit("/", 1)[1]
    fiche = web.get(url).text
    assert "Nouvelle SARL" in fiche and "+33199000500" in fiche and "Ajouter un contact" in fiche
    r = web.post(f"/app/societes/{sid}/contacts/nouveau", data={
        "prenom": "Inès", "nom": "Roux", "email": "ines@nouvelle.example", "fonction": "DSI", "autorise": "1",
        "telephones": "06 39 98 05 01\n+33639980502"})
    assert "Inès Roux" in r.text and "+33639980501, +33639980502" in r.text
    # l'appelant est désormais reconnu
    assert web.get("/app/fiche", params={"telephone": "0639980502"}, follow_redirects=False).status_code == 303
    cid = r.text.split('href="/app/contacts/')[1].split('"')[0]
    r = web.post(f"/app/contacts/{cid}/modifier", data={"prenom": "Inès", "nom": "Roux-Martin", "telephones": "06 39 98 05 03"})
    assert "Roux-Martin" in r.text and "non autorisé" in r.text and "+33639980503" in r.text
    r = web.post(f"/app/societes/{sid}/modifier", data={"nom": "Nouvelle SAS", "telephones": "abc"})
    assert "Enregistrement impossible" in r.text
    assert "Nouvelle SARL" in web.get(url).text  # rien n'a changé


def test_support_ne_gere_pas_les_contacts(demo):
    connecte("CRM.Support")
    try:
        sid = demo.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
        assert "Ajouter un contact" not in demo.get(f"/app/societes/{sid}").text
        assert demo.get(f"/app/societes/{sid}/contacts/nouveau").status_code == 403
    finally:
        app.dependency_overrides.pop(get_web_user, None)


def test_reaffecter_et_desassigner(web):
    web.post("/app/utilisateurs/ingenieurs", data={"nom": "Sam Ingé"})
    assert "pas encore connecté" in web.get("/app/utilisateurs").text
    page = web.get("/app/tickets/TCK-2026-000001")
    numero = "TCK-2026-000001"
    if page.status_code != 200:  # numéro dépendant de l'année de création
        numero = web.get("/app/tickets").text.split('href="/app/tickets/TCK-')[1].split('"')[0]
        numero = f"TCK-{numero}"
        page = web.get(f"/app/tickets/{numero}")
    assert '<option value="Sam Ingé"' in page.text and "Non assigné" in page.text
    r = web.post(f"/app/tickets/{numero}/modifier", data={"statut": "en_cours", "technicien": "Sam Ingé"})
    assert "Assigné à Sam Ingé" in r.text
    r = web.post(f"/app/tickets/{numero}/modifier",
                 data={"statut": "en_cours", "technicien": "__autre__", "technicien_autre": "Prestataire X"})
    assert "Assigné à Prestataire X" in r.text
    r = web.post(f"/app/tickets/{numero}/modifier", data={"statut": "en_cours", "technicien": ""})
    assert "Ticket désassigné" in r.text and "Technicien : non assigné" in r.text
    uid = web.get("/app/utilisateurs").text.split('/app/utilisateurs/manuel-')[1].split("/")[0]
    web.post(f"/app/utilisateurs/manuel-{uid}/retirer")
    assert "Sam Ingé" not in web.get("/app/utilisateurs").text


def test_ajouter_et_modifier_un_contrat(web):
    sid = web.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
    fiche = web.get(f"/app/societes/{sid}").text
    assert "Ajouter un contrat" in fiche and "Modifier le contrat" in fiche
    form = web.get(f"/app/societes/{sid}/contrats/nouveau").text
    assert 'value="Contact Center"' in form
    r = web.post(f"/app/societes/{sid}/contrats/nouveau", data={
        "reference": "CT-NEW", "niveau_service": "Silver", "statut": "actif", "solutions": ["Zoom"],
        "nouveaux_produits": "Ringover, Genesys", "delai_p1_heures": "3", "delai_p2_heures": "6",
        "delai_p3_heures": "12", "delai_p4_heures": "48", "date_debut": "2027-01-01", "date_fin": "2027-12-31"})
    assert "CT-NEW" in r.text and "Zoom, Ringover, Genesys" in r.text and "P1 3 h" in r.text
    assert "31/12/2027" in r.text or "01/01/2028" in r.text
    cid = r.text.split('href="/app/contrats/')[-1].split("/")[0]
    form = web.get(f"/app/contrats/{cid}/modifier").text
    assert 'value="Genesys" checked' in form and 'value="2027-01-01"' in form
    r = web.post(f"/app/contrats/{cid}/modifier", data={
        "reference": "CT-NEW", "niveau_service": "Gold", "statut": "suspendu", "solutions": ["Teams"],
        "delai_p1_heures": "2", "delai_p2_heures": "4", "delai_p3_heures": "8", "delai_p4_heures": "24"})
    assert "Gold" in r.text and "suspendu" in r.text and "P1 2 h" in r.text
    r = web.post(f"/app/contrats/{cid}/modifier", data={
        "reference": "CT-NEW", "niveau_service": "Gold", "statut": "actif",
        "delai_p1_heures": "2", "delai_p2_heures": "4", "delai_p3_heures": "8", "delai_p4_heures": "24"})
    assert "Cochez au moins un produit" in r.text


def test_support_ne_modifie_pas_les_contrats(demo):
    connecte("CRM.Support")
    try:
        sid = demo.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
        assert "Ajouter un contrat" not in demo.get(f"/app/societes/{sid}").text
        assert demo.get(f"/app/societes/{sid}/contrats/nouveau").status_code == 403
    finally:
        app.dependency_overrides.pop(get_web_user, None)



def test_fiche_contact_journal_et_contacts_lies(web):
    sid = web.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
    contacts = web.get(f"/api/societes/{sid}", headers=ADMIN).json()["contacts"]
    marie = next(c for c in contacts if c["prenom"] == "Marie")
    paul = next(c for c in contacts if c["prenom"] == "Paul")
    r = web.post("/app/tickets", data={"societe_id": sid, "contact_id": marie["id"], "solution": "Teams",
                                       "categorie": "Panne", "description": "Écran noir", "impact": "eleve",
                                       "urgence": "eleve"})
    assert "P1" in r.text and "Élevé" in r.text
    numero = r.url.path.rsplit("/", 1)[1]
    assert f"/app/contacts/{paul['id']}" not in r.text.split("Contacts liés")[1].split("</p>")[0]
    r = web.post(f"/app/tickets/{numero}/journal", data={"type": "resume_appel", "contact_id": paul["id"],
                                                         "texte": "Paul demande un point", "visible_client": "1"})
    assert "Paul demande un point" in r.text and "Résumé d&#39;appel" in r.text
    assert f'href="/app/contacts/{paul["id"]}"' in r.text.split("Contacts liés")[1].split("</p>")[0]
    r = web.post(f"/app/tickets/{numero}/journal", data={"type": "note_interne", "texte": "Note secrète",
                                                         "visible_client": "1"})
    assert web.get(f"/api/tickets/{numero}", headers=ADMIN).json()["historique"][-1]["visible_client"] is False
    r = web.post(f"/app/tickets/{numero}/contacts/{paul['id']}/retirer")
    assert "aucun" in r.text.split("Contacts liés")[1].split("</p>")[0]
    r = web.post(f"/app/tickets/{numero}/contacts", data={"contact_id": paul["id"]})
    assert f'href="/app/contacts/{paul["id"]}"' in r.text.split("Contacts liés")[1].split("</p>")[0]
    page = web.get(f"/app/contacts/{paul['id']}").text
    assert numero in page and "Contact lié" in page and "Paul demande un point" in page
    r = web.post(f"/app/contacts/{marie['id']}/appels", data={"resume": "Rappel de Marie", "minutes": "2,5",
                                                              "ticket": numero})
    assert "Rappel de Marie" in r.text and "2 min 30 s" in r.text
    assert "Rappel de Marie" in web.get(f"/app/tickets/{numero}").text
    r = web.post(f"/app/contacts/{marie['id']}/appels", data={"resume": "Hors ticket", "ticket": "__aucun__"})
    assert "Hors ticket" in r.text


def test_filtres_avances_des_tickets(web):
    from datetime import datetime, timedelta
    sid = web.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
    contacts = web.get(f"/api/societes/{sid}", headers=ADMIN).json()["contacts"]
    marie = next(c for c in contacts if c["prenom"] == "Marie")
    paul = next(c for c in contacts if c["prenom"] == "Paul")
    page = web.get("/app/tickets").text
    assert "Marie" in page and "Créé du" in page and "Échéance SLA" in page
    tous = {"statut": "tous"}
    assert "2 ticket(s)" in web.get("/app/tickets", params={**tous, "contact_id": marie["id"]}).text
    assert "0 ticket(s)" in web.get("/app/tickets", params={**tous, "contact_id": paul["id"]}).text
    assert "1 ticket(s)" in web.get("/app/tickets", params={**tous, "solution": "Webex"}).text
    assert "1 ticket(s)" in web.get("/app/tickets", params={**tous, "categorie": "Question"}).text
    assert "1 ticket(s)" in web.get("/app/tickets", params={**tous, "q": "son"}).text
    demain = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d")
    assert "0 ticket(s)" in web.get("/app/tickets", params={**tous, "cree_du": demain}).text
    assert "3 ticket(s)" in web.get("/app/tickets", params={**tous, "cree_au": demain}).text
    # le P4 d'Acme (créé il y a 30 h, 24 h de délai) est en retard ; le P2 (créé il y a 3 h, 4 h) arrive à échéance
    assert "1 ticket(s)" in web.get("/app/tickets", params={"echeance": "retard"}).text
    assert "1 ticket(s)" in web.get("/app/tickets", params={"echeance": "4h"}).text
    assert "0 ticket(s)" in web.get("/app/tickets", params={"technicien": "aucun"}).text
    r = web.get("/app/tickets", params={**tous, "tri": "priorite"}, headers={"HX-Request": "true"}).text
    assert r.index("P2") < r.index("P3") < r.index("P4")


# ---------- Écran de reprise d'appel (Conversation Context Nimbus) ----------

def _ticket_ia(web):
    """Simule l'appel traité par le Virtual User : ticket P1 créé puis appel enregistré, avant le transfert."""
    from tests.conftest import MCP
    sid = web.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
    t = web.post("/api/tickets", headers=MCP, json={
        "societe_id": sid, "telephone_appelant": "+33639980101", "solution": "Teams", "categorie": "Panne",
        "description": "Plus aucun appel entrant sur Teams depuis 9 h, tout le site.", "priorite": "P1", "canal": "ia",
    }).json()
    web.post("/api/interactions", headers=MCP, json={
        "societe_id": sid, "ticket_id": t["id"], "numero": "+33639980101", "motif": "Création de ticket",
        "resume": "Teams coupé pour 40 utilisateurs, ticket P1 créé, transfert accepté.",
    })
    return sid, t["numero"]


def test_reprise_appel_avec_ticket(web):
    sid, numero = _ticket_ia(web)
    page = web.get("/app/appel", params={"societe": sid, "ticket": numero}).text
    assert "Reprise d'appel" in page and "Marie" in page and "Acme Industries" in page
    assert "CT-2026-001" in page and numero in page and "P1" in page
    assert "Teams coupé pour 40 utilisateurs" in page and "Création de ticket" in page


def test_reprise_appel_ticket_seul_retrouve_la_societe(web):
    _, numero = _ticket_ia(web)
    page = web.get("/app/appel", params={"societe": "", "ticket": numero}).text
    assert "Acme Industries" in page and numero in page


def test_reprise_appel_sans_ticket(web):
    sid, _ = _ticket_ia(web)
    page = web.get("/app/appel", params={"societe": sid, "ticket": ""}).text
    assert "Pas de ticket pour cet appel" in page and "Teams coupé" in page


def test_reprise_appel_parametres_vides_ou_non_remplaces(web):
    r = web.get("/app/appel", params={"societe": "", "ticket": ""}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/app/societes"
    r = web.get("/app/appel", params={"societe": "$(CustomContextParameters.NXO_SocieteId)",
                                      "ticket": "$(CustomContextParameters.NXO_NumeroTicket)"},
                follow_redirects=False)
    assert r.status_code == 303


def test_reprise_appel_ticket_inconnu(web):
    sid = web.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
    page = web.get("/app/appel", params={"societe": sid, "ticket": "TCK-2026-999999"}).text
    assert "Ticket TCK-2026-999999 introuvable" in page


def test_types_du_journal_update_nxo_et_update_client(web):
    sid = web.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
    numero = web.get(f"/api/societes/{sid}/tickets", headers=ADMIN).json()[0]["numero"]
    page = web.get(f"/app/tickets/{numero}").text
    assert ">Update NXO<" in page and ">Update client<" in page and "Mise à jour client" not in page
    web.post(f"/app/tickets/{numero}/journal", data={"type": "update_client", "texte": "Info du client"})
    assert "Update client" in web.get(f"/app/tickets/{numero}").text


def test_historique_du_ticket_plus_recent_en_premier(web):
    sid = web.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
    numero = web.get(f"/api/societes/{sid}/tickets", headers=ADMIN).json()[0]["numero"]
    web.post(f"/app/tickets/{numero}/journal", data={"type": "update_client", "texte": "Premier ajout"})
    web.post(f"/app/tickets/{numero}/journal", data={"type": "update_client", "texte": "Second ajout"})
    page = web.get(f"/app/tickets/{numero}").text
    assert page.index("Second ajout") < page.index("Premier ajout")


def test_couleur_par_type_dans_le_journal(web):
    sid = web.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
    numero = web.get(f"/api/societes/{sid}/tickets", headers=ADMIN).json()[0]["numero"]
    for type_ in ("mise_a_jour_client", "update_client", "resume_appel", "note_interne"):
        web.post(f"/app/tickets/{numero}/journal", data={"type": type_, "texte": f"Entrée {type_}"})
    page = web.get(f"/app/tickets/{numero}").text
    for type_ in ("mise_a_jour_client", "update_client", "resume_appel", "note_interne"):
        assert f'badge j-{type_}' in page and f'class="e-{type_}' in page
