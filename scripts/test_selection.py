"""Unit tests for catalogue rules without downloading OSM or contacting Wikidata."""
import ast, math, re
from pathlib import Path
source = Path(__file__).with_name("lieux.py").read_text()
tree = ast.parse(source)
names = {"nom_cime", "classer", "classe", "ancien", "culte"}
constants = {"MANEGES", "BANAL", "BAT_OK", "MM_OK", "MOTS"}
selected = [node for node in tree.body if (isinstance(node, ast.FunctionDef) and node.name in names) or (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in constants for t in node.targets))]
env = {"math": math, "re": re}
exec(compile(ast.Module(body=selected, type_ignores=[]), "<selection>", "exec"), env)
c, nom = env["classer"], env["nom_cime"]
assert c({"natural":"peak"}, 0, None) == ("cime","sommet")
assert c({"mountain_pass":"yes"}, 0, None) == ("cime","col")
assert nom({"natural":"peak","ele":"1920"}) == "Sommet sans nom · 1920 m"
assert nom({"natural":"peak"}) is None
assert nom({"natural":"peak","ele":"nan"}) is None
assert c({"leisure":"park"}, 5000, None) == ("nature","parc")
assert c({"leisure":"park"}, 2000, None) is None
assert c({"leisure":"garden"}, 2500, "Q1") == ("nature","parc")
assert c({"tourism":"museum"}, 0, None) == ("patrimoine","monument")
assert c({"place":"square"}, 1900, None) == ("patrimoine","monument")
assert c({"place":"square"}, 100, None) is None
assert c({"tourism":"artwork","artwork_type":"statue"}, 0, None) is None
assert c({"tourism":"artwork","artwork_type":"statue"}, 0, "Q1") == ("curiosite","curiosite")
assert c({"historic":"memorial","memorial":"plaque"}, 0, "Q1") is None
assert c({"shop":"supermarket","tourism":"attraction"}, 0, "Q1") is None
assert c({"building":"apartments","heritage":"2"}, 0, "Q1") is None
assert c({"building":"theatre","heritage":"2"}, 0, None) == ("patrimoine","monument")
assert c({"leisure":"playground"}, 12000, "Q1") is None
print("Selection tests OK: mountains, culture, urban nature, exclusions")


# Cas réels grenoblois (tags OSM, minimisés aux champs de classification).
# Fontaine des Trois Ordres, way 236529929 : ne doit pas devenir un lac rejeté pour sa taille.
assert c({"name": "Fontaine des trois Ordres", "amenity": "fountain", "natural": "water",
          "fountain": "decorative", "wikipedia": "fr:Fontaine des trois ordres"}, 220, "Q3076251") == ("curiosite", "fontaine")
# Halles Sainte-Claire, way 32500864, inscrites MH.
assert c({"name": "Halle Sainte-Claire", "amenity": "marketplace", "building": "yes",
          "tourism": "attraction", "heritage": "3", "ref:mhs": "PA38000025"}, 1400, "Q22979290") == ("patrimoine", "monument")
# Préfecture de l'Isère, relation 53331, protégée MH malgré office=government.
assert c({"name": "Préfecture de l'Isère", "office": "government", "government": "prefecture",
          "building": "public", "heritage": "2", "ref:mhs": "PA00135711"}, 3000, "Q3146068") == ("patrimoine", "monument")

# Seuils et garde-fous : pas d'ajout massif de commerces, marchés, bureaux ou bassins ordinaires.
assert c({"amenity": "fountain", "natural": "water"}, 220, None) is None
assert c({"natural": "water"}, 220, None) is None
assert c({"natural": "water", "water": "lake"}, 25000, None) == ("nature", "lac")
assert c({"natural": "water", "water": "lake"}, 1000, "Q1") == ("nature", "lac")
assert c({"amenity": "fountain", "natural": "water", "ref:mhs": "PA00000001"}, 50, None) == ("curiosite", "fontaine")
assert c({"amenity": "fountain"}, 0, "Q1") == ("curiosite", "fontaine")
assert c({"amenity": "marketplace", "building": "yes"}, 1400, "Q1") is None
assert c({"amenity": "marketplace", "heritage": "2"}, 1400, "Q1") is None
assert c({"building": "market_hall", "ref:mhs": "PA00000001"}, 1400, None) == ("patrimoine", "monument")
assert c({"building": "retail", "shop": "supermarket", "ref:mhs": "PA00000001"}, 1400, "Q1") is None
assert c({"office": "government", "building": "public"}, 3000, "Q1") is None
assert c({"office": "company", "building": "public", "heritage": "2"}, 3000, "Q1") is None
assert c({"office": "government", "heritage": "2"}, 0, "Q1") is None
assert c({"office": "government", "building": "public", "heritage": "2", "shop": "supermarket"}, 3000, "Q1") is None
assert c({"amenity": "courthouse", "building": "yes", "ref:mhs": "PA00000001"}, 3000, None) == ("patrimoine", "monument")
print("Protected markets, government buildings and documented fountains: regression tests OK")
