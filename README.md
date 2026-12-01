# FixIt Campus

Application web de signalement et de suivi des incidents d'un campus. Le projet fournit une API REST FastAPI, une interface française sans framework JavaScript, une base SQLite persistante et un stockage local des pièces jointes.

## Démarrer l'application

Prérequis : Python 3.10 ou plus récent.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8001
```

Ouvrir http://127.0.0.1:8000. La documentation interactive de l'API est disponible à http://127.0.0.1:8000/docs.

La base est créée dans `data/fixit-campus.sqlite3`; les pièces jointes sont enregistrées dans `data/uploads`. Ces données sont conservées au redémarrage. `FIXIT_DATABASE` et `FIXIT_UPLOAD_DIR` permettent de changer les chemins.

Au premier lancement, les référentiels (catégories, bâtiment principal et zones) sont créés automatiquement. Pour créer un compte administrateur initial, définir ces deux variables d'environnement avant le lancement :

```powershell
$env:FIXIT_BOOTSTRAP_ADMIN_EMAIL = "admin@universite.fr"
$env:FIXIT_BOOTSTRAP_ADMIN_PASSWORD = "choisir-un-secret-de-12-caracteres"
python -m uvicorn main:app --reload
```

Le compte bootstrap n'est ajouté que s'il n'existe pas déjà. Inscrivez les autres utilisateurs normalement, puis un administrateur peut promouvoir un compte en agent ou administrateur via `PATCH /api/admin/users/{user_id}/role?role=agent`. La variable `FIXIT_COOKIE_SECURE=1` active l'attribut `Secure` du cookie lorsqu'on sert l'application en HTTPS; ne pas l'activer pour le développement local HTTP.

## Parcours fonctionnels

- Inscription, connexion et déconnexion avec cookie de session `HttpOnly`, expiration et jeton CSRF pour les opérations d'écriture.
- Création, modification et annulation de ses signalements tant qu'ils sont nouveaux et non affectés.
- Référentiels prédéfinis, recherche, filtres, pagination et tri des tickets.
- Téléversement contrôlé d'images et de PDF (5 Mo maximum), stockage sous nom aléatoire et téléchargement protégé par les permissions du ticket.
- Affectation par un agent, transitions de statut contrôlées, motif de rejet, résolution, réouverture et historique.
- Commentaires publics et notes internes (les notes internes ne sont jamais renvoyées aux étudiants).
- Notifications personnelles, tableau de bord par rôle, statistiques, export CSV et journal d'audit administrateur.
- Cache HTTP avec ETag et revalidation conditionnelle pour `GET /api/categories`.

Les demandes utilisateur sont des comptes `student` par défaut. Les rôles `agent` et `admin` sont vérifiés côté serveur. Les identifiants de session sont stockés sous forme hachée; les mots de passe utilisent PBKDF2-HMAC-SHA256 avec sel aléatoire.

## Vérifications

```powershell
python -m pytest
```

Les tests couvrent le parcours création de compte → ticket → pièce jointe → affectation → note interne → transitions → réouverture, ainsi que l'isolation des tickets et le refus des écritures sans jeton CSRF.

## Banc d'essai HTTP avec WebScope

Les routes `/api/demo/*` forment un banc d'essai sans authentification, séparé
des signalements réels. Elles sont faites pour être appelées depuis WebScope
sur le port où FixIt est lancé (par exemple `8010`). La ressource est gardée en
mémoire et revient à son état initial au redémarrage de FixIt.

| Méthode | URL | Résultat |
|---|---|---|
| GET | `/api/demo/resource` | Lit la ressource de démonstration |
| POST | `/api/demo/resource` | Crée/remplace l'état de démonstration, `201` |
| PUT | `/api/demo/resource` | Remplace l'état, `200` |
| PATCH | `/api/demo/resource` | Modifie seulement les champs fournis, `200` |
| HEAD | `/api/demo/resource` | En-têtes GET sans corps |
| DELETE | `/api/demo/resource` | Supprime la ressource, `204`; GET suivant renvoie `404` |
| OPTIONS | `/api/demo/resource` | `204` et en-tête `Allow` |

Sur l'API des vrais signalements, `PUT /api/tickets/{id}` remplace les champs
modifiables (titre, description, catégorie, bâtiment, emplacement, priorité,
récurrence) et requiert une session avec jeton CSRF, comme PATCH. HEAD est
accepté sur les routes GET et renvoie leurs en-têtes sans le corps. OPTIONS
renvoie `204` et la liste `Allow` pour une route connue.

Pour vérifier un PUT étudiant, utilisez un ticket nouveau appartenant au
compte connecté. `GET /api/tickets` ne renvoie que les tickets du demandeur.
Un ticket qui appartient à un autre compte répond `403`. Vérifiez dans le
journal HTTP Inspector que la ligne sélectionnée est bien `PUT
/api/tickets/{id}`; une erreur `GET /favicon.ico` concerne seulement l'icône du
navigateur. Redémarrez FixIt après toute modification du serveur.

Le cache se teste à part sur `GET /api/demo/cache`, une réponse stable avec
`ETag` et `Cache-Control: public, max-age=30`. Les mutations de `/resource`
n'affectent donc pas le résultat du cache.

Pour POST, PUT et PATCH, ajouter `Content-Type: application/json` dans les
en-têtes WebScope et mettre un objet JSON dans le corps, par exemple :

```json
{"title":"Test WebScope","message":"Essai des méthodes HTTP"}
```

PATCH accepte aussi un seul champ, par exemple `{"message":"Modifié par PATCH"}`.
POST recrée la ressource après un DELETE.

La route `GET /api/demo/accept-html` renvoie une page HTML. Avec
`Accept: text/html`, elle répond `200`; avec `Accept: text/plain`, elle répond
`406 Not Acceptable`. Elle illustre la négociation de contenu et l'effet de
l'en-tête `Accept`.

## Pages d'erreur personnalisées

Les pages HTML se trouvent dans `error_pages/`. Le serveur utilise le fichier
qui porte le code HTTP (`404.html`, `405.html`, `500.html`, etc.) et remplace
`{{status_code}}`, `{{status_text}}` et `{{message}}`. Si un fichier manque,
`default.html` sert de modèle. Les erreurs de l'API sous `/api/` restent en
JSON pour ne pas casser les clients.

Envoyer deux GET de `/api/demo/cache`. Avec Redis sur `127.0.0.1:6379`, le
premier indique `MISS` et le suivant `HIT`. Sans Redis, le proxy utilise un
cache mémoire local et indique `MEMORY_MISS`, puis `MEMORY_HIT` (jusqu'à
expiration ou redémarrage du proxy). `Cache-Control: no-cache` force une
revalidation conditionnelle; `Cache-Control: no-store` contourne le cache.
Les requêtes portent `X-MyHTTP-Proxy: 127.0.0.1:8888` quand elles passent par le
proxy WebScope.

Dans le navigateur, ouvrir `http://127.0.0.1:8010/api/demo/resource` (adapter
le port si nécessaire), choisir la méthode dans la liste, et saisir l'URL dans
la barre. Les réponses, statuts et en-têtes sont présentés sous la barre et
dans l'HTTP Inspector.

Les résultats des essais déjà réalisés sont consignés dans
[WEBSCOPE_HTTP_TESTS.md](WEBSCOPE_HTTP_TESTS.md).
Les essais effectués depuis l'interface réelle FixIt sont dans
[WEBSCOPE_REAL_SITE_TESTS.md](WEBSCOPE_REAL_SITE_TESTS.md).

## API principale

| Méthode | Route | Accès |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login`, `/api/auth/logout` | Public / session |
| GET | `/api/auth/me`, `/api/categories`, `/api/buildings`, `/api/locations` | Public ou session |
| GET, POST | `/api/tickets` | Session |
| GET, PATCH, DELETE | `/api/tickets/{id}` | Propriétaire, agent ou admin selon l'action |
| POST | `/api/tickets/{id}/assign`, `/status`, `/comments`, `/attachments`, `/reopen` | Selon rôle et permissions |
| GET | `/api/notifications` | Session du propriétaire |
| GET | `/api/admin/statistics`, `/api/admin/audit-logs`, `/api/admin/tickets/export` | Agent ou admin selon la route |

Une session est nécessaire pour consulter les tickets. Toute action qui modifie des données (hors connexion/inscription) doit transmettre le jeton retourné par `GET /api/auth/me` dans l'en-tête `X-CSRF-Token`.

## Limites de déploiement

Le stockage local et SQLite sont destinés au MVP mono-instance. Pour un déploiement multi-instance, migrer vers PostgreSQL et un stockage objet privé, configurer HTTPS et `FIXIT_COOKIE_SECURE=1`, effectuer des sauvegardes et ajouter une politique de conservation des journaux et fichiers.
