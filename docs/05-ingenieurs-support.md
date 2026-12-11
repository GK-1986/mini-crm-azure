# Ajouter des ingénieurs support

Les ingénieurs support traitent les tickets : ils peuvent être assignés à un ticket, le prendre en charge,
le commenter et changer son statut. Ils ne peuvent pas modifier les sociétés, contacts ou contrats.

Les comptes sont créés dans Microsoft Entra ID (le CRM ne reçoit volontairement aucun droit pour créer des comptes).

## 1. Créer le rôle « Ingénieur support » (une seule fois)

Portail Azure > **Microsoft Entra ID** > **App registrations** > `CRM-API` > **App roles** > **Create app role** :

| Champ | Valeur |
| --- | --- |
| Display name | Ingénieur support |
| Allowed member types | Users/Groups |
| Value | `CRM.Support` |
| Description | Traite les tickets (assignation, commentaires, statut) |

**Apply**.

## 2. Ajouter un ingénieur (2 minutes par personne)

1. **Créer le compte** si la personne n'en a pas : Entra ID > **Users** > **New user** > **Create new user**
   (ou **Invite external user** pour une adresse hors de votre organisation). Notez le mot de passe temporaire.
2. **Lui donner le rôle** : Entra ID > **Enterprise applications** > `CRM-API` > **Users and groups** > **Add user/group** >
   choisissez la personne > rôle **Ingénieur support** > **Assign**.
3. **Équipe** (facultatif) : ajoutez la personne au groupe de sécurité de son équipe pour qu'elle ne voie que les sociétés de cette équipe.
4. La personne ouvre `https://<crm>/app` et se connecte.

Dès sa première connexion, elle apparaît dans l'onglet **Utilisateurs** et dans la liste des techniciens proposée sur chaque ticket.

## Dans l'interface

- **Tickets > Mes tickets** : les tickets assignés à l'ingénieur connecté.
- Sur un ticket : **Prendre en charge** l'assigne à soi et le passe « En cours ».
- Le champ **Technicien assigné** est une liste : ingénieurs support, managers et admins connus du CRM,
  « Non assigné » pour retirer l'affectation, et « Autre » pour saisir un nom libre.
- Un admin peut ajouter un ingénieur à cette liste **avant sa première connexion** : onglet **Utilisateurs** >
  « Ajouter un ingénieur à la liste des techniciens » (utilisez le nom affiché dans Entra ; à sa première connexion,
  la ligne est remplacée par son compte).
