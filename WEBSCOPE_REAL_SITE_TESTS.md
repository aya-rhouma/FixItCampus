# Essais WebScope sur le vrai site FixIt Campus

Ce rapport décrit les essais réalisés sur l'interface réelle FixIt, ouverte
dans WebScope via `http://fixit.test/`. Cet hôte passe par le proxy WebScope
`127.0.0.1:8888`, qui relaie les requêtes vers FixIt sur le port `8010`.

Les commandes pour démarrer FixIt et WebScope sont dans
[le rapport général des essais HTTP](WEBSCOPE_HTTP_TESTS.md). Les valeurs de
cookie et de jeton CSRF, ainsi que les données personnelles du compte, sont
volontairement omises.

## Connexion par le formulaire du site

1. Ouvrir `http://fixit.test/` dans WebScope.
2. Dans la page FixIt, remplir les champs **Email universitaire** et **Mot de
   passe**, puis cliquer sur **Se connecter**.
3. Le formulaire envoie `POST /api/auth/login` en JSON.
4. Résultat observé : `200 OK`, informations du compte et `csrf_token` dans le
   corps, ainsi qu'un en-tête `Set-Cookie` pour `fixit_session`.
5. L'inspecteur HTTP permet de voir le POST et sa réponse via le proxy.

Le cookie de session et le jeton CSRF sont nécessaires pour les opérations
authentifiées. Le formulaire garde le jeton CSRF en mémoire et le navigateur
gère le cookie pour les actions effectuées dans l'interface.

## Lecture de la session

Après connexion, le site charge le compte, les référentiels, les signalements
et les notifications. Les appels GET observés ont répondu `200 OK`. Un appel
à `GET /api/auth/me` a également répondu `200 OK` et retourné le compte
connecté, confirmant que le cookie de session était accepté.

## Mise à jour d'un signalement avec PUT

Le PUT a été essayé depuis la barre de requêtes manuelles WebScope sur :

```text
PUT http://fixit.test/api/tickets/{id}
```

Conditions : le compte doit être authentifié; le ticket doit appartenir à ce
compte, être à l'état `NOUVEAU` et ne pas être affecté. La requête doit inclure
`Content-Type: application/json`, le cookie `fixit_session` et le
`X-CSRF-Token` correspondant au même login. Le JSON doit fournir les champs
complets du ticket : titre, description, identifiants de catégorie, bâtiment
et emplacement, priorité et indicateur de récurrence.

Un premier essai a répondu `401 Connexion requise.`. Le journal du proxy a
montré que le nom envoyé pour le cookie était `ixit_session`, avec le `f`
initial manquant. Après correction en `fixit_session`, le PUT a répondu
`200 OK`.

La réponse réussie a confirmé la mise à jour du ticket : titre et description
modifiés, statut toujours `NOUVEAU`, aucun agent affecté, et nouvelle valeur
`updated_at`. L'API a aussi renvoyé les champs associés (catégorie, bâtiment,
emplacement, historique, commentaires et pièces jointes).

## Diagnostic des réponses dans HTTP Inspector

Pour que les requêtes internes du vrai site soient associées à leurs réponses
proxy dans l'inspecteur, utiliser `fixit.test`, et non `127.0.0.1`. Le panneau
**Réponse** de la requête sélectionnée doit afficher le statut, les en-têtes,
le corps et la mention du proxy.

Une réponse `401 Connexion requise.` indique généralement que le cookie est
absent, mal nommé, périmé ou ne correspond pas au serveur/session utilisée.
Vérifier que l'en-tête est nommé exactement `Cookie`, que sa paire commence
par `fixit_session=`, et que le jeton CSRF provient du même login. Ne jamais
consigner ni partager leurs valeurs.

Une erreur `GET /favicon.ico` concerne l'icône de la page; elle ne représente
pas le résultat du PUT. Toujours vérifier la méthode et l'URL de la ligne
sélectionnée dans l'inspecteur.

## Pages d'erreur personnalisées

Les pages du site pour les erreurs HTTP sont dans `error_pages/`. Les erreurs
de navigation HTML utilisent ces modèles; les réponses d'erreur de l'API
restent en JSON.
