# CW5 — hébergement du candidat national (non activé)

## Candidat immuable
- Run : 48966739721 ; artefact : 16613319863 (`CW5-border-qualified-staged-not-live`).
- Version : `938702c1253b472fb5dbbf45b44630435c0f2ddcc32d1f4079a55c8b4016432e`.
- SHA-256 index : `036b56a075356caf8b38ad12c37296d1d477c8497b5165afdfd1a110a0fa613c`.
- 1 594 packs, 136 propriétaires explicitement vides, 3 189 objets publics, 2 243 929 082 octets.
- 36 845 fenêtres structurelles échantillonnées conformes (dont 787 résolues par les bordures). Ce n'est pas une certification nationale de routage.
- L'artefact GitHub est temporaire ; le préfixe `cw5/<version>/` est à conserver intégralement.

## Préparation Cloudflare (action du propriétaire du compte)
1. Vérifier les conditions tarifaires R2 du compte avant activation ; aucun service payant n'est autorisé implicitement.
2. Créer un bucket dédié aux données publiques CW5, séparé des éventuelles données privées. Aucun tracé ni journal utilisateur.
3. Connecter un sous-domaine HTTPS d'un domaine Cloudflare contrôlé par CIMES ; ne pas utiliser `r2.dev`.
4. Configurer CORS en lecture seule : origines réelles de l'application iOS et de l'audit navigateur, méthodes GET/HEAD, en-tête Range autorisé, Content-Range et Content-Encoding exposés. Vérifier les origines réelles avant de les épingler. Désactiver toute transformation/compression HTTP des fichiers .cwp.
5. Pour l'upload S3, utiliser un accès limité à ce bucket. Conserver les clés dans les secrets GitHub (jamais dans le code ou le chat) et le nom du bucket, l'endpoint S3 et le domaine dans des variables de configuration.

Documentation : https://developers.cloudflare.com/r2/buckets/cors/ ; https://developers.cloudflare.com/r2/buckets/public-buckets/ ; https://developers.cloudflare.com/r2/get-started/s3/

## Ordre strict de publication
- Attendre la qualification du lecteur final et des fenêtres mixtes.
- Télécharger l'artefact épinglé, vérifier les SHA et uploader les packs/sidecars sous le préfixe immuable, puis l'index staged en dernier. Ne pas écraser une version existante.
- Contrôler le domaine HTTPS : GET index (200), SHA exact, sidecars (200), plages CWP (206, Content-Range exact, aucun Content-Encoding de transformation, SHA des blocs), CORS depuis les origines réelles. Comparer les résultats lecteur/album avec l'artefact local.
- Ne pas déclarer `certificate_12km` tant que les contrôles requis n'ont pas réussi. Ne jamais rendre un propriétaire manquant implicitement vide.
- Une éventuelle certification produit un nouvel index hash-pinned et un nouveau préfixe immuable ; aucune mutation silencieuse d'une version déjà publiée.
- Épingler la version autorisée dans le worker seulement après qualification ; conserver le pilote et le retour arrière.
- Codemagic puis validation iPhone réelle avant publication de l'application.

État : artefact assemblé, hébergement non configuré/confirmé, aucun upload R2, aucun coût engagé, activation production désactivée.
