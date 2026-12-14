"""Build a test-only precise administrative release with a conservative tile index.
One record per code, never copy full high-resolution geometry into each tile.
Existing simplified display geometry is preserved independently. No activation.
"""
import argparse,collections,gzip,hashlib,json,math,pathlib,subprocess
import h3
from shapely.geometry import shape,Point
from shapely import make_valid
from atlas_territory_audit import GEO,CAT,REPLACED,Index,read,sha,rev,features,code_of,load_tiles,app_locate
SOURCE_SHA="0a315fa7707bd66c779e703a2de2d5ab88e53303df02e1aabde5071f7230a362"
POLICY="atlas-territory-5m-v1-conservative-bbox-neighbour"
def encode(o):return json.dumps(o,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
def write(p,o):
    p.parent.mkdir(parents=True,exist_ok=True)
    b=encode(o);p.write_bytes(b);return len(b),len(gzip.compress(b,mtime=0))
def digest(o):return hashlib.sha256(encode(o)).hexdigest()
def metro(c):
    return len(c)==5 and (c[:2] in ("2A","2B") or c[:2].isdigit() and 1<=int(c[:2])<=95)
def conservative_tiles(b):
    w,s,e,n=b
    rect=h3.LatLngPoly([(s,w),(s,e),(n,e),(n,w)])
    base=set(h3.h3shape_to_cells_experimental(rect,5,contain="bbox_overlap"))
    # Even a tiny polygon must be indexed in the tile containing its centre.
    base.add(h3.latlng_to_cell((s+n)/2,(w+e)/2,5))
    return set(t for cell in base for t in h3.grid_disk(cell,1))
def metrics(sizes):
    a=sorted(sizes)
    return {"count":len(a),"sumBytes":sum(a),"medianBytes":a[len(a)//2],"p95Bytes":a[min(len(a)-1,int(.95*len(a)))],"maxBytes":a[-1]} if a else {}
def main(a):
    assert rev(a.geo)==GEO and rev(a.catalogue)==CAT and sha(a.reference)==SOURCE_SHA
    out=a.out;out.mkdir(parents=True,exist_ok=True)
    ci,comm,ctiles,conf,invalid,cgeom=load_tiles(a.geo/"enrichi/atlas-communes","communes")
    ai,arr,atiles,aconf,ainvalid,ageom=load_tiles(a.geo/"enrichi/atlas-arrondissements","communes")
    assert len(comm)==34790 and len(arr)==45 and set(arr)<=set(comm)
    old={**comm,**arr};added={"65465":"Vielle-Aure"};wanted=(set(old)-REPLACED)|set(added)
    assert len(wanted)==34788 and not set(added)&set(old)
    release=digest({"policy":POLICY,"geometry_sha256":SOURCE_SHA,"previous":GEO,"inventory":sorted(wanted)})
    headers={"schema":1,"release":release,"geometry_sha256":SOURCE_SHA}
    official={};names={};polys={};invalid_ref=[];unexpected=[];all_seen=set()
    for ft in features(a.reference):
        p=ft["properties"];code=code_of(p)
        assert code and code not in all_seen
        all_seen.add(code)
        if code not in wanted:
            if metro(code) and code not in REPLACED:unexpected.append(code)
            continue
        g=shape(ft["geometry"])
        if not g.is_valid or g.is_empty:
            invalid_ref.append(code);g=make_valid(g)
        coords=ft["geometry"]["coordinates"];typ=ft["geometry"]["type"]
        assert typ in ("Polygon","MultiPolygon")
        coords=[coords] if typ=="Polygon" else coords
        assert all(len(r)>=4 and r[0]==r[-1] and all(len(p)==2 and all(math.isfinite(x) for x in p) for p in r) for poly in coords for r in poly)
        official[code]=g;polys[code]=coords
        # Preserve the current presentation name, especially arrondissement titles.
        names[code]=old[code]["name"] if code in old else added[code]
        if code in added:assert p.get("nom")==added[code],p
    missing=sorted(wanted-set(official))
    assert not missing,("Missing existing codes",missing)
    tiles=collections.defaultdict(dict);gs=[];gz=[];displays=[];tile_sizes=[];tile_gz=[];bbox={}
    for code in sorted(wanted):
        g=official[code];b=list(g.bounds);assert len(b)==4 and b[0]<b[2] and b[1]<b[3]
        bbox[code]=b
        for t in conservative_tiles(b):tiles[t][code]=b
        row={**headers,"code":code,"name":names[code],"polygons":polys[code],"bounds":b}
        n,z=write(out/"geometry"/(code+".json"),row);gs.append(n);gz.append(z)
        # Exact copy of the previous low-resolution presentation. This is
        # not used for ownership, place counts, or H3 masks.
        display=old[code]["polygons"] if code in old else polys[code]
        n,_=write(out/"display"/(code+".json"),{**headers,"code":code,"name":names[code],"polygons":display});displays.append(n)
    for t,rows in sorted(tiles.items()):
        n,z=write(out/"tiles"/(t+".json"),{**headers,"candidates":rows});tile_sizes.append(n);tile_gz.append(z)
    write(out/"index.json",{**headers,"tileRes":5,"tiles":sorted(tiles),"territoryCount":len(wanted),"policy":POLICY,"status":"candidate-not-published","activation_allowed":False})
    print("CIMES_5M_BUILD",json.dumps({"territories":len(wanted),"tiles":len(tiles),"geometry":metrics(gs),"compressedGeometry":metrics(gz),"tileIndex":metrics(tile_sizes),"compressedTileIndex":metrics(tile_gz),"display":metrics(displays),"invalidReference":len(invalid_ref),"unexpectedMainlandCodes":len(unexpected)}),flush=True)
    ref=Index(official);rawidx=Index(cgeom);arridx=Index(ageom)
    stats=collections.defaultdict(collections.Counter);misses=[];examples=[]
    def check(p,label,ident):
        t=h3.latlng_to_cell(p.y,p.x,5)
        expected=ref.matches(p)
        candidates=tiles.get(t,{})
        shortlisted={c for c,b in candidates.items() if b[0]<=p.x<=b[2] and b[1]<=p.y<=b[3]}
        actual=ref.matches(p,shortlisted)
        if actual!=expected:
            if len(misses)<100:misses.append({"label":label,"id":ident,"tile":t,"expected":expected,"actual":actual})
            stats[label]["indexMismatch"]+=1
        stats[label]["tested"]+=1
        stats[label]["candidateUnique" if len(actual)==1 else "candidateAmbiguous" if actual else "candidateOutside"]+=1
        # Current implementation's exact per-tile priority.
        am=atiles.get(t,set());cm=(ctiles.get(t,set())-am)-REPLACED
        previous=sorted(app_locate(p,cm,comm,rawidx)+app_locate(p,am-REPLACED,arr,arridx))
        if len(expected)==1 and previous!=expected:stats[label]["oldMismatchOnUniqueReference"]+=1
        if label=="interior" and names.get(ident) in ("Bésayes","Marches","Grenoble","Quimper","Arcachon","Saint-Véran","Les Villages Vovéens","Vielle-Aure"):
            examples.append({"code":ident,"name":names[ident],"old":previous,"new":actual})
    seen=set()
    for code,g in official.items():
        check(g.representative_point(),"interior",code)
        parts=[g] if g.geom_type=="Polygon" else [p for p in getattr(g,"geoms",[]) if p.geom_type=="Polygon"]
        if not parts:continue
        ring=max(parts,key=lambda p:p.area).exterior
        for fraction in (.125,.375,.625,.875):
            p=ring.interpolate(fraction,normalized=True)
            for res in (9,10):
                h=h3.latlng_to_cell(p.y,p.x,res)
                if h in seen:continue
                seen.add(h);y,x=h3.cell_to_latlng(h);check(Point(x,y),"hex-"+str(res),h)
    places=set()
    for f in sorted(a.catalogue.glob("enrichi/*/lieux/*.json")):
        if f.name=="index.json":continue
        for row in read(f).get("elements",[]):
            y,x=row.get("lat"),row.get("lon")
            if not isinstance(y,(int,float)) or not isinstance(x,(int,float)):continue
            k=(str(row["id"]),y,x)
            if k in places:continue
            places.add(k);check(Point(x,y),"catalogue",k[0])
    assert len(places)==185299 and len(seen)>260000
    # A release stays explicitly unapproved even when these data tests pass.
    # Performance must be measured on-device, and a journal replay must pass
    # before replacing the old version.
    gate={"referenceChecksum":True,"existingTerritoryInventory":not missing,"sourceGeometryValid":not invalid_ref,"indexParityOnSample":not misses and all(not v["indexMismatch"] for v in stats.values()),"displayPreservedByConstruction":True,"unexpectedReferenceCodesReviewed":not unexpected}
    report={**headers,"status":"candidate-not-published","activation_allowed":False,"territories":len(wanted),"tiles":len(tiles),"addedOfficialCodes":added,"unexpectedMainlandCodes":sorted(unexpected),"missing":missing,"invalidReferenceCodes":invalid_ref,"indexMismatchExamples":misses,"metrics":{k:dict(v) for k,v in stats.items()},"witnesses":examples,"geometryBytes":metrics(gs),"geometryGzipBytes":metrics(gz),"tileIndexBytes":metrics(tile_sizes),"tileIndexGzipBytes":metrics(tile_gz),"previousDisplayBytes":metrics(displays),"gates":gate,"pending":["independent arrondissement topology review","app resolver parity","native performance","atomic local journal replay","photo audit"],"publication":False}
    write(a.report/"report.json",report)
    print("CIMES_5M_CANDIDATE_GATE",json.dumps(report,ensure_ascii=False),flush=True)
    assert all(gate.values()),"Candidate index incomplete; diagnostic only"
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for f in ("geo","catalogue","reference","out","report"):p.add_argument("--"+f,type=pathlib.Path,required=True)
    main(p.parse_args())
