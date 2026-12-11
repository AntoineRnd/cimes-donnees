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
