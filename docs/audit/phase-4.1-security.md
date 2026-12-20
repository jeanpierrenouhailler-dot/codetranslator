# Phase 4.1 — Sécurité de l'API locale, de `tsc` et de la sandbox

## API locale (`server.ts`, `server/access.ts`)

| Mesure | Comportement | Preuve |
| --- | --- | --- |
| Adresse d'écoute | `127.0.0.1` par défaut. Une autre adresse seulement par `CODETRANSLATOR_HOST`, choix explicite. | test « is not reachable from the network » : l'adresse du réseau local est refusée (ECONNREFUSED) |
| Jeton d'accès | Obligatoire dès que l'adresse n'est pas locale. `CODETRANSLATOR_ACCESS_TOKEN` (24 à 200 caractères sûrs) ou un jeton aléatoire de 24 octets affiché au démarrage. Un jeton trop court empêche le démarrage. | tests de configuration ; 401 sans jeton, Bearer accepté |
| Lien d'accès | `/?token=…` pose un cookie `HttpOnly`, `SameSite=Strict`, puis redirige vers `/` (le jeton quitte l'adresse). Comparaison à temps constant. | test « turns the link into a cookie… » |
| Noms d'hôte (DNS rebinding) | En local, seuls `localhost`, `127.0.0.1` et `[::1]` sont acceptés dans `Host`. | `Host: evil.example` → 403 `HOST_REFUSED` |
| Origine | Une requête dont l'`Origin` diffère de l'hôte est refusée, `null` compris, quelle que soit la méthode. | `Origin: https://evil.example` → 403 `ORIGIN_REFUSED` |
| Mandataires | Une requête portant `X-Forwarded-For` ou `Forwarded` n'est pas considérée comme locale. | test « refuses other sites… » |
| Fichiers servis par Vite | Seuls `/`, `/index.html`, `/src/`, `/node_modules/` et `/@…` ; `fs.allow` limité à `src`, `node_modules` et `index.html`. La base, les projets importés, `server.ts`, `.env`, `@fs` et les chemins avec `..` renvoient 404. | test « never serves the database… » |
| Canal de rechargement de Vite | Il partage le serveur HTTP, donc l'adresse et le contrôle d'accès ; il n'ouvre plus de port 24678. | `ss -ltnp` : seul `127.0.0.1:3177` |
| Exécution et import de dossier | Réservés à la machine locale, même avec le jeton. | 403 depuis une adresse distante |
| Requêtes malformées | JSON invalide : 400 ; corps trop gros : 413 ; chemin hors espace : `PATH_SECURITY_ERROR`. | test « answers 4xx… » |
| Base SQLite dans git | `data/codetranslator.sqlite` n'est plus suivie (`.gitignore : data/*.sqlite*`). Le fichier local est conservé. | `git status` |
| Référence FastAPI | `TrustedHostMiddleware` (localhost, 127.0.0.1). Défaut corrigé au passage : avec `from __future__ import annotations`, FastAPI prenait chaque corps JSON pour un paramètre d'URL, et **toutes** les routes POST répondaient 422. | `tests/test_phase41_fastapi.py` ; essai uvicorn réel : `Host: evil.example` → 400 |
| Tauri | `devUrl` pointe vers `http://127.0.0.1:3000`. | lecture ; l'application Desktop n'est ni construite ni testée |

**CORS n'est pas une authentification.** Le contrôle d'origine refuse les requêtes que le navigateur étiquette comme venant
d'un autre site. Il ne protège pas d'un programme local, qui peut envoyer n'importe quel en-tête : sur la machine,
l'utilisateur et ses programmes restent de confiance. C'est la limite assumée d'un outil local.

Le serveur de développement charge Monaco (jsdelivr) et les polices (Google Fonts) depuis Internet. Le code source n'est
pas envoyé à ces services, mais l'adresse IP et l'en-tête `Referer` le sont. Sans réseau, l'éditeur se replie sur une zone
de texte. Ce point reste ouvert.

## `tsc` pendant la traduction (A6)

| Situation | Où tourne `tsc` | Ce que le résultat indique |
| --- | --- | --- |
| Sandbox disponible (Linux x86-64 vérifié) | Dans la sandbox : sans réseau, système en lecture seule, seccomp, cgroup, limites de temps et de mémoire | `validation.isolation = "bubblewrap"` |
| Pas de sandbox | Sur la machine, avec : compilateur pris **uniquement** dans le `node_modules` du dépôt (un `tsc` posé dans le dossier courant est ignoré), environnement réduit (aucun secret, pas de `PATH`), limites de CPU (60 s), de taille de fichier (1 Mio) et sans fichier `core` | `isolation = "none"`, et le message dit « Vérification faite hors sandbox » ; l'interface affiche « (hors sandbox) » |
| Pas de sandbox et `CODETRANSLATOR_REQUIRE_SANDBOX=1` | Nulle part | vérification « non vérifiée », traduction au mieux partielle |

`tsc --noEmit` lit le code généré sans l'exécuter. Hors sandbox, le risque restant est celui d'un défaut du compilateur
déclenché par un fichier hostile : **il n'est pas éliminé**, seulement réduit et annoncé.

Défaut A3 corrigé : une erreur de syntaxe dans un fichier masquait les erreurs de types des autres. Le validateur retire
maintenant les fichiers en erreur de syntaxe et relance `tsc` sur le reste.

## Sandbox

Aucune protection n'a été retirée. Changements :

- le test d'annulation (A20) vérifie l'unité de **sa** propre exécution, et non toutes celles de la machine ;
- `python3 -m sandbox.report` écrit l'état de la sandbox et le résultat de chaque contrôle d'isolation ; la CI le publie,
  et signale par un avertissement que les tests d'exécution sont **ignorés** quand la sandbox manque.

Plateforme vérifiée : **Linux x86-64, Debian 13, noyau 6.12** (24 tests d'attaque et d'isolation réussis). Windows et
macOS : exécution refusée, non testés, non conformes. La CI GitHub (Ubuntu 24.04) installe Bubblewrap et lève la restriction
AppArmor ; ce job **n'a pas encore tourné** : sa réussite sur cette plateforme n'est pas établie.
