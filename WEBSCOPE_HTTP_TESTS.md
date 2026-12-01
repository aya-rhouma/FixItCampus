# Résultats des essais HTTP avec WebScope

Essais réalisés contre FixIt Campus sur `http://127.0.0.1:8010`, à travers le
proxy WebScope `127.0.0.1:8888`. La présence de `X-MyHTTP-Proxy` confirme le
passage par le proxy.

## Commandes de lancement

Lancer les deux applications dans **deux fenêtres PowerShell distinctes**.
Garder les deux terminaux ouverts pendant les essais. Ouvrir le premier
terminal à la racine du dossier `FixItCampus` et le second à la racine du
projet WebScope.

### Terminal 1 — FixIt Campus

```powershell
$env:FIXIT_DATABASE = "$env:TEMP\fixit-campus-webscope.sqlite3"
$env:FIXIT_UPLOAD_DIR = "$env:TEMP\fixit-campus-webscope-uploads"
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8010
```

FixIt est alors disponible sur `http://127.0.0.1:8010`. La base et les
pièces jointes de démonstration sont conservées dans le dossier temporaire
Windows.

### Terminal 2 — WebScope

```powershell
.\.venv\Scripts\Activate.ps1
python main.py
```

WebScope démarre son proxy sur `127.0.0.1:8888`. Dans sa barre de requête,
utiliser l'alias `http://fixit.test/...` pour que le vrai site et ses appels
Fetch passent tous par le proxy et que l'inspecteur puisse joindre réponses et
requêtes. L'alias est routé vers FixIt sur `127.0.0.1:8010`. Les essais
manuels peuvent aussi utiliser `http://127.0.0.1:8010/...`. Redis est facultatif :
sans Redis, le proxy utilise son cache mémoire pour les réponses compatibles.

## Méthodes HTTP

Toutes les méthodes ont été envoyées à `/api/demo/resource` :

| Méthode | Résultat observé | Vérification |
|---|---:|---|
| GET | `200 OK` | JSON initial de la ressource |
| POST | `201 Created` | La ressource a été créée/mise à jour |
| PUT | `200 OK` | La ressource a été remplacée |
| PATCH | `200 OK` | Le champ `message` a été modifié |
| HEAD | `200 OK` | Aucun corps; `Content-Length: 75` et `Content-Type: application/json` présents |
| DELETE | `204 No Content` | Suppression sans corps |
| OPTIONS | `204 No Content` | `Allow: GET, HEAD, POST, PUT, PATCH, DELETE, OPTIONS` |

POST, PUT et PATCH utilisent `Content-Type: application/json`. Les méthodes
GET et HEAD sont cacheables; les méthodes d'écriture indiquent `BYPASS`.

## Cache et proxy

Deux GET consécutifs à `/api/demo/cache` ont produit `MEMORY_MISS`, puis
`MEMORY_HIT`. La seconde réponse indique `X-MyHTTP-Origin: cache`. Redis
n'était pas disponible; le cache mémoire du proxy a pris le relais.

Les requêtes observées portaient `X-MyHTTP-Proxy: 127.0.0.1:8888`. La réponse
servie depuis le cache avait `Version HTTP: None` dans l'inspecteur, car elle
n'a pas été récupérée auprès du serveur amont lors du HIT.

## Négociation avec Accept

Essais sur `GET /api/demo/accept-html` :

| En-tête de requête | Résultat | Type de réponse |
|---|---:|---|
| `Accept: text/html` | `200 OK` | `text/html; charset=utf-8` |
| `Accept: text/plain` | `406 Not Acceptable` | `application/json` avec le détail du format attendu |

## Authentification et cookies

1. `POST /api/auth/login` avec `Content-Type: application/json` a renvoyé
   `200 OK`, les informations de l'utilisateur et un `csrf_token`.
2. La réponse contenait `Set-Cookie: fixit_session=…; HttpOnly; Max-Age=43200;
   Path=/; SameSite=lax`. Le proxy a relayé ce cookie.
3. `GET /api/auth/me` a renvoyé `200 OK` et le compte connecté, ce qui confirme
   que le cookie a été renvoyé par le gestionnaire réseau de WebScope.
4. `PATCH /api/users/me`, avec le cookie de session et l'en-tête
   `X-CSRF-Token`, a renvoyé `200 OK` et confirmé la modification du profil.

L'onglet Cookies a montré le `Set-Cookie` reçu lors du login. Il a indiqué
« Aucun cookie accessible » sur les requêtes suivantes, même si l'authentification
a fonctionné. Les valeurs réelles du cookie de session et du jeton CSRF ne sont
pas consignées dans ce rapport.

## Autres réponses observées

- `GET /api/health` : `200 OK`, corps `{"status":"ok"}`.
- `GET /api/categories` : `200 OK`, JSON et en-tête `ETag`.
- `GET /page-inconnue` : `404 Not Found`.
- `POST /api/auth/register` : `201 Created` après ajout de
  `Content-Type: application/json`.
