"""Tickets de support et leur historique."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app import schemas as s
from app.access import auteur, societe_visible
from app.auth import Principal, Roles, require_roles
from app.db import get_db
from app.phones import NumeroInvalide, to_e164

router = APIRouter(prefix="/api/tickets", tags=["Tickets"])

lecteur = require_roles(*Roles.READERS)
redacteur = require_roles(*Roles.TICKET_WRITERS)
journaliste = require_roles(*Roles.INTERACTION_WRITERS)  # + CallLogger (résumés d'appel de Nimbus)

LIBELLES_STATUT = {
    "nouveau": "Nouveau",
    "en_cours": "En cours",
    "en_attente_client": "En attente client",
    "resolu": "Résolu",
    "clos": "Fermé",
}


def contact_de_societe(db: Session, societe_id: int, contact_id: int | None = None,
                       telephone: str | None = None) -> m.Contact | None:
    """Contact de la société, par id (422 s'il est d'une autre société) ou par numéro (None si inconnu)."""
    if contact_id is not None:
        contact = db.get(m.Contact, contact_id)
        if contact is None or contact.societe_id != societe_id:
            raise HTTPException(422, "Ce contact n'appartient pas à la société du ticket")
        return contact
    if telephone:
        try:
            numero = to_e164(telephone)
        except NumeroInvalide as exc:
            raise HTTPException(422, str(exc)) from exc
        return db.scalars(
            select(m.Contact)
            .join(m.ContactTelephone)
            .where(m.Contact.societe_id == societe_id, m.ContactTelephone.numero == numero)
        ).first()
    return None


def lier_contact(ticket: m.Ticket, contact: m.Contact) -> bool:
    """Ajoute le contact aux contacts liés s'il n'est ni demandeur ni déjà lié."""
    if contact.id == ticket.contact_id or contact in ticket.contacts_lies:
        return False
    ticket.contacts_lies.append(contact)
    return True


def recalculer_echeance(db: Session, ticket: m.Ticket) -> None:
    contrat = db.get(m.Contrat, ticket.contrat_id) if ticket.contrat_id else None
    if contrat:
        ticket.echeance = ticket.cree_le + timedelta(hours=contrat.delai_heures(ticket.priorite))


def charger_ticket(db: Session, ref: str, p: Principal) -> m.Ticket:
    """ref = id numérique ou numéro lisible (TCK-2026-000001)."""
    if ref.isdigit():
        ticket = db.get(m.Ticket, int(ref))
    else:
        ticket = db.scalars(select(m.Ticket).where(m.Ticket.numero == ref.upper())).first()
    if ticket is None:
        raise HTTPException(404, "Ticket introuvable")
    societe_visible(db, ticket.societe_id, p)  # 404 si hors périmètre
    return ticket


def vue(ticket: m.Ticket, vue_client: bool) -> s.TicketOut:
    out = s.TicketOut.model_validate(ticket)
    if vue_client:
        out.historique = [e for e in out.historique if e.visible_client]
    return out


@router.post("", response_model=s.TicketOut, status_code=201, summary="Créer un ticket")
def creer_ticket(data: s.TicketIn, db: Session = Depends(get_db), p: Principal = Depends(redacteur)):
    """Vérifie que le contact est autorisé et qu'un contrat actif couvre la solution,
    puis calcule l'échéance selon le délai contractuel de la priorité."""
    societe = societe_visible(db, data.societe_id, p)

    contact = contact_de_societe(db, societe.id, data.contact_id, data.telephone_appelant)
    if contact is not None and not contact.autorise:
        raise HTTPException(403, f"{contact.prenom} {contact.nom} n'est pas autorisé à ouvrir des tickets")

    contrat = next(
        (c for c in societe.contrats if c.statut == "actif" and data.solution in (c.solutions or [])), None
    )
    if contrat is None:
        raise HTTPException(422, f"Aucun contrat actif ne couvre la solution {data.solution}")

    priorite = data.priorite
    if data.impact and data.urgence:
        priorite = m.MATRICE_PRIORITE[(data.impact, data.urgence)]
    lies = [contact_de_societe(db, societe.id, cid) for cid in data.contacts_lies]

    ticket = m.Ticket(
        societe_id=societe.id,
        contact_id=contact.id if contact else None,
        contrat_id=contrat.id,
        solution=data.solution,
        categorie=data.categorie,
        description=data.description,
        priorite=priorite,
        impact=data.impact,
        urgence=data.urgence,
        technicien=data.technicien,
        canal=data.canal or ("ia" if p.is_application else "humain"),
    )
    db.add(ticket)
    db.flush()
    ticket.numero = f"TCK-{ticket.cree_le.year}-{ticket.id:06d}"
    ticket.echeance = ticket.cree_le + timedelta(hours=contrat.delai_heures(priorite))
    for c in lies:
        lier_contact(ticket, c)
    ticket.historique.append(
        m.TicketEvenement(auteur=auteur(p), type="changement_statut", texte="Ticket créé : Nouveau",
                          contact_id=contact.id if contact else None)
    )
    db.commit()
    db.refresh(ticket)
    return vue(ticket, False)


@router.get("/{ref}", response_model=s.TicketOut, summary="Lire un ticket (id ou numéro)")
def lire_ticket(
    ref: str,
    vue_client: bool = Query(False, alias="vue_client", description="true : historique visible client uniquement"),
    db: Session = Depends(get_db),
    p: Principal = Depends(lecteur),
):
    return vue(charger_ticket(db, ref, p), vue_client)


@router.patch("/{ref}", response_model=s.TicketOut, summary="Changer statut, priorité ou technicien")
def modifier_ticket(ref: str, data: s.TicketPatch, db: Session = Depends(get_db), p: Principal = Depends(redacteur)):
    ticket = charger_ticket(db, ref, p)
    qui = auteur(p)
    if data.statut and data.statut != ticket.statut:
        texte = f"Statut : {LIBELLES_STATUT[ticket.statut]} → {LIBELLES_STATUT[data.statut]}"
        if data.commentaire:
            texte += f". {data.commentaire}"
        ticket.statut = data.statut
        ticket.historique.append(
            m.TicketEvenement(auteur=qui, type="changement_statut", texte=texte, visible_client=data.visible_client)
        )
    elif data.commentaire:
        ticket.historique.append(
            m.TicketEvenement(auteur=qui, type="commentaire", texte=data.commentaire, visible_client=data.visible_client)
        )
    if data.impact:
        ticket.impact = data.impact
    if data.urgence:
        ticket.urgence = data.urgence
    nouvelle_priorite = data.priorite
    if (data.impact or data.urgence) and ticket.impact and ticket.urgence:
        nouvelle_priorite = m.MATRICE_PRIORITE[(ticket.impact, ticket.urgence)]
    if nouvelle_priorite and nouvelle_priorite != ticket.priorite:
        ticket.priorite = nouvelle_priorite
        recalculer_echeance(db, ticket)
        ticket.historique.append(
            m.TicketEvenement(auteur=qui, type="commentaire", texte=f"Priorité passée à {nouvelle_priorite}",
                              visible_client=False)
        )
    nouveau_tech = (data.technicien or "").strip() or None if data.technicien is not None else ticket.technicien
    if nouveau_tech != ticket.technicien:
        ticket.technicien = nouveau_tech
        ticket.historique.append(
            m.TicketEvenement(auteur=qui, type="commentaire",
                              texte=f"Assigné à {nouveau_tech}" if nouveau_tech else "Ticket désassigné",
                              visible_client=False)
        )
    ticket.maj_le = m.maintenant()
    db.commit()
    db.refresh(ticket)
    return vue(ticket, False)


@router.post("/{ref}/commentaires", response_model=s.TicketOut, status_code=201, summary="Ajouter un commentaire")
def commenter(ref: str, data: s.CommentaireIn, db: Session = Depends(get_db), p: Principal = Depends(redacteur)):
    ticket = charger_ticket(db, ref, p)
    ticket.historique.append(
        m.TicketEvenement(auteur=auteur(p), type="commentaire", texte=data.texte, visible_client=data.visible_client)
    )
    ticket.maj_le = m.maintenant()
    db.commit()
    db.refresh(ticket)
    return vue(ticket, False)


@router.post("/{ref}/contacts", response_model=s.TicketOut, summary="Lier un autre contact de la société au ticket")
def ajouter_contact(ref: str, data: s.ContactLienIn, db: Session = Depends(get_db),
                    p: Principal = Depends(redacteur)):
    ticket = charger_ticket(db, ref, p)
    contact = contact_de_societe(db, ticket.societe_id, data.contact_id)
    if lier_contact(ticket, contact):
        ticket.historique.append(m.TicketEvenement(
            auteur=auteur(p), type="commentaire", texte=f"Contact lié : {contact.prenom} {contact.nom}",
            visible_client=False, contact_id=contact.id))
        ticket.maj_le = m.maintenant()
        db.commit()
        db.refresh(ticket)
    return vue(ticket, False)


@router.delete("/{ref}/contacts/{contact_id}", response_model=s.TicketOut, summary="Retirer un contact lié")
def retirer_contact(ref: str, contact_id: int, db: Session = Depends(get_db), p: Principal = Depends(redacteur)):
    ticket = charger_ticket(db, ref, p)
    contact = next((c for c in ticket.contacts_lies if c.id == contact_id), None)
    if contact is not None:
        ticket.contacts_lies.remove(contact)
        ticket.historique.append(m.TicketEvenement(
            auteur=auteur(p), type="commentaire", texte=f"Contact retiré : {contact.prenom} {contact.nom}",
            visible_client=False))
        db.commit()
        db.refresh(ticket)
    return vue(ticket, False)


def journaliser(ticket: m.Ticket, data: s.JournalIn, db: Session, p: Principal,
                contact: m.Contact | None = None) -> m.TicketEvenement:
    """Ajoute une entrée au journal du ticket. Un résumé d'appel crée aussi l'appel dans le journal d'appels
    du contact. Un contact de la société qui n'est pas encore sur le ticket y est lié."""
    if contact is None:
        telephone = data.telephone or (data.appel.numero if data.appel else None)
        contact = contact_de_societe(db, ticket.societe_id, data.contact_id, telephone)
    visible = data.visible_client if data.visible_client is not None else data.type != "note_interne"
    qui = auteur(p)
    interaction = None
    if data.type == "resume_appel" or data.appel is not None:
        appel = data.appel or s.AppelDetails()
        numero = None
        if appel.numero:
            try:
                numero = to_e164(appel.numero)
            except NumeroInvalide:
                numero = None
        interaction = m.Interaction(
            societe_id=ticket.societe_id, contact_id=contact.id if contact else None, ticket_id=ticket.id,
            canal="telephone", motif=f"Appel · {ticket.numero}", resume=data.texte,
            sens=appel.sens, numero=numero, debut=appel.debut, duree_secondes=appel.duree_secondes,
            agent=appel.agent, transcription=appel.transcription, nimbus_session_id=appel.nimbus_session_id,
            auteur=qui,
        )
        db.add(interaction)
        db.flush()
    if contact is not None and lier_contact(ticket, contact):
        ticket.historique.append(m.TicketEvenement(
            auteur=qui, type="commentaire", texte=f"Contact lié : {contact.prenom} {contact.nom}",
            visible_client=False, contact_id=contact.id))
    evenement = m.TicketEvenement(
        auteur=qui, type=data.type, texte=data.texte, visible_client=visible,
        contact_id=contact.id if contact else None, interaction_id=interaction.id if interaction else None,
    )
    ticket.historique.append(evenement)
    ticket.maj_le = m.maintenant()
    db.commit()
    db.refresh(ticket)
    return evenement


@router.post("/{ref}/journal", response_model=s.TicketOut, status_code=201,
             summary="Journaliser : résumé d'appel, mise à jour client ou note interne")
def ajouter_au_journal(ref: str, data: s.JournalIn, db: Session = Depends(get_db),
                       p: Principal = Depends(journaliste)):
    """Pour Nimbus (via Power Automate) : `type` = resume_appel, avec `appel` (numéro, durée, agent…).
    Le contact qui appelle peut être un autre contact de la même société : il est alors lié au ticket."""
    ticket = charger_ticket(db, ref, p)
    journaliser(ticket, data, db, p)
    return vue(ticket, False)
