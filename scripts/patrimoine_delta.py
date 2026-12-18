"""Read-only pilot for the exact three heritage-rule changes; no rarity or catalogue writes."""
import argparse, ast, collections, json, math, re, unicodedata
from pathlib import Path

CITIES = {"75056":"Paris","69123":"Lyon","13055":"Marseille","38185":"Grenoble"}
FUNCS = {"geom","ring_area_m2","simplify","centroid","classer","classe","ancien","culte","sous_type","acces_incertain"}
CONSTS = {"MANEGES","BANAL","BAT_OK","MM_OK","MOTS","NON","BANAL_NOM","GENERIQUE","RURAL"}
def rules(path):
    selected = [n for n in ast.parse(path.read_text()).body if
        isinstance(n,ast.FunctionDef) and n.name in FUNCS or
        isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in CONSTS for t in n.targets)]
    env = {"math":math,"re":re}
    exec(compile(ast.Module(body=selected,type_ignores=[]),str(path),"exec"),env)
    return env
def norm(x):
    return "".join(c for c in unicodedata.normalize("NFD",x.lower()) if c.isalnum())
def meters(a,b):
    return math.hypot((a["lat"]-b["lat"])*110540,(a["lon"]-b["lon"])*111320*math.cos(math.radians(a["lat"])))
def same(a,b):
    if a["id"]==b["id"] or a["id"] in b.get("aliases",[]):return True
    if a.get("wd") and a["wd"]==b.get("wd"):return True
    return norm(a["n"])==norm(b["n"]) and meters(a,b)<400
def ring_contains(r,lon,lat):
    inside=False
    for (x,y),(u,v) in zip(r,r[1:]):
        if (y>lat)!=(v>lat) and lon<(u-x)*(lat-y)/(v-y)+x:inside=not inside
    return inside
def contains(g,lon,lat):
    polys=[g["coordinates"]] if g["type"]=="Polygon" else g["coordinates"]
    return any(ring_contains(p[0],lon,lat) and not any(ring_contains(h,lon,lat) for h in p[1:]) for p in polys)
def accepted(env,t,area,wd,name):
    if not name or t.get("access") in env["NON"] or env["BANAL_NOM"].match(name):return None
    c=env["classer"](t,area,wd)
    if not c:return None
    if not wd and env["GENERIQUE"].match(name) and c[1] not in env["RURAL"]:return None
    if not wd and name[0].islower():return None
    if c[1]=="lac" and area<5000:return None
    return c
def candidate(f,old,new):
    t=f.get("properties",{}); name=(t.get("name:fr") or t.get("name") or "").strip()
    if not f.get("id") or not f.get("geometry"):return None
    gm=new["geom"](f["geometry"])
    if not gm:return None
    lat,lon,area,poly=gm
    wd=t.get("wikidata") if re.fullmatch(r"Q\d+",t.get("wikidata") or "") else None
    before=accepted(old,t,area,wd,name); after=accepted(new,t,area,wd,name)
    if before or not after or after not in (("curiosite","fontaine"),("patrimoine","monument")):return None
    e={"id":str(f["id"]),"n":name,"f":after[0],"c":after[1],"lat":round(lat,6),"lon":round(lon,6)}
    if wd:e["wd"]=wd
    if poly:e.update(poly=poly,ha=round(area/10000,1))
    if new["classe"](t):e["mho"]=1
    if new["acces_incertain"](t,after,wd):e["acc"]="?"
    t2=new["sous_type"](t,after,name)
    if t2:e["t2"]=t2
    if (t.get("wikimedia_commons") or "").startswith("File:"):e["img"]=t["wikimedia_commons"][5:]
    return e,("fontaines" if after[1]=="fontaine" else "halles" if t.get("amenity")=="marketplace" or t.get("building") in ("marketplace","market_hall") else "administratif"),t.get("ref:mhs")
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--geojsonseq",type=Path,required=True);p.add_argument("--reference",type=Path,required=True)
    p.add_argument("--contours",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    old=rules(args.reference/"scripts/lieux.py");new=rules(Path(__file__).with_name("lieux.py"))
    contours={city:json.loads((args.contours/(code+".json")).read_text())["geometry"] for code,city in CITIES.items()}
    existing=[]
    for region in ("rhone-alpes","ile-de-france","provence-alpes-cote-d-azur"):
        for tile in (args.reference/"enrichi"/region/"lieux").glob("*.json"):
            if tile.name!="index.json":existing.extend(json.loads(tile.read_text())["elements"])
    assert existing,"reference catalogue absent"
    ids={x["id"]:x for x in existing};bywd=collections.defaultdict(list);byname=collections.defaultdict(list)
    for x in existing:
        if x.get("wd"):bywd[x["wd"]].append(x)
        byname[norm(x["n"])].append(x)
        for a in x.get("aliases",[]):ids[a]=x
    found={city:[] for city in contours};already=collections.Counter()
    with args.geojsonseq.open() as f:
        for line in f:
            if not line.strip():continue
            hit=candidate(json.loads(line.strip().lstrip("\x1e")),old,new)
            if not hit:continue
            e,kind,ref=hit
            city=next((city for city,g in contours.items() if contains(g,e["lon"],e["lat"])),None)
            if not city:continue
            if e["id"] in ids or any(same(e,x) for x in bywd.get(e.get("wd"),[])+byname[norm(e["n"])]):
                already[city]+=1;continue
            if any(same(e,x["place"]) for x in found[city]):continue
            found[city].append({"place":e,"rule":kind,"ref_mhs":ref})
    report={city:{"candidates":len(rows),"by_rule":dict(collections.Counter(x["rule"] for x in rows)),"already_in_catalogue":already[city]} for city,rows in found.items()}
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (args.output/"candidates.json").write_text(json.dumps(found,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
if __name__=="__main__":main()
