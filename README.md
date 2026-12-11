# Mini CRM support de démo sur Azure

Mini CRM orienté support (sociétés clientes, contacts autorisés, contrats, tickets, historique, interactions et rappels)
pour tester la chaîne **Luware Nimbus + serveur MCP + CRM** : un client appelle le centre d'appel pour créer un ticket
ou connaître l'avancement d'un ticket. Power Automate assure la remontée de fiche et la journalisation des appels.

- **API** : Python / FastAPI, documentation interactive sur `/docs`
- **Sécurité** : jetons OAuth 2.0 Microsoft Entra ID, rôles et cloisonnement des données
- **Hébergement** : Azure App Service, PostgreSQL Flexible Server, Key Vault, Application Insights
- **Déploiement** : automatique à chaque `push` sur `main` (GitHub Actions + Bicep)

## Démarrer

1. [Préparer Azure, Entra ID et GitHub](docs/01-azure-et-entra.md) (une seule fois)
2. [Tester l'API avec Postman](docs/02-tester-avec-postman.md)
3. [API du cas d'usage support](docs/03-api-support.md)
4. [Activer l'interface web](docs/04-interface-web.md)
5. [Ajouter des ingénieurs support](docs/05-ingenieurs-support.md)

## Avancement

| Étape | Contenu | État |
| --- | --- | --- |
| 1 | Fondations Azure, sécurité, déploiement | fait |
| 2 | API support : sociétés, contrats, tickets, interactions, droits | fait |
| 3 | Interface web (connexion Entra ID, tickets, remontée de fiche) | fait |
| 4 | Démo Nimbus + Power Automate | à venir |

## Rôles

| Rôle | Type | Droits |
| --- | --- | --- |
| `CRM.Admin` | utilisateur | tout |
| `CRM.Manager` | utilisateur | fiches de son équipe |
| `CRM.Commercial` | utilisateur | lit son équipe, modifie ses fiches |
| `CRM.Lecture` | utilisateur | lecture de son équipe |
| `CRM.Support` | utilisateur (ingénieur support) | traite les tickets de son équipe |
| `CRM.ScreenPop.Read` | application (CRM-ScreenPop) | lecture seule pour la remontée de fiche |
| `CRM.CallLog.ReadWrite` | application (CRM-CallLogger) | lecture + journaux d'appel, résumés, transcriptions |
| `CRM.Ticket.ReadWrite` | application (CRM-MCP) | lecture + tickets, commentaires, interactions, rappels |

## Développement local

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
uvicorn app.main:app --reload
```
