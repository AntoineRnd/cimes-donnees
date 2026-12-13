#!/usr/bin/env python3
"""Stage exact 5m geometry for mobile delivery, separately from walking masks.
H3 r5 lookup tiles contain candidate codes and bounds only; canonical commune polygons
are fetched on demand by code. No production writes or player information."""
import argparse,collections,gzip,json,pathlib,re,shutil
import h3,ijson
from shapely import make_valid
from shapely.geometry import shape,Polygon,mapping
from rarete_atlas_staging import digest,write
from rarete_boundary_5m import sha_file, RARITY, ARR,PARENTS
GEOMETRY_SHA="0a315fa7707bd66c779e703a2de2d5ab88e53303df02e1aabde5071f7230a362"
RELEASE="b66bf9503b7c41272dd1827eb840150698022d4ff52fbd14eab9e56673757c87"
def parts(g):
    if g.geom_type=="Polygon":return [g] if not g.is_empty else []
    return [p for c in getattr(g,"geoms",[]) for p in parts(c)]
def rings(p):return mapping(p)["coordinates"]
def read(p):return json.loads(p.read_text())
def main():
    ap=argparse.ArgumentParser()
    for name in ("geometry","delivery","out"):ap.add_argument("--"+name,type=pathlib.Path,required=True)
    a=ap.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    assert sha_file(a.geometry)==GEOMETRY_SHA
    package=a.out/"delivery-candidate";shutil.copytree(a.delivery/"delivery-candidate",package)
    manifest=read(package/"manifest.json");assert manifest["release"]==RELEASE and manifest["geometry_sha256"]==GEOMETRY_SHA and manifest["rarity_sha256"]==RARITY and not manifest["activation_allowed"]
    # One exact full geometry per code; coarse lookup tiles contain only the
    # codes and bounding boxes of possible candidates (no lossy clipping).
    # The mobile client must load all candidates whose bounds contain the point
    # before deciding unique membership, and may never infer from a bbox alone.
    geo=package/"geometry";geo.mkdir()
    full=geo/"communes";full.mkdir()
    lookup=geo/"lookup";lookup.mkdir()
    expected=set()
    for prefix in manifest["territory_shards"]:
        expected.update(read(package/"territories"/(prefix+".json"))["territories"])
    seen=set();tiles=collections.defaultdict(dict);meta={};bounds_meta={}
    with gzip.open(a.geometry,"rb") as f:
        for x in ijson.items(f,"features.item",use_float=True):
            p=x["properties"];code=str(p.get("code") or p.get("insee") or p.get("INSEE_COM") or "")
            if code not in expected:continue
            assert code not in seen and x.get("geometry"),code
            g=make_valid(shape(x["geometry"]));polys=parts(g)
            assert polys,code
            name=p.get("nom") or p.get("NOM") or p.get("name") or code
            bounds=list(g.bounds)
            obj={"schema":1,"release":RELEASE,"geometry_sha256":GEOMETRY_SHA,"code":code,"name":name,"polygons":[rings(p) for p in polys]}
            folder=full/code[:2];folder.mkdir(exist_ok=True)
            path=folder/(code+".json");write(path,obj)
            # Round trip exact coordinate values (no precision reduction).
            actual=read(path);assert digest(actual)==digest(obj)
            meta[code]={"sha256":digest(obj),"bytes":path.stat().st_size}
            bounds_meta[code]=bounds;seen.add(code)
            covered=set()
            for poly in polys:
                outer=[(y,x) for x,y in poly.exterior.coords]
                holes=[[(y,x) for x,y in r.coords] for r in poly.interiors]
                covered.update(h3.h3shape_to_cells_experimental(h3.LatLngPoly(outer,*holes),5,contain="overlap"))
            assert covered,code
            for tile in covered:tiles[tile][code]=bounds
    assert seen==expected and ARR<=seen and not (PARENTS&seen),(len(seen),len(expected),sorted(expected-seen))
    tile_meta={}
    for tile,entries in sorted(tiles.items()):
        obj={"schema":1,"release":RELEASE,"geometry_sha256":GEOMETRY_SHA,"candidates":entries}
        path=lookup/(tile+".json");write(path,obj)
        tile_meta[tile]={"sha256":digest(obj),"bytes":path.stat().st_size}
    # Verify lookup index has no missing codes and contains no foreign release.
    recovered=set()
    for tile in tile_meta:
        x=read(lookup/(tile+".json"))
        assert x["release"]==RELEASE and digest(x)==tile_meta[tile]["sha256"]
        for code,b in x["candidates"].items():
            assert b==bounds_meta[code];recovered.add(code)
    assert recovered==seen
    # Split integrity metadata by prefix to avoid a giant startup download.
    md=geo/"metadata";md.mkdir();groups=collections.defaultdict(dict)
    for code,m in meta.items():groups[code[:2]][code]=m
    group_meta={}
    for prefix,entries in sorted(groups.items()):
        obj={"schema":1,"release":RELEASE,"geometry_sha256":GEOMETRY_SHA,"communes":entries}
        path=md/(prefix+".json");write(path,obj);group_meta[prefix]={"sha256":digest(obj),"bytes":path.stat().st_size}
    geom_manifest={"schema":1,"status":"staging-not-live","release":RELEASE,"geometry_sha256":GEOMETRY_SHA,"tileRes":5,"lookup_tiles":tile_meta,"commune_metadata":group_meta,"commune_count":len(seen),"activation_allowed":False}
    write(geo/"index.json",geom_manifest)
    manifest["geometry_delivery_sha256"]=digest(geom_manifest);manifest["activation_allowed"]=False
    manifest["blockers"]=["mobile loader integration and migration qualification","legacy and duplicate review","live catalogue alignment","CW5 qualification"]
    write(package/"manifest.json",manifest)
    report={"status":"staging-not-live","release":RELEASE,"geometry_sha256":GEOMETRY_SHA,"communes":len(seen),"lookup_tiles":len(tiles),"largest_lookup_bytes":max(m["bytes"] for m in tile_meta.values()),"largest_full_geometry_bytes":max(m["bytes"] for m in meta.values()),"full_geometry_bytes":sum(m["bytes"] for m in meta.values()),"geometry_index_bytes":(geo/"index.json").stat().st_size,"over_350kb":sum(m["bytes"]>350000 for m in meta.values()),"all_45_arrondissements":True,"activation_allowed":False}
    write(a.out/"report.json",report);print(json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
