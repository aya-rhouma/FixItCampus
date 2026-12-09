# Guide de tests sur le vrai site FixIt Campus

Ce guide exerce l'interface réelle de FixIt et ses routes métier dans WebScope. Lancer d'abord FixIt et WebScope comme décrit dans [le guide général des méthodes, du proxy et du cache](WEBSCOPE_HTTP_TESTS.md). Pour inspecter les requêtes internes du site avec leurs réponses, ouvrir `http://fixit.test/`, pas l'adresse loopback.

## 1. Tester le login et la création de cookie depuis le formulaire

1. Dans WebScope, naviguer vers `http://fixit.test/`.
2. Dans la liste des méthodes en haut de WebScope, choisir **POST** avant de soumettre le formulaire. WebScope transmet cette méthode choisie aux actions du site.
3. Dans FixIt, remplir les champs **Email universitaire** et **Mot de passe**, puis cliquer **Se connecter**.
4. Dans HTTP Inspector, choisir `POST /api/auth/login`, puis l'onglet **Réponse**.

Attendu : `200 OK`, JSON contenant l'utilisateur et `csrf_token`, et en-tête `Set-Cookie: fixit_session=…`. Le cookie porte notamment `HttpOnly`, `Path=/` et `SameSite=lax`. Ne copiez pas ses valeurs dans un rapport ou une capture partagée.

Après le login, le JavaScript du site garde le jeton CSRF en mémoire et le navigateur envoie automatiquement le cookie pour les requêtes de même origine. Les GET de chargement du tableau de bord doivent répondre `200`. Vous pouvez sélectionner `GET /api/auth/me` dans l'inspecteur pour confirmer la session.

## 2. Enregistrer une modification de profil (PATCH réel)

1. Après connexion, garder la méthode WebScope sur **PATCH**.
2. Cliquer sur **Profil** dans le bandeau du compte.
3. Modifier le prénom ou le nom, puis cliquer **Enregistrer le profil**.
4. Dans HTTP Inspector, sélectionner `PATCH /api/users/me`.

Attendu : `200 OK` et la réponse JSON avec le profil modifié. Le site ajoute `X-CSRF-Token` automatiquement et joint le cookie de session. Réglé sur PATCH, WebScope fait passer l'action profil de PATCH au serveur. Remettre POST ensuite pour les actions POST, notamment la déconnexion.

## 3. Créer un vrai signalement (POST réel)

1. Après connexion avec un compte étudiant, choisir **POST** dans WebScope.
2. Cliquer sur **Nouveau signalement**.
3. Saisir un titre (4 caractères minimum), une description (10 caractères minimum), puis choisir catégorie, bâtiment et emplacement. La liste d'emplacements dépend du bâtiment.
4. Cliquer **Envoyer le signalement**.
5. Dans HTTP Inspector, sélectionner `POST /api/tickets`.

Attendu : `201 Created` et la représentation du ticket, avec son numéro, son identifiant, son statut `NOUVEAU` et ses relations. Le cookie et le jeton CSRF sont gérés par le site.

## 4. Modifier un ticket réel avec PATCH depuis le site

L'interface étudiante ne présente pas forcément un formulaire d'édition de ticket dans le parcours courant. On peut donc envoyer PATCH manuellement après le login manuel décrit à la section 7. Pour tester une modification depuis l'interface, utiliser plutôt PATCH du profil à la section 2. Le PATCH ticket requiert un ticket nouveau, non affecté et appartenant au compte.

## 5. Supprimer un ticket réel avec DELETE

L'interface actuelle n'offre pas de bouton d'annulation/suppression; le DELETE se teste depuis la barre de requêtes manuelles. Créer d'abord un ticket de test, noter son id, et supprimer uniquement ce ticket. Conditions : propriétaire ou administrateur; pour un compte étudiant, statut `NOUVEAU`, sans affectation; session et jeton CSRF valides. Les pièces jointes associées sont supprimées avec le ticket.

La procédure de login manuel, qui fournit les en-têtes `Cookie` et `X-CSRF-Token` à réutiliser, est donnée à la section 7.

## 6. Lire, tester HEAD, OPTIONS et PUT sur les routes réelles

### GET

Après connexion via le formulaire, les lectures du tableau de bord apparaissent automatiquement. Pour les requêtes manuelles, choisir GET et utiliser par exemple `http://fixit.test/api/tickets`. Ajouter le cookie de session; réponse attendue `200 OK` avec uniquement les tickets autorisés au compte.

### HEAD

1. Choisir **HEAD**.
2. Utiliser une route GET, par exemple `http://fixit.test/api/health` (route publique) ou `/api/categories`.
3. Vider le corps et envoyer.

Attendu : mêmes en-têtes que GET et corps vide. Les routes GET privées conservent leurs exigences de session.

### OPTIONS

1. Choisir **OPTIONS** sur `http://fixit.test/api/tickets` ou une autre route connue.
2. Vider le corps et envoyer.

Attendu : `204 No Content`, avec `Allow` indiquant les méthodes prises en charge sur cette route. OPTIONS décrit les méthodes sans effectuer l'action.

### PUT

PUT remplace les champs modifiables d'un ticket. Il faut un ticket nouveau, non affecté et appartenant au compte étudiant connecté. Pour une procédure fiable, utiliser l'authentification manuelle de la section 7.

1. Faire GET sur `/api/tickets` avec le cookie et relever l'id de son ticket `NOUVEAU`.
2. Choisir PUT, URL `http://fixit.test/api/tickets/ID`, remplacer ID par le nombre.
3. Ajouter `Content-Type: application/json`, `Cookie: fixit_session=…`, et `X-CSRF-Token: …`, valeurs du même login manuel.
4. Envoyer un corps complet, en gardant des IDs de catégorie, bâtiment et emplacement valides :

   ```json
   {
     "title": "Essai PUT WebScope",
     "description": "Remplacement du ticket pour tester la méthode PUT.",
     "category_id": 1,
     "building_id": 1,
     "location_id": 1,
     "priority": "normale",
     "recurring": false
   }
   ```

Attendu : `200 OK` et les champs mis à jour. Si le ticket n'appartient pas au compte, réponse `403`; s'il a été affecté ou a quitté l'état nouveau, réponse `409`. Les identifiants de référence doivent exister, sinon `422`.

## 7. Faire un login manuel pour réutiliser le cookie et le jeton

Les requêtes HTTP manuelles de WebScope utilisent un gestionnaire réseau distinct du stockage de cookies du site WebEngine. Pour les appels manuels protégés, ne supposez pas que le cookie du formulaire sera transmis par ce gestionnaire.

1. Dans WebScope, sélectionner **POST**, saisir `http://fixit.test/api/auth/login`, ajouter `Content-Type: application/json`, et envoyer :

   ```json
   {"email":"votre-email","password":"votre-mot-de-passe"}
   ```

2. Dans la réponse, garder localement le champ `csrf_token`. Dans l'en-tête `Set-Cookie`, copier uniquement la paire `fixit_session=VALEUR`, jusqu'au premier point-virgule. Ne pas copier `Path`, `HttpOnly`, `Max-Age` ou `SameSite`.
3. Pour une requête manuelle protégée, ajouter les trois en-têtes :
   - `Content-Type: application/json` pour les requêtes avec JSON;
   - `Cookie: fixit_session=VALEUR`;
   - `X-CSRF-Token: JETON_DU_MÊME_LOGIN`.
4. Vérifier d'abord avec GET `http://fixit.test/api/auth/me`. Ajouter le Cookie; pas de corps nécessaire. Attendu : `200 OK`.
5. Si le GET répond `401`, vérifier que le nom du cookie est écrit exactement `fixit_session`, qu'il vient du dernier login, et que l'hôte est toujours `fixit.test`.
6. Garder ces en-têtes jusqu'à la fin des appels manuels de cette session. Après le login manuel, la valeur de CSRF est celle du JSON de ce login.

Ne jamais publier les valeurs du cookie ou du jeton CSRF; ils donnent accès à la session.

## 8. Vérifier la déconnexion et l'expiration du cookie

Pour le vrai formulaire, choisir **POST**, cliquer **Déconnexion**, puis repérer `POST /api/auth/logout` et son `Set-Cookie` de suppression. Pour une déconnexion manuelle, envoyer POST à `/api/auth/logout` avec Cookie et X-CSRF-Token du même login. Après déconnexion, refaire GET `/api/auth/me` : attendu `401`. Le cookie de session expire également après 12 heures.

## 9. Lire les réponses dans l'HTTP Inspector

Toujours utiliser `fixit.test` pour ce parcours. Cliquer sur la ligne qui correspond exactement à la méthode et à l'URL visées, puis ouvrir l'onglet **Réponse**. Le statut, les en-têtes, le corps et `X-MyHTTP-Proxy: 127.0.0.1:8888` doivent être visibles.

Un `GET /favicon.ico` correspond seulement à l'icône de page; ne le confondre pas avec la requête API. Les pages HTML personnalisées pour erreurs de navigation sont sous `error_pages/`; les erreurs `/api/` restent au format JSON.


