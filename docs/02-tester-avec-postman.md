# Tester l'API avec Postman

1. Dans Postman : **Import** > choisissez le fichier [`postman/mini-crm.postman_collection.json`](../postman/mini-crm.postman_collection.json).
2. Ouvrez la collection **Mini CRM** > onglet **Variables** et remplissez la colonne *Current value* :

   | Variable | Valeur |
   | --- | --- |
   | `baseUrl` | l'adresse du CRM, par exemple `https://crm-web-xxxx.azurewebsites.net` |
   | `tenantId` | ID de tenant |
   | `apiAppIdUri` | `api://<client-id de CRM-API>` |
   | `postmanClientId` / `postmanClientSecret` | CRM-Postman |
   | `screenPopClientId` / `screenPopClientSecret` | CRM-ScreenPop |
   | `callLoggerClientId` / `callLoggerClientSecret` | CRM-CallLogger |
   | `mcpClientId` / `mcpClientSecret` | CRM-MCP |
   | `telephoneAppelant`, `societeId`, `ticket` | déjà remplis pour les données de démo |

   Enregistrez (Ctrl+S).

## En tant qu'utilisateur

Dossier **1. Utilisateur** > onglet **Authorization** > **Get New Access Token**.
Connectez-vous avec votre compte Microsoft, puis **Use Token**.
Lancez **Qui suis-je ?** : la réponse indique `"type": "utilisateur"` et vos rôles (par exemple `CRM.Admin`).

Ensuite, lancez une fois **Charger les données de démo (admin)** : trois sociétés fictives, leurs contrats et tickets
(détail dans [03-api-support.md](03-api-support.md)).

## En tant qu'application

Dossiers **2. ScreenPop**, **3. CallLogger** et **4. MCP** : même manipulation, sans connexion (flux *client credentials*).
**Qui suis-je ?** renvoie `"type": "application"` avec son seul rôle d'application.
Le dossier **4. MCP** rejoue le scénario complet : identifier l'appelant, lire le contrat, créer un ticket, le suivre, demander un rappel.

## Ce qui doit échouer (c'est voulu)

- Sans jeton : erreur **401**.
- **Santé de la base** avec une application : erreur **403**, réservée aux admins.
- **Créer un ticket** avec `telephoneAppelant` = `+33639980102` (Paul Martin, non autorisé) : erreur **403**.
- ScreenPop ne peut rien écrire, CallLogger ne peut pas commenter un ticket : erreur **403**.
- Un utilisateur sans rôle attribué ne peut même pas obtenir de jeton (attribution obligatoire).
