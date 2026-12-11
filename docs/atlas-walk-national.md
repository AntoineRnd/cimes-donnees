# Réseau piéton Atlas — passage national
Objectif : France métropolitaine (Corse incluse), outre-mer à qualifier séparément.
La V1 grenobloise et le build iOS restent inchangés.

## Contrat de partitionnement
- Grille fixe de 0,125° : un seul propriétaire par camp (floor(lat/step), floor(lon/step)).
- Marge de 17,5 km autour du cœur de chaque zone ; limite de requête 12 km.
- Un calcul n'utilise qu'un seul instantané CW4. Les IDs denses ne sont jamais fusionnés entre zones.
- Source nationale complète pour la production, avec recouvrement des bords et contrôle des limites littorales et frontalières. Les sources régionales des sept essais ne constituent pas une preuve de couverture.
- Catalogue de toutes les régions, sélection géographique par boîte, sans modifier la rareté ou les identifiants. Attachement incertain omis.
- Même moteur CW4, même masque r10, mêmes règles de chemins accessibles que Grenoble.
- Pas de position personnelle ni de traces sur le serveur ; uniquement des données publiques.
- En cas de zone absente/incomplète, ne pas annoncer un résultat nul : disponibilité inconnue.

## Étape 1 (ce workflow)
Sept villes de référence : Paris, Lyon, Grenoble, Quimper, Arcachon, Voves, Bésayes.
Archives temporaires et mesures par ville : poids des manifestes, nombre de fichiers, poids gzip, limites du client actuel, attachement des lieux, ambiguïtés du camp, limites aux quatre coins du cœur.
Un dépassement de budget fait échouer le contrôle national, pas un déploiement. Un camp ambigu est rapporté, jamais déplacé.
Le client actuel reste sur son pilote épinglé.

## Étape 2 (après mesures)
Adapter l'index en deux niveaux et, si nécessaire, regrouper les petites tuiles dans des objets avec plages d'octets. Vérifier les limites de lecture de l'iPhone et tester les raccords sur la même source métropolitaine.
Produire un inventaire de zones terrestres à partir des contours officiels, y compris Corse et bordures ; éviter le téléchargement de milliers de fichiers GitHub.
Stockage objet versionné (R2 envisagé, aucun compte ni coût autorisé à ce stade). Un manifeste de publication atomique référence seulement les zones complètement validées, checksum et provenance. Pas de publication directe depuis ce workflow.
Le téléchargement de données nationales, l'intégration client, les simulations de progression et le déploiement effectif restent à réaliser.

## Décision suivante — stockage sans recouvrement (CW5)
Le workflow CW4 ci-dessus reste une référence comparative, pas une architecture cible.
Les packs CW5 sont de 0,25° (environ 17–28 km en métropole), propriétaires disjoints.
Le client sélectionnera tous les packs touchant l'enveloppe du rayon 12 km + 150 m, et fusionnera leurs liens par identifiant OSM global, pas par identifiant dense CW4.
Les segments transfrontières appartiennent une seule fois à la plus petite clé de leurs extrémités. Les deux extrémités sont des ancres obligatoires. Les segments proches d'un bord ont aussi des ancres obligatoires pour les rattachements depuis une zone voisine. L'extraction utilise un halo temporaire (2,3 km), pas un recouvrement du stockage.
Masques r10 dédupliqués par cellule et attribués à la zone du centre de cellule. Attachements par lieu et géométrie de snap attribués une seule fois. La lecture sélective par Range est une optimisation à qualifier ; le rapport donne aussi le coût du téléchargement intégral.
Format CWP5 : 4 octets "CWP5", longueur JSON uint32 little-endian, en-tête JSON, blocs gzip indépendants. Offsets relatifs au début des blocs. Liens "CW5" varint (delta source, delta cible, poids/direction), identifiants OSM stables dans le même instantané. Le client CW4 actuel ne doit pas interpréter ces fichiers.
Qualification : Paris (Île-de-France), Quimper (Bretagne), Voves (Centre-Val de Loire). Publication bornée dans walk/v5-qualification uniquement si les trois calculs et les intégrités passent. Ce ne sont PAS trois régions complètes. Pour couvrir les sept villes, il faudra également Auvergne-Rhône-Alpes et Aquitaine. Production : source métropolitaine cohérente, inventaire de packs terrestres, raccords et budgets validés, adaptation du client avant activation.

## Qualification CW5 — seconde vague
Les trois premiers échantillons sont archivés sous `walk/v5-qualification/48850510959/`. La seconde vague couvre Grenoble, Lyon, Bésayes (rhone-alpes) et Arcachon (aquitaine), avec les mêmes limites par fichier (20 Mo) et par publication (120 Mo), vérification SHA-256 et publication distincte par identifiant de run. Les échantillons régionaux ne peuvent pas être fusionnés en une source nationale certifiée. La production, les simulations de progression et la compatibilité iPhone restent des contrôles séparés.
