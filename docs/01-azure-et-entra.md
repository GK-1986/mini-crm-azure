# Étape 1 : préparer Azure, Entra ID et GitHub

Ce guide se suit une seule fois, dans l'ordre. Comptez 45 minutes environ.
À la fin, chaque modification poussée sur GitHub se déploie toute seule sur Azure.

Gardez un bloc-notes ouvert : vous allez noter plusieurs identifiants (marqués **À NOTER**).

---

## A. Créer le groupe de ressources

1. Ouvrez le [portail Azure](https://portal.azure.com) et lancez **Cloud Shell** (icône `>_` en haut), en mode **Bash**.
2. Collez :

   ```bash
   az group create --name rg-crm-demo --location francecentral
   az account show --query "{abonnement:id, tenant:tenantId}" -o table
   ```

3. **À NOTER** : l'ID d'abonnement et l'ID de tenant affichés.
4. Activer les services Azure utilisés (une fois par abonnement) :

   ```bash
   for ns in Microsoft.Web Microsoft.DBforPostgreSQL Microsoft.KeyVault Microsoft.Insights Microsoft.OperationalInsights; do
     az provider register --namespace $ns
   done
   az provider list --query "[?contains('Microsoft.Web Microsoft.DBforPostgreSQL Microsoft.KeyVault Microsoft.Insights Microsoft.OperationalInsights', namespace)].{service:namespace, etat:registrationState}" -o table
   ```

   Relancez la dernière commande jusqu'à voir **Registered** partout (quelques minutes).

---

## B. App registration « CRM-API » (l'API elle-même)

Portail Azure > **Microsoft Entra ID** > **App registrations** (Inscriptions d'applications) > **New registration**.

1. Nom : `CRM-API`. Types de comptes : **Accounts in this organizational directory only** (locataire unique). Pas d'URI de redirection. **Register**.
2. **À NOTER** : `Application (client) ID` → c'est **API_CLIENT_ID**.
3. **Expose an API** (Exposer une API) :
   - À côté de *Application ID URI*, cliquez **Add** et gardez la valeur proposée `api://<client-id>`. **Save**.
     **À NOTER** : cette valeur → **API_APP_ID_URI**.
   - **Add a scope** : nom `CRM.Access`, *Who can consent* : **Admins and users**, nom d'affichage « Accéder au CRM », description « Permet d'utiliser le CRM au nom de l'utilisateur ». État **Enabled**. **Add scope**.
4. **App roles** (Rôles d'application) > **Create app role**, sept fois :

   | Display name | Allowed member types | Value | Description |
   | --- | --- | --- | --- |
   | Admin CRM | Users/Groups | `CRM.Admin` | Tout voir et tout modifier |
   | Manager CRM | Users/Groups | `CRM.Manager` | Gérer les fiches de son équipe |
   | Commercial CRM | Users/Groups | `CRM.Commercial` | Modifier ses propres fiches |
   | Lecture CRM | Users/Groups | `CRM.Lecture` | Lecture seule de son équipe |
   | Remontée de fiche | Applications | `CRM.ScreenPop.Read` | Lecture seule pour la remontée de fiche |
   | Journal d'appels | Applications | `CRM.CallLog.ReadWrite` | Lecture et écriture des appels, résumés et transcriptions |
   | Tickets (serveur MCP) | Applications | `CRM.Ticket.ReadWrite` | Lecture, création et suivi des tickets, commentaires, rappels |

5. **Manifest** : la propriété `requestedAccessTokenVersion` est imbriquée dans le bloc `"api": { … }`.
   Cherchez-la avec Ctrl+F, remplacez `null` par `2`, puis **Save** :

   ```json
   "api": {
       ...
       "requestedAccessTokenVersion": 2,
       ...
   }
   ```

   Dans l'ancien éditeur de manifeste (format AAD Graph), la même propriété s'appelle `accessTokenAcceptedVersion` et se trouve au premier niveau.
6. **Token configuration** : cliquez sur le bouton **+ Add groups claim** (et non sur *Add optional claim*, inutile ici).
   Dans le panneau : cochez **Security groups**. Dans les sections *ID*, *Access* et *SAML*, laissez **Group ID** sélectionné. **Add**.
   Cela permet de limiter un utilisateur aux sociétés de son équipe (champ `equipe` d'une société = ID du groupe Entra).
7. Exiger l'attribution d'un rôle : Microsoft Entra ID > **Enterprise applications** > `CRM-API` > **Properties** > *Assignment required?* : **Yes**. **Save**.
8. Attribuer les rôles aux utilisateurs : même écran (Enterprise applications > `CRM-API`) > **Users and groups** > **Add user/group**.
   - Sous **Users**, cliquez **None Selected**. Dans la recherche, tapez **le nom de la personne** (par exemple votre prénom), pas « CRM ». Sélectionnez-la > **Select**.
   - Sous **Select a role**, cliquez **None Selected** > choisissez le rôle (commencez par vous donner **Admin CRM**) > **Select** > **Assign**.
   - Recommencez pour chaque utilisateur de test. Un utilisateur ne peut avoir qu'un rôle par attribution : refaites **Add user/group** pour lui en donner un autre.

   > Sans licence Entra ID P1, Azure affiche « Groups are not available for assignment… » : les rôles s'attribuent alors utilisateur par utilisateur. C'est sans conséquence pour la démo. Le cloisonnement par équipe fonctionne toujours, car il repose sur l'appartenance aux groupes de sécurité (étape 6), pas sur l'attribution de rôles à des groupes.
   >
   > Les rôles d'application (`CRM.ScreenPop.Read`, `CRM.CallLog.ReadWrite`, `CRM.Ticket.ReadWrite`) ne s'attribuent pas ici : ils sont donnés aux app registrations par le consentement administrateur (sections D, E et E bis).

> L'app registration **CRM-Web** (interface web) sera créée à l'étape 3, quand l'interface existera.

---

## C. App registration « CRM-Postman » (tests avec un utilisateur)

1. **New registration** : nom `CRM-Postman`, locataire unique.
   *Redirect URI* : plateforme **Web**, valeur `https://oauth.pstmn.io/v1/callback`. **Register**.
2. **À NOTER** : son `Application (client) ID`.
3. **Certificates & secrets** > **New client secret** > durée 6 mois. **À NOTER** : la *Value* (visible une seule fois).
4. **API permissions** > **Add a permission** > **My APIs** > `CRM-API` > **Delegated permissions** > cochez `CRM.Access` > **Add permissions**.
5. Cliquez **Grant admin consent for …** et confirmez.

---

## D. App registration « CRM-ScreenPop » (lecture seule, remontée de fiche)

1. **New registration** : nom `CRM-ScreenPop`, locataire unique, pas de redirection.
2. **À NOTER** : son `Application (client) ID`.
3. **Certificates & secrets** > **New client secret** (12 mois). **À NOTER** : la *Value*.
4. **API permissions** > **Add a permission** > **My APIs** > `CRM-API` > **Application permissions** > cochez `CRM.ScreenPop.Read` > **Add permissions**.
5. **Grant admin consent for …**.

## E. App registration « CRM-CallLogger » (lecture et écriture des appels)

Même chose que D, avec le nom `CRM-CallLogger` et la permission d'application `CRM.CallLog.ReadWrite`.

## E bis. App registration « CRM-MCP » (votre serveur MCP)

Même chose que D, avec le nom `CRM-MCP` et la permission d'application `CRM.Ticket.ReadWrite`.
Votre serveur MCP obtient un jeton avec :

```
POST https://login.microsoftonline.com/<tenant>/oauth2/v2.0/token
grant_type=client_credentials
client_id=<client-id de CRM-MCP>
client_secret=<secret>
scope=api://<client-id de CRM-API>/.default
```

---

## F. App registration « CRM-GitHub-Deploy » (déploiement sans mot de passe)

Cette identité permet à GitHub de déployer dans Azure, sans secret à renouveler.

1. **New registration** : nom `CRM-GitHub-Deploy`, locataire unique. **À NOTER** : son `Application (client) ID` → **AZURE_CLIENT_ID**.
2. **Certificates & secrets** > onglet **Federated credentials** > **Add credential** :
   - Scénario : **GitHub Actions deploying Azure resources**
   - Organization : `GK-1986` · Organization ID : `221409829`
   - Repository : `mini-crm-azure` · Repository ID : `1492366141`
   - Entity type : **Environment** · GitHub environment name : `production`
   - Vérifiez le *Subject identifier* calculé : `repo:GK-1986@221409829/mini-crm-azure@1492366141:environment:production`

   > Les deux ID sont des identifiants GitHub qui ne changent jamais, même si le dépôt est renommé.
   > Les dépôts créés depuis juillet 2026 émettent automatiquement ce format : aucun réglage à faire côté GitHub ni dans le workflow.
   > Pour un autre dépôt, on les obtient avec `https://api.github.com/repos/<owner>/<repo>` (champs `owner.id` et `id`).
   - Nom : `github-production`. **Add**.
3. Donner le droit de déployer : portail > **Resource groups** > `rg-crm-demo` > **Access control (IAM)** > **Add role assignment** > rôle **Contributor** > *Members* : **User, group, or service principal** > sélectionnez `CRM-GitHub-Deploy` > **Review + assign**.

---

## G. Renseigner GitHub

Sur GitHub, dépôt `mini-crm-azure` > **Settings**.

1. **Environments** > **New environment** > nom `production` > **Configure environment**.
2. Dans cet environnement, section **Environment secrets** > **Add secret**, quatre fois :

   | Nom | Valeur |
   | --- | --- |
   | `AZURE_CLIENT_ID` | client ID de CRM-GitHub-Deploy |
   | `AZURE_TENANT_ID` | ID de tenant (section A) |
   | `AZURE_SUBSCRIPTION_ID` | ID d'abonnement (section A) |
   | `PG_ADMIN_PASSWORD` | un mot de passe fort de votre choix (16 caractères ou plus, majuscules, minuscules, chiffres). Gardez-le aussi de côté. |

3. Section **Environment variables** > **Add variable**, trois fois :

   | Nom | Valeur |
   | --- | --- |
   | `AZURE_RESOURCE_GROUP` | `rg-crm-demo` |
   | `API_CLIENT_ID` | client ID de CRM-API |
   | `API_APP_ID_URI` | `api://<client-id de CRM-API>` |
   | `APP_NAMES` (facultatif) | noms affichés dans l'historique, par exemple `<client-id CRM-MCP>=CRM-MCP;<client-id CRM-ScreenPop>=CRM-ScreenPop;<client-id CRM-CallLogger>=CRM-CallLogger` |

> Les variables et secrets doivent être dans l'environnement `production`. S'il en manque, l'étape « Vérifier la configuration GitHub » échoue en listant les noms manquants.

---

## H. Lancer le premier déploiement

1. Dépôt > onglet **Actions** > workflow **Tests et déploiement** > **Run workflow** > **Run workflow**.
2. Attendez la fin (10 à 15 minutes la première fois : la base PostgreSQL est longue à créer).
3. La dernière étape affiche `CRM en ligne : https://crm-web-xxxx.azurewebsites.net`.
4. Vérifiez dans le navigateur :
   - `…/health` répond `{"status":"ok"}` ;
   - `…/docs` affiche la documentation de l'API ;
   - `…/api/me` répond une erreur 401 : c'est normal, il faut un jeton.

Ensuite, passez au guide [02-tester-avec-postman.md](02-tester-avec-postman.md).

### Erreur « SubscriptionIsOverQuotaForSku » (quota App Service à 0)

Certains abonnements (MPN, essai) n'ont aucun quota App Service par défaut. Deux solutions :

1. **Demander le quota (recommandé)** : portail Azure > **Quotas** > **App Service** > filtre région **France Central** >
   ligne **B1** (ou *Basic*) > crayon **Adjust** / **New quota request** > nouvelle limite **3** > **Submit**.
   L'approbation est souvent automatique en quelques minutes. Relancez ensuite le workflow.
2. **Changer de niveau ou de région sans toucher au code** : dans l'environnement GitHub `production`, ajoutez la variable
   `APP_SERVICE_SKU` (par exemple `S1` ou `P0v3`, plus chers) et/ou `APP_LOCATION` (par exemple `westeurope`), puis relancez.
   La base PostgreSQL reste en France Central.

### Erreur « SkuNotAvailable » sur PostgreSQL

Le niveau PostgreSQL n'est pas proposé à votre abonnement dans cette région.

1. Voir les niveaux disponibles (Cloud Shell) :

   ```bash
   az postgres flexible-server list-skus --location westeurope -o table
   ```

   Cherchez une ligne `Standard_B1ms` (ou `Standard_B2s`). Essayez d'autres régions si besoin (`northeurope`, `germanywestcentral`, `swedencentral`).
2. Supprimez le serveur en échec, sinon Azure refuse de le recréer ailleurs :

   ```bash
   az postgres flexible-server list -g rg-crm-demo --query "[].name" -o tsv
   az postgres flexible-server delete -g rg-crm-demo -n <nom affiché> --yes
   ```

3. Dans l'environnement GitHub `production`, ajoutez la variable `PG_LOCATION` (par exemple `westeurope`) et, si besoin, `PG_SKU`. Relancez le workflow.

## En cas de problème

Envoyez-moi une capture de l'étape en rouge dans l'onglet **Actions** : je corrige.
