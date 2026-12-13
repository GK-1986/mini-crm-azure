"""Interface web : pages HTML rendues côté serveur, avec HTMX pour les mises à jour partielles."""
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import models as m
from app import schemas as s
from app.access import filtrer_societes, societe_visible
from app.auth import Roles
from app.config import Settings, get_settings
from app.db import get_db
from app.routers import interactions as api_interactions
from app.routers import societes as api_societes
from app.routers import tickets as api_tickets
from app.web import session as websession
from app.web.session import COOKIE, WebUser, get_web_user

router = APIRouter(prefix="/app", include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).resolve().parent.parent / "templates")
PARIS = ZoneInfo("Europe/Paris")

STATUTS = api_tickets.LIBELLES_STATUT


def date_fr(value: datetime | None, avec_heure: bool = True) -> str:
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(PARIS).strftime("%d/%m/%Y %H:%M" if avec_heure else "%d/%m/%Y")


def en_retard(ticket) -> bool:
    if ticket.echeance is None or ticket.statut not in m.STATUTS_OUVERTS:
        return False
    ech = ticket.echeance if ticket.echeance.tzinfo else ticket.echeance.replace(tzinfo=timezone.utc)
    return ech < datetime.now(timezone.utc)


templates.env.filters["date_fr"] = date_fr
templates.env.globals.update(STATUTS=STATUTS, TYPES_JOURNAL=m.TYPES_JOURNAL,
                             NIVEAUX={"eleve": "Élevé", "moyen": "Moyen", "faible": "Faible"}, en_retard=en_retard)


def techniciens(db: Session) -> list[str]:
    """Ingénieurs support (et managers, admins) déjà connectés au CRM, pour le choix du technicien."""
    noms = {u.nom for u in db.scalars(select(m.Utilisateur)) if set(u.roles) & Roles.ASSIGNABLE}
    return sorted(noms, key=str.lower)


def produits_societe(db: Session, soc: m.Societe) -> list[str]:
    """Produits couverts par les contrats actifs de la société (sinon tout le catalogue)."""
    noms = sorted({x for c in soc.contrats if c.statut == "actif" for x in c.solutions}, key=str.lower)
    return noms or api_societes.catalogue(db)


def page(request: Request, name: str, user: WebUser | None, **ctx) -> HTMLResponse:
    p = user.principal if user else None
    return templates.TemplateResponse(
        request,
        name,
        {
            "user": p,
            "peut_ecrire": bool(p and p.has_any_role(*Roles.TICKET_WRITERS)),
            "est_admin": bool(p and Roles.ADMIN in p.roles),
            "peut_gerer": bool(p and p.has_any_role(*Roles.REFERENTIAL_WRITERS)),
            **ctx,
        },
    )


# ---------- Connexion ----------

@router.get("/login")
def login(request: Request, next: str = "/app", db: Session = Depends(get_db),
          settings: Settings = Depends(get_settings)):
    if not settings.web_enabled:
        return page(request, "erreur.html", None, titre="Interface web non configurée",
                    message="L'app registration CRM-Web n'est pas encore renseignée (voir docs/04-interface-web.md).")
    url, sid = websession.start_login(db, request, settings, next)
    resp = RedirectResponse(url, status_code=303)
    resp.set_cookie(COOKIE, sid, httponly=True, secure=request.url.scheme == "https" or bool(settings.public_base_url),
                    samesite="lax", max_age=8 * 3600)
    return resp


@router.get("/auth/callback")
def callback(request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    try:
        return RedirectResponse(websession.finish_login(db, request, settings), status_code=303)
    except websession.LoginRequired:
        return RedirectResponse("/app/login", status_code=303)
    except HTTPException as exc:
        return page(request, "erreur.html", None, titre="Connexion impossible", message=exc.detail)


@router.get("/logout")
def logout(request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    websession.logout(db, request)
    resp = RedirectResponse(
        f"https://login.microsoftonline.com/{settings.azure_tenant_id}/oauth2/v2.0/logout", status_code=303
    )
    resp.delete_cookie(COOKIE)
    return resp


# ---------- Pages ----------

@router.get("", response_class=HTMLResponse)
def accueil(request: Request, db: Session = Depends(get_db), user: WebUser = Depends(get_web_user)):
    p = user.principal
    tickets = db.scalars(
        filtrer_societes(
            select(m.Ticket).join(m.Societe, m.Ticket.societe_id == m.Societe.id)
            .where(m.Ticket.statut.in_(m.STATUTS_OUVERTS)).order_by(m.Ticket.echeance), p)
    ).all()
    rappels = db.execute(
        filtrer_societes(
            select(m.Interaction, m.Societe).join(m.Societe, m.Interaction.societe_id == m.Societe.id)
            .where(m.Interaction.date_rappel.is_not(None), m.Interaction.rappel_fait.is_(False))
            .order_by(m.Interaction.date_rappel), p)
    ).all()
    return page(request, "accueil.html", user, tickets=tickets, rappels=rappels)


def _ressemble_a_un_numero(q: str) -> bool:
    return bool(re.fullmatch(r"[+\d][\d\s.\-()]{5,}", q.strip()))


@router.get("/societes", response_class=HTMLResponse)
def societes(request: Request, q: str = "", db: Session = Depends(get_db), user: WebUser = Depends(get_web_user)):
    p = user.principal
    stmt = select(m.Societe).order_by(m.Societe.nom).limit(100)
    if q and _ressemble_a_un_numero(q):
        try:
            res = api_societes.rechercher_par_telephone(q, db, p)
            liste = [db.get(m.Societe, res.societe.id)] if res.trouve else []
        except HTTPException:
            liste = []
    else:
        if q:
            stmt = stmt.where(m.Societe.nom.ilike(f"%{q}%"))
        liste = db.scalars(filtrer_societes(stmt, p)).all()
    gabarit = "_societes_lignes.html" if request.headers.get("HX-Request") else "societes.html"
    return page(request, gabarit, user, societes=liste, q=q)


# ---------- Gestion des sociétés et contacts (Admin, Manager) ----------

def _lignes(texte: str) -> list[str]:
    return [ligne.strip() for ligne in re.split(r"[\n,]", texte or "") if ligne.strip()]


def _tel_societe(texte: str) -> list[s.TelephoneIn]:
    """Une ligne par numéro, libellé facultatif après « ; » : « 01 99 00 01 00 ; Standard »."""
    out = []
    for ligne in (l.strip() for l in (texte or "").splitlines() if l.strip()):
        numero, _, libelle = ligne.partition(";")
        out.append(s.TelephoneIn(numero=numero.strip(), libelle=libelle.strip() or None))
    return out


@router.get("/societes/nouvelle", response_class=HTMLResponse)
def societe_nouvelle(request: Request, user: WebUser = Depends(get_web_user)):
    _ecrivain(user, Roles.REFERENTIAL_WRITERS)
    return page(request, "societe_form.html", user, societe=None, valeurs={}, erreur=None)


@router.post("/societes/nouvelle")
def societe_creer(request: Request, nom: str = Form(...), telephones: str = Form(""), db: Session = Depends(get_db),
                  user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.REFERENTIAL_WRITERS)
    try:
        soc = api_societes.creer_societe(s.SocieteIn(nom=nom, telephones=_tel_societe(telephones)), db, p)
    except HTTPException as exc:
        db.rollback()
        return page(request, "societe_form.html", user, societe=None, erreur=exc.detail,
                    valeurs={"nom": nom, "telephones": telephones})
    return RedirectResponse(f"/app/societes/{soc.id}", status_code=303)


@router.get("/societes/{societe_id}/modifier", response_class=HTMLResponse)
def societe_edition(request: Request, societe_id: int, db: Session = Depends(get_db),
                    user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.REFERENTIAL_WRITERS)
    soc = societe_visible(db, societe_id, p)
    tels = "\n".join(f"{t.numero} ; {t.libelle}" if t.libelle else t.numero for t in soc.telephones)
    return page(request, "societe_form.html", user, societe=soc, valeurs={"nom": soc.nom, "telephones": tels},
                erreur=None)


@router.post("/societes/{societe_id}/modifier")
def societe_enregistrer(request: Request, societe_id: int, nom: str = Form(...), telephones: str = Form(""),
                        db: Session = Depends(get_db), user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.REFERENTIAL_WRITERS)
    try:
        api_societes.modifier_societe(societe_id, s.SocietePatch(nom=nom, telephones=_tel_societe(telephones)), db, p)
    except HTTPException as exc:
        db.rollback()
        return page(request, "societe_form.html", user, societe=societe_visible(db, societe_id, p), erreur=exc.detail,
                    valeurs={"nom": nom, "telephones": telephones})
    return RedirectResponse(f"/app/societes/{societe_id}", status_code=303)


@router.get("/societes/{societe_id}/contacts/nouveau", response_class=HTMLResponse)
def contact_nouveau(request: Request, societe_id: int, telephone: str = "", db: Session = Depends(get_db),
                    user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.REFERENTIAL_WRITERS)
    soc = societe_visible(db, societe_id, p)
    return page(request, "contact_form.html", user, societe=soc, contact=None, erreur=None,
                valeurs={"autorise": True, "telephones": telephone})


@router.post("/societes/{societe_id}/contacts/nouveau")
def contact_creer(request: Request, societe_id: int, prenom: str = Form(...), nom: str = Form(...),
                  email: str = Form(""), fonction: str = Form(""), autorise: str = Form(""),
                  telephones: str = Form(""), db: Session = Depends(get_db), user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.REFERENTIAL_WRITERS)
    data = s.ContactIn(prenom=prenom, nom=nom, email=email or None, fonction=fonction or None,
                       autorise=bool(autorise), telephones=_lignes(telephones))
    try:
        api_societes.creer_contact(societe_id, data, db, p)
    except HTTPException as exc:
        db.rollback()
        return page(request, "contact_form.html", user, societe=societe_visible(db, societe_id, p), contact=None,
                    erreur=exc.detail, valeurs={**data.model_dump(), "telephones": telephones})
    return RedirectResponse(f"/app/societes/{societe_id}", status_code=303)


@router.get("/contacts/{contact_id}", response_class=HTMLResponse)
def contact_fiche(request: Request, contact_id: int, db: Session = Depends(get_db),
                  user: WebUser = Depends(get_web_user)):
    """Fiche 360° du contact : coordonnées, tickets, journal d'appels et entrées de journal."""
    contact = api_societes.charger_contact(db, contact_id, user.principal)
    fiche = api_societes.fiche_contact(db, contact)
    ouverts = [t for t in fiche.tickets if t.statut in m.STATUTS_OUVERTS]
    return page(request, "contact.html", user, contact=contact, fiche=fiche, ouverts=ouverts)


@router.post("/contacts/{contact_id}/appels")
def contact_appel(contact_id: int, resume: str = Form(...), sens: str = Form("entrant"), minutes: str = Form(""),
                  ticket: str = Form(""), db: Session = Depends(get_db), user: WebUser = Depends(get_web_user)):
    """Enregistre un appel du contact ; le résumé va au ticket choisi (par défaut : son dernier ticket ouvert)."""
    p = _ecrivain(user, Roles.INTERACTION_WRITERS)
    duree = int(float(minutes.replace(",", ".")) * 60) if minutes.strip() else None
    data = s.AppelIn(contact_id=contact_id, resume=resume, sens=sens, duree_secondes=duree,
                     agent=user.principal.name, ticket=ticket if ticket and ticket != "__aucun__" else None)
    if ticket == "__aucun__":
        contact = api_societes.charger_contact(db, contact_id, p)
        api_interactions.creer_interaction(
            s.InteractionIn(societe_id=contact.societe_id, contact_id=contact_id, motif="Appel", resume=resume,
                            sens=sens, duree_secondes=duree, agent=user.principal.name), db, p)
    else:
        api_interactions.enregistrer_appel(data, db, p)
    return RedirectResponse(f"/app/contacts/{contact_id}", status_code=303)


@router.get("/contacts/{contact_id}/modifier", response_class=HTMLResponse)
def contact_edition(request: Request, contact_id: int, db: Session = Depends(get_db),
                    user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.REFERENTIAL_WRITERS)
    contact = db.get(m.Contact, contact_id)
    if contact is None:
        raise HTTPException(404, "Contact introuvable")
    soc = societe_visible(db, contact.societe_id, p)
    valeurs = {"prenom": contact.prenom, "nom": contact.nom, "email": contact.email, "fonction": contact.fonction,
               "autorise": contact.autorise, "telephones": "\n".join(t.numero for t in contact.telephones)}
    return page(request, "contact_form.html", user, societe=soc, contact=contact, erreur=None, valeurs=valeurs)


@router.post("/contacts/{contact_id}/modifier")
def contact_enregistrer(request: Request, contact_id: int, prenom: str = Form(...), nom: str = Form(...),
                        email: str = Form(""), fonction: str = Form(""), autorise: str = Form(""),
                        telephones: str = Form(""), db: Session = Depends(get_db),
                        user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.REFERENTIAL_WRITERS)
    data = s.ContactPatch(prenom=prenom, nom=nom, email=email or "", fonction=fonction or "",
                          autorise=bool(autorise), telephones=_lignes(telephones))
    try:
        contact = api_societes.modifier_contact(contact_id, data, db, p)
    except HTTPException as exc:
        db.rollback()
        contact = db.get(m.Contact, contact_id)
        if contact is None:
            raise
        return page(request, "contact_form.html", user, societe=societe_visible(db, contact.societe_id, p),
                    contact=contact, erreur=exc.detail, valeurs={**data.model_dump(), "telephones": telephones})
    return RedirectResponse(f"/app/societes/{contact.societe_id}", status_code=303)


# ---------- Contrats ----------

def _date_form(texte: str) -> datetime | None:
    texte = texte.strip()
    return datetime.strptime(texte, "%Y-%m-%d").replace(tzinfo=timezone.utc) if texte else None


def _valeurs_contrat(ct: m.Contrat | None) -> dict:
    if ct is None:
        return {"solutions": [], "niveau_service": "Standard", "delai_p1_heures": 4, "delai_p2_heures": 8,
                "delai_p3_heures": 24, "delai_p4_heures": 72, "statut": "actif"}
    v = {c: getattr(ct, c) for c in ("reference", "solutions", "niveau_service", "delai_p1_heures", "delai_p2_heures",
                                     "delai_p3_heures", "delai_p4_heures", "statut")}
    v["date_debut"] = ct.date_debut.strftime("%Y-%m-%d") if ct.date_debut else ""
    v["date_fin"] = ct.date_fin.strftime("%Y-%m-%d") if ct.date_fin else ""
    return v


def _contrat_depuis_form(db: Session, form) -> dict:
    """Lit le formulaire de contrat ; ajoute au catalogue les nouveaux produits saisis."""
    solutions = [x for x in form.getlist("solutions") if x]
    for nom in re.split(r"[,;\n]", form.get("nouveaux_produits", "")):
        nom = nom.strip()
        if nom:
            produit = api_societes.ajouter_produit(s.ProduitIn(nom=nom), db)
            if produit.nom not in solutions:
                solutions.append(produit.nom)
    if not solutions:
        raise HTTPException(422, "Cochez au moins un produit")
    return {
        "reference": form.get("reference", "").strip(),
        "solutions": solutions,
        "niveau_service": form.get("niveau_service", "").strip(),
        **{f"delai_p{i}_heures": int(form.get(f"delai_p{i}_heures") or 0) for i in range(1, 5)},
        "statut": form.get("statut", "actif"),
        "date_debut": _date_form(form.get("date_debut", "")),
        "date_fin": _date_form(form.get("date_fin", "")),
    }


def _form_contrat(request, user, db, soc, contrat, valeurs, erreur=None):
    return page(request, "contrat_form.html", user, societe=soc, contrat=contrat, valeurs=valeurs, erreur=erreur,
                catalogue=api_societes.catalogue(db))


@router.get("/societes/{societe_id}/contrats/nouveau", response_class=HTMLResponse)
def contrat_nouveau(request: Request, societe_id: int, db: Session = Depends(get_db),
                    user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.REFERENTIAL_WRITERS)
    return _form_contrat(request, user, db, societe_visible(db, societe_id, p), None, _valeurs_contrat(None))


@router.post("/societes/{societe_id}/contrats/nouveau")
async def contrat_creer(request: Request, societe_id: int, db: Session = Depends(get_db),
                        user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.REFERENTIAL_WRITERS)
    form = await request.form()
    try:
        data = s.ContratIn(**_contrat_depuis_form(db, form))
        api_societes.creer_contrat(societe_id, data, db, p)
    except (HTTPException, ValueError) as exc:
        db.rollback()
        valeurs = {**form, "solutions": form.getlist("solutions")}
        return _form_contrat(request, user, db, societe_visible(db, societe_id, p), None, valeurs,
                             getattr(exc, "detail", str(exc)))
    return RedirectResponse(f"/app/societes/{societe_id}", status_code=303)


@router.get("/contrats/{contrat_id}/modifier", response_class=HTMLResponse)
def contrat_edition(request: Request, contrat_id: int, db: Session = Depends(get_db),
                    user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.REFERENTIAL_WRITERS)
    contrat = db.get(m.Contrat, contrat_id)
    if contrat is None:
        raise HTTPException(404, "Contrat introuvable")
    soc = societe_visible(db, contrat.societe_id, p)
    return _form_contrat(request, user, db, soc, contrat, _valeurs_contrat(contrat))


@router.post("/contrats/{contrat_id}/modifier")
async def contrat_enregistrer(request: Request, contrat_id: int, db: Session = Depends(get_db),
                              user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.REFERENTIAL_WRITERS)
    contrat = db.get(m.Contrat, contrat_id)
    if contrat is None:
        raise HTTPException(404, "Contrat introuvable")
    soc = societe_visible(db, contrat.societe_id, p)
    form = await request.form()
    try:
        data = s.ContratPatch(**_contrat_depuis_form(db, form))
        api_societes.modifier_contrat(contrat_id, data, db, p)
    except (HTTPException, ValueError) as exc:
        db.rollback()
        valeurs = {**form, "solutions": form.getlist("solutions")}
        return _form_contrat(request, user, db, soc, contrat, valeurs, getattr(exc, "detail", str(exc)))
    return RedirectResponse(f"/app/societes/{soc.id}", status_code=303)


@router.get("/societes/{societe_id}", response_class=HTMLResponse)
def societe(request: Request, societe_id: int, contact: int | None = None, db: Session = Depends(get_db),
            user: WebUser = Depends(get_web_user)):
    p = user.principal
    soc = societe_visible(db, societe_id, p)
    tickets = api_societes.lister_tickets_societe(societe_id, False, db, p)
    interactions = api_societes.lister_interactions(societe_id, False, db, p)
    return page(request, "societe.html", user, societe=soc, tickets=tickets, interactions=interactions,
                contrats=soc.contrats, contact_appelant=contact)


@router.get("/fiche", response_class=HTMLResponse)
def fiche(request: Request, telephone: str = Query(...), db: Session = Depends(get_db),
          user: WebUser = Depends(get_web_user)):
    """Remontée de fiche : URL ouverte par Nimbus lors d'un appel entrant."""
    try:
        res = api_societes.rechercher_par_telephone(telephone, db, user.principal)
    except HTTPException as exc:
        return page(request, "erreur.html", user, titre="Numéro illisible", message=exc.detail)
    if not res.trouve:
        return page(request, "fiche_inconnue.html", user, numero=res.numero)
    url = f"/app/contacts/{res.contact.id}" if res.contact else f"/app/societes/{res.societe.id}"
    return RedirectResponse(url, status_code=303)


@router.get("/appel", response_class=HTMLResponse)
def reprise_appel(request: Request, societe: str = "", ticket: str = "", db: Session = Depends(get_db),
                  user: WebUser = Depends(get_web_user)):
    """Écran de reprise d'appel, ouvert par Nimbus (Conversation Context) au transfert du Virtual User.

    societe = NXO_SocieteId, ticket = NXO_NumeroTicket ; l'un ou l'autre peut être vide
    (ou rester sous la forme $(…) si Nimbus n'a pas remplacé le paramètre).
    """
    p = user.principal
    ref = ticket.strip().upper()
    tk = None
    if re.fullmatch(r"TCK-\d{4}-\d+|\d+", ref):
        try:
            tk = api_tickets.charger_ticket(db, ref, p)
        except HTTPException:
            tk = None
    societe_id = tk.societe_id if tk else (int(societe) if societe.strip().isdigit() else None)
    if societe_id is None:
        return RedirectResponse("/app/societes", status_code=303)
    soc = societe_visible(db, societe_id, p)

    interactions = list(db.scalars(
        select(m.Interaction).where(m.Interaction.societe_id == soc.id).order_by(m.Interaction.cree_le.desc()).limit(10)
    ))
    # Ce que l'IA a enregistré juste avant le transfert : le dernier appel lié au ticket, sinon le dernier appel.
    resume_ia = next((i for i in interactions if tk and i.ticket_id == tk.id), None) or (
        interactions[0] if interactions else None)
    contact = (tk.contact if tk else None) or (
        db.get(m.Contact, resume_ia.contact_id) if resume_ia and resume_ia.contact_id else None)
    ouverts = api_societes.tickets_ouverts(db, soc.id)
    autres = [t for t in ouverts if not tk or t.id != tk.id]
    return page(request, "appel.html", user, societe=soc, ticket=tk, ticket_demande=ref if ref and not tk else "",
                contact=contact, contrat=api_societes.contrat_actif(db, soc.id), resume_ia=resume_ia,
                autres_tickets=autres, nb_ouverts=len(ouverts), derniers_appels=[i for i in interactions if i is not resume_ia][:3])


ECHEANCES = {
    "retard": "En retard",
    "4h": "Dans les 4 h",
    "aujourdhui": "Aujourd'hui",
    "semaine": "Dans les 7 jours",
}
TRIS = {
    "recents": "Plus récents d'abord",
    "anciens": "Plus anciens d'abord",
    "echeance": "Échéance la plus proche",
    "priorite": "Priorité (P1 d'abord)",
    "maj": "Dernière mise à jour",
}


def _jour_paris(texte: str, fin: bool = False) -> datetime | None:
    """Date AAAA-MM-JJ saisie (heure de Paris) → instant UTC de début (ou de fin) de journée."""
    try:
        jour = datetime.strptime(texte.strip(), "%Y-%m-%d").replace(tzinfo=PARIS)
    except ValueError:
        return None
    if fin:
        jour += timedelta(days=1)
    return jour.astimezone(timezone.utc)


@router.get("/tickets", response_class=HTMLResponse)
def tickets_liste(request: Request, statut: str = "ouverts", priorite: str = "", societe_id: str = "",
                  contact_id: str = "", technicien: str = "", solution: str = "", categorie: str = "",
                  cree_du: str = "", cree_au: str = "", echeance: str = "", q: str = "", tri: str = "recents",
                  db: Session = Depends(get_db), user: WebUser = Depends(get_web_user)):
    p = user.principal
    stmt = select(m.Ticket).join(m.Societe, m.Ticket.societe_id == m.Societe.id)
    if statut == "ouverts":
        stmt = stmt.where(m.Ticket.statut.in_(m.STATUTS_OUVERTS))
    elif statut in STATUTS:
        stmt = stmt.where(m.Ticket.statut == statut)
    if priorite:
        stmt = stmt.where(m.Ticket.priorite == priorite)
    if societe_id.isdigit():
        stmt = stmt.where(m.Ticket.societe_id == int(societe_id))
    if contact_id.isdigit():
        cid = int(contact_id)
        lies = select(m.ticket_contacts.c.ticket_id).where(m.ticket_contacts.c.contact_id == cid)
        stmt = stmt.where(or_(m.Ticket.contact_id == cid, m.Ticket.id.in_(lies)))
    if technicien == "moi":
        stmt = stmt.where(m.Ticket.technicien == p.name)
    elif technicien == "aucun":
        stmt = stmt.where(m.Ticket.technicien.is_(None))
    elif technicien:
        stmt = stmt.where(m.Ticket.technicien.ilike(f"%{technicien}%"))
    if solution:
        stmt = stmt.where(m.Ticket.solution == solution)
    if categorie:
        stmt = stmt.where(m.Ticket.categorie == categorie)
    if (debut := _jour_paris(cree_du)) is not None:
        stmt = stmt.where(m.Ticket.cree_le >= debut)
    if (fin := _jour_paris(cree_au, fin=True)) is not None:
        stmt = stmt.where(m.Ticket.cree_le < fin)
    now = datetime.now(timezone.utc)
    if echeance in ECHEANCES:
        stmt = stmt.where(m.Ticket.echeance.is_not(None), m.Ticket.statut.in_(m.STATUTS_OUVERTS))
        if echeance == "retard":
            stmt = stmt.where(m.Ticket.echeance < now)
        else:
            if echeance == "4h":
                limite = now + timedelta(hours=4)
            elif echeance == "aujourdhui":
                limite = _jour_paris(now.astimezone(PARIS).strftime("%Y-%m-%d"), fin=True)
            else:
                limite = now + timedelta(days=7)
            stmt = stmt.where(m.Ticket.echeance >= now, m.Ticket.echeance < limite)
    if q.strip():
        motif = f"%{q.strip()}%"
        stmt = stmt.where(or_(m.Ticket.numero.ilike(motif), m.Ticket.description.ilike(motif),
                              m.Societe.nom.ilike(motif)))
    ordre = {
        "anciens": [m.Ticket.cree_le.asc()],
        "echeance": [m.Ticket.echeance.asc()],
        "priorite": [m.Ticket.priorite.asc(), m.Ticket.echeance.asc()],
        "maj": [m.Ticket.maj_le.desc()],
    }.get(tri, [m.Ticket.cree_le.desc()])
    stmt = stmt.order_by(*ordre).limit(500)
    tickets = db.scalars(filtrer_societes(stmt, p)).unique().all()
    filtres = {"statut": statut, "priorite": priorite, "societe_id": societe_id, "contact_id": contact_id,
               "technicien": technicien, "solution": solution, "categorie": categorie, "cree_du": cree_du,
               "cree_au": cree_au, "echeance": echeance, "q": q, "tri": tri}
    if request.headers.get("HX-Request"):
        return page(request, "_tickets_tableau.html", user, tickets=tickets)
    societes = db.scalars(filtrer_societes(select(m.Societe).order_by(m.Societe.nom), p)).all()
    contacts = [(c, soc.nom) for soc in societes for c in sorted(soc.contacts, key=lambda c: (c.nom, c.prenom))]
    categories = sorted({c for c in db.scalars(select(m.Ticket.categorie).distinct()) if c})
    return page(request, "tickets.html", user, tickets=tickets, societes=societes, contacts=contacts,
                filtres=filtres, techniciens=techniciens(db), produits=api_societes.catalogue(db),
                categories=categories or ["Panne", "Demande", "Question"], ECHEANCES=ECHEANCES, TRIS=TRIS)


@router.get("/tickets/nouveau", response_class=HTMLResponse)
def ticket_nouveau(request: Request, societe_id: int | None = None, contact_id: int | None = None,
                   db: Session = Depends(get_db), user: WebUser = Depends(get_web_user)):
    if societe_id is None:
        societes = db.scalars(filtrer_societes(select(m.Societe).order_by(m.Societe.nom), user.principal)).all()
        return page(request, "ticket_choix_societe.html", user, societes=societes)
    soc = societe_visible(db, societe_id, user.principal)
    return page(request, "ticket_nouveau.html", user, societe=soc, contact_id=contact_id, erreur=None,
                techniciens=techniciens(db), produits=produits_societe(db, soc))


@router.post("/tickets")
def ticket_creer(request: Request, societe_id: int = Form(...), contact_id: str = Form(""), solution: str = Form(...),
                 categorie: str = Form(...), description: str = Form(...), priorite: str = Form("P3"),
                 impact: str = Form(""), urgence: str = Form(""), contacts_lies: list[int] = Form([]),
                 technicien: str = Form(""), technicien_autre: str = Form(""), db: Session = Depends(get_db),
                 user: WebUser = Depends(get_web_user)):
    if technicien == "__autre__":
        technicien = technicien_autre
    try:
        data = s.TicketIn(societe_id=societe_id, contact_id=int(contact_id) if contact_id else None, solution=solution,
                          categorie=categorie, description=description, priorite=priorite, canal="humain",
                          impact=impact or None, urgence=urgence or None,
                          contacts_lies=[c for c in contacts_lies if str(c) != contact_id],
                          technicien=technicien or None)
        ticket = api_tickets.creer_ticket(data, db, _ecrivain(user, Roles.TICKET_WRITERS))
    except (HTTPException, ValueError) as exc:
        soc = societe_visible(db, societe_id, user.principal)
        return page(request, "ticket_nouveau.html", user, societe=soc, contact_id=contact_id,
                    erreur=getattr(exc, "detail", str(exc)), techniciens=techniciens(db),
                    produits=produits_societe(db, soc))
    return RedirectResponse(f"/app/tickets/{ticket.numero}", status_code=303)


@router.get("/tickets/{ref}", response_class=HTMLResponse)
def ticket(request: Request, ref: str, db: Session = Depends(get_db), user: WebUser = Depends(get_web_user)):
    t = api_tickets.charger_ticket(db, ref, user.principal)
    contrat = db.get(m.Contrat, t.contrat_id) if t.contrat_id else None
    return page(request, "ticket.html", user, ticket=t, techniciens=techniciens(db),
                ticket_delai=contrat.delai_heures(t.priorite) if contrat else "?")


@router.post("/tickets/{ref}/commentaires", response_class=HTMLResponse)
def ticket_commenter(request: Request, ref: str, texte: str = Form(...), visible_client: str = Form(""),
                     db: Session = Depends(get_db), user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.TICKET_WRITERS)
    api_tickets.commenter(ref, s.CommentaireIn(texte=texte, visible_client=bool(visible_client)), db, p)
    t = api_tickets.charger_ticket(db, ref, p)
    return page(request, "_historique.html", user, ticket=t)


@router.post("/tickets/{ref}/modifier")
def ticket_modifier(ref: str, statut: str = Form(...), technicien: str = Form(""), technicien_autre: str = Form(""),
                    commentaire: str = Form(""), impact: str = Form(""), urgence: str = Form(""),
                    priorite: str = Form(""), db: Session = Depends(get_db), user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.TICKET_WRITERS)
    t = api_tickets.charger_ticket(db, ref, p)
    if technicien == "__autre__":
        technicien = technicien_autre
    data = s.TicketPatch(statut=statut, technicien=technicien, commentaire=commentaire or None,
                         impact=impact or None, urgence=urgence or None, priorite=priorite or None)
    api_tickets.modifier_ticket(ref, data, db, p)
    return RedirectResponse(f"/app/tickets/{t.numero}", status_code=303)


@router.post("/tickets/{ref}/journal")
def ticket_journal(ref: str, type: str = Form("mise_a_jour_client"), texte: str = Form(...),
                   contact_id: str = Form(""), visible_client: str = Form(""), db: Session = Depends(get_db),
                   user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.INTERACTION_WRITERS)
    t = api_tickets.charger_ticket(db, ref, p)
    appel = s.AppelDetails(agent=user.principal.name) if type == "resume_appel" else None
    data = s.JournalIn(type=type, texte=texte, contact_id=int(contact_id) if contact_id else None,
                       visible_client=bool(visible_client) if type != "note_interne" else False, appel=appel)
    api_tickets.journaliser(t, data, db, p)
    return RedirectResponse(f"/app/tickets/{t.numero}#historique", status_code=303)


@router.post("/tickets/{ref}/contacts")
def ticket_lier_contact(ref: str, contact_id: int = Form(...), db: Session = Depends(get_db),
                        user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.TICKET_WRITERS)
    t = api_tickets.ajouter_contact(ref, s.ContactLienIn(contact_id=contact_id), db, p)
    return RedirectResponse(f"/app/tickets/{t.numero}", status_code=303)


@router.post("/tickets/{ref}/contacts/{contact_id}/retirer")
def ticket_retirer_contact(ref: str, contact_id: int, db: Session = Depends(get_db),
                           user: WebUser = Depends(get_web_user)):
    p = _ecrivain(user, Roles.TICKET_WRITERS)
    t = api_tickets.retirer_contact(ref, contact_id, db, p)
    return RedirectResponse(f"/app/tickets/{t.numero}", status_code=303)


@router.post("/interactions/{interaction_id}/rappel-fait", response_class=HTMLResponse)
def rappel_fait(interaction_id: int, db: Session = Depends(get_db), user: WebUser = Depends(get_web_user)):
    api_interactions.rappel_fait(interaction_id, db, _ecrivain(user, Roles.INTERACTION_WRITERS))
    return HTMLResponse("")


def _ecrivain(user: WebUser, roles: set[str]):
    if not user.principal.has_any_role(*roles):
        raise HTTPException(403, "Votre rôle ne permet pas cette modification")
    return user.principal


@router.get("/utilisateurs", response_class=HTMLResponse)
def utilisateurs(request: Request, db: Session = Depends(get_db), user: WebUser = Depends(get_web_user),
                 settings: Settings = Depends(get_settings)):
    if Roles.ADMIN not in user.principal.roles:
        raise HTTPException(403, "Page réservée aux administrateurs")
    liste = db.scalars(select(m.Utilisateur).order_by(m.Utilisateur.derniere_connexion.desc())).all()
    portail = "https://entra.microsoft.com/#view/Microsoft_AAD_IAM/StartboardApplicationsMenuBlade/~/AppAppsPreview"
    return page(request, "utilisateurs.html", user, utilisateurs=liste, portail=portail,
                api_client_id=settings.api_client_id)


@router.post("/utilisateurs/ingenieurs")
def ajouter_ingenieur(nom: str = Form(...), email: str = Form(""), db: Session = Depends(get_db),
                      user: WebUser = Depends(get_web_user)):
    """Ajoute un ingénieur à la liste des techniciens avant sa première connexion."""
    if Roles.ADMIN not in user.principal.roles:
        raise HTTPException(403, "Réservé aux administrateurs")
    nom = nom.strip()
    if nom and not db.scalars(select(m.Utilisateur).where(m.Utilisateur.nom == nom)).first():
        db.add(m.Utilisateur(object_id=f"manuel-{secrets.token_hex(8)}", nom=nom, email=email.strip() or None,
                             roles=[Roles.SUPPORT], groupes=[]))
        db.commit()
    return RedirectResponse("/app/utilisateurs", status_code=303)


@router.post("/utilisateurs/{object_id}/retirer")
def retirer_ingenieur(object_id: str, db: Session = Depends(get_db), user: WebUser = Depends(get_web_user)):
    """Retire de la liste un ingénieur ajouté à la main (pas encore connecté)."""
    if Roles.ADMIN not in user.principal.roles:
        raise HTTPException(403, "Réservé aux administrateurs")
    u = db.get(m.Utilisateur, object_id)
    if u is not None and object_id.startswith("manuel-"):
        db.delete(u)
        db.commit()
    return RedirectResponse("/app/utilisateurs", status_code=303)
