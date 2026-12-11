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

LIBELLES_STATUT = {
    "nouveau": "Nouveau",
    "en_cours": "En cours",
    "en_attente_client": "En attente client",
    "resolu": "Résolu",
    "clos": "Clos",
}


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

    contact = None
    if data.contact_id is not None:
        contact = db.get(m.Contact, data.contact_id)
        if contact is None or contact.societe_id != societe.id:
            raise HTTPException(422, "Ce contact n'appartient pas à la société")
    elif data.telephone_appelant:
        try:
            numero = to_e164(data.telephone_appelant)
        except NumeroInvalide as exc:
            raise HTTPException(422, str(exc)) from exc
        contact = db.scalars(
            select(m.Contact)
            .join(m.ContactTelephone)
            .where(m.Contact.societe_id == societe.id, m.ContactTelephone.numero == numero)
        ).first()
    if contact is not None and not contact.autorise:
        raise HTTPException(403, f"{contact.prenom} {contact.nom} n'est pas autorisé à ouvrir des tickets")

    contrat = next(
        (c for c in societe.contrats if c.statut == "actif" and data.solution in (c.solutions or [])), None
    )
    if contrat is None:
        raise HTTPException(422, f"Aucun contrat actif ne couvre la solution {data.solution}")

    ticket = m.Ticket(
        societe_id=societe.id,
        contact_id=contact.id if contact else None,
        contrat_id=contrat.id,
        solution=data.solution,
        categorie=data.categorie,
        description=data.description,
        priorite=data.priorite,
        technicien=data.technicien,
        canal=data.canal or ("ia" if p.is_application else "humain"),
    )
    db.add(ticket)
    db.flush()
    ticket.numero = f"TCK-{ticket.cree_le.year}-{ticket.id:06d}"
    ticket.echeance = ticket.cree_le + timedelta(hours=contrat.delai_heures(data.priorite))
    ticket.historique.append(
        m.TicketEvenement(auteur=auteur(p), type="changement_statut", texte="Ticket créé : Nouveau")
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
    if data.priorite and data.priorite != ticket.priorite:
        ticket.priorite = data.priorite
        contrat = db.get(m.Contrat, ticket.contrat_id) if ticket.contrat_id else None
        if contrat:
            ticket.echeance = ticket.cree_le + timedelta(hours=contrat.delai_heures(data.priorite))
        ticket.historique.append(
            m.TicketEvenement(auteur=qui, type="commentaire", texte=f"Priorité passée à {data.priorite}",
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
