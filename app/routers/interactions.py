"""Interactions (appels, e-mails…) et rappels."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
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
