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
