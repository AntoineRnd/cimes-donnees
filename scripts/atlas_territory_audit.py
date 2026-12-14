"""Read-only audit of the actual CIMES Atlas release against Etalab 2026 5m.
No private locations, no writes to published data. Not a GPS/field certificate."""
import argparse,collections,gzip,hashlib,json,pathlib,subprocess,unicodedata
import h3,ijson
from shapely.geometry import shape,Point,Polygon,MultiPolygon
from shapely import make_valid
from shapely.strtree import STRtree
GEO="9cf294cf473b7e386016ee58869ef40cc75d5da4"
CAT="f286448a96c1d44420cbfac1b6139e38d3b81b06"
REPLACED={"75056","69123","13055"}
def read(p):return json.loads(p.read_text())
def norm(n):return unicodedata.normalize("NFC",str(n)).casefold().strip()
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def rev(p):return subprocess.check_output(["git","-C",str(p),"rev-parse","HEAD"],text=True).strip()
def load_tiles(base,field):
    idx=read(base/"index.json");assert idx["schema"]==1 and idx["tileRes"]==5
    assert len(set(idx["tiles"]))==len(idx["tiles"])
    rows={};membership={};conflicts=[];invalid=[];geoms={}
    assert set(idx["tiles"])=={p.stem for p in base.glob("*.json") if p.name!="index.json"}
    for tile in idx["tiles"]:
        assert h3.is_valid_cell(tile) and h3.get_resolution(tile)==5
        j=read(base/(tile+".json"));assert j["schema"]==1
        membership[tile]=set(j[field])
        for code,r in j[field].items():
            if code in rows:
                if rows[code]!=r:conflicts.append({"code":code,"tile":tile})
            else:rows[code]=r
    for code,r in rows.items():
        g=MultiPolygon([Polygon(p[0],p[1:]) for p in r["polygons"]])
        if not g.is_valid or g.is_empty:invalid.append(code);g=make_valid(g)
        geoms[code]=g
    return idx,rows,membership,conflicts,invalid,geoms
class Index:
    def __init__(self,geoms):
        self.codes=list(geoms);self.geoms=list(geoms.values());self.tree=STRtree(self.geoms)
    def matches(self,p,allowed=None):
        return sorted(self.codes[i] for i in self.tree.query(p) if (allowed is None or self.codes[i] in allowed) and self.geoms[i].covers(p))
def app_ring(x,y,r):
    inside=False
    for i,a in enumerate(r):
        b=r[i-1]
        if (a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:inside=not inside
    return inside
def app_locate(p,members,rows,index):
    # Same ray crossing as current app; bbox spatial index is an acceleration,
    # never a substitute for checking the original rings.
    return sorted(c for c in (index.codes[i] for i in index.tree.query(p)) if c in members and any(app_ring(p.x,p.y,poly[0]) and not any(app_ring(p.x,p.y,h) for h in poly[1:]) for poly in rows[c]["polygons"]))
def features(p):
    with gzip.open(p,"rb") as f:
        yield from ijson.items(f,"features.item",use_float=True)
def code_of(props):
    value=props.get("code") or props.get("code_insee") or props.get("insee") or props.get("codeCommune") or props.get("commune")
    if isinstance(value,dict):value=value.get("code") or value.get("insee")
    return str(value).strip().upper().zfill(5) if value is not None else ""
def main(a):
    assert rev(a.geo)==GEO and rev(a.catalogue)==CAT
    a.out.mkdir(parents=True,exist_ok=True)
    ci,comm,ctiles,conf,invalid,cgeom=load_tiles(a.geo/"enrichi/atlas-communes","communes")
    ai,arr,atiles,aconf,ainvalid,ageom=load_tiles(a.geo/"enrichi/atlas-arrondissements","communes")
    assert len(comm)==ci["communes"]==34790 and len(arr)==ai["count"]==45
    overlap=sorted(set(comm)&set(arr))
    overlap_details=[{"code":c,"communeName":comm[c]["name"],"arrondissementName":arr[c]["name"],"samePolygons":comm[c]["polygons"]==arr[c]["polygons"]} for c in overlap]
    print("CIMES_AUDIT_DUPLICATE_CODES",json.dumps(overlap_details,ensure_ascii=False),flush=True)
    (a.out/"duplicate-codes.json").write_text(json.dumps(overlap_details,ensure_ascii=False,indent=2))
    # App merges the arrondissement entry over the commune entry, tile by tile.
    # Shared IDs are legitimate inputs to this audit, not a reason to stop.
    official={};names={};badref=[]
    for ft in features(a.reference):
        props=ft["properties"];code=code_of(props)
        assert code and code not in names,(code,list(props))
        names[code]=props.get("nom") or props.get("name")
        if code not in comm:continue
        g=shape(ft["geometry"])
        if not g.is_valid:badref.append(code);g=make_valid(g)
        official[code]=g
    missing=sorted(set(comm)-set(official))
    name_diffs=[{"code":c,"cimes":r["name"],"reference":names[c]} for c,r in comm.items() if c in official and names[c] and norm(r["name"])!=norm(names[c])]
    source_rows={**comm,**arr};appgeom={**cgeom,**ageom};appidx=Index(appgeom);refidx=Index(official);rawidx=Index(cgeom);arridx=Index(ageom)
    # Municipal arrondissement identities are separate; parent city comparison
    # maps them only for this audit, not for ownership in the app.
    def parent(c):
        return "75056" if c.startswith("751") and c in arr else "69123" if c.startswith("6938") and c in arr else "13055" if c.startswith("132") and c in arr else c
    stats=collections.defaultdict(collections.Counter);examples=collections.defaultdict(list);affected=collections.defaultdict(set)
    def check(p,label,ident,expected=None):
        tile=h3.latlng_to_cell(p.y,p.x,5)
        members=(ctiles.get(tile,set())|atiles.get(tile,set()))-REPLACED
        # An arrondissement entry overrides a commune only if present in
        # this particular tile. Replay exactly the app's per-tile merge.
        am=atiles.get(tile,set())
        cm=(ctiles.get(tile,set())-am)-REPLACED
        got=sorted(app_locate(p,cm,comm,rawidx)+app_locate(p,am-REPLACED,arr,arridx))
        ref=refidx.matches(p)
        parents=sorted(set(parent(c) for c in got))
        ref_parents=sorted(set(parent(c) for c in ref))
        bucket="same"
        if len(ref_parents)!=1:bucket="reference-ambiguous-or-outside"
        elif not got:bucket="app-no-match"
        elif len(got)!=1:bucket="app-ambiguous"
        elif parents!=ref_parents:bucket="different-commune"
        stats[label][bucket]+=1
        if expected is not None:
            stats[label]["expectedMatches"]+=ref_parents==[parent(expected)]
        if bucket in {"app-no-match","app-ambiguous","different-commune"}:
            affected[label].update(ref);affected[label].update(parents)
            if len(examples[label])<500:examples[label].append({"id":ident,"lat":p.y,"lon":p.x,"app":got,"reference":ref,"tile":tile,"classification":bucket})
        # Distinguish missing tile member from wrong simplified geometry.
        if len(ref)==1 and ref[0] not in REPLACED and ref[0] not in members:
            stats[label]["referenceCodeMissingFromTile"]+=1
        if len(got)==1 and got[0] in arr and any(c in arr for c in ref):
            stats[label]["arrondissementExactMatch" if got[0] in ref else "arrondissementMismatch"]+=1
        return {"app":got,"reference":ref,"classification":bucket}
    witnesses={};wanted={"bésayes","marches","grenoble","paris","lyon","quimper","arcachon","les villages vovéens","voves","saint-véran"}
    for code,g in official.items():
        p=g.representative_point()
        result=check(p,"interior",code,code)
        if norm(names[code]) in wanted:witnesses[code]={"name":names[code],"referenceInterior":result,"interiorCoordinate":[p.y,p.x]}
    print("CIMES_AUDIT_INTERIOR",json.dumps(dict(stats["interior"])),flush=True)
    mairie_count=0;mairie_props=None;mairie_unmatched=collections.Counter();mairie_total=0
    for ft in features(a.mairies):
        props=ft["properties"];mairie_props=list(props);code=code_of(props)
        mairie_total+=1
        if code not in official:
            mairie_unmatched[code or "<missing>"]+=1;continue
        p=shape(ft["geometry"])
        if p.geom_type!="Point":continue
        mairie_count+=1
        result=check(p,"mairies",code,code)
        if code in witnesses:witnesses[code]["mairie"]={**result,"coordinate":[p.y,p.x]}
    mairie_coverage_ok=mairie_count>30000
    print("CIMES_AUDIT_MAIRIE_COVERAGE",json.dumps({"total":mairie_total,"matched":mairie_count,"coverageOK":mairie_coverage_ok,"unmatchedExamples":mairie_unmatched.most_common(10)}),flush=True)
    print("CIMES_AUDIT_MAIRIES",json.dumps(dict(stats["mairies"])),flush=True)
    (a.out/"witnesses.json").write_text(json.dumps(witnesses,indent=2,ensure_ascii=False))
    print("CIMES_AUDIT_WITNESSES",json.dumps(witnesses,ensure_ascii=False),flush=True)
    # Whole pinned place catalogue. Deduplicate raw ID+coordinate; preserve
    # distinct positions with same ID as separate discrepancies.
    seen=set();categories=collections.Counter()
    for f in sorted(a.catalogue.glob("enrichi/*/lieux/*.json")):
        if f.name=="index.json":continue
        for r in read(f).get("elements",[]):
            y,x=r.get("lat"),r.get("lon")
            if not isinstance(y,(int,float)) or not isinstance(x,(int,float)):continue
            k=(str(r["id"]),y,x)
            if k in seen:continue
            seen.add(k);categories[r.get("t") or r.get("c") or "unknown"]+=1
            check(Point(x,y),"catalogue",k[0])
    catalogue_coverage_ok=len(seen)>150000
    print("CIMES_AUDIT_CATALOGUE",len(seen),json.dumps(dict(stats["catalogue"])),flush=True)
    # Deterministic near-border H3 sample for every represented commune:
    # four points on largest exterior ring, at res9 and res10. Compare
    # each cell centre to source boundary and record centre-crossing effects.
    cells=set();boundary_point_comparisons=collections.Counter()
    for code,g in official.items():
        polygons=[g] if g.geom_type=="Polygon" else [p for p in getattr(g,"geoms",[]) if p.geom_type=="Polygon"]
        if not polygons:continue
        ring=max(polygons,key=lambda p:p.area).exterior
        for f in (.125,.375,.625,.875):
            p=ring.interpolate(f,normalized=True)
            for res in (9,10):
                h=h3.latlng_to_cell(p.y,p.x,res)
                if h in cells:continue
                cells.add(h);y,x=h3.cell_to_latlng(h)
                check(Point(x,y),"hex-centres-"+str(res),h)
    print("CIMES_AUDIT_HEXES",len(cells),flush=True)
    # Detect physical overlap / gaps at app resolution via all tested points;
    # full topological overlay is a separate, more expensive qualification.
    report={"status":"diagnostic-not-published","geoCommit":GEO,"catalogueCommit":CAT,"referenceSha256":sha(a.reference),"mairiesSha256":sha(a.mairies),"communes":len(comm),"arrondissements":len(arr),"referenceMatched":len(official),"missingReferenceCodes":missing,"nameDifferences":name_diffs,"duplicateCommuneArrondissementCodes":overlap_details,"conflictingCopies":conf+aconf,"invalidSourcePolygons":invalid+ainvalid,"invalidReferencePolygons":badref,"catalogueUniqueIdCoordinates":len(seen),"catalogueCategories":dict(categories),"mairiesChecked":mairie_count,"mairiesSourceTotal":mairie_total,"mairiesCoverageOK":mairie_coverage_ok,"mairiesUnmatchedCodes":dict(mairie_unmatched),"catalogueCoverageOK":catalogue_coverage_ok,"hexCentresChecked":len(cells),"metrics":{k:dict(v) for k,v in stats.items()},"affectedCommuneCounts":{k:len(v) for k,v in affected.items()},"witnesses":witnesses,"limitations":["Reference is simplified at 5m, not cadastral or GPS ground truth.","Four boundary samples per commune per resolution; not exhaustive H3 inventory.","Historical activity allocation and photo contents not independently verified.","Paris/Lyon/Marseille parent-level comparison only; arrondissement boundary precision separate."],"publication":False}
    (a.out/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False))
    (a.out/"examples.json").write_text(json.dumps(examples,indent=2,ensure_ascii=False))
    (a.out/"affected-communes.json").write_text(json.dumps({k:sorted(v) for k,v in affected.items()},indent=2))
    print("CIMES_TERRITORY_AUDIT",json.dumps({k:v for k,v in report.items() if k in ("status","communes","arrondissements","referenceMatched","catalogueUniqueIdCoordinates","mairiesChecked","hexCentresChecked","metrics","affectedCommuneCounts","witnesses")},ensure_ascii=False),flush=True)
    assert mairie_coverage_ok and catalogue_coverage_ok,"Coverage incomplete; diagnostic artifacts retained"
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for f in ("geo","catalogue","reference","mairies","out"):p.add_argument("--"+f,type=pathlib.Path,required=True)
    main(p.parse_args())
