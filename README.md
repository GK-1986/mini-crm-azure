# Mini CRM de démo sur Azure

Mini CRM (entreprises, contacts, opportunités, activités, notes) pour une démonstration
**Luware Nimbus + Power Automate** : remontée de fiche à l'appel entrant et journalisation des résumés d'appels.

- **API** : Python / FastAPI, documentation interactive sur `/docs`
- **Sécurité** : jetons OAuth 2.0 Microsoft Entra ID, rôles et cloisonnement des données
- **Hébergement** : Azure App Service, PostgreSQL Flexible Server, Key Vault, Application Insights
- **Déploiement** : automatique à chaque `push` sur `main` (GitHub Actions + Bicep)

## Démarrer

1. [Préparer Azure, Entra ID et GitHub](docs/01-azure-et-entra.md) (une seule fois)
2. [Tester l'API avec Postman](docs/02-tester-avec-postman.md)

## Avancement

| Étape | Contenu | État |
| --- | --- | --- |
| 1 | Fondations Azure, sécurité, déploiement | en cours |
| 2 | API CRM (objets, droits, recherche par numéro, journal d'appels) | à venir |
| 3 | Interface web | à venir |
| 4 | Démo Nimbus + Power Automate | à venir |

## Rôles

| Rôle | Type | Droits |
| --- | --- | --- |
| `CRM.Admin` | utilisateur | tout |
| `CRM.Manager` | utilisateur | fiches de son équipe |
| `CRM.Commercial` | utilisateur | lit son équipe, modifie ses fiches |
| `CRM.Lecture` | utilisateur | lecture de son équipe |
| `CRM.ScreenPop.Read` | application (CRM-ScreenPop) | lecture seule pour la remontée de fiche |
| `CRM.CallLog.ReadWrite` | application (CRM-CallLogger) | lecture + journaux d'appel, résumés, transcriptions |

## Développement local

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest
uvicorn app.main:app --reload
```
