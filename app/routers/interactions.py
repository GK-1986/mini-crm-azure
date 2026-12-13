"""Interactions (appels, e-mails…) et rappels."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import models as m
from app import schemas as s
from app.access import auteur, filtrer_societes, societe_visible
from app.auth import Principal, Roles, require_roles
from app.db import get_db
from app.phones import NumeroInvalide, to_e164

router = APIRouter(prefix="/api/interactions", tags=["Interactions et rappels"])

redacteur = require_roles(*Roles.INTERACTION_WRITERS)


@router.post("", response_model=s.InteractionOut, status_code=201, summary="Enregistrer une interaction ou un rappel")
def creer_interaction(data: s.InteractionIn, db: Session = Depends(get_db), p: Principal = Depends(redacteur)):
    """Journal d'appel (sens, numéro, heure, durée, résumé, transcription) ou demande de rappel.
    Sans societe_id, la société et le contact sont retrouvés à partir du numéro."""
    numero = None
    if data.numero:
        try:
            numero = to_e164(data.numero)
        except NumeroInvalide as exc:
            raise HTTPException(422, str(exc)) from exc

    societe_id, contact_id = data.societe_id, data.contact_id
    if contact_id is None and numero:
        stmt = select(m.Contact).join(m.ContactTelephone).join(m.Societe, m.Contact.societe_id == m.Societe.id)
        stmt = stmt.where(m.ContactTelephone.numero == numero)
        if societe_id:
            stmt = stmt.where(m.Contact.societe_id == societe_id)
        contact = db.scalars(filtrer_societes(stmt, p)).first()
        if contact:
            contact_id, societe_id = contact.id, societe_id or contact.societe_id
    if societe_id is None and numero:
        stmt = select(m.Societe).join(m.SocieteTelephone).where(m.SocieteTelephone.numero == numero)
        societe = db.scalars(filtrer_societes(stmt, p)).first()
        societe_id = societe.id if societe else None
    if societe_id is None:
        raise HTTPException(422, "Société inconnue : fournir societe_id ou un numéro connu")
    societe_visible(db, societe_id, p)

    if data.ticket_id is not None:
        ticket = db.get(m.Ticket, data.ticket_id)
        if ticket is None or ticket.societe_id != societe_id:
            raise HTTPException(422, "Ce ticket n'appartient pas à la société")

    interaction = m.Interaction(
        **data.model_dump(exclude={"societe_id", "contact_id", "numero"}),
        societe_id=societe_id,
        contact_id=contact_id,
        numero=numero,
        auteur=auteur(p),
    )
    db.add(interaction)
    db.commit()
    return interaction


@router.post("/{interaction_id}/rappel-fait", response_model=s.InteractionOut, summary="Marquer un rappel comme fait")
def rappel_fait(interaction_id: int, db: Session = Depends(get_db), p: Principal = Depends(redacteur)):
    interaction = db.get(m.Interaction, interaction_id)
    if interaction is None:
        raise HTTPException(404, "Interaction introuvable")
    societe_visible(db, interaction.societe_id, p)
    interaction.rappel_fait = True
    db.commit()
    return interaction


appels_router = APIRouter(prefix="/api/appels", tags=["Interactions et rappels"])


@appels_router.post("", response_model=s.AppelOut, status_code=201,
                    summary="Résumé d'appel Nimbus : au ticket indiqué, sinon au dernier ticket ouvert du contact")
def enregistrer_appel(data: s.AppelIn, db: Session = Depends(get_db), p: Principal = Depends(redacteur)):
    """Retrouve le contact (contact_id ou numéro). Si `ticket` est donné, ou si le contact a un ticket ouvert
    (demandeur ou contact lié), le résumé est journalisé sur ce ticket. Sinon il est seulement ajouté
    au journal d'appels du contact."""
    from app.routers import tickets as api_tickets

    contact = None
    if data.contact_id is not None:
        contact = db.get(m.Contact, data.contact_id)
        if contact is None:
            raise HTTPException(404, "Contact introuvable")
        societe_visible(db, contact.societe_id, p)
    elif data.numero:
        try:
            numero = to_e164(data.numero)
        except NumeroInvalide as exc:
            raise HTTPException(422, str(exc)) from exc
        stmt = (select(m.Contact).join(m.ContactTelephone).join(m.Societe, m.Contact.societe_id == m.Societe.id)
                .where(m.ContactTelephone.numero == numero))
        contact = db.scalars(filtrer_societes(stmt, p)).first()

    ticket = None
    if data.ticket:
        ticket = api_tickets.charger_ticket(db, data.ticket, p)
        if contact is not None and contact.societe_id != ticket.societe_id:
            raise HTTPException(422, "Ce contact n'appartient pas à la société du ticket")
    elif contact is not None:
        ticket = tickets_ouverts_contact(db, contact.id)[:1]
        ticket = ticket[0] if ticket else None

    details = s.AppelDetails(**data.model_dump(include=set(s.AppelDetails.model_fields)))
    if ticket is not None:
        evt = api_tickets.journaliser(
            ticket, s.JournalIn(type="resume_appel", texte=data.resume, appel=details), db, p, contact=contact)
        interaction = db.get(m.Interaction, evt.interaction_id)
        if data.motif:  # « Création de ticket », « Suivi de ticket »… plutôt que « Appel · TCK-… »
            interaction.motif = data.motif
            db.commit()
        return s.AppelOut(interaction=interaction, ticket_numero=ticket.numero, contact=contact)

    if contact is None:
        raise HTTPException(422, "Appelant inconnu : fournir contact_id, un numéro de contact connu ou un ticket")
    interaction = creer_interaction(
        s.InteractionIn(societe_id=contact.societe_id, contact_id=contact.id, canal="telephone",
                        motif=data.motif or "Appel", resume=data.resume,
                        **details.model_dump()),
        db, p)
    return s.AppelOut(interaction=interaction, ticket_numero=None, contact=contact)


def tickets_ouverts_contact(db: Session, contact_id: int) -> list[m.Ticket]:
    """Tickets ouverts dont le contact est demandeur ou contact lié, le plus récemment modifié d'abord."""
    lies = select(m.ticket_contacts.c.ticket_id).where(m.ticket_contacts.c.contact_id == contact_id)
    return list(db.scalars(
        select(m.Ticket)
        .where(m.Ticket.statut.in_(m.STATUTS_OUVERTS), or_(m.Ticket.contact_id == contact_id, m.Ticket.id.in_(lies)))
        .order_by(m.Ticket.maj_le.desc())
    ).unique())
