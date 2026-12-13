"""Independent massif / cross-border audit of the frozen isolation simulation.
Comparison-only OSM peaks are never exported as cards. Broad border boxes are
a pilot coverage approximation, not certification of the international boundary.
"""
import argparse,collections,hashlib,json,math,pathlib,re,time,urllib.request,urllib.parse
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from shapely.geometry import Point
from rarete_atlas_staging import load,write,global_geometry,global_matches
from rarete_nature_direct_audit import norm
from rarete_identity_isolation_sensitivity import xyz
from rarete_territoriale_simulation import L
BOXES={"pyrenees":(42,-2.1,43.6,3.4),"alpes-sud":(43.5,6.1,45.1,8.0),"alpes-nord":(44.9,6.0,46.6,8.2),"jura-suisse":(45.8,5.6,48.0,8.1),"rhin":(47.3,7.0,49.2,8.6),"nord-est":(48.7,3.8,50.4,8.0),"nord":(49.7,2.1,51.3,4.7)}
NAMES={"alpes":"Alpes","massif des alpes":"Alpes","massif alpin":"Alpes","massif central":"Massif central","pyrenees":"Pyrénées","massif des pyrenees":"Pyrénées","jura":"Jura","massif du jura":"Jura","massif jurassien":"Jura","vosges":"Vosges","massif des vosges":"Vosges","massif vosgien":"Vosges","corse":"Corse"}
def parse_massifs(path):
    sheets=pd.read_excel(path,sheet_name=None,header=None,dtype=str)
    mapping={};schemas=[]
    def label(v):return NAMES.get(norm(str(v)))
    for sheet,frame in sheets.items():
        schemas.append({"sheet":sheet,"rows":len(frame),"head":frame.head(10).fillna("").values.tolist()})
        # Select columns by explicit header, or named sheet for massif-specific tables.
        for ri,row in enumerate(frame.head(20).fillna("").values.tolist()):
            cols=[norm(str(v)) for v in row]
            codecols=[i for i,x in enumerate(cols) if x in ("code commune","code insee","code insee commune","code insee de la commune","code officiel geographique","code geographique","codgeo","com","code com","code commune 2022","code insee 2022","code commune cog 2022") or ("commune" in x and ("code" in x or "insee" in x))]
            massifcols=[i for i,x in enumerate(cols) if ("massif" in x and not ("code" in x or "numero" in x)) or x in ("massif","libelle massif")]
            if len(codecols)!=1:continue
            for values in frame.iloc[ri+1:].fillna("").values.tolist():
                v=str(values[codecols[0]]).strip()
                if not re.fullmatch(r"(?:[0-9]{4,5}|2[AB][0-9]{3})",v):continue
                names={label(values[i]) for i in massifcols if label(values[i])}
                if not names and label(sheet):names={label(sheet)}
                if len(names)!=1:continue
                code=v.zfill(5);name=next(iter(names))
                if code in mapping and mapping[code]!=name:raise ValueError("Massif code conflict "+code)
                mapping[code]=name
            break
    return mapping,schemas
def fetch_box(box):
    q='[out:json][timeout:90];node["natural"="peak"]["name"]('+','.join(map(str,box))+');out body;'
    req=urllib.request.Request("https://overpass-api.de/api/interpreter",data=urllib.parse.urlencode({"data":q}).encode(),headers={"User-Agent":"CIMES-public-catalogue-audit/1.0"})
    for i in range(3):
        try:
            with urllib.request.urlopen(req,timeout=120) as f:d=json.load(f)
            if d.get("remark"):raise ValueError(d["remark"])
            assert isinstance(d.get("elements"),list)
            return d
        except Exception:
            if i==2:raise
            time.sleep(10*(i+1))
def ele(v):
    try:z=float(str(v).strip().replace(",","."))
    except (ValueError,TypeError):return None
    return z if math.isfinite(z) and -100<=z<=5000 else None
def main():
    a=argparse.ArgumentParser()
    for arg in ("source","isolation","massifs","out"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=a.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    source,_,_,conflicts=load(a.source);assert not conflicts
    rows=json.loads((a.isolation/"dominance-cache.json").read_text())
    assert len(rows)==22782 and set(rows)<=set(source)
    keys=sorted(k for k in rows if rows[k]["status"]=="ok")
    variants=sorted(rows[keys[0]]["variants"])
    tree=cKDTree(np.array([xyz(source[k]) for k in keys]));radius={r:2*math.sin(r/6371/2) for r in (3,6)}
    mapping,schemas=parse_massifs(a.massifs);write(a.out/"massif-schema.json",schemas)
    print("CIMES_MASSIF_SCHEMA",json.dumps(schemas,ensure_ascii=False),flush=True)
    print("CIMES_MASSIF_CODES",json.dumps({"rows":len(mapping),"groups":dict(collections.Counter(mapping.values()))}),flush=True)
    massif_ok=len(mapping)>3000 and set(mapping.values())>={"Alpes","Pyrénées","Massif central","Vosges","Jura"}
    if massif_ok:
        gtree,shapes,codes=global_geometry(a.source)
        groups=collections.defaultdict(list)
        for k in keys:
            p=source[k];hits=global_matches(Point(p["lon"],p["lat"]),gtree,codes)
            name=mapping.get(hits[0],"Hors périmètre / non rattaché") if len(hits)==1 else "Non résolu"
            groups[name].append(k)
        stats={name:{v:{"summits":len(ids),"exceptional":sum(rows[k]["variants"][v]["rarity"]=="exceptionnelle" for k in ids),"bonusPositive":sum(rows[k]["variants"][v]["bonus"]>0 for k in ids),"bonusFull":sum(rows[k]["variants"][v]["bonus"]==1 for k in ids)} for v in variants} for name,ids in groups.items()}
        write(a.out/"massif-report.json",stats);print("CIMES_MASSIF_REPORT",json.dumps(stats,ensure_ascii=False),flush=True)
    external={};coverage={};failures={}
    # All named nodes in the broad border boxes, not merely those tagged with a
    # foreign country. Missing inland catalogue peaks are also useful comparators.
    for name,box in BOXES.items():
        try:
            d=fetch_box(box);coverage[name]={"bbox":box,"timestamp":d.get("osm3s",{}).get("timestamp_osm_base"),"nodes":len(d["elements"])}
            for e in d["elements"]:
                ident="n"+str(e["id"])
                if ident in rows:continue
                tags=e.get("tags",{});p={"id":ident,"n":tags.get("name"),"lat":e["lat"],"lon":e["lon"],"ele":ele(tags.get("ele"))}
                external[ident]=p
        except Exception as e:failures[name]=str(e)[:200]
        write(a.out/"border-comparators.json",external)
        time.sleep(2)
    conflicts_by_peak=collections.defaultdict(lambda:{"higher3":[],"higher6":[],"unknown3":[],"unknown6":[]})
    for e in external.values():
        hits=tree.query_ball_point(xyz(e),radius[6])
        for i in hits:
            k=keys[i];z=rows[k]["elevation"]
            # Exact same OSM node was removed above; near duplicate needs review.
            d=float(np.linalg.norm(tree.data[i]-xyz(e)))
            if e["ele"] is None:kind="unknown"
            elif e["ele"]>z:kind="higher"
            else:continue
            item={"id":e["id"],"name":e["n"],"ele":e["ele"]}
            conflicts_by_peak[k][kind+"6"].append(item)
            if d<=radius[3]:conflicts_by_peak[k][kind+"3"].append(item)
    affected=[]
    for k,c in conflicts_by_peak.items():
        old=rows[k]["dominanceBonus"]
        new=0 if c["higher3"] or c["unknown3"] else min(old,.5) if c["higher6"] or c["unknown6"] else old
        if new<old:affected.append({"id":k,"name":source[k]["n"],"oldDominance":old,"conservativeDominance":new,**c})
    report={"status":"comparison-only-pilot-not-live","massifMappingValid":massif_ok,"borderBoxes":coverage,"failedBoxes":failures,"externalComparators":len(external),"missingComparatorElevation":sum(e["ele"] is None for e in external.values()),"affectedDominance":len(affected),"limitations":["Broad boxes, not exact 6km border geometry; external nodes are comparison-only, not foreign-country-certified.","No elevation from missing tags; unknown higher neighbors block confidence.","OSM live query snapshot differs from frozen catalogue; completeness not certified.","Massif list COG 2022; current commune code joins require audit. No production changes."]}
    write(a.out/"border-impact.json",affected);write(a.out/"report.json",report)
    print("CIMES_BORDER_PILOT",json.dumps(report,ensure_ascii=False),flush=True)
    if failures or not massif_ok:raise SystemExit("Incomplete massif or border evidence; cannot certify")
if __name__=="__main__":main()
