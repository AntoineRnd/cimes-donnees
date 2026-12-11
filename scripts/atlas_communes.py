#!/usr/bin/env python3
"""Public commune polygons, sharded by H3 r5. No activity data or extraction."""
import argparse,gzip,json,collections,re,pathlib
import h3
from shapely.geometry import shape,mapping
from shapely import make_valid
def build(features):
    tiles=collections.defaultdict(dict)
    names={}
    for f in features:
        p=f["properties"]; code=str(p.get("code") or p.get("insee") or p.get("INSEE_COM") or "")
        if not re.fullmatch(r"(?:[0-9]{5}|2[AB][0-9]{3})",code) or code.startswith(("97","98")): continue
        name=p.get("nom") or p.get("NOM") or p.get("name")
        if not name or not f.get("geometry"): continue
        g=make_valid(shape(f["geometry"]))
        if g.is_empty: continue
        # The source itself is simplified to 100 m; do not simplify a second time.
        parts=[g] if g.geom_type=="Polygon" else [x for x in getattr(g,"geoms",[]) if x.geom_type=="Polygon"]
        for poly in parts:
            outer=[(y,x) for x,y in poly.exterior.coords]
            holes=[[(y,x) for x,y in r.coords] for r in poly.interiors]
            cells=h3.h3shape_to_cells_experimental(h3.LatLngPoly(outer,*holes),5,contain="overlap")
            if not cells: raise ValueError("uncovered polygon "+code)
            geometry=mapping(poly)["coordinates"]
            for cell in cells:
                item=tiles[cell].setdefault(code,{"name":name,"polygons":[]})
                item["polygons"].append(geometry)
        if parts: names[code]=name
    return tiles,names
def main():
    a=argparse.ArgumentParser();a.add_argument("--source",required=True);a.add_argument("--out",required=True);a.add_argument("--year",required=True);a=a.parse_args()
    with gzip.open(a.source,"rt",encoding="utf-8") as f: tiles,names=build(json.load(f)["features"])
    assert len(names)>34000, "incomplete commune coverage"
    out=pathlib.Path(a.out);out.mkdir(parents=True,exist_ok=True)
    for cell,communes in sorted(tiles.items()):
        (out/(cell+".json")).write_text(json.dumps({"schema":1,"communes":communes},ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    (out/"index.json").write_text(json.dumps({"schema":1,"year":a.year,"tileRes":5,"communes":len(names),"tiles":sorted(tiles),"source":"Etalab contours administratifs 100m","precisionMetres":100},ensure_ascii=False),encoding="utf-8")
    print(len(names),"communes;",len(tiles),"tiles")
if __name__=="__main__":main()
