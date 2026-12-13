"""Jeu de données fictif pour la démo (numéros pris dans les plages réservées à la fiction)."""
from datetime import timedelta

from sqlalchemy.orm import Session

from app import models as m


def charger(db: Session) -> dict:
    now = m.maintenant()

    acme = m.Societe(
        nom="Acme Industries",
        telephones=[m.SocieteTelephone(numero="+33199000100", libelle="Standard")],
        contacts=[
            m.Contact(prenom="Marie", nom="Durand", email="marie.durand@acme.example", fonction="Responsable IT",
                      autorise=True, telephones=[m.ContactTelephone(numero="+33639980101")]),
            m.Contact(prenom="Paul", nom="Martin", email="paul.martin@acme.example", fonction="Stagiaire",
                      autorise=False, telephones=[m.ContactTelephone(numero="+33639980102")]),
        ],
        contrats=[
            m.Contrat(reference="CT-2026-001", solutions=["Teams", "Contact Center"], niveau_service="Gold",
                      delai_p1_heures=2, delai_p2_heures=4, delai_p3_heures=8, delai_p4_heures=24,
                      statut="actif", date_debut=now - timedelta(days=200), date_fin=now + timedelta(days=165)),
        ],
    )
    horizon = m.Societe(
        nom="Banque Horizon",
        telephones=[m.SocieteTelephone(numero="+33199000200", libelle="Accueil")],
        contacts=[
            m.Contact(prenom="Lukas", nom="Meier", email="lukas.meier@horizon.example", fonction="DSI",
                      autorise=True, telephones=[m.ContactTelephone(numero="+33639980201")]),
        ],
        contrats=[
            m.Contrat(reference="CT-2026-002", solutions=["Webex", "Alcatel"], niveau_service="Silver",
                      delai_p1_heures=4, delai_p2_heures=8, delai_p3_heures=24, delai_p4_heures=72,
                      statut="actif", date_debut=now - timedelta(days=90), date_fin=now + timedelta(days=275)),
        ],
    )
    transports = m.Societe(
        nom="Transports Rapides",
        telephones=[m.SocieteTelephone(numero="+33199000300", libelle="Standard")],
        contacts=[
            m.Contact(prenom="Sophie", nom="Bernard", email="sophie.bernard@transports.example",
                      fonction="Office manager", autorise=True, telephones=[m.ContactTelephone(numero="+33639980301")]),
        ],
        contrats=[
            m.Contrat(reference="CT-2025-014", solutions=["Zoom"], niveau_service="Bronze", delai_p1_heures=8,
                      delai_p2_heures=24, delai_p3_heures=48, delai_p4_heures=120, statut="expire",
                      date_debut=now - timedelta(days=400), date_fin=now - timedelta(days=35)),
        ],
    )
    db.add_all([acme, horizon, transports])
    db.flush()

    def ticket(societe, contact, contrat, solution, categorie, description, priorite, statut, il_y_a_heures,
               technicien, historique):
        cree = now - timedelta(hours=il_y_a_heures)
        t = m.Ticket(societe_id=societe.id, contact_id=contact.id, contrat_id=contrat.id, solution=solution,
                     categorie=categorie, description=description, priorite=priorite, statut=statut,
                     technicien=technicien, canal="humain", cree_le=cree, maj_le=now,
                     echeance=cree + timedelta(hours=contrat.delai_heures(priorite)))
        db.add(t)
        db.flush()
        t.numero = f"TCK-{cree.year}-{t.id:06d}"
        for decalage, auteur_, type_, texte, visible in historique:
            t.historique.append(m.TicketEvenement(date=cree + timedelta(hours=decalage), auteur=auteur_,
                                                  type=type_, texte=texte, visible_client=visible))
        return t

    t1 = ticket(acme, acme.contacts[0], acme.contrats[0], "Teams", "Panne",
           "Pas de son sur les appels Teams sortants depuis la mise à jour de lundi.", "P2", "en_cours", 3,
           "Karim (support N2)", [
               (0, "Agent humain", "changement_statut", "Ticket créé : Nouveau", True),
               (1, "Karim (support N2)", "changement_statut", "Statut : Nouveau → En cours", True),
               (1.5, "Karim (support N2)", "commentaire", "Problème reproduit, pilote audio en cause.", True),
               (2, "Karim (support N2)", "commentaire", "Escalade éditeur envisagée si pas de correctif.", False),
           ])
    ticket(acme, acme.contacts[0], acme.contrats[0], "Contact Center", "Demande",
           "Ajouter deux agents dans la file Service client.", "P4", "en_attente_client", 30,
           "Julie (support N1)", [
               (0, "Agent humain", "changement_statut", "Ticket créé : Nouveau", True),
               (5, "Julie (support N1)", "changement_statut",
                "Statut : Nouveau → En attente client. Merci de nous transmettre les adresses des deux agents.", True),
           ])
    ticket(horizon, horizon.contacts[0], horizon.contrats[0], "Webex", "Question",
           "Comment enregistrer une réunion Webex dans le cloud ?", "P3", "resolu", 72,
           "Julie (support N1)", [
               (0, "Agent humain", "changement_statut", "Ticket créé : Nouveau", True),
               (6, "Julie (support N1)", "changement_statut",
                "Statut : Nouveau → Résolu. Procédure envoyée par e-mail.", True),
           ])
    marie = acme.contacts[0]
    appel = m.Interaction(societe_id=acme.id, contact_id=marie.id, ticket_id=t1.id, canal="telephone",
                          motif=f"Appel · {t1.numero}", sens="entrant", numero="+33639980101",
                          resume="Marie demande un point d'avancement ; on lui confirme l'escalade éditeur en cours.",
                          debut=now - timedelta(minutes=50), duree_secondes=142, agent="Agent IA Nimbus",
                          auteur="CRM-CallLogger")
    db.add(appel)
    db.flush()
    t1.historique.append(m.TicketEvenement(date=now - timedelta(minutes=48), auteur="CRM-CallLogger",
                                           type="resume_appel", texte=appel.resume, visible_client=True,
                                           contact_id=marie.id, interaction_id=appel.id))
    db.add(m.Interaction(societe_id=horizon.id, contact_id=horizon.contacts[0].id, canal="telephone",
                         motif="Demande de rappel", resume="Souhaite un point sur le renouvellement du contrat.",
                         date_rappel=now + timedelta(days=1), sens="entrant", numero="+33639980201",
                         debut=now - timedelta(hours=2), duree_secondes=185, auteur="Données de démo"))
    db.commit()
    return {"societes": 3, "contacts": 4, "contrats": 3, "tickets": 3, "interactions": 2}
