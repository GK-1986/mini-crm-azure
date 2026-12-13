"""Cloisonnement des données : qui voit quelles sociétés."""
from fastapi import HTTPException
from sqlalchemy import Select, or_
from sqlalchemy.orm import Session

from app.auth import Principal, Roles
from app.models import Societe


def voit_tout(p: Principal) -> bool:
    # Les applications (ScreenPop, CallLogger, MCP) travaillent pour tout le centre d'appel.
    return p.is_application or Roles.ADMIN in p.roles


def filtrer_societes(stmt: Select, p: Principal) -> Select:
    """Restreint une requête sur Societe aux sociétés de l'équipe de l'utilisateur."""
    if voit_tout(p):
        return stmt
    return stmt.where(or_(Societe.equipe.is_(None), Societe.equipe.in_(p.groups or {"-"})))


def societe_visible(db: Session, societe_id: int, p: Principal) -> Societe:
    societe = db.get(Societe, societe_id)
    if societe is None or not (voit_tout(p) or societe.equipe is None or societe.equipe in p.groups):
        raise HTTPException(404, "Société introuvable")
    return societe


NOM_ASSISTANT_IA = "Assistant IA Luware"


def auteur(p: Principal) -> str:
    """Nom affiché dans l'historique. Le serveur MCP (seule application avec CRM.Ticket.ReadWrite)
    est l'assistant vocal du Virtual User Nimbus."""
    if p.is_application and Roles.TICKET_READWRITE in p.roles:
        return NOM_ASSISTANT_IA
    if p.is_application:
        return p.name if p.name.startswith("CRM-") else f"Application {p.name or p.object_id}"
    return p.name or p.object_id
