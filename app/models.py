"""Modèle de données du CRM support."""
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Table, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def maintenant() -> datetime:
    return datetime.now(timezone.utc)


STATUTS_OUVERTS = ("nouveau", "en_cours", "en_attente_client")

# Types d'entrées du journal d'un ticket
TYPES_JOURNAL = {
    "resume_appel": "Résumé d'appel",
    "mise_a_jour_client": "Update NXO",  # information de NXO au client (clé conservée pour l'existant)
    "update_client": "Update client",  # information complémentaire apportée par le client
    "note_interne": "Note interne",
    "commentaire": "Commentaire",
    "changement_statut": "Changement",
}

# Priorité selon impact × urgence (matrice ITIL 3 × 3)
NIVEAUX = ("eleve", "moyen", "faible")
MATRICE_PRIORITE = {
    ("eleve", "eleve"): "P1", ("eleve", "moyen"): "P2", ("moyen", "eleve"): "P2",
    ("eleve", "faible"): "P3", ("moyen", "moyen"): "P3", ("faible", "eleve"): "P3",
    ("moyen", "faible"): "P4", ("faible", "moyen"): "P4", ("faible", "faible"): "P4",
}


class Societe(Base):
    __tablename__ = "societes"

    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(200), index=True)
    # ID du groupe Entra ID de l'équipe qui suit ce client (vide = visible de tous)
    equipe: Mapped[str | None] = mapped_column(String(64), index=True)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)

    telephones: Mapped[list["SocieteTelephone"]] = relationship(
        back_populates="societe", cascade="all, delete-orphan", lazy="selectin"
    )
    contacts: Mapped[list["Contact"]] = relationship(back_populates="societe", cascade="all, delete-orphan")
    contrats: Mapped[list["Contrat"]] = relationship(back_populates="societe", cascade="all, delete-orphan")


class SocieteTelephone(Base):
    __tablename__ = "societe_telephones"

    id: Mapped[int] = mapped_column(primary_key=True)
    societe_id: Mapped[int] = mapped_column(ForeignKey("societes.id", ondelete="CASCADE"), index=True)
    numero: Mapped[str] = mapped_column(String(20), index=True)  # E.164
    libelle: Mapped[str | None] = mapped_column(String(100))

    societe: Mapped[Societe] = relationship(back_populates="telephones")


class Contact(Base):
    __tablename__ = "contacts"

    id: Mapped[int] = mapped_column(primary_key=True)
    societe_id: Mapped[int] = mapped_column(ForeignKey("societes.id", ondelete="CASCADE"), index=True)
    prenom: Mapped[str] = mapped_column(String(100))
    nom: Mapped[str] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(200))
    fonction: Mapped[str | None] = mapped_column(String(100))
    autorise: Mapped[bool] = mapped_column(Boolean, default=True)  # peut ouvrir des tickets

    societe: Mapped[Societe] = relationship(back_populates="contacts")
    telephones: Mapped[list["ContactTelephone"]] = relationship(
        back_populates="contact", cascade="all, delete-orphan", lazy="selectin"
    )


class ContactTelephone(Base):
    __tablename__ = "contact_telephones"

    id: Mapped[int] = mapped_column(primary_key=True)
    contact_id: Mapped[int] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    numero: Mapped[str] = mapped_column(String(20), index=True)  # E.164

    contact: Mapped[Contact] = relationship(back_populates="telephones")


class Contrat(Base):
    __tablename__ = "contrats"

    id: Mapped[int] = mapped_column(primary_key=True)
    societe_id: Mapped[int] = mapped_column(ForeignKey("societes.id", ondelete="CASCADE"), index=True)
    reference: Mapped[str] = mapped_column(String(50))
    solutions: Mapped[list[str]] = mapped_column(JSON, default=list)
    niveau_service: Mapped[str] = mapped_column(String(50))
    delai_p1_heures: Mapped[int] = mapped_column(Integer, default=4)
    delai_p2_heures: Mapped[int] = mapped_column(Integer, default=8)
    delai_p3_heures: Mapped[int] = mapped_column(Integer, default=24)
    delai_p4_heures: Mapped[int] = mapped_column(Integer, default=72)
    statut: Mapped[str] = mapped_column(String(20), default="actif")
    date_debut: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    date_fin: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    societe: Mapped[Societe] = relationship(back_populates="contrats")

    def delai_heures(self, priorite: str) -> int:
        return getattr(self, f"delai_{priorite.lower()}_heures")


ticket_contacts = Table(
    "ticket_contacts",
    Base.metadata,
    Column("ticket_id", ForeignKey("tickets.id", ondelete="CASCADE"), primary_key=True),
    Column("contact_id", ForeignKey("contacts.id", ondelete="CASCADE"), primary_key=True),
)


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[str | None] = mapped_column(String(30), unique=True, index=True)
    societe_id: Mapped[int] = mapped_column(ForeignKey("societes.id"), index=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id"))
    contrat_id: Mapped[int | None] = mapped_column(ForeignKey("contrats.id"))
    solution: Mapped[str] = mapped_column(String(50))
    categorie: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text)
    priorite: Mapped[str] = mapped_column(String(2), default="P3")
    statut: Mapped[str] = mapped_column(String(30), default="nouveau", index=True)
    technicien: Mapped[str | None] = mapped_column(String(200))
    canal: Mapped[str] = mapped_column(String(20))
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)
    maj_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant, onupdate=maintenant)
    echeance: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    impact: Mapped[str | None] = mapped_column(String(10))  # eleve | moyen | faible
    urgence: Mapped[str | None] = mapped_column(String(10))

    societe: Mapped[Societe] = relationship(lazy="joined")
    contact: Mapped[Contact | None] = relationship(lazy="joined")  # demandeur
    contacts_lies: Mapped[list[Contact]] = relationship(secondary=ticket_contacts, lazy="selectin",
                                                        order_by="Contact.nom")
    historique: Mapped[list["TicketEvenement"]] = relationship(
        back_populates="ticket", cascade="all, delete-orphan", order_by="TicketEvenement.date", lazy="selectin"
    )


class TicketEvenement(Base):
    __tablename__ = "ticket_historique"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), index=True)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)
    auteur: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(30))  # voir TYPES_JOURNAL
    texte: Mapped[str] = mapped_column(Text)
    visible_client: Mapped[bool] = mapped_column(Boolean, default=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), index=True)
    interaction_id: Mapped[int | None] = mapped_column(Integer)

    ticket: Mapped[Ticket] = relationship(back_populates="historique")
    contact: Mapped[Contact | None] = relationship(lazy="joined")

    @property
    def contact_nom(self) -> str | None:
        return f"{self.contact.prenom} {self.contact.nom}" if self.contact else None


class Interaction(Base):
    """Une interaction client (appel, e-mail…) et, si besoin, un rappel à faire."""

    __tablename__ = "interactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    societe_id: Mapped[int] = mapped_column(ForeignKey("societes.id"), index=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id"))
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id"))
    canal: Mapped[str] = mapped_column(String(20))
    motif: Mapped[str] = mapped_column(String(200))
    resume: Mapped[str | None] = mapped_column(Text)
    date_rappel: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    rappel_fait: Mapped[bool] = mapped_column(Boolean, default=False)
    # Détails d'appel
    sens: Mapped[str | None] = mapped_column(String(10))  # entrant | sortant
    numero: Mapped[str | None] = mapped_column(String(20))
    debut: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duree_secondes: Mapped[int | None] = mapped_column(Integer)
    transcription: Mapped[str | None] = mapped_column(Text)
    nimbus_session_id: Mapped[str | None] = mapped_column(String(100))
    agent: Mapped[str | None] = mapped_column(String(200))  # agent du centre d'appel qui a pris l'appel
    auteur: Mapped[str] = mapped_column(String(200))
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)

    contact: Mapped[Contact | None] = relationship(lazy="joined")
    ticket: Mapped[Ticket | None] = relationship(lazy="joined")


class WebSession(Base):
    """Session de l'interface web : cache de jetons MSAL (le navigateur ne garde qu'un identifiant)."""

    __tablename__ = "web_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    maj_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant, onupdate=maintenant)


class Utilisateur(Base):
    """Utilisateur vu par le CRM lors de sa connexion à l'interface web (les comptes sont gérés dans Entra ID)."""

    __tablename__ = "utilisateurs"

    object_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    nom: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(200))
    roles: Mapped[list[str]] = mapped_column(JSON, default=list)
    groupes: Mapped[list[str]] = mapped_column(JSON, default=list)
    premiere_connexion: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)
    derniere_connexion: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=maintenant)


PRODUITS_PAR_DEFAUT = ("Teams", "Zoom", "Webex", "Alcatel", "Contact Center")


class Produit(Base):
    """Catalogue des solutions qu'un contrat peut couvrir."""

    __tablename__ = "produits"

    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(100), unique=True)
