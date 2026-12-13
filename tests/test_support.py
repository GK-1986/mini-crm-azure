"""Scénario de démo : un client appelle pour créer ou suivre un ticket."""
from tests.conftest import ADMIN, CALLLOGGER, EQUIPE_A, MCP, SCREENPOP, user

MARIE = "06 39 98 01 01"  # contact autorisé d'Acme, saisi au format national
PAUL = "+33639980102"  # contact non autorisé d'Acme


def acme_id(c):
    return c.get("/api/societes?nom=acme", headers=MCP).json()[0]["id"]


def test_recherche_par_telephone_contact(demo):
    r = demo.get("/api/societes/recherche", params={"telephone": MARIE}, headers=SCREENPOP)
    assert r.status_code == 200
    body = r.json()
    assert body["trouve"] is True
    assert body["numero"] == "+33639980101"
    assert body["societe"]["nom"] == "Acme Industries"
    assert body["contact"]["prenom"] == "Marie"
    assert body["contact_autorise"] is True
    assert body["contrat_actif"]["niveau_service"] == "Gold"
    assert {t["statut"] for t in body["tickets_ouverts"]} == {"en_cours", "en_attente_client"}


def test_recherche_par_numero_de_societe(demo):
    body = demo.get("/api/societes/recherche", params={"telephone": "+33199000200"}, headers=SCREENPOP).json()
    assert body["societe"]["nom"] == "Banque Horizon"
    assert body["contact"] is None


def test_recherche_numero_inconnu(demo):
    body = demo.get("/api/societes/recherche", params={"telephone": "+33639989999"}, headers=SCREENPOP).json()
    assert body == {"numero": "+33639989999", "trouve": False, "societe": None, "contact": None,
                    "contact_autorise": None, "contrat_actif": None, "tickets_ouverts": []}


def test_recherche_numero_illisible(demo):
    assert demo.get("/api/societes/recherche", params={"telephone": "abc"}, headers=SCREENPOP).status_code == 422


def test_recherche_par_nom(demo):
    r = demo.get("/api/societes", params={"nom": "BANQUE"}, headers=MCP)
    assert [s["nom"] for s in r.json()] == ["Banque Horizon"]


def test_lecture_contrat(demo):
    contrats = demo.get(f"/api/societes/{acme_id(demo)}/contrats", headers=MCP).json()
    assert contrats[0]["solutions"] == ["Teams", "Contact Center"]
    assert contrats[0]["delai_p1_heures"] == 2


def test_creation_ticket_par_ia(demo):
    r = demo.post("/api/tickets", headers=MCP, json={
        "societe_id": acme_id(demo), "telephone_appelant": MARIE, "solution": "Teams",
        "categorie": "Panne", "description": "Plus aucun appel entrant.", "priorite": "P1",
    })
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["numero"].startswith("TCK-") and t["numero"].endswith(f"{t['id']:06d}")
    assert t["canal"] == "ia"
    assert t["statut"] == "nouveau"
    assert t["contact"]["prenom"] == "Marie"
    # Contrat Gold : P1 = 2 heures
    from datetime import datetime
    delta = datetime.fromisoformat(t["echeance"]) - datetime.fromisoformat(t["cree_le"])
    assert delta.total_seconds() == 2 * 3600
    assert t["historique"][0]["auteur"] == "Assistant IA Luware"
    # relecture par numéro lisible
    assert demo.get(f"/api/tickets/{t['numero']}", headers=SCREENPOP).json()["id"] == t["id"]


def test_creation_refusee_contact_non_autorise(demo):
    r = demo.post("/api/tickets", headers=MCP, json={
        "societe_id": acme_id(demo), "telephone_appelant": PAUL, "solution": "Teams",
        "categorie": "Panne", "description": "x",
    })
    assert r.status_code == 403
    assert "Paul Martin" in r.json()["detail"]


def test_creation_refusee_solution_hors_contrat(demo):
    r = demo.post("/api/tickets", headers=MCP, json={
        "societe_id": acme_id(demo), "solution": "Zoom", "categorie": "Panne", "description": "x",
    })
    assert r.status_code == 422
    assert "Zoom" in r.json()["detail"]


def test_screenpop_ne_peut_pas_creer(demo):
    r = demo.post("/api/tickets", headers=SCREENPOP, json={
        "societe_id": acme_id(demo), "solution": "Teams", "categorie": "Panne", "description": "x",
    })
    assert r.status_code == 403


def test_tickets_ouverts_et_vue_client(demo):
    ouverts = demo.get(f"/api/societes/{acme_id(demo)}/tickets", params={"ouverts": True}, headers=MCP).json()
    assert len(ouverts) == 2
    teams = next(t for t in ouverts if t["solution"] == "Teams")
    complet = demo.get(f"/api/tickets/{teams['id']}", headers=MCP).json()
    client = demo.get(f"/api/tickets/{teams['id']}", params={"vue_client": True}, headers=MCP).json()
    assert len(client["historique"]) == len(complet["historique"]) - 1
    assert all(e["visible_client"] for e in client["historique"])


def test_commentaire_et_changement_de_statut(demo):
    tid = demo.get(f"/api/societes/{acme_id(demo)}/tickets", params={"ouverts": True}, headers=MCP).json()[0]["id"]
    r = demo.post(f"/api/tickets/{tid}/commentaires", headers=MCP, json={"texte": "Le client a rappelé."})
    assert r.status_code == 201
    assert r.json()["historique"][-1]["texte"] == "Le client a rappelé."
    r = demo.patch(f"/api/tickets/{tid}", headers=user("CRM.Admin", name="Karim"),
                   json={"statut": "resolu", "commentaire": "Pilote mis à jour."})
    dernier = r.json()["historique"][-1]
    assert dernier["type"] == "changement_statut"
    assert dernier["auteur"] == "Karim"
    assert "→ Résolu" in dernier["texte"]


def test_journal_appel_par_numero(demo):
    r = demo.post("/api/interactions", headers=CALLLOGGER, json={
        "numero": MARIE, "sens": "entrant", "debut": "2026-12-11T09:00:00+01:00", "duree_secondes": 240,
        "motif": "Suivi de ticket", "resume": "La cliente demande l'avancement.", "transcription": "Bonjour…",
        "nimbus_session_id": "abc-123",
    })
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["numero"] == "+33639980101"
    assert body["contact_id"] is not None
    assert body["auteur"] == "CRM-CallLogger"


def test_demande_de_rappel(demo):
    sid = acme_id(demo)
    r = demo.post("/api/interactions", headers=MCP, json={
        "societe_id": sid, "canal": "telephone", "motif": "Rappel demandé",
        "date_rappel": "2026-12-12T10:00:00+01:00",
    })
    assert r.status_code == 201
    a_faire = demo.get(f"/api/societes/{sid}/interactions", params={"rappels_a_faire": True}, headers=MCP).json()
    assert [i["motif"] for i in a_faire] == ["Rappel demandé"]
    assert demo.post(f"/api/interactions/{r.json()['id']}/rappel-fait", headers=MCP).status_code == 200


def test_callogger_ne_peut_pas_ecrire_de_ticket(demo):
    tid = demo.get(f"/api/societes/{acme_id(demo)}/tickets", headers=MCP).json()[0]["id"]
    assert demo.post(f"/api/tickets/{tid}/commentaires", headers=CALLLOGGER, json={"texte": "x"}).status_code == 403


def test_cloisonnement_par_equipe(client):
    client.post("/api/societes", headers=ADMIN, json={"nom": "Client équipe A", "equipe": EQUIPE_A})
    client.post("/api/societes", headers=ADMIN, json={"nom": "Client équipe B", "equipe": "bbbb"})
    vus = client.get("/api/societes", headers=user("CRM.Lecture", groups=[EQUIPE_A])).json()
    assert [s["nom"] for s in vus] == ["Client équipe A"]
    b = client.get("/api/societes", params={"nom": "équipe B"}, headers=ADMIN).json()[0]["id"]
    assert client.get(f"/api/societes/{b}", headers=user("CRM.Lecture", groups=[EQUIPE_A])).status_code == 404


def test_referentiel_reserve_aux_gestionnaires(client):
    body = {"nom": "Nouvelle", "telephones": [{"numero": "01 99 00 04 00"}]}
    assert client.post("/api/societes", headers=MCP, json=body).status_code == 403
    r = client.post("/api/societes", headers=user("CRM.Manager"), json=body)
    assert r.status_code == 201
    assert r.json()["telephones"][0]["numero"] == "+33199000400"


def test_donnees_demo_pas_deux_fois(demo):
    assert demo.post("/api/admin/donnees-demo", headers=ADMIN).status_code == 409
    assert demo.post("/api/admin/donnees-demo", params={"reinitialiser": True}, headers=ADMIN).status_code == 200


def test_serveur_mcp_affiche_comme_assistant_ia(demo):
    from tests.conftest import bearer, make_token
    mcp = bearer(make_token(scp=None, idtyp="app", roles=["CRM.Ticket.ReadWrite"], name=None, azp="39a78249-x"))
    tid = demo.get(f"/api/societes/{acme_id(demo)}/tickets", headers=MCP).json()[0]["id"]
    r = demo.post(f"/api/tickets/{tid}/commentaires", headers=mcp, json={"texte": "x"})
    assert r.json()["historique"][-1]["auteur"] == "Assistant IA Luware"


def test_application_inconnue_affichee_par_son_id(demo):
    from tests.conftest import bearer, make_token
    inconnue = bearer(make_token(scp=None, idtyp="app", roles=["CRM.CallLog.ReadWrite"], name=None, azp="39a78249-x"))
    tid = demo.get(f"/api/societes/{acme_id(demo)}/tickets", headers=MCP).json()[0]["id"]
    r = demo.post(f"/api/tickets/{tid}/journal", headers=inconnue, json={"type": "update_client", "texte": "x"})
    assert r.json()["historique"][-1]["auteur"] == "Application 39a78249-x"


def test_modifier_contact_et_societe(demo):
    sid = acme_id(demo)
    gest = user("CRM.Manager")
    c = demo.post(f"/api/societes/{sid}/contacts", headers=gest,
                  json={"prenom": "Zoé", "nom": "Petit", "telephones": ["06 39 98 01 09"]}).json()
    r = demo.patch(f"/api/contacts/{c['id']}", headers=gest,
                   json={"fonction": "DAF", "autorise": False, "telephones": ["+33 6 39 98 01 08", "01 99 00 01 09"]})
    assert r.status_code == 200
    assert r.json()["fonction"] == "DAF" and r.json()["autorise"] is False
    assert [t["numero"] for t in r.json()["telephones"]] == ["+33639980108", "+33199000109"]
    found = demo.get("/api/societes/recherche", params={"telephone": "0639980108"}, headers=MCP).json()
    assert found["contact"]["prenom"] == "Zoé"
    r = demo.patch(f"/api/societes/{sid}", headers=gest,
                   json={"nom": "Acme Industries SA", "telephones": [{"numero": "01 99 00 01 01", "libelle": "Support"}]})
    assert r.json()["nom"] == "Acme Industries SA"
    assert r.json()["telephones"] == [{"numero": "+33199000101", "libelle": "Support"}]
    assert demo.patch(f"/api/contacts/{c['id']}", headers=MCP, json={"nom": "x"}).status_code == 403


def test_modifier_contrat_et_catalogue_produits(demo):
    assert {"Teams", "Zoom", "Webex", "Alcatel", "Contact Center"} <= {
        p["nom"] for p in demo.get("/api/produits", headers=MCP).json()}
    assert demo.post("/api/produits", json={"nom": "Genesys"}, headers=MCP).status_code == 403
    assert demo.post("/api/produits", json={"nom": "Genesys"}, headers=ADMIN).status_code == 201
    assert demo.post("/api/produits", json={"nom": "genesys"}, headers=ADMIN).json()["nom"] == "Genesys"
    sid = demo.get("/api/societes", params={"nom": "acme"}, headers=ADMIN).json()[0]["id"]
    ct = demo.get(f"/api/societes/{sid}/contrats", headers=ADMIN).json()[0]
    r = demo.patch(f"/api/contrats/{ct['id']}", json={"solutions": ["Teams", "Inconnu"]}, headers=ADMIN)
    assert r.status_code == 422
    r = demo.patch(f"/api/contrats/{ct['id']}", json={"solutions": ["Teams", "Genesys"], "delai_p1_heures": 2},
                   headers=ADMIN)
    assert r.status_code == 200
    assert r.json()["solutions"] == ["Teams", "Genesys"] and r.json()["delai_p1_heures"] == 2
    assert r.json()["niveau_service"] == ct["niveau_service"]
    assert demo.patch(f"/api/contrats/{ct['id']}", json={"statut": "suspendu"}, headers=MCP).status_code == 403


def _acme(demo):
    soc = demo.get("/api/societes/recherche", params={"telephone": "+33639980101"}, headers=ADMIN).json()
    contacts = demo.get(f"/api/societes/{soc['societe']['id']}", headers=ADMIN).json()["contacts"]
    marie = next(c for c in contacts if c["prenom"] == "Marie")
    paul = next(c for c in contacts if c["prenom"] == "Paul")
    return soc["societe"]["id"], marie, paul


def test_ticket_contacts_lies_et_impact_urgence(demo):
    sid, marie, paul = _acme(demo)
    r = demo.post("/api/tickets", headers=MCP, json={
        "societe_id": sid, "contact_id": marie["id"], "solution": "Teams", "categorie": "Panne",
        "description": "Plus de son", "impact": "eleve", "urgence": "moyen", "contacts_lies": [paul["id"]]})
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["priorite"] == "P2" and t["contact"]["id"] == marie["id"]
    assert [c["id"] for c in t["contacts_lies"]] == [paul["id"]]
    t = demo.patch(f"/api/tickets/{t['numero']}", json={"urgence": "eleve"}, headers=MCP).json()
    assert t["priorite"] == "P1"
    autre = demo.get("/api/societes", params={"nom": "a"}, headers=ADMIN).json()
    etranger = next(s for s in autre if s["id"] != sid)
    contacts = demo.get(f"/api/societes/{etranger['id']}", headers=ADMIN).json()["contacts"]
    if contacts:
        r = demo.post(f"/api/tickets/{t['numero']}/contacts", json={"contact_id": contacts[0]["id"]}, headers=MCP)
        assert r.status_code == 422
    t = demo.delete(f"/api/tickets/{t['numero']}/contacts/{paul['id']}", headers=MCP).json()
    assert t["contacts_lies"] == []


def test_journal_resume_appel_par_un_autre_contact(demo):
    sid, marie, paul = _acme(demo)
    numero = demo.post("/api/tickets", headers=MCP, json={
        "societe_id": sid, "contact_id": marie["id"], "solution": "Teams", "categorie": "Panne",
        "description": "x"}).json()["numero"]
    # Paul (même société, non autorisé à créer) appelle pour demander un point : Nimbus envoie le résumé
    r = demo.post(f"/api/tickets/{numero}/journal", headers=CALLLOGGER, json={
        "type": "resume_appel", "texte": "Paul demande où en est le ticket",
        "appel": {"numero": "+33639980102", "duree_secondes": 95, "agent": "Agent Nimbus"}})
    assert r.status_code == 201, r.text
    t = r.json()
    assert paul["id"] in [c["id"] for c in t["contacts_lies"]]
    entree = t["historique"][-1]
    assert entree["type"] == "resume_appel" and entree["contact_nom"] == "Paul " + paul["nom"]
    assert entree["visible_client"] and entree["interaction_id"]
    note = demo.post(f"/api/tickets/{numero}/journal", headers=MCP,
                     json={"type": "note_interne", "texte": "Vérifier la licence"}).json()["historique"][-1]
    assert note["visible_client"] is False
    assert "Vérifier la licence" not in str(demo.get(f"/api/tickets/{numero}?vue_client=true", headers=MCP).json())
    fiche = demo.get(f"/api/contacts/{paul['id']}", headers=SCREENPOP).json()
    assert fiche["tickets"][0]["numero"] == numero and fiche["tickets"][0]["role"] == "lie"
    assert fiche["appels"][0]["duree_secondes"] == 95 and fiche["appels"][0]["agent"] == "Agent Nimbus"
    assert fiche["journal"][0]["type"] == "resume_appel"
    assert demo.get("/api/contacts/recherche", params={"telephone": "06 39 98 01 02"},
                    headers=SCREENPOP).json()["contact"]["id"] == paul["id"]
    other = demo.post(f"/api/tickets/{numero}/journal", headers=SCREENPOP, json={"texte": "x"})
    assert other.status_code == 403


def test_appel_sans_ticket_va_au_dernier_ticket_ouvert(demo):
    sid, marie, paul = _acme(demo)
    numero = demo.post("/api/tickets", headers=MCP, json={
        "societe_id": sid, "contact_id": marie["id"], "solution": "Teams", "categorie": "Panne",
        "description": "récent"}).json()["numero"]
    r = demo.post("/api/appels", headers=CALLLOGGER, json={
        "numero": "+33639980101", "resume": "Marie rappelle, toujours pas de son", "duree_secondes": 60})
    assert r.status_code == 201, r.text
    assert r.json()["ticket_numero"] == numero and r.json()["contact"]["id"] == marie["id"]
    assert demo.get(f"/api/tickets/{numero}", headers=MCP).json()["historique"][-1]["texte"].startswith("Marie rappelle")
    # Paul n'a aucun ticket : l'appel va seulement dans son journal d'appels
    r = demo.post("/api/appels", headers=CALLLOGGER, json={"numero": "+33639980102", "resume": "Question"})
    assert r.status_code == 201 and r.json()["ticket_numero"] is None
    assert demo.get(f"/api/contacts/{paul['id']}", headers=MCP).json()["appels"][0]["resume"] == "Question"
    assert demo.post("/api/appels", headers=CALLLOGGER,
                     json={"numero": "+33639989999", "resume": "x"}).status_code == 422


def test_appel_du_serveur_mcp_garde_son_motif(demo):
    """Le serveur MCP journalise le résumé sur le ticket créé ou consulté, avec son motif."""
    sid, marie, _ = _acme(demo)
    numero = demo.post("/api/tickets", headers=MCP, json={
        "societe_id": sid, "contact_id": marie["id"], "solution": "Teams", "categorie": "Panne",
        "description": "Teams coupé pour tout le site"}).json()["numero"]
    r = demo.post("/api/appels", headers=MCP, json={
        "ticket": numero, "numero": "+33639980101", "motif": "Création de ticket", "sens": "entrant",
        "resume": "Ticket P1 créé par l'IA, transfert accepté.", "duree_secondes": 180})
    assert r.status_code == 201, r.text
    assert r.json()["interaction"]["motif"] == "Création de ticket" and r.json()["ticket_numero"] == numero
    dernier = demo.get(f"/api/tickets/{numero}", headers=MCP).json()["historique"][-1]
    assert dernier["type"] == "resume_appel" and dernier["texte"].startswith("Ticket P1 créé par l'IA")


def test_journal_update_client_par_le_serveur_mcp(demo):
    """« Update client » : information complémentaire dictée par le client au Virtual User."""
    sid, marie, _ = _acme(demo)
    numero = demo.post("/api/tickets", headers=MCP, json={
        "societe_id": sid, "contact_id": marie["id"], "solution": "Teams", "categorie": "Panne",
        "description": "Pas de son dans Teams"}).json()["numero"]
    r = demo.post(f"/api/tickets/{numero}/journal", headers=MCP,
                  json={"type": "update_client", "texte": "Le site de Lyon est aussi touché.", "telephone": "+33639980101"})
    assert r.status_code == 201, r.text
    e = r.json()["historique"][-1]
    assert e["type"] == "update_client" and e["visible_client"] is True and e["texte"].startswith("Le site de Lyon")
    vue_client = demo.get(f"/api/tickets/{numero}", params={"vue_client": True}, headers=MCP).json()
    assert any(x["type"] == "update_client" for x in vue_client["historique"])
