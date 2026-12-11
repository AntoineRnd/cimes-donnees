"""Repack the existing public OSM graph without changing its topology.
Small 0.025 degree tiles, exact node IDs, no new geographic extraction.
"""
import collections, json, math, pathlib, sys
src,dst=map(pathlib.Path,sys.argv[1:3])
index=json.loads((src/"index.json").read_text())
version=index["version"]+"-small"
factor=40
folder=dst/version
folder.mkdir(parents=True,exist_ok=False)
grid=collections.defaultdict(dict)
for name in index["tiles"]:
    j=json.loads((src/index["version"]/(name+".json")).read_text())
    assert j["version"]==index["version"] and j["tile"]==name
    for row in j["edges"]:
        a,b,lat,lon,lat2,lon2,d=row
        key=(a,b,d)
        for y in range(math.floor(min(lat,lat2)*factor),math.floor(max(lat,lat2)*factor)+1):
            for x in range(math.floor(min(lon,lon2)*factor),math.floor(max(lon,lon2)*factor)+1):
                grid[f"{y}_{x}"][key]=row
s,w,n,e=index["bounds"]
meta={}
for y in range(math.floor(s*factor),math.floor(n*factor)+1):
    for x in range(math.floor(w*factor),math.floor(e*factor)+1):
        name=f"{y}_{x}"
        rows=list(grid.pop(name,{}).values())
        p=folder/(name+".json")
        # Flat integer coordinates reduce JSON size; node identifiers are retained exactly.
        flat=[v for a,b,lat,lon,lat2,lon2,d in rows for v in (a,b,round(lat*1e6),round(lon*1e6),round(lat2*1e6),round(lon2*1e6),d)]
        p.write_text(json.dumps({"version":version,"tile":name,"edges":flat},separators=(",",":")))
        meta[name]=[len(rows),p.stat().st_size]
assert not grid, "Unexpected tiles outside coverage"
out={**index,"schema":2,"version":version,"factor":factor,"tiles":meta}
(dst/"index.json").write_text(json.dumps(out,separators=(",",":")))
for k,v in meta.items():
    data=json.loads((folder/(k+".json")).read_text())
    assert len(data["edges"])==7*v[0]
print(f"{len(meta)} tiles, {sum(v[0] for v in meta.values()):,} records, {sum(v[1] for v in meta.values())/1048576:.1f} MiB total")
for name,lat,lon in [("Grenoble",45.1885,5.7245),("La Tronche",45.2068,5.7373)]:
    for limit in (3000,5000,8000,12000):
        dy=(limit+150)/110540;dx=(limit+150)/(111000*math.cos(math.radians(lat)))
        keys=[f"{y}_{x}" for y in range(math.floor((lat-dy)*factor),math.floor((lat+dy)*factor)+1) for x in range(math.floor((lon-dx)*factor),math.floor((lon+dx)*factor)+1)]
        if all(k in meta for k in keys):
            print(name,limit,len(keys),"tiles",sum(meta[k][0] for k in keys),"edges",round(sum(meta[k][1] for k in keys)/1048576,2),"MiB raw")
