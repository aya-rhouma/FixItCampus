# Guide de tests HTTP FixIt avec WebScope

Ce guide permet de refaire les essais depuis la barre de requêtes WebScope. Les routes `/api/demo/*` sont un banc isolé et sans authentification. Les routes `/api/*` ordinaires exercent les fonctions réelles de FixIt et appliquent leurs contrôles de session et de permissions.

## 1. Démarrer FixIt et WebScope

Ouvrir deux fenêtres PowerShell. Dans la première, se placer à la racine du dossier `FixItCampus` :

```powershell
$env:FIXIT_DATABASE = "$env:TEMP\fixit-campus-webscope.sqlite3"
$env:FIXIT_UPLOAD_DIR = "$env:TEMP\fixit-campus-webscope-uploads"
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8010
```

Garder le serveur lancé. Dans la seconde fenêtre, se placer à la racine du projet WebScope :

```powershell
.\.venv\Scripts\Activate.ps1
python main.py
```

Garder également WebScope ouvert. Pour que le vrai site et ses appels Fetch soient visibles avec leurs réponses dans l'HTTP Inspector, naviguer vers `http://fixit.test/`. Le proxy WebScope écoute sur `127.0.0.1:8888` et route cet alias vers FixIt sur le port `8010`.

## 2. Préparer une requête manuelle

Les contrôles sont en haut de la fenêtre WebScope :

1. Choisir la méthode dans la liste déroulante.
2. Saisir l'URL complète, en utilisant l'hôte `fixit.test`.
3. Pour ajouter un en-tête, saisir son nom et sa valeur, puis cliquer **Ajouter**.
4. Pour une requête avec corps JSON, ajouter `Content-Type: application/json` et coller le JSON brut dans **Corps de la requête**.
5. Cliquer sur la flèche d'envoi.
6. Dans **HTTP Inspector**, sélectionner la ligne correspondant à la méthode et à l'URL exactes, puis lire l'onglet **Réponse**.

Avant de changer de scénario, retirer les anciens en-têtes et vider le corps si le nouvel essai n'en a pas besoin. Les requêtes GET/HEAD simples ne nécessitent pas d'en-tête ou de corps.

## 3. Essayer chacune des sept méthodes

Toutes les méthodes de cette section utilisent la ressource de démonstration :

```text
http://fixit.test/api/demo/resource
```

Elle est temporaire, isolée des tickets réels et remise à l'état initial quand FixIt redémarre.

### GET — lire

1. Choisir **GET**.
2. Saisir l'URL de la ressource.
3. Vider le corps et les en-têtes manuels.
4. Envoyer.

Attendu : `200 OK` et un JSON contenant `id`, `title` et `message`.

### POST — créer ou recréer

1. Choisir **POST** et garder l'URL de la ressource.
2. Ajouter `Content-Type: application/json`.
3. Envoyer ce corps :

   ```json
   {"title":"Essai POST","message":"Ressource créée avec POST"}
   ```

Attendu : `201 Created` avec la représentation JSON. POST recrée aussi la ressource si un DELETE l'a supprimée.

### PUT — remplacer

1. Choisir **PUT** et garder l'URL de la ressource.
2. Garder `Content-Type: application/json`.
3. Envoyer l'objet complet :

   ```json
   {"title":"Essai PUT","message":"Ressource remplacée"}
   ```

Attendu : `200 OK`; la réponse montre les nouvelles valeurs.

### PATCH — modifier partiellement

1. Choisir **PATCH** et garder l'URL.
2. Envoyer seulement le champ à modifier :

   ```json
   {"message":"Message modifié par PATCH"}
   ```

Attendu : `200 OK`; le message change et le titre précédent est conservé.

### HEAD — recevoir les en-têtes sans corps

1. Choisir **HEAD**.
2. Garder l'URL de la ressource.
3. Vider le corps de requête et retirer les en-têtes qui ne sont pas nécessaires.
4. Envoyer.

Attendu : `200 OK`, corps vide, avec les en-têtes GET, dont `Content-Length` et `Content-Type`.

### DELETE — supprimer la ressource de démonstration

1. Choisir **DELETE** sur l'URL de la ressource.
2. Vider le corps et retirer les en-têtes précédents.
3. Envoyer.

Attendu : `204 No Content`, sans corps. Envoyer ensuite un GET : il doit répondre `404`. Recréer la ressource avec le POST ci-dessus.

### OPTIONS — découvrir les méthodes permises

1. Choisir **OPTIONS** sur l'URL de la ressource.
2. Vider corps et en-têtes manuels.
3. Envoyer.

Attendu : `204 No Content` et `Allow: GET, HEAD, POST, PUT, PATCH, DELETE, OPTIONS`.

## 4. Tester le cache HTTP

Utiliser la réponse stable de démonstration, séparée de la ressource modifiable :

```text
http://fixit.test/api/demo/cache
```

1. Choisir **GET**, retirer les en-têtes manuels, puis envoyer une première fois.
2. Repérer `X-MyHTTP-Cache`. Le résultat normal est `MISS` avec Redis ou `MEMORY_MISS` sans Redis.
3. Renvoyer immédiatement la même requête, sans modifier URL ni en-têtes.
4. Attendu : `HIT` avec Redis ou `MEMORY_HIT` avec le cache mémoire. La réponse indique aussi `X-MyHTTP-Origin: cache`.
5. Le cache mémoire expire après 30 secondes ou au redémarrage du proxy. Refaire alors deux GET pour retrouver MISS puis HIT.

Pour essayer les directives, ajouter `Cache-Control: no-cache` et renvoyer le GET afin de forcer une revalidation; `Cache-Control: no-store` contourne le cache. Les écritures POST/PUT/PATCH/DELETE indiquent normalement `BYPASS`. Les routes privées ou authentifiées ne sont pas mises en cache partagé.

## 5. Vérifier le proxy

1. Envoyer GET à `http://fixit.test/api/health`.
2. Dans les en-têtes de réponse, vérifier `X-MyHTTP-Proxy: 127.0.0.1:8888`.
3. Vérifier `X-MyHTTP-Origin: serveur`; lors d'un cache HIT, l'origine devient `cache`.

Le proxy relaie les méthodes HTTP et journalise la requête, la réponse et leur durée. HTTPS passe par un tunnel CONNECT; son contenu demeure chiffré.

## 6. Tester l'en-tête Accept

La route de test renvoie du HTML et refuse les formats qui ne correspondent pas :

```text
http://fixit.test/api/demo/accept-html
```

1. Choisir GET et ajouter `Accept: text/html`. Envoyer : attendu `200 OK`, type `text/html`.
2. Remplacer la valeur par `Accept: text/plain`. Envoyer : attendu `406 Not Acceptable`, avec le détail JSON expliquant que cette ressource est HTML.
3. Retirer l'en-tête après le test.

## 7. Comprendre les statuts courants

- `401` : session absente ou invalide.
- `403` : session valide mais droit ou jeton CSRF insuffisant.
- `404` : ressource absente.
- `405` : méthode non autorisée pour cette route; lire `Allow`.
- `409` : conflit d'état, par exemple ticket déjà affecté.
- `422` : JSON, champ ou identifiant invalide.
- `MEMORY_MISS` / `MEMORY_HIT` : cache mémoire actif parce que Redis n'est pas utilisé.

Pour l'authentification par formulaire, la création de cookies, et les méthodes sur les vrais signalements, suivre le guide [WEBSCOPE_REAL_SITE_TESTS.md](WEBSCOPE_REAL_SITE_TESTS.md).
