"""Schémas d'entrée et de sortie de l'API (visibles dans /docs)."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Priorite = Literal["P1", "P2", "P3", "P4"]
StatutTicket = Literal["nouveau", "en_cours", "en_attente_client", "resolu", "clos"]
Canal = Literal["ia", "humain", "portail"]
Solution = str  # nom d'un produit du catalogue (GET /api/produits)
StatutContrat = Literal["actif", "suspendu", "expire"]
CanalInteraction = Literal["telephone", "email", "portail", "chat", "autre"]


class Lecture(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Sociétés et contacts ----------

class TelephoneOut(Lecture):
    numero: str
    libelle: str | None = None


class ContactTelephoneOut(Lecture):
    numero: str


class ContactOut(Lecture):
    id: int
    societe_id: int
    prenom: str
    nom: str
    email: str | None
    fonction: str | None
    autorise: bool
    telephones: list[ContactTelephoneOut]


class SocieteResume(Lecture):
    id: int
    nom: str
    telephones: list[TelephoneOut]


class SocieteOut(SocieteResume):
    equipe: str | None
    contacts: list[ContactOut] = []


class TelephoneIn(BaseModel):
    numero: str = Field(examples=["+33 1 23 45 67 89"])
    libelle: str | None = Field(None, examples=["Standard"])


class SocieteIn(BaseModel):
    nom: str
    equipe: str | None = Field(None, description="ID du groupe Entra ID de l'équipe en charge")
    telephones: list[TelephoneIn] = []


class ContactIn(BaseModel):
    prenom: str
    nom: str
    email: str | None = None
    fonction: str | None = None
    autorise: bool = True
    telephones: list[str] = []


class SocietePatch(BaseModel):
    nom: str | None = None
    equipe: str | None = None
    telephones: list[TelephoneIn] | None = Field(None, description="Remplace la liste des numéros")


class ContactPatch(BaseModel):
    prenom: str | None = None
    nom: str | None = None
    email: str | None = None
    fonction: str | None = None
    autorise: bool | None = None
    telephones: list[str] | None = Field(None, description="Remplace la liste des numéros")


# ---------- Contrats ----------

class ContratIn(BaseModel):
    reference: str
    solutions: list[Solution]
    niveau_service: str = Field(examples=["Gold"])
    delai_p1_heures: int = 4
    delai_p2_heures: int = 8
    delai_p3_heures: int = 24
    delai_p4_heures: int = 72
    statut: StatutContrat = "actif"
    date_debut: datetime | None = None
    date_fin: datetime | None = None


class ContratPatch(BaseModel):
    reference: str | None = None
    solutions: list[Solution] | None = None
    niveau_service: str | None = None
    delai_p1_heures: int | None = None
    delai_p2_heures: int | None = None
    delai_p3_heures: int | None = None
    delai_p4_heures: int | None = None
    statut: StatutContrat | None = None
    date_debut: datetime | None = None
    date_fin: datetime | None = None


class ProduitIn(BaseModel):
    nom: str = Field(min_length=1, max_length=100)


class ProduitOut(Lecture):
    id: int
    nom: str


class ContratOut(ContratIn, Lecture):
    id: int
    societe_id: int
    solutions: list[str]
    statut: str


# ---------- Tickets ----------

class EvenementOut(Lecture):
    date: datetime
    auteur: str
    type: str
    texte: str
    visible_client: bool


class TicketResume(Lecture):
    id: int
    numero: str
    societe_id: int
    solution: str
    categorie: str
    priorite: str
    statut: str
    technicien: str | None
    cree_le: datetime
    maj_le: datetime
    echeance: datetime | None


class TicketOut(TicketResume):
    description: str
    canal: str
    contact: ContactOut | None
    societe: SocieteResume
    historique: list[EvenementOut]


class TicketIn(BaseModel):
    societe_id: int
    contact_id: int | None = None
    telephone_appelant: str | None = Field(
        None, description="Si contact_id est vide, le contact est retrouvé par ce numéro"
    )
    solution: Solution
    categorie: str = Field(examples=["Panne", "Demande", "Question"])
    description: str
    priorite: Priorite = "P3"
    canal: Canal | None = Field(None, description="Par défaut : ia pour une application, humain pour un utilisateur")
    technicien: str | None = None


class TicketPatch(BaseModel):
    statut: StatutTicket | None = None
    priorite: Priorite | None = None
    technicien: str | None = Field(None, description="Nom du technicien ; chaîne vide pour désassigner")
    commentaire: str | None = Field(None, description="Texte ajouté à l'historique avec le changement")
    visible_client: bool = True


class CommentaireIn(BaseModel):
    texte: str
    visible_client: bool = True


# ---------- Interactions et rappels ----------

class InteractionIn(BaseModel):
    societe_id: int | None = Field(None, description="Facultatif si numero permet de retrouver la société")
    contact_id: int | None = None
    ticket_id: int | None = None
    canal: CanalInteraction = "telephone"
    motif: str
    resume: str | None = None
    date_rappel: datetime | None = Field(None, description="Date de rappel souhaitée par le client")
    sens: Literal["entrant", "sortant"] | None = None
    numero: str | None = None
    debut: datetime | None = None
    duree_secondes: int | None = None
    transcription: str | None = None
    nimbus_session_id: str | None = None


class InteractionOut(Lecture):
    id: int
    societe_id: int
    contact_id: int | None
    ticket_id: int | None
    canal: str
    motif: str
    resume: str | None
    date_rappel: datetime | None
    rappel_fait: bool
    sens: str | None
    numero: str | None
    debut: datetime | None
    duree_secondes: int | None
    transcription: str | None
    nimbus_session_id: str | None
    auteur: str
    cree_le: datetime


# ---------- Recherche par téléphone ----------

class RechercheTelephone(BaseModel):
    numero: str
    trouve: bool
    societe: SocieteResume | None = None
    contact: ContactOut | None = None
    contact_autorise: bool | None = None
    contrat_actif: ContratOut | None = None
    tickets_ouverts: list[TicketResume] = []
