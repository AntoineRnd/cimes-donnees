"""Build IRIS walkable-cell masks from public IGN geometry and existing OSM masks."""
import json, pathlib, collections, argparse, re
import h3
import numpy as np
from shapely import contains_xy, make_valid
from shapely.geometry import shape
from shapely.strtree import STRtree

def districts(features):
    rows={}
    for f in features:
        p={k.lower():v for k,v in f["properties"].items()}
        code=str(p.get("code_iris") or p.get("iris") or "")
        name=p.get("nom_iris") or p.get("nomiris")
        typ=str(p.get("typ_iris") or p.get("type_iris") or "").upper()
        if not re.fullmatch(r"(?:[0-9]{5}|2[AB][0-9]{3})[0-9]{4}",code) or code.startswith(("97","98")):continue
        if typ != "H" or code.endswith("0000") or not name:continue
        g=make_valid(shape(f["geometry"]))
        if not g.is_empty:
            if code in rows:raise ValueError("duplicate IRIS "+code)
            rows[code]=(name,g)
    return rows

def assign(rows, cells):
    geoms=[g for _,g in rows.values()];codes=list(rows);tree=STRtree(geoms)
    result=collections.defaultdict(list)
    for cell in sorted(set(cells)):
        lat,lon=h3.cell_to_latlng(cell)
        from shapely.geometry import Point
        matches=tree.query(Point(lon,lat),predicate="within")
        if len(matches)==1:result[codes[int(matches[0])]].append(cell)
    return result

def main():
    a=argparse.ArgumentParser();a.add_argument("--iris",required=True);a.add_argument("--data",default="data");a.add_argument("--out",required=True);a=a.parse_args()
    rows=districts(json.loads(pathlib.Path(a.iris).read_text())["features"])
    assert len(rows)>10000, "IRIS incomplets ou attributs inattendus"
    # Restrict processing to tiles intersecting actual subdivided IRIS.
    tile_rows=collections.defaultdict(dict)
    for code,(name,g) in rows.items():
        parts=[g] if g.geom_type=="Polygon" else [p for p in getattr(g,"geoms",[]) if p.geom_type=="Polygon"]
        for p in parts:
            poly=h3.LatLngPoly([(y,x) for x,y in p.exterior.coords],*[[(y,x) for x,y in r.coords] for r in p.interiors])
            for tile in h3.h3shape_to_cells_experimental(poly,5,contain="overlap"):
                tile_rows[tile][code]=(name,g)
    roots=sorted(pathlib.Path(a.data).glob("*/acces/index.json"));assert len(roots)==22
    sources=collections.defaultdict(list);versions={}
    for index in roots:
        d=json.loads(index.read_text());versions[d["region"]]=d["version"]
        for t in d["res"]["10"]["tuiles"]:
            if t in tile_rows:sources[t].append(index.parent/"10"/(t+".json"))
    all_cells=collections.defaultdict(set)
    for tile,rr in sorted(tile_rows.items()):
        cells=set()
        for f in sources[tile]:
            d=json.loads(f.read_text());assert d["res"]==10
            cells.update(d["cells"])
        for code,cc in assign(rr,cells).items():all_cells[code].update(cc)
    out=pathlib.Path(a.out);out.mkdir(parents=True,exist_ok=True)
    by_tile=collections.defaultdict(dict)
    for code,cc in sorted(all_cells.items()):
        if not cc:continue
        # Full denominator, including across tile boundaries, in every referenced tile.
        record={"name":rows[code][0],"cells":sorted(cc),"total":len(cc)}
        for tile in {h3.cell_to_parent(c,5) for c in cc}:by_tile[tile][code]=record
    for tile,rr in sorted(by_tile.items()):
        (out/(tile+".json")).write_text(json.dumps({"schema":1,"res":10,"districts":rr},ensure_ascii=False,separators=(",",":")))
    assert len(all_cells)>10000
    for name,prefix in (("Grenoble","38185"),("Paris","751"),("Lyon","6938"),("Quimper","29232")):
        count=sum(c.startswith(prefix) for c in all_cells)
        print(f"Contrôle {name} ({prefix}): {count} quartiers habitat",flush=True)
        assert count>0, f"{name} ({prefix}): aucun quartier habitat"
    (out/"index.json").write_text(json.dumps({"schema":1,"res":10,"tileRes":5,"districts":len(all_cells),"tiles":sorted(by_tile),"accessVersions":versions,"sources":["IGN-INSEE Contours IRIS (Licence Ouverte)","OpenStreetMap contributors (ODbL)"],"rule":"centre H3 dans un IRIS unique; voies cartographiées, accès non garanti"},ensure_ascii=False))
    print(len(all_cells),"quartiers",len(by_tile),"tuiles")
if __name__=="__main__":main()
