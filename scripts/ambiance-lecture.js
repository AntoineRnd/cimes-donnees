// Lecture côté appli : ambiance d'un lieu, à figer sur la carte au moment de la découverte.
// Fichiers : enrichi/ambiances/<tuile H3 res 5>.json = {res: 7, cells: {cellule: code}}
// Si la zone manque (frontière, île), on prend l'ambiance la plus fréquente des zones voisines, sinon « campagne ».
import { latLngToCell, cellToParent, gridDisk } from "h3-js";
export const AMBIANCES = { m: "montagne", l: "littoral", med: "mediterranee", v: "grande-ville", b: "village", c: "campagne" };
export function ambianceDe(lat, lon, chargerTuile /* (tuile) => {cells} | null, avec cache */) {
  const z = latLngToCell(lat, lon, 7);
  const code = zone => (chargerTuile(cellToParent(zone, 5)) || { cells: {} }).cells[zone];
  if (code(z)) return AMBIANCES[code(z)];
  const n = {};
  for (const v of gridDisk(z, 1)) { const c = code(v); if (c) n[c] = (n[c] || 0) + 1; }
  const best = Object.entries(n).sort((a, b) => b[1] - a[1])[0];
  return best ? AMBIANCES[best[0]] : "campagne";
}
