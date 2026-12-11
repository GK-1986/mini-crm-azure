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

   Enregistrez (Ctrl+S).

## En tant qu'utilisateur

Dossier **1. Utilisateur** > onglet **Authorization** > **Get New Access Token**.
Connectez-vous avec votre compte Microsoft, puis **Use Token**.
Lancez **Qui suis-je ?** : la réponse indique `"type": "utilisateur"` et vos rôles (par exemple `CRM.Admin`).

## En tant qu'application

Dossiers **2. ScreenPop** et **3. CallLogger** : même manipulation, sans connexion (flux *client credentials*).
**Qui suis-je ?** renvoie `"type": "application"` avec le seul rôle `CRM.ScreenPop.Read` ou `CRM.CallLog.ReadWrite`.

## Ce qui doit échouer (c'est voulu)

- Sans jeton : erreur **401**.
- **Santé de la base** avec ScreenPop ou CallLogger : erreur **403**, réservée aux admins.
- Un utilisateur sans rôle attribué ne peut même pas obtenir de jeton (attribution obligatoire).
