# API du cas d'usage support (Nimbus + MCP + CRM)

Scénario : un client appelle le centre d'appel Nimbus pour **créer un ticket** ou **connaître l'avancement** d'un ticket.
L'agent IA s'appuie sur votre serveur MCP, qui appelle cette API avec le jeton de **CRM-MCP** (rôle `CRM.Ticket.ReadWrite`).

La documentation interactive complète est sur `https://<crm>/docs`.

## Enchaînement type

1. **Identifier l'appelant** : `GET /api/societes/recherche?telephone=+33639980101`
   → société, contact reconnu et s'il est autorisé, contrat actif, tickets ouverts.
   Si `trouve` vaut `false`, demander le nom de la société : `GET /api/societes?nom=acme`.
2. **Suivi d'un ticket** : `GET /api/tickets/TCK-2026-000001?vue_client=true`
   → statut, technicien, échéance et seulement l'historique visible du client.
3. **Création d'un ticket** : `POST /api/tickets`

   ```json
   {
     "societe_id": 1,
     "telephone_appelant": "+33639980101",
     "solution": "Teams",
     "categorie": "Panne",
     "description": "Plus aucun appel entrant depuis ce matin.",
     "priorite": "P2"
   }
   ```

   Le CRM retrouve le contact par son numéro, refuse si le contact n'est pas autorisé (403)
   ou si aucun contrat actif ne couvre la solution (422), puis calcule l'échéance selon le contrat.
   `canal` vaut `ia` par défaut pour une application.
4. **Ajouter une précision** : `POST /api/tickets/{id ou numéro}/commentaires` avec `{"texte": "…", "visible_client": true}`.
5. **Demande de rappel** : `POST /api/interactions` avec `motif`, `date_rappel` et `societe_id` (ou `numero`).
6. **Journal de l'appel** (CRM-CallLogger, en fin d'appel) : `POST /api/interactions`

   ```json
   {
     "numero": "+33639980101",
     "sens": "entrant",
     "debut": "2026-12-11T09:00:00+01:00",
     "duree_secondes": 240,
     "motif": "Suivi de ticket",
     "ticket_id": 1,
     "resume": "Résumé produit par Nimbus",
     "transcription": "…",
     "nimbus_session_id": "…"
   }
   ```

## Modèle ITSM : contacts, journal du ticket et résumés d'appel

- **Chaque contact a un identifiant** (`id`) et appartient à une société. Sa fiche 360° :
  `GET /api/contacts/{id}` ou `GET /api/contacts/recherche?telephone=…`
  → coordonnées, société, tickets (rôle `demandeur` ou `lie`), journal d'appels et activité sur les tickets.
- **Demandeur et contacts liés** : le ticket a un demandeur (`contact`) et des `contacts_lies`, d'autres contacts
  de la même société qui peuvent appeler pour suivre ou modifier le ticket.
  `POST /api/tickets/{ref}/contacts` `{"contact_id": 2}` les lie, `DELETE /api/tickets/{ref}/contacts/{id}` les retire.
  Un contact d'une autre société est refusé (422).
- **Priorité ITIL** : `impact` et `urgence` (`eleve`, `moyen`, `faible`) calculent la priorité
  (Élevé × Élevé = P1, Élevé × Moyen = P2, Moyen × Moyen = P3, Faible × Faible = P4…) et l'échéance du contrat.
- **Journal du ticket** : `POST /api/tickets/{ref}/journal` (rôles ticket + `CRM.CallLog.ReadWrite`)

  ```json
  {
    "type": "resume_appel",
    "texte": "Le client demande un point d'avancement.",
    "appel": {"numero": "+33639980102", "sens": "entrant", "duree_secondes": 95, "agent": "Agent IA Nimbus"}
  }
  ```

  `type` : `resume_appel`, `mise_a_jour_client` (« Update NXO » : information de NXO au client), `update_client` (« Update client » : information complémentaire apportée par le client), `note_interne` (jamais visible du client) ou `commentaire`.
  Le contact est retrouvé par `contact_id`, `telephone` ou `appel.numero` ; s'il n'était pas encore sur le ticket,
  il y est lié. Un résumé d'appel crée aussi l'appel dans le journal d'appels du contact.
- **Résumé d'appel Nimbus sans numéro de ticket** : `POST /api/appels` (CRM-CallLogger, via Power Automate)

  ```json
  {
    "numero": "+33639980101",
    "resume": "Résumé produit par Nimbus Companion",
    "sens": "entrant",
    "debut": "2026-12-13T09:00:00+01:00",
    "duree_secondes": 240,
    "agent": "Agent IA Nimbus",
    "transcription": "…",
    "ticket": null
  }
  ```

  Avec `ticket`, le résumé va dans ce ticket. Sinon il va dans le dernier ticket ouvert du contact (demandeur
  ou lié), sinon seulement dans son journal d'appels. La réponse indique `ticket_numero`.

## Toutes les routes

| Méthode | Route | Rôles autorisés |
| --- | --- | --- |
| GET | `/api/societes/recherche?telephone=` | tous |
| GET | `/api/societes?nom=` | tous |
| GET | `/api/societes/{id}` | tous |
| GET | `/api/societes/{id}/contrats` | tous |
| GET | `/api/societes/{id}/tickets?ouverts=true` | tous |
| GET | `/api/societes/{id}/interactions?rappels_a_faire=true` | tous |
| GET | `/api/tickets/{id ou numéro}?vue_client=true` | tous |
| POST | `/api/tickets` | Admin, Manager, Commercial, Ticket.ReadWrite |
| PATCH | `/api/tickets/{id ou numéro}` (statut, priorité, technicien) | Admin, Manager, Commercial, Ticket.ReadWrite |
| POST | `/api/tickets/{id ou numéro}/commentaires` | Admin, Manager, Commercial, Ticket.ReadWrite |
| POST | `/api/interactions` | les précédents + CallLog.ReadWrite |
| POST | `/api/interactions/{id}/rappel-fait` | les précédents + CallLog.ReadWrite |
| POST | `/api/societes`, `/api/societes/{id}/contacts`, `/api/societes/{id}/contrats` | Admin, Manager |
| PATCH | `/api/societes/{id}` (nom, numéros), `/api/contacts/{id}` (champs, numéros, autorisé) | Admin, Manager |
| PATCH | `/api/contrats/{id}` (produits, niveau, délais P1–P4, statut, dates ; seuls les champs envoyés changent) | Admin, Manager |
| GET | `/api/contacts/{id}`, `/api/contacts/recherche?telephone=` (fiche 360°) | tous |
| POST / DELETE | `/api/tickets/{ref}/contacts` (lier ou retirer un contact) | Admin, Manager, Commercial, Support, Ticket.ReadWrite |
| POST | `/api/tickets/{ref}/journal` (résumé d'appel, mise à jour client, note interne) | rôles ticket + CallLog.ReadWrite |
| POST | `/api/appels` (résumé d'appel Nimbus, rattaché automatiquement au ticket) | rôles ticket + CallLog.ReadWrite |
| GET | `/api/produits` (catalogue des produits que peut couvrir un contrat) | tous |
| POST | `/api/produits` `{"nom": "Genesys"}` (ajout au catalogue) | Admin, Manager |
| POST | `/api/admin/donnees-demo?reinitialiser=false` | Admin |

## Données de démo

Après le premier déploiement, un admin appelle une fois `POST /api/admin/donnees-demo` (dossier Postman « Utilisateur »).

| Société | Numéros | Contrat | Particularité |
| --- | --- | --- | --- |
| Acme Industries | standard +33 1 99 00 01 00 ; Marie Durand +33 6 39 98 01 01 ; Paul Martin +33 6 39 98 01 02 | Gold, Teams + Contact Center, actif | 2 tickets ouverts ; Paul n'est pas autorisé |
| Banque Horizon | accueil +33 1 99 00 02 00 ; Lukas Meier +33 6 39 98 02 01 | Silver, Webex + Alcatel, actif | 1 ticket résolu, 1 rappel à faire |
| Transports Rapides | standard +33 1 99 00 03 00 ; Sophie Bernard +33 6 39 98 03 01 | Bronze, Zoom, **expiré** | création de ticket refusée |

Les numéros sont pris dans les plages réservées à la fiction par l'ARCEP.
