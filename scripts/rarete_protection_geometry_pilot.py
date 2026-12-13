"""Official DREAL ARA pilot; identity + spatial inclusion, not generic containment.
The ministry SITE inventory declares incomplete coverage. This is regional,
not a national protection inventory, and outputs no production files.
"""
import argparse,collections,hashlib,json,pathlib,re,tempfile,urllib.request,zipfile
import geopandas as gpd
from shapely import make_valid
from shapely.geometry import Point,Polygon
from shapely.strtree import STRtree
from rarete_aplusplus_comparison import BASE,historical_scores,memorial_bonus,REVIEW_TYPES
from rarete_atlas_staging import load,digest,write
from rarete_nature_direct_audit import norm,protection_increment
from rarete_territoriale_simulation import L
SOURCES={
    "site-classe":("https://www.data.gouv.fr/api/1/datasets/r/c83635c0-b1f5-41ef-b85e-86c8bc84ca53",1.5),
    "site-inscrit":("https://www.data.gouv.fr/api/1/datasets/r/fd929df5-633c-44de-bda3-d1920ba05936",.75)}
def identity(s):
    s=norm(s)
    s=re.sub(r"^sites? (?:classe|classes|inscrit|inscrits)(?: (?:de|du|des|d))? ","",s)
    s=re.sub(r"^site (?:de|du|des|d) ","",s)
    return re.sub(r"^(?:le|la|les|l) ","",s).strip()
def match_name(a,b):
    # No substring match (e.g. Sommet X vs Massif X). No fuzzy auto-promotion.
    return bool(identity(a)) and identity(a)==identity(b)
def geom(p):
    if p.get("poly"):
        try:
            g=make_valid(Polygon([(x[1],x[0]) for x in p["poly"]]))
            if g.is_empty or g.area<=0:return None
            return g
        except Exception:return None
    return Point(p["lon"],p["lat"])
def included(place,site):
    if place.geom_type=="Point":return site.covers(place)
    return place.area>0 and place.intersection(site).area/place.area>=.80
def tests():
    a=Polygon([(0,0),(1,0),(1,1),(0,1)])
    b=Polygon([(-2,-2),(2,-2),(2,2),(-2,2)])
    assert included(a,b) and included(Point(.5,.5),b)
    assert match_name("Cascade X","Site classé de la cascade X")
    assert not match_name("Sommet X","Massif X")
    assert not included(Point(4,4),b)
def read_layer(url,root,kind):
    data=urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"CIMES-public-geodata-audit/1.0"}),timeout=120).read()
    checksum=hashlib.sha256(data).hexdigest()
    f=root/(kind+".data");f.write_bytes(data)
    if zipfile.is_zipfile(f):
        with zipfile.ZipFile(f) as z:
            paths=[n for n in z.namelist() if n.lower().endswith((".shp",".tab",".gpkg",".geojson"))]
        if len(paths)!=1:raise ValueError("Ambiguous dataset files: "+repr(paths))
        frame=gpd.read_file("zip://"+str(f)+"!"+paths[0])
    else:
        f=f.rename(root/(kind+".geojson"));frame=gpd.read_file(f)
    if frame.crs is None:raise ValueError("Missing CRS")
    frame=frame.to_crs(2154)
    print("CIMES_PROTECTION_SCHEMA",json.dumps({"kind":kind,"rows":len(frame),"columns":list(frame.columns)},ensure_ascii=False),flush=True)
    by_normalized={norm(c).replace(" ",""):c for c in frame.columns if c!="geometry"}
    # Only explicit site-name/label fields; do not infer from arbitrary text.
    namefield=next((by_normalized[x] for x in ("nomsite","nomdusite","nom","libellesite","libelle","nomsup","nomgen","nomgenerateur","nomsc","nomsi","nomsici") if x in by_normalized),None)
    if not namefield:raise ValueError("Unknown name field; inspect schema")
    rows=[]
    for _,row in frame.iterrows():
        name=row[namefield];g=row.geometry
        if not isinstance(name,str) or not name.strip() or g is None or g.is_empty:continue
        g=make_valid(g)
        if g.area>0:rows.append((name,g))
    assert rows
    return rows,{"url":url,"sha256":checksum,"sourceRows":len(frame),"usableRows":len(rows),"nameField":namefield}
def main():
    tests()
    a=argparse.ArgumentParser();a.add_argument("--nature",type=pathlib.Path,required=True);a.add_argument("--out",type=pathlib.Path,required=True);a.add_argument("--source",type=pathlib.Path,default=pathlib.Path("enrichi"));a=a.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    source,_,_,conflicts=load(a.source);assert not conflicts
    base=json.loads((a.source/"rarete/rarete-par-lieu-corrigee.json").read_text());assert digest(base)==BASE
    before=json.loads((a.nature/"candidate-direct-evidence-not-live.json").read_text());assert set(before)==set(base)
    mismatches={r["id"] for r in json.loads((a.nature/"type-mismatches.json").read_text())}
    direct={r["id"]:r["increment"] for r in json.loads((a.nature/"direct-protection-rows.json").read_text())}
    scored,type_base,bonus,_=historical_scores(source,base)
    rows=[];metadata={};errors={}
    with tempfile.TemporaryDirectory() as td:
        for kind,(url,amount) in SOURCES.items():
            try:
                features,meta=read_layer(url,pathlib.Path(td),kind);metadata[kind]=meta
                rows.extend((name,g,kind,amount) for name,g in features)
            except Exception as e:
                errors[kind]=str(e);print("CIMES_PROTECTION_SOURCE_ERROR",kind,str(e),flush=True)
    assert rows,"No official geometries available"
    tree=STRtree([r[1] for r in rows])
    from pyproj import Transformer
    from shapely.ops import transform
    projector=Transformer.from_crs(4326,2154,always_xy=True).transform
    candidates=[];inside=0;named=0;raised=0;changed=0;invalid=0
    for k in sorted(before):
        p=dict(source[k])
        # Catalogue extends over old regions, so use all places and a spatial
        # index, not regional file labels. Bounding box only accelerates.
        if not(43.8<=p["lat"]<=47.1 and 2.0<=p["lon"]<=7.5):continue
        place=geom(p)
        if place is None:invalid+=1;continue
        g=transform(projector,place)
        hits=[rows[int(i)] for i in tree.query(g) if included(g,rows[int(i)][1])]
        if not hits:continue
        inside+=1
        matches=[(n,kind,v) for n,_,kind,v in hits if match_name(p["n"],n)]
        if not matches:continue
        named+=1
        if k in REVIEW_TYPES:p["c"],p["t2"]=REVIEW_TYPES[k]
        if k in mismatches:p.update(sl=0,wd=None,wp=None,wikipedia=None)
        amount=max(v for _,_,v in matches);new_inc=protection_increment(p,amount)
        old_inc=direct.get(k,0);extra=max(0,new_inc-old_inc)
        sc=round(type_base(p)+bonus(p)+memorial_bonus(p,type_base)+max(old_inc,new_inc),3)
        level=2 if sc>=4.25 and not scored[k]["gen"] else 1 if sc>=2 else 0
        result=L[max(L.index(before[k]),level)] if extra else before[k]
        raised+=int(extra>0);changed+=int(result!=before[k])
        candidates.append({"id":k,"name":p["n"],"category":p.get("c"),"matches":matches,"extraBonus":extra,"score":sc,"before":before[k],"after":result})
    report={"status":"regional-pilot-not-live","scope":"DREAL Auvergne-Rhone-Alpes only","sources":metadata,"sourceErrors":errors,"invalidPlaceGeometries":invalid,"funnel":{"inside":inside,"nameMatch":named,"scoreIncrease":raised,"rarityChange":changed},"transitions":dict(collections.Counter(r["before"]+"->"+r["after"] for r in candidates if r["before"]!=r["after"])),"limitations":["Not complete national layer.","Exact normalized name only; no partial name promotions.","Polygon overlap in Lambert-93; minimum 80% of place only.","No automatic bonus from mere inclusion.","No publication."]}
    write(a.out/"report.json",report);write(a.out/"matches.json",candidates)
    print("CIMES_OFFICIAL_PROTECTION_FUNNEL",json.dumps(report,ensure_ascii=False),flush=True)
    if errors:raise SystemExit("One or more official layers missing; partial result only")
if __name__=="__main__":main()
