"""Sociétés clientes, contacts, contrats et recherche par téléphone."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import models as m
from app import schemas as s
from app.access import filtrer_societes, societe_visible
from app.auth import Principal, Roles, require_roles
from app.db import get_db
from app.phones import NumeroInvalide, to_e164

router = APIRouter(prefix="/api/societes", tags=["Sociétés"])

lecteur = require_roles(*Roles.READERS)
gestionnaire = require_roles(*Roles.REFERENTIAL_WRITERS)


def normaliser(numero: str) -> str:
    try:
        return to_e164(numero)
    except NumeroInvalide as exc:
        raise HTTPException(422, str(exc)) from exc


def contrat_actif(db: Session, societe_id: int) -> m.Contrat | None:
    return db.scalars(
        select(m.Contrat).where(m.Contrat.societe_id == societe_id, m.Contrat.statut == "actif").order_by(m.Contrat.id)
    ).first()


def tickets_ouverts(db: Session, societe_id: int) -> list[m.Ticket]:
    return list(
        db.scalars(
            select(m.Ticket)
            .where(m.Ticket.societe_id == societe_id, m.Ticket.statut.in_(m.STATUTS_OUVERTS))
            .order_by(m.Ticket.cree_le.desc())
        )
    )


@router.get("/recherche", response_model=s.RechercheTelephone, summary="Rechercher par numéro de téléphone")
def rechercher_par_telephone(
    telephone: str = Query(..., examples=["+33123456789"]),
    db: Session = Depends(get_db),
    p: Principal = Depends(lecteur),
):
    """Identifie l'appelant : numéro d'un contact, sinon numéro connu de la société.
    Renvoie aussi le contrat actif et les tickets ouverts. `trouve` vaut false si le numéro est inconnu."""
    numero = normaliser(telephone)
    contact = None
    stmt = (
        select(m.Contact)
        .join(m.ContactTelephone)
        .join(m.Societe, m.Contact.societe_id == m.Societe.id)
        .where(m.ContactTelephone.numero == numero)
    )
    contact = db.scalars(filtrer_societes(stmt, p)).first()
    if contact is not None:
        societe = contact.societe
    else:
        stmt = select(m.Societe).join(m.SocieteTelephone).where(m.SocieteTelephone.numero == numero)
        societe = db.scalars(filtrer_societes(stmt, p)).first()
    if societe is None:
        return s.RechercheTelephone(numero=numero, trouve=False)
    return s.RechercheTelephone(
        numero=numero,
        trouve=True,
        societe=societe,
        contact=contact,
        contact_autorise=contact.autorise if contact else None,
        contrat_actif=contrat_actif(db, societe.id),
        tickets_ouverts=tickets_ouverts(db, societe.id),
    )


@router.get("", response_model=list[s.SocieteResume], summary="Rechercher par nom de société")
def lister_societes(
    nom: str | None = Query(None, description="Partie du nom, sans tenir compte des majuscules"),
    db: Session = Depends(get_db),
    p: Principal = Depends(lecteur),
):
    stmt = select(m.Societe).order_by(m.Societe.nom).limit(50)
    if nom:
        stmt = stmt.where(m.Societe.nom.ilike(f"%{nom}%"))
    return list(db.scalars(filtrer_societes(stmt, p)))


@router.get("/{societe_id}", response_model=s.SocieteOut, summary="Lire une société et ses contacts")
def lire_societe(societe_id: int, db: Session = Depends(get_db), p: Principal = Depends(lecteur)):
    return societe_visible(db, societe_id, p)


@router.post("", response_model=s.SocieteOut, status_code=201, summary="Créer une société")
def creer_societe(data: s.SocieteIn, db: Session = Depends(get_db), p: Principal = Depends(gestionnaire)):
    societe = m.Societe(
        nom=data.nom,
        equipe=data.equipe,
        telephones=[m.SocieteTelephone(numero=normaliser(t.numero), libelle=t.libelle) for t in data.telephones],
    )
    db.add(societe)
    db.commit()
    return societe


@router.patch("/{societe_id}", response_model=s.SocieteOut, summary="Modifier une société (nom, numéros)")
def modifier_societe(
    societe_id: int, data: s.SocietePatch, db: Session = Depends(get_db), p: Principal = Depends(gestionnaire)
):
    societe = societe_visible(db, societe_id, p)
    if data.nom is not None:
        societe.nom = data.nom
    if "equipe" in data.model_fields_set:
        societe.equipe = data.equipe or None
    if data.telephones is not None:
        nouveaux = [m.SocieteTelephone(numero=normaliser(t.numero), libelle=t.libelle) for t in data.telephones]
        societe.telephones.clear()
        db.flush()
        societe.telephones.extend(nouveaux)
    db.commit()
    db.refresh(societe)
    return societe


@router.post("/{societe_id}/contacts", response_model=s.ContactOut, status_code=201, summary="Ajouter un contact")
def creer_contact(
    societe_id: int, data: s.ContactIn, db: Session = Depends(get_db), p: Principal = Depends(gestionnaire)
):
    societe_visible(db, societe_id, p)
    contact = m.Contact(
        societe_id=societe_id,
        **data.model_dump(exclude={"telephones"}),
        telephones=[m.ContactTelephone(numero=normaliser(t)) for t in data.telephones],
    )
    db.add(contact)
    db.commit()
    return contact


@router.get("/{societe_id}/contrats", response_model=list[s.ContratOut], summary="Lire les contrats")
def lire_contrats(societe_id: int, db: Session = Depends(get_db), p: Principal = Depends(lecteur)):
    societe_visible(db, societe_id, p)
    return list(db.scalars(select(m.Contrat).where(m.Contrat.societe_id == societe_id).order_by(m.Contrat.id)))


def catalogue(db: Session) -> list[str]:
    """Noms des produits du catalogue (créé avec les produits par défaut s'il est vide)."""
    noms = list(db.scalars(select(m.Produit.nom).order_by(m.Produit.nom)))
    if not noms:
        db.add_all(m.Produit(nom=n) for n in m.PRODUITS_PAR_DEFAUT)
        db.commit()
        noms = sorted(m.PRODUITS_PAR_DEFAUT)
    return noms


def verifier_solutions(db: Session, solutions: list[str]) -> None:
    inconnus = [x for x in solutions if x not in catalogue(db)]
    if inconnus:
        raise HTTPException(422, f"Produit(s) absent(s) du catalogue : {', '.join(inconnus)}")


@router.post("/{societe_id}/contrats", response_model=s.ContratOut, status_code=201, summary="Ajouter un contrat")
def creer_contrat(
    societe_id: int, data: s.ContratIn, db: Session = Depends(get_db), p: Principal = Depends(gestionnaire)
):
    societe_visible(db, societe_id, p)
    verifier_solutions(db, data.solutions)
    contrat = m.Contrat(societe_id=societe_id, **data.model_dump())
    db.add(contrat)
    db.commit()
    return contrat


@router.get("/{societe_id}/tickets", response_model=list[s.TicketResume], summary="Lister les tickets d'une société")
def lister_tickets_societe(
    societe_id: int,
    ouverts: bool = Query(False, description="true : seulement nouveau, en cours, en attente client"),
    db: Session = Depends(get_db),
    p: Principal = Depends(lecteur),
):
    societe_visible(db, societe_id, p)
    if ouverts:
        return tickets_ouverts(db, societe_id)
    return list(
        db.scalars(select(m.Ticket).where(m.Ticket.societe_id == societe_id).order_by(m.Ticket.cree_le.desc()))
    )


@router.get(
    "/{societe_id}/interactions", response_model=list[s.InteractionOut], summary="Lister les interactions et rappels"
)
def lister_interactions(
    societe_id: int,
    rappels_a_faire: bool = Query(False),
    db: Session = Depends(get_db),
    p: Principal = Depends(lecteur),
):
    societe_visible(db, societe_id, p)
    stmt = select(m.Interaction).where(m.Interaction.societe_id == societe_id).order_by(m.Interaction.cree_le.desc())
    if rappels_a_faire:
        stmt = stmt.where(m.Interaction.date_rappel.is_not(None), m.Interaction.rappel_fait.is_(False))
    return list(db.scalars(stmt))


contacts_router = APIRouter(prefix="/api/contacts", tags=["Contacts"])


def charger_contact(db: Session, contact_id: int, p: Principal) -> m.Contact:
    contact = db.get(m.Contact, contact_id)
    if contact is None:
        raise HTTPException(404, "Contact introuvable")
    societe_visible(db, contact.societe_id, p)
    return contact


def fiche_contact(db: Session, contact: m.Contact) -> s.ContactFiche:
    lies = select(m.ticket_contacts.c.ticket_id).where(m.ticket_contacts.c.contact_id == contact.id)
    tickets = db.scalars(
        select(m.Ticket).where(or_(m.Ticket.contact_id == contact.id, m.Ticket.id.in_(lies)))
        .order_by(m.Ticket.cree_le.desc())
    ).unique().all()
    appels = db.scalars(
        select(m.Interaction).where(m.Interaction.contact_id == contact.id).order_by(m.Interaction.cree_le.desc())
    ).unique().all()
    journal = db.scalars(
        select(m.TicketEvenement).where(m.TicketEvenement.contact_id == contact.id)
        .order_by(m.TicketEvenement.date.desc())
    ).unique().all()
    return s.ContactFiche(
        contact=s.ContactOut.model_validate(contact),
        societe=s.SocieteResume.model_validate(contact.societe),
        tickets=[s.TicketContact.model_validate({**s.TicketResume.model_validate(t).model_dump(),
                                                 "role": "demandeur" if t.contact_id == contact.id else "lie"})
                 for t in tickets],
        appels=[s.InteractionOut.model_validate(i) for i in appels],
        journal=[s.EvenementOut.model_validate(e) for e in journal],
    )


@contacts_router.get("/recherche", response_model=s.ContactFiche, summary="Fiche 360° d'un contact par téléphone")
def rechercher_contact(telephone: str = Query(..., examples=["+33639980101"]), db: Session = Depends(get_db),
                       p: Principal = Depends(lecteur)):
    numero = normaliser(telephone)
    stmt = (select(m.Contact).join(m.ContactTelephone).join(m.Societe, m.Contact.societe_id == m.Societe.id)
            .where(m.ContactTelephone.numero == numero))
    contact = db.scalars(filtrer_societes(stmt, p)).first()
    if contact is None:
        raise HTTPException(404, "Aucun contact avec ce numéro")
    return fiche_contact(db, contact)


@contacts_router.get("/{contact_id}", response_model=s.ContactFiche,
                     summary="Fiche 360° d'un contact : société, tickets, appels, journal")
def lire_contact(contact_id: int, db: Session = Depends(get_db), p: Principal = Depends(lecteur)):
    return fiche_contact(db, charger_contact(db, contact_id, p))


@contacts_router.patch("/{contact_id}", response_model=s.ContactOut, summary="Modifier un contact")
def modifier_contact(
    contact_id: int, data: s.ContactPatch, db: Session = Depends(get_db), p: Principal = Depends(gestionnaire)
):
    contact = db.get(m.Contact, contact_id)
    if contact is None:
        raise HTTPException(404, "Contact introuvable")
    societe_visible(db, contact.societe_id, p)
    for champ in ("prenom", "nom", "email", "fonction", "autorise"):
        valeur = getattr(data, champ)
        if valeur is not None:
            setattr(contact, champ, valeur)
    if data.telephones is not None:
        nouveaux = [m.ContactTelephone(numero=normaliser(t)) for t in data.telephones]
        contact.telephones.clear()
        db.flush()
        contact.telephones.extend(nouveaux)
    db.commit()
    db.refresh(contact)
    return contact


contrats_router = APIRouter(prefix="/api/contrats", tags=["Contrats et produits"])


@contrats_router.patch("/{contrat_id}", response_model=s.ContratOut, summary="Modifier un contrat")
def modifier_contrat(
    contrat_id: int, data: s.ContratPatch, db: Session = Depends(get_db), p: Principal = Depends(gestionnaire)
):
    contrat = db.get(m.Contrat, contrat_id)
    if contrat is None:
        raise HTTPException(404, "Contrat introuvable")
    societe_visible(db, contrat.societe_id, p)
    if data.solutions is not None:
        verifier_solutions(db, data.solutions)
    for champ, valeur in data.model_dump(exclude_unset=True).items():
        setattr(contrat, champ, valeur)
    db.commit()
    db.refresh(contrat)
    return contrat


produits_router = APIRouter(prefix="/api/produits", tags=["Contrats et produits"])


@produits_router.get("", response_model=list[s.ProduitOut], summary="Catalogue des produits")
def lister_produits(db: Session = Depends(get_db), _: Principal = Depends(lecteur)):
    catalogue(db)
    return list(db.scalars(select(m.Produit).order_by(m.Produit.nom)))


@produits_router.post("", response_model=s.ProduitOut, status_code=201, summary="Ajouter un produit au catalogue")
def ajouter_produit(data: s.ProduitIn, db: Session = Depends(get_db), _: Principal = Depends(gestionnaire)):
    nom = data.nom.strip()
    existant = db.scalars(select(m.Produit).where(m.Produit.nom.ilike(nom))).first()
    if existant:
        return existant
    catalogue(db)
    produit = m.Produit(nom=nom)
    db.add(produit)
    db.commit()
    return produit
