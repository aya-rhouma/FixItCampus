# FixIt Campus --- Cahier des fonctionnalités

**Projet :** FixIt Campus\
**Type :** application web de signalement et de suivi des problèmes sur
un campus universitaire\
**Objectif principal :** permettre aux étudiants et au personnel de
signaler rapidement des incidents, puis de suivre leur traitement par
les services responsables.\
**Contexte technique :** projet conçu pour être utilisé avec le
navigateur pédagogique WebScope afin d'observer les requêtes et réponses
HTTP, les cookies, les en-têtes, le cache et les échanges avec le
serveur.

------------------------------------------------------------------------

## 1. Vision du produit

FixIt Campus centralise les problèmes rencontrés dans les bâtiments
universitaires : équipements défectueux, problèmes de réseau, propreté,
éclairage, plomberie, mobilier, sécurité des locaux et autres incidents
liés aux infrastructures.

L'application doit permettre de :

-   créer un signalement avec une description et un emplacement précis ;
-   joindre une ou plusieurs photos ;
-   catégoriser et prioriser les incidents ;
-   attribuer les signalements à un service ou à un agent ;
-   suivre l'évolution du traitement ;
-   communiquer avec le demandeur ;
-   consulter des statistiques et un historique.

Le MVP doit être suffisamment complet pour présenter un véritable
parcours métier et générer des échanges HTTP significatifs.

## 2. Acteurs et rôles

### 2.1 Visiteur

-   Consulter la page d'accueil et la présentation du service.
-   Consulter les consignes de signalement.
-   Accéder à la page de connexion et d'inscription.

### 2.2 Étudiant / membre du campus

-   Créer un compte et se connecter.
-   Créer, consulter et suivre ses signalements.
-   Ajouter des photos ou des pièces jointes.
-   Ajouter un commentaire à son signalement.
-   Recevoir des notifications.
-   Modifier ou annuler un signalement tant qu'il n'est pas pris en
    charge, selon les règles définies.
-   Consulter son profil et son historique.

### 2.3 Agent de maintenance

-   Consulter les signalements qui lui sont attribués ou ceux de son
    service.
-   Filtrer et trier les demandes.
-   Prendre en charge un signalement.
-   Modifier son statut.
-   Ajouter des commentaires internes ou publics.
-   Ajouter une note de résolution.
-   Déclarer un problème résolu.

### 2.4 Administrateur

-   Gérer les utilisateurs et leurs rôles.
-   Gérer les catégories, bâtiments et emplacements.
-   Consulter et assigner tous les signalements.
-   Modifier la priorité si nécessaire.
-   Gérer les services de maintenance.
-   Consulter les statistiques et les journaux d'activité.
-   Traiter les signalements abusifs ou dupliqués.

## 3. Fonctionnalités détaillées

### 3.1 Authentification et gestion de compte

-   Inscription avec nom, prénom, email universitaire et mot de passe.
-   Validation des champs et vérification de l'unicité de l'email.
-   Connexion et déconnexion.
-   Gestion de session avec cookie sécurisé.
-   Affichage du profil connecté.
-   Modification des informations personnelles autorisées.
-   Changement de mot de passe.
-   Réinitialisation du mot de passe (fonctionnalité optionnelle si
    l'envoi d'email n'est pas disponible).
-   Protection des pages privées.
-   Gestion des rôles et autorisations.
-   Messages d'erreur explicites en cas d'identifiants invalides ou de
    compte désactivé.

### 3.2 Tableau de bord étudiant

-   Afficher le nombre de signalements ouverts, en cours et résolus.
-   Afficher les signalements récents de l'utilisateur.
-   Afficher les dernières mises à jour.
-   Accéder rapidement à la création d'un signalement.
-   Afficher les notifications non lues.

### 3.3 Création d'un signalement

Formulaire contenant : - titre ; - description détaillée ; - catégorie
; - bâtiment ; - étage ou zone ; - emplacement précis (salle,
laboratoire, couloir, bureau, etc.) ; - priorité suggérée par
l'utilisateur, si autorisée ; - photo(s) ou pièce(s) jointe(s) ; -
option pour signaler un problème récurrent.

Règles : - titre et description obligatoires ; - catégorie et
emplacement obligatoires ; - longueur maximale de la description ; -
types et tailles de fichiers autorisés ; - validation côté client et
côté serveur ; - génération d'un numéro de ticket unique ; - statut
initial `NOUVEAU` ; - date de création enregistrée automatiquement ; -
confirmation visuelle après création.

### 3.4 Catégories de signalement

Prévoir des catégories administrables, par exemple : - Électricité et
éclairage ; - Réseau / Wi-Fi ; - Informatique et matériel ; - Plomberie
; - Climatisation et ventilation ; - Mobilier ; - Propreté ; - Accès et
portes ; - Sécurité des locaux ; - Autre.

Chaque catégorie peut avoir une description et un service responsable
par défaut.

### 3.5 Gestion des emplacements

-   Liste des campus ou sites.
-   Liste des bâtiments.
-   Étages ou zones.
-   Salles et espaces communs.
-   Recherche d'un emplacement.
-   Filtrage des signalements par bâtiment et emplacement.
-   Administration des emplacements.

### 3.6 Liste et recherche des signalements

-   Afficher les signalements accessibles selon le rôle.
-   Recherche par numéro de ticket ou mots-clés.
-   Filtrer par statut, catégorie, bâtiment, priorité et date.
-   Trier par date, priorité ou dernière mise à jour.
-   Pagination des résultats.
-   Afficher une carte ou une vue par bâtiment en fonctionnalité
    optionnelle.
-   Distinguer clairement les signalements personnels et les
    signalements publics.

### 3.7 Détail d'un signalement

Afficher : - numéro de ticket ; - titre et description ; - catégorie et
emplacement ; - date de création et de mise à jour ; - statut et
priorité ; - demandeur (selon les permissions) ; - agent ou service
responsable ; - photos et pièces jointes ; - commentaires ; - historique
chronologique des changements ; - actions disponibles selon le rôle et
le statut.

### 3.8 Cycle de vie du signalement

Statuts proposés : 1. `NOUVEAU` --- signalement créé. 2. `A_VALIDER` ---
vérification initiale. 3. `ASSIGNE` --- affecté à un service ou agent.
4. `EN_COURS` --- intervention commencée. 5. `EN_ATTENTE` --- attente de
matériel, d'information ou d'accès. 6. `RESOLU` --- intervention
terminée. 7. `CLOTURE` --- demande clôturée après confirmation ou délai.
8. `REJETE` --- signalement invalide ou hors périmètre.

Fonctionnalités : - transitions de statut contrôlées ; - date et auteur
de chaque transition ; - motif obligatoire pour le rejet ; - motif
facultatif pour la mise en attente ; - possibilité de rouvrir un
signalement résolu si le problème persiste ; - journal d'audit non
modifiable par les utilisateurs ordinaires.

### 3.9 Affectation et traitement par les agents

-   Affecter un signalement à un service.
-   Affecter ou réaffecter à un agent.
-   Définir une priorité : faible, normale, élevée, urgente.
-   Ajouter une note interne non visible par le demandeur.
-   Ajouter une réponse publique visible par le demandeur.
-   Définir une date cible d'intervention (optionnelle).
-   Enregistrer le résultat de l'intervention.
-   Marquer le signalement comme résolu.
-   Consulter les demandes en retard.

### 3.10 Commentaires et échanges

-   Ajouter un commentaire au signalement.
-   Distinguer commentaire public et note interne.
-   Afficher les commentaires par ordre chronologique.
-   Enregistrer l'auteur et la date.
-   Limiter la modification ou suppression des commentaires.
-   Prévenir les utilisateurs concernés lors d'une nouvelle réponse.

### 3.11 Pièces jointes

-   Téléverser des images et documents autorisés.
-   Vérifier extension, type MIME et taille côté serveur.
-   Renommer les fichiers de manière sûre.
-   Associer les fichiers à un signalement.
-   Afficher une prévisualisation des images.
-   Télécharger une pièce jointe avec contrôle d'accès.
-   Supprimer une pièce jointe selon les permissions.
-   Gérer les erreurs de fichier trop volumineux ou de format non
    autorisé.

### 3.12 Notifications

-   Notifications dans l'application.
-   Notification lors de la création du ticket.
-   Notification lors de l'affectation.
-   Notification lors d'un changement de statut.
-   Notification lors d'un commentaire.
-   Notification lors de la résolution ou du rejet.
-   Marquer une notification comme lue.
-   Marquer toutes les notifications comme lues.
-   Envoi d'emails : optionnel.

### 3.13 Tableau de bord agent

-   Liste des tickets à traiter.
-   Tickets assignés à l'agent.
-   Tickets urgents et en retard.
-   Filtres par catégorie, statut et bâtiment.
-   Actions rapides de prise en charge.
-   Indicateurs : tickets ouverts, en cours, résolus et temps moyen de
    traitement.

### 3.14 Tableau de bord administrateur

-   Gestion des utilisateurs, rôles et services.
-   Gestion des catégories et emplacements.
-   Vue globale de tous les tickets.
-   Affectation et réaffectation.
-   Gestion des priorités.
-   Consultation des signalements rejetés ou dupliqués.
-   Statistiques par période, catégorie, bâtiment et service.
-   Export CSV des données autorisées.
-   Consultation des logs d'administration.

### 3.15 Historique et audit

Enregistrer les événements importants : - création du signalement ; -
changement de statut ; - affectation ou réaffectation ; - changement de
priorité ; - ajout de commentaire ; - ajout ou suppression de pièce
jointe ; - résolution, clôture ou rejet.

Chaque événement doit conserver l'auteur, la date, le type d'action et
les informations nécessaires à la compréhension de l'évolution.

### 3.16 Statistiques

-   Nombre de signalements par statut.
-   Nombre de signalements par catégorie.
-   Nombre de signalements par bâtiment.
-   Évolution quotidienne ou mensuelle.
-   Temps moyen entre création et prise en charge.
-   Temps moyen de résolution.
-   Taux de résolution.
-   Nombre de tickets urgents et en retard.

## 4. Pages de l'application

### Pages publiques

-   Accueil.
-   Présentation du service.
-   Connexion.
-   Inscription.
-   Aide / FAQ.

### Espace étudiant

-   Tableau de bord.
-   Nouveau signalement.
-   Mes signalements.
-   Détail d'un signalement.
-   Notifications.
-   Profil.

### Espace agent

-   Tableau de bord agent.
-   File des signalements.
-   Signalements assignés.
-   Détail et traitement d'un ticket.

### Espace administrateur

-   Tableau de bord global.
-   Gestion des signalements.
-   Gestion des utilisateurs.
-   Gestion des catégories.
-   Gestion des bâtiments et emplacements.
-   Gestion des services.
-   Statistiques et export.

## 5. API REST proposée

Les routes sont indicatives et peuvent être adaptées à l'implémentation.

### Authentification

-   `POST /api/auth/register`
-   `POST /api/auth/login`
-   `POST /api/auth/logout`
-   `GET /api/auth/me`
-   `PATCH /api/users/me`
-   `POST /api/auth/change-password`

### Signalements

-   `GET /api/tickets`
-   `POST /api/tickets`
-   `GET /api/tickets/{ticket_id}`
-   `PATCH /api/tickets/{ticket_id}`
-   `DELETE /api/tickets/{ticket_id}` (si autorisé et non pris en
    charge)
-   `POST /api/tickets/{ticket_id}/assign`
-   `POST /api/tickets/{ticket_id}/status`
-   `POST /api/tickets/{ticket_id}/comments`
-   `GET /api/tickets/{ticket_id}/comments`
-   `POST /api/tickets/{ticket_id}/attachments`
-   `GET /api/tickets/{ticket_id}/attachments`
-   `POST /api/tickets/{ticket_id}/reopen`

### Référentiels

-   `GET /api/categories`
-   `GET /api/buildings`
-   `GET /api/locations`
-   `GET /api/services`
-   `GET /api/agents`

### Notifications

-   `GET /api/notifications`
-   `PATCH /api/notifications/{notification_id}/read`
-   `POST /api/notifications/read-all`

### Administration et statistiques

-   `GET /api/admin/users`
-   `PATCH /api/admin/users/{user_id}/role`
-   `GET /api/admin/statistics`
-   `GET /api/admin/audit-logs`
-   `GET /api/admin/tickets/export`

## 6. Échanges HTTP à démontrer avec WebScope

Le site doit utiliser des appels `fetch()` vers l'API, afin que les
actions de l'interface génèrent de véritables requêtes HTTP.

Scénarios de démonstration :

1.  Charger la liste des catégories : `GET /api/categories`.
2.  Charger les signalements : `GET /api/tickets`.
3.  Créer un signalement : `POST /api/tickets` → `201 Created`.
4.  Consulter le détail : `GET /api/tickets/{id}`.
5.  Ajouter une photo : `POST /api/tickets/{id}/attachments` avec
    `multipart/form-data`.
6.  Ajouter un commentaire : `POST /api/tickets/{id}/comments`.
7.  Modifier le statut : `POST /api/tickets/{id}/status`.
8.  Tenter une action sans connexion : `401 Unauthorized`.
9.  Consulter un ticket inexistant : `404 Not Found`.
10. Envoyer des données invalides : `422 Unprocessable Entity` ou
    `400 Bad Request`, selon l'API.
11. Tenter une transition de statut interdite : `409 Conflict`.
12. Recharger une ressource cacheable : observer `HIT`, `MISS` ou
    revalidation selon la politique du cache.
13. Se déconnecter : observer la requête de logout et l'expiration du
    cookie.

Pour les réponses, prévoir des statuts cohérents : `200 OK`,
`201 Created`, `204 No Content`, `400 Bad Request`, `401 Unauthorized`,
`403 Forbidden`, `404 Not Found`, `409 Conflict`,
`422 Unprocessable Entity` et `500 Internal Server Error` pour les
erreurs inattendues.

## 7. Règles de sécurité et qualité

-   Hachage des mots de passe avec une méthode adaptée.
-   Vérification des rôles et permissions côté serveur.
-   Validation de toutes les entrées côté serveur.
-   Protection contre les injections SQL par requêtes paramétrées ou
    ORM.
-   Protection CSRF si l'authentification repose sur des cookies et que
    le contexte l'exige.
-   Cookies de session avec `HttpOnly`, `SameSite` et `Secure` en HTTPS.
-   Limitation de taille et validation des pièces jointes.
-   Ne jamais exposer les notes internes aux étudiants.
-   Ne pas stocker de données sensibles inutiles dans les logs.
-   Gestion centralisée des erreurs.
-   Tests unitaires et tests d'intégration des routes principales.

## 8. Modèle de données indicatif

Tables principales : - `users` : comptes, email, mot de passe haché,
rôle, état. - `departments` : services de maintenance. - `categories` :
catégories de signalement. - `buildings` : bâtiments du campus. -
`locations` : salles et emplacements. - `tickets` : signalements et état
courant. - `ticket_assignments` : affectations aux agents. -
`ticket_comments` : commentaires publics et notes internes. -
`ticket_attachments` : fichiers associés. - `ticket_status_history` :
historique des transitions. - `notifications` : notifications des
utilisateurs. - `audit_logs` : journal des actions sensibles.

## 9. MVP recommandé

Pour une première version réalisable, implémenter :

1.  Inscription, connexion et déconnexion.
2.  Création et consultation de ses signalements.
3.  Catégories et emplacements prédéfinis.
4.  Upload d'une image.
5.  Liste et détail des signalements.
6.  Tableau de bord agent.
7.  Affectation d'un ticket.
8.  Changement de statut.
9.  Commentaires publics.
10. Historique des statuts.
11. Notifications internes simples.
12. API REST et gestion des erreurs.

Les statistiques avancées, l'envoi d'emails, l'export, la carte et la
gestion complète des référentiels peuvent être ajoutés dans une deuxième
version.

## 10. Stack technique suggérée

-   **Backend :** Python + FastAPI.
-   **Frontend :** HTML, CSS et JavaScript (ou un framework frontend si
    souhaité).
-   **Base de données :** SQLite pour le MVP, PostgreSQL en évolution.
-   **ORM :** SQLAlchemy.
-   **Fichiers :** stockage local dans un dossier dédié pour le MVP.
-   **Cache :** Redis, si nécessaire pour les scénarios WebScope.
-   **Tests :** Pytest + HTTPX.
-   **Documentation API :** OpenAPI/Swagger générée par FastAPI.

## 11. Critères d'acceptation

Le MVP est validé lorsque :

-   un étudiant peut créer un compte et se connecter ;
-   un étudiant peut créer un signalement avec une photo ;
-   le ticket reçoit un identifiant unique ;
-   l'étudiant peut consulter et suivre son ticket ;
-   un agent peut consulter les tickets qui lui sont accessibles ;
-   un agent peut prendre en charge et résoudre un ticket ;
-   les changements de statut sont historisés ;
-   les permissions sont vérifiées côté serveur ;
-   les erreurs HTTP sont cohérentes et visibles ;
-   les actions de l'interface génèrent des requêtes HTTP observables
    dans WebScope ;
-   les données restent enregistrées après redémarrage du serveur.

------------------------------------------------------------------------

**Résultat attendu :** FixIt Campus doit être une application de
signalement réellement utilisable, et non une simple page de
démonstration. Elle servira de projet métier pour tester la navigation,
l'inspection HTTP, les cookies, le cache, les requêtes multipart, les
réponses d'erreur et les échanges client-serveur de WebScope.
