import pathlib,json,csv,zipfile,collections
import h3
ROOT=pathlib.Path("enrichi")
OUT=pathlib.Path("/tmp/cimes-simulation")
OUT.mkdir(exist_ok=True)
def load(p):return json.loads(p.read_text(encoding="utf-8"))
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
idx=load(ROOT/"atlas-iris/index.json")
cities={"Grenoble":{},"Paris":{},"Quimper":{}}
for tile in idx["tiles"]:
    for code,r in load(ROOT/"atlas-iris"/(tile+".json"))["districts"].items():
        city="Quimper" if code.startswith("29232") else "Grenoble" if code.startswith("38185") else "Paris" if code[:3]=="751" and code[:5] in {f"751{i:02}" for i in range(1,21)} else None
        if not city:continue
        assert r["total"]==len(set(r["cells"])) and r["total"]>0
        assert all(h3.get_resolution(c)==10 for c in r["cells"])
        if code in cities[city]:assert cities[city][code]==r
        cities[city][code]=r
codes={"m":"montagne","l":"littoral","med":"mediterranee","v":"grande-ville","b":"village","c":"campagne"}
cache={}
def ambiance(lat,lon):
    cell=h3.latlng_to_cell(lat,lon,7);tile=h3.cell_to_parent(cell,5)
    if tile not in cache:
        p=ROOT/"ambiances"/(tile+".json")
        cache[tile]=load(p)["cells"] if p.exists() else {}
    return codes.get(cache[tile].get(cell))
audit=[]
for w in load(pathlib.Path("scripts/ambiances-temoins.json")):
    got=ambiance(w["lat"],w["lon"])
    audit.append({**w,"obtenu":got,"ok":got in w["attendu"]})
    print(("OK" if got in w["attendu"] else "ECART"),w["lieu"],":",got,flush=True)
write(OUT/"audit-26-ambiances.json",audit)
with (OUT/"audit-26-ambiances.csv").open("w",encoding="utf-8-sig",newline="") as f:
    w=csv.writer(f);w.writerow(["Lieu","Attendu","Obtenu","OK"])
    for r in audit:w.writerow([r["lieu"]," / ".join(r["attendu"]),r["obtenu"],r["ok"]])
summary={}
for city,records in cities.items():
    assert len(records)>10,city
    allcells=set()
    for code,r in records.items():
        assert not allcells.intersection(r["cells"])
        allcells.update(r["cells"])
    region={"Grenoble":"rhone-alpes","Paris":"ile-de-france","Quimper":"bretagne"}[city]
    access_root=pathlib.Path("data")/region/"acces/10"
    tiles={h3.cell_to_parent(c,5) for c in allcells}
    mask=set()
    for t in tiles:
        p=access_root/(t+".json")
        if p.exists():mask.update(load(p)["cells"])
    assert allcells<=mask,(city,len(allcells-mask))
    write(OUT/(city+"-iris.json"),{"schema":1,"res":10,"districts":records})
    write(OUT/(city+"-acces-r10.json"),{"res":10,"scope":"all accessible cells in H3 r5 tiles containing city IRIS; includes surroundings","cells":sorted(mask)})
    with (OUT/(city+"-quartiers.csv")).open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(["code_iris","nom","hexagones","ambiance_majoritaire","seuil_60","seuil_70","seuil_80"])
        import math
        for code,r in sorted(records.items()):
            counts=collections.Counter(ambiance(*h3.cell_to_latlng(c)) for c in r["cells"])
            counts.pop(None,None)
            w.writerow([code,r["name"],r["total"],counts.most_common(1)[0][0] if counts else "",*[math.ceil(r["total"]*n/100) for n in (60,70,80)]])
    summary[city]={"quartiers":len(records),"hexagones_iris":len(allcells),"hexagones_accessibles_tuiles":len(mask)}
    print(city,summary[city],flush=True)
write(OUT/"metadata.json",{"source_commit":"f303466b47787af294a4b2e98f116c79eebb10a5","iris_index":idx,"cities":summary,"audit":{"ok":sum(r["ok"] for r in audit),"total":len(audit)},"rules":{"resolution":10,"interpolation_max_m":20,"minimum_samples":3,"border_margin_fraction_of_mean_edge":0.15}})
(OUT/"LISEZMOI.md").write_text("""# CIMES — simulation quartiers
Uniquement des données publiques : aucun tracé personnel, activité, compte ou camp de base.
Les fichiers IRIS donnent les masques complets des quartiers habitat (codes INSEE IRIS), avec dénominateurs uniques. Les fichiers accès incluent toutes les cellules cartographiées accessibles des tuiles englobantes, donc aussi des alentours.
Les masques ne constituent PAS un graphe routier : des cellules voisines ne garantissent pas une liaison piétonne. Pour des itinéraires réalistes, utiliser un graphe OSM public distinct, sans données personnelles ; sinon qualifier la simulation d'approximation.
Moteur CIMES : H3 r10 ; chaque segment est subdivisé en ceil(distance/20 m) intervalles (au moins 1), le premier point n'est compté qu'au premier segment de chaque ligne. Un point doit être à au moins 15 % du côté moyen H3 de chaque bord. Au moins 3 points valides dans une cellule pendant une même sortie. Pas de tampon autour de la trace ; union des cellules validées entre sorties. Progression = intersection avec masque IRIS / total du masque. Comparer 60, 70, 80 %. Seuils entiers arrondis au supérieur dans les CSV.
Ambiance majoritaire des cellules accessibles à titre indicatif, non règle définitive du moteur.
Sources : IGN-INSEE Contours IRIS (Licence Ouverte), © contributeurs OpenStreetMap ODbL https://www.openstreetmap.org/copyright ; classification CIMES. Instantané des accès 27 novembre 2026.
""",encoding="utf-8")
with zipfile.ZipFile("/tmp/CIMES-simulation-quartiers-Grenoble-Paris-Quimper.zip","w",zipfile.ZIP_DEFLATED) as z:
    for p in sorted(OUT.iterdir()):z.write(p,p.name)
print("AUDIT",sum(r["ok"] for r in audit),"/",len(audit),flush=True)
