# Étape 3 : activer l'interface web

L'interface web est incluse dans l'application : il suffit de créer l'app registration **CRM-Web**
et de renseigner deux valeurs dans GitHub. Comptez 10 minutes.

Adresse de votre CRM : `https://crm-web-pds7syi7zynv6.azurewebsites.net` (ci-dessous : `<crm>`).

## A. Créer l'app registration « CRM-Web »

Portail Azure > **Microsoft Entra ID** > **App registrations** > **New registration**.

1. Nom : `CRM-Web`. Types de comptes : **Accounts in this organizational directory only**.
   *Redirect URI* : plateforme **Web**, valeur `https://<crm>/app/auth/callback`. **Register**.
2. **À NOTER** : son `Application (client) ID` → **WEB_CLIENT_ID**.
3. **Certificates & secrets** > **New client secret** (12 mois). **À NOTER** : la *Value* → **WEB_CLIENT_SECRET**.
4. **API permissions** > **Add a permission** > **My APIs** > `CRM-API` > **Delegated permissions** > cochez `CRM.Access` > **Add permissions**.
5. Cliquez **Grant admin consent for …** et confirmez.

> Les rôles (Admin CRM, Manager…) restent ceux attribués sur **CRM-API** (étape B.8 du premier guide) :
> rien à attribuer sur CRM-Web.

## B. Renseigner GitHub

Dépôt > **Settings** > **Environments** > `production` :

| Type | Nom | Valeur |
| --- | --- | --- |
| Variable | `WEB_CLIENT_ID` | client ID de CRM-Web |
| Secret | `WEB_CLIENT_SECRET` | la *Value* du secret de CRM-Web |

Puis **Actions** > **Tests et déploiement** > **Run workflow**.

## C. Se connecter

Ouvrez `https://<crm>/app` : vous êtes redirigé vers la page de connexion Microsoft, puis vers l'accueil du CRM.

| Page | Contenu |
| --- | --- |
| Accueil | tickets ouverts de vos sociétés (échéance dépassée en rouge), rappels à faire |
| Sociétés | recherche instantanée par nom ou par numéro de téléphone |
| Fiche société | contacts (autorisés ou non), contrats et délais, tickets, interactions et transcriptions |
| Ticket | description, échéance, historique (commentaires internes grisés), ajout de commentaire, changement de statut et de technicien |
| Fiche contact | coordonnées, tickets (demandeur ou contact lié), journal d'appels avec résumés, activité ; bouton « Enregistrer un appel » |
| Ticket | demandeur, contacts liés (lier / retirer), impact × urgence, journal : résumé d'appel, mise à jour client, note interne |
| Remontée de fiche | `https://<crm>/app/fiche?telephone=+33639980101` ouvre la fiche du contact appelant (ou de la société si seul le standard est connu) |
| Reprise d'appel | `https://<crm>/app/appel?societe=1&ticket=TCK-2026-000005` : écran ouvert par Nimbus au transfert du Virtual User. Appelant, société, contrat actif, résumé de l'IA, ticket concerné, autres tickets ouverts et derniers appels. Paramètres vides acceptés (sans ticket : pas de bloc ticket ; sans rien : liste des sociétés) |

L'adresse de remontée de fiche est celle à configurer dans Nimbus (Conversation Context) à l'étape 4.

## Ce que voit chaque rôle

- **Admin CRM** : toutes les sociétés, toutes les actions.
- **Manager CRM** et **Commercial CRM** : les sociétés de leur équipe, création et suivi des tickets.
- **Lecture CRM** : les sociétés de leur équipe, sans bouton de modification.
- Un utilisateur sans rôle voit le message « Aucun rôle CRM ne vous est attribué ».

## En cas de problème

- **AADSTS50011 (redirect URI mismatch)** : l'adresse de l'étape A.1 doit être exactement `https://<crm>/app/auth/callback`.
- **AADSTS65001 (consent)** : refaites l'étape A.5.
- **« Interface web non configurée »** : `WEB_CLIENT_ID` ou `WEB_CLIENT_SECRET` manquent dans l'environnement `production`, ou le workflow n'a pas été relancé.
