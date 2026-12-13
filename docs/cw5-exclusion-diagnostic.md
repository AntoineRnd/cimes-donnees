# CW5 — diagnostic des exclusions OSM (lot 10)

Branche d'essai exclusivement. Base de données : 85f34eb75dac0b7261d0022a263512ab90824c2e. Les packs et le filtre de production sont inchangés.

Le filtre effectivement appelé par atlas_walk_partition.py est atlas_walk_graph.py (allowed, blocked, direction). Le diagnostic distingue les motifs d'exclusion des segments et la présence de tags descriptifs (surface, smoothness, sac_scale, ponts et tunnels). La présence d'un tag ne prouve ni accessibilité réelle ni sécurité. Le code de diagnostic vérifie la parité avec les prédicats utilisés en production.

Les comptages sont des occurrences de segments de la source, pas des arêtes uniques publiées. Plusieurs motifs peuvent s'appliquer à une même occurrence. Les fenêtres sont de 100 et 250 m autour de points publics. La proximité géométrique ne prouve pas une connexion. Le diagnostic ne décide jamais de rouvrir un chemin.

## Qualification initiale
Tests synthétiques des prédicats et d'un extrait OSM XML lu par osmium. Aucun téléchargement national. Le CLI exige un extrait local complet, limité à 512 Mio, un SHA-256 exact et une liste de centres publics. Le fichier de centres est un objet JSON libellé -> [latitude, longitude]. La provenance de l'extrait devra être établie avant d'en tirer des conclusions sur CW5 national.

## Suite
Récupérer un extrait local avec provenance de la source France épinglée, idéalement depuis un artefact déjà produit ; sinon prévoir un seul téléchargement source contrôlé et réutiliser les extraits. Examiner Paris, Quimper et les cas ruraux de l'audit national. Comparer les exclusions de la source aux segments effectivement retenus, puis aux rattachements du lecteur et aux albums. Les 141 cas suspects ne sont pas 141 erreurs prouvées. Ne pas modifier le filtre d'accès, ni les packs, sans analyse indépendante et tests positifs/négatifs. Aucun certificat ni activation.

## Reprise du lot 10 — 13 décembre
Run 49085848195 : tests initiaux verts. Les artefacts des constructions nationales consultés contiennent les packs/checkpoints, pas les extraits OSM bruts nécessaires. Source nationale épinglée reprise du workflow overnight (france-261201.osm.pbf, SHA-256 bafdc4bc0c4fe7e33a9bc80ac8e55bdc075d84a3ae45624fbaae08da12ffd05a). Un seul téléchargement, aucun retry automatique, aucune substitution par latest. Le nouveau batch reprend 16 positions exactes du journal public/synthétique de l'audit application 49026277509 (Paris, Quimper, Voves, Bésayes, cas ruraux et décentrés). Extraction complete_ways en une commande, fenêtre avec halo, rapport et extraits bornés réutilisables 7 jours. Données © contributeurs OpenStreetMap, ODbL. La comparaison est seulement indicative : si un segment admissible est proche mais absent du résultat de l'audit historique, contrôler pack et rattachement, sans conclure automatiquement à un bug. Aucun calcul de connectivité ou preuve d'album dans ce diagnostic. Aucun audit national ni activation.
