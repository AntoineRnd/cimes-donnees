# CW5 — diagnostic des exclusions OSM (lot 10)

Branche d'essai exclusivement. Base de données : 85f34eb75dac0b7261d0022a263512ab90824c2e. Les packs et le filtre de production sont inchangés.

Le filtre effectivement appelé par atlas_walk_partition.py est atlas_walk_graph.py (allowed, blocked, direction). Le diagnostic distingue les motifs d'exclusion des segments et la présence de tags descriptifs (surface, smoothness, sac_scale, ponts et tunnels). La présence d'un tag ne prouve ni accessibilité réelle ni sécurité. Le code de diagnostic vérifie la parité avec les prédicats utilisés en production.

Les comptages sont des occurrences de segments de la source, pas des arêtes uniques publiées. Plusieurs motifs peuvent s'appliquer à une même occurrence. Les fenêtres sont de 100 et 250 m autour de points publics. La proximité géométrique ne prouve pas une connexion. Le diagnostic ne décide jamais de rouvrir un chemin.

## Qualification initiale
Tests synthétiques des prédicats et d'un extrait OSM XML lu par osmium. Aucun téléchargement national. Le CLI exige un extrait local complet, limité à 512 Mio, un SHA-256 exact et une liste de centres publics. Le fichier de centres est un objet JSON libellé -> [latitude, longitude]. La provenance de l'extrait devra être établie avant d'en tirer des conclusions sur CW5 national.

## Suite
Récupérer un extrait local avec provenance de la source France épinglée, idéalement depuis un artefact déjà produit ; sinon prévoir un seul téléchargement source contrôlé et réutiliser les extraits. Examiner Paris, Quimper et les cas ruraux de l'audit national. Comparer les exclusions de la source aux segments effectivement retenus, puis aux rattachements du lecteur et aux albums. Les 141 cas suspects ne sont pas 141 erreurs prouvées. Ne pas modifier le filtre d'accès, ni les packs, sans analyse indépendante et tests positifs/négatifs. Aucun certificat ni activation.
