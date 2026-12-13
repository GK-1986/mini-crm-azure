# Sauvegarde et restauration

Trois niveaux de sauvegarde, du plus simple au plus complet.

## 1. Sauvegardes automatiques d'Azure (rien à faire)

Le serveur PostgreSQL garde **7 jours** de sauvegardes automatiques (réglé dans `infra/main.bicep`,
`backupRetentionDays: 7`). Pour revenir à un instant précis :

1. Portail Azure > **Resource groups** > `rg-crm-demo` > le serveur `crm-pg-...` (type *Azure Database for PostgreSQL flexible server*).
2. Menu **Overview** > bouton **Restore**.
3. Choisissez **Select a custom restore point**, la date et l'heure, et un **nouveau nom de serveur** (Azure crée un serveur à côté, l'ancien n'est pas touché).
4. Une fois le nouveau serveur prêt, il faut faire pointer l'application dessus (réglage `PGHOST` de l'App Service) : demandez de l'aide avant cette étape.

## 2. Workflow « Sauvegarde » (à lancer avant chaque grosse modification)

GitHub > dépôt `mini-crm-azure` > onglet **Actions** > **Sauvegarde** (à gauche) > **Run workflow** > branche `main` > **Run workflow**.

Il produit, sans rien modifier à l'application :

- un **tag + une release** `sauvegarde-AAAA-MM-JJ-HHhMM` (le code exact à cet instant, téléchargeable en zip) ;
- un **artefact** (en bas de la page du run) qui contient :
  - `crm.dump` et `crm.sql` : la base de données complète ;
  - `nombre-de-lignes.txt` : nombre de lignes par table, pour vérifier ;
  - `ressources.txt` et `groupe-de-ressources.json` : la liste et le modèle ARM de tout `rg-crm-demo` (CRM et serveur MCP) ;
  - `app-service-reglages-noms.txt` : les noms des réglages de l'App Service (pas les valeurs secrètes) ;
  - `image-serveur-mcp.txt` : l'image Docker du serveur MCP en service.

L'artefact est gardé **90 jours** par GitHub : téléchargez-le (bouton à côté de son nom) pour le conserver plus longtemps.

Pendant l'export, le workflow ouvre le pare-feu PostgreSQL à l'adresse du runner GitHub, puis le referme (même en cas d'erreur).

## 3. Restaurer

- **Le code** : GitHub > **Actions** > **Tests et déploiement** > **Run workflow** et choisissez le tag de la sauvegarde
  à la place de `main` (ou remettez `main` sur ce commit).
- **La base** depuis `crm.dump` (sur un poste avec les outils PostgreSQL 16 et dont l'IP est autorisée dans le pare-feu) :

  ```bash
  pg_restore --clean --if-exists --no-owner \
    -h <serveur>.postgres.database.azure.com -U crmadmin -d crm crm.dump
  ```

  `--clean` remplace les tables existantes : faites d'abord une nouvelle sauvegarde.
