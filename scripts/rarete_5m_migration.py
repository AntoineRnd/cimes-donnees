#!/usr/bin/env python3
"""Stage a 5m index and compare actual H3 r9 access masks on benchmark communes.
No live write, no new OSM extraction, no change to any earned reward."""
import argparse, collections, gzip, hashlib, json, pathlib, shutil, urllib.request
import h3, ijson
from shapely import make_valid
from shapely.geometry import shape, Polygon
from rarete_atlas_staging import digest, write
from rarete_boundary_5m import sha_file, RARITY

GEOMETRY_SHA="0a315fa7707bd66c779e703a2de2d5ab88e53303df02e1aabde5071f7230a362"
ACCESS_PIN="c5fe684ba97e2607b8fba6da49b236f182834879"
OLD_GEO_PIN="9cf294cf473b7e386016ee58869ef40cc75d5da4"
WITNESSES={"26049","38516","38185","28422","29232","33009","75101","69381","13201"}
# App's region bounding boxes, [south,west,north,east], for exactly the same access union.
REGIONS={"alsace":[47.36,6.75,49.07,8.22],"aquitaine":[42.78,-1.84,45.7,1.44],"auvergne":[44.61,1.98,46.8,4.49],"basse-normandie":[48.19,-1.95,49.72,.93],"bourgogne":[46.17,2.85,48.38,5.51],"bretagne":[47.29,-5.14,48.88,-1.03],"centre":[46.33,.05,48.94,3.12],"champagne-ardenne":[47.6,3.41,50.16,5.86],"corse":[41.34,8.54,43.03,9.56],"franche-comte":[46.26,5.28,48.02,7.23],"haute-normandie":[48.66,.06,50.07,1.8],"ile-de-france":[48.12,1.44,49.25,3.56],"languedoc-roussillon":[41.99,1.25,44.98,4.83],"limousin":[44.93,.67,46.44,2.62],"lorraine":[47.71,4.85,49.61,7.64],"midi-pyrenees":[42.57,-.41,45.03,3.44],"nord-pas-de-calais":[49.94,1.56,51.09,4.29],"pays-de-la-loire":[46.27,-2.62,48.57,.92],"picardie":[48.84,1.38,50.37,4.26],"poitou-charentes":[45.12,-1.56,47.15,1.15],"provence-alpes-cote-d-azur":[42.99,4.21,45.16,7.75],"rhone-alpes":[44.13,3.69,46.52,7.19]}
def read(p):return json.loads(p.read_text())
def polygons(g):
    if g.geom_type=="Polygon":return [g]
    return [p for child in getattr(g,"geoms",[]) for p in polygons(child)]
def cells(parts):
    result=set()
    for p in parts:
        outer=[(y,x) for x,y in p.exterior.coords]
        holes=[[(y,x) for x,y in r.coords] for r in p.interiors]
        result.update(h3.polygon_to_cells(h3.LatLngPoly(outer,*holes),9))
    return result
def bounds(parts):
    b=[p.bounds for p in parts]
    return [min(x[0] for x in b),min(x[1] for x in b),max(x[2] for x in b),max(x[3] for x in b)]
def old_parts(root):
    by=collections.defaultdict(dict)
    for folder in ("atlas-communes","atlas-arrondissements"):
        local=collections.defaultdict(dict)
        for f in sorted((root/folder).glob("*.json")):
            if f.name=="index.json":continue
            for code,c in read(f)["communes"].items():
                if code not in WITNESSES:continue
                for p in c["polygons"]:
                    local[code][digest(p)]=p
        # Same priority as app: official arrondissement layer overrides commune.
        for code,parts in local.items():by[code]=parts
    return {c:[p for coords in parts.values() for p in polygons(make_valid(Polygon(coords[0],coords[1:])))] for c,parts in by.items()}
def new_parts(path):
    out={}
    with gzip.open(path,"rb") as f:
        for x in ijson.items(f,"features.item",use_float=True):
            p=x["properties"];code=str(p.get("code") or p.get("insee") or p.get("INSEE_COM") or "")
            if code in WITNESSES:out[code]=polygons(make_valid(shape(x["geometry"])))
    return out
CACHE={}
def access_json(path):
    if path not in CACHE:
        url="https://raw.githubusercontent.com/AntoineRnd/cimes-donnees/"+ACCESS_PIN+"/data/"+path
        with urllib.request.urlopen(url,timeout=25) as r:CACHE[path]=json.load(r)
    return CACHE[path]
def accessible(parts,all_cells):
    w,s,e,n=bounds(parts)
    found=set();versions={}
    for region,(rs,rw,rn,re) in REGIONS.items():
        if n<rs or s>rn or e<rw or w>re:continue
        i=access_json(region+"/acces/index.json")
        assert "9" in i["res"] and i["tuile_res"]<=9
        versions[region]=i["version"]
        avail=set(i["res"]["9"]["tuiles"])
        for t in sorted({h3.cell_to_parent(c,i["tuile_res"]) for c in all_cells}&avail):
            found.update(access_json(region+"/acces/9/"+t+".json")["cells"])
    assert versions
    return found&all_cells,versions
def main():
    ap=argparse.ArgumentParser()
    for name in ("geometry","old-geo","boundary","delivery","out"):ap.add_argument("--"+name,type=pathlib.Path,required=True)
    a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    assert sha_file(a.geometry)==GEOMETRY_SHA
    src=read(a.boundary/"territory-index-5m-candidate.json")
    assert src["geometry_sha256"]==GEOMETRY_SHA and src["rarity_sha256"]==RARITY and not src["activation_allowed"]
    package=a.out/"delivery-candidate";shutil.copytree(a.delivery/"delivery-candidate",package)
    manifest=read(package/"manifest.json");assert manifest["rarity_sha256"]==RARITY and not manifest["activation_allowed"]
    rarity={}
    for key,meta in manifest["rarity_shards"].items():
        data=read(package/"rarity"/(key+".json"))
        assert digest(data)==meta["sha256"]
        assert not set(data)&set(rarity);rarity.update(data)
    assert len(rarity)==181741
    geometry_index=digest(src["territories"])
    release=digest({"previous":manifest["release"],"rarity":RARITY,"geometry":GEOMETRY_SHA,"territory_index":geometry_index})
    shutil.rmtree(package/"territories");(package/"territories").mkdir()
    grouped=collections.defaultdict(dict);seen=set()
    for code,row in src["territories"].items():
        assert row["counts"]==list(map(len,row["ids"]))
        for tier,ids in enumerate(row["ids"]):
            for ident in ids:
                assert ident not in seen and rarity[ident]==tier
                seen.add(ident)
        grouped[code[:2]][code]={"ids":row["ids"],"counts":row["counts"]}
    assert len(seen)==177318 and len(src["unresolved_ids"])==4423 and not seen&set(src["unresolved_ids"])
    meta={}
    for prefix,entries in grouped.items():
        payload={"schema":1,"release":release,"rarity_sha256":RARITY,"territories":entries}
        path=package/"territories"/(prefix+".json");write(path,payload)
        assert read(path)==payload
        meta[prefix]={"territories":len(entries),"sha256":digest(payload),"bytes":path.stat().st_size}
    write(package/"unassigned-territory-ids.json",src["unresolved_ids"])
    manifest.update(release=release,geometry_sha256=GEOMETRY_SHA,geometry_index_sha256=geometry_index,territory_shards=meta,unresolved_count=len(src["unresolved_ids"]),unassigned_sha256=digest(src["unresolved_ids"]),activation_allowed=False)
    manifest["blockers"]=["5m geometry delivery and app migration","benchmark access mask qualification","legacy and duplicate review","live catalogue alignment"]
    write(package/"manifest.json",manifest)
    old=old_parts(a.old_geo);new=new_parts(a.geometry)
    assert set(old)==set(new)==WITNESSES
    results={}
    for code in sorted(WITNESSES):
        p,q=old[code],new[code];x,y=cells(p),cells(q)
        assert 0<len(x)<=50000 and 0<len(y)<=50000
        xa,vx=accessible(p,x);ya,vy=accessible(q,y)
        assert all(vx[k]==vy[k] for k in set(vx)&set(vy))
        results[code]={"old_cells":len(x),"new_cells":len(y),"old_accessible":len(xa),"new_accessible":len(ya),"accessible_retained":len(xa&ya),"accessible_removed":len(xa-ya),"accessible_added":len(ya-xa),"old_required_90":(9*len(xa)+9)//10,"new_required_90":(9*len(ya)+9)//10,"access_versions_old":vx,"access_versions_new":vy}
        print(code,results[code],flush=True)
    report={"status":"staging-not-live","release":release,"geometry_sha256":GEOMETRY_SHA,"old_geometry_pin":OLD_GEO_PIN,"access_pin":ACCESS_PIN,"exact_rarity_parity":len(seen),"unassigned":len(src["unresolved_ids"]),"benchmark_masks":results,"activation_allowed":False,"limitations":["H3 centre containment only; access masks are existing pinned catalogue, not CW5 certification","No user journal used; existing awards remain immutable","National geometry delivery and migration still required"]}
    write(a.out/"report.json",report);print(json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
