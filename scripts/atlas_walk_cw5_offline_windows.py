"""Offline structural seam checks of the pinned staged CW5 release.
Not independent reconstruction, not a 12 km certificate, never publication.
"""
import argparse,gzip,hashlib,json,math,pathlib
from atlas_walk_cw5_stage_release import check_pack,sha

VERSION="1ab0edbba4a273474e9c47a00c14f5e1a5f52861ce186adc88d84526c1721019"
ROOT_SHA="9edb2eae82736b1c1f5208e9ced800f1dc077246cb7859accd12af7c2d9e3faa"
CENTERS={"paris":(48.8566,2.3522),"lyon":(45.7640,4.8357),"grenoble":(45.1885,5.7245),"quimper":(47.9960,-4.1020),"arcachon":(44.6580,-1.1680),"voves":(48.2713,1.6256),"besayes":(44.9648,5.0800)}
def keys(center):
    lat,lon=center
    dy=12150/110540;dx=12150/(111000*math.cos(math.radians(lat)))
    return {f"s{y}_{x}" for y in range(math.floor((lat-dy)*4),math.floor((lat+dy)*4)+1) for x in range(math.floor((lon-dx)*4),math.floor((lon+dx)*4)+1)}
def block(path,row,label):
    b=row["blocks"][label]
    with path.open("rb") as f:
        f.seek(row["header_bytes"]+b["offset"]);data=f.read(b["bytes"])
    assert hashlib.sha256(data).hexdigest()==b["sha256"]
    return gzip.decompress(data)
def links(data):
    assert data[:3]==b"CW5"
    i=3
    def read():
        nonlocal i
        n=shift=0
        while True:
            assert i<len(data) and shift<=56
            b=data[i];i+=1;n|=(b&127)<<shift
            if b<128:return n
            shift+=7
    count=read();a=0
    for _ in range(count):
        a+=read();b=a+read();v=read();w,d=divmod(v,3)
        assert 0<a<b<2**53 and 0<w<=100000
        yield (a,b,d-1),w
    assert i==len(data)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--staged",type=pathlib.Path,required=True)
    p.add_argument("--out",type=pathlib.Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    root=a.staged/"cw5"/VERSION
    index_path=root/"index.json";assert sha(index_path)==ROOT_SHA
    index=json.loads(index_path.read_text())
    assert index["schema"]==5 and index["status"]=="staged-not-live" and len(index["packs"])==1594
    report={"status":"running-not-live","version":VERSION,"national_certificate":False,"independent_rebuild":False,"published":False,"cities":{}}
    def save():
        (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    save()
    for city,center in CENTERS.items():
        requested=keys(center);present=requested&set(index["packs"]);missing=requested-present
        assert present
        rows={};merged={};nodes=set();cross=0;outside=0;missing_anchors=0;access=set()
        for ident in sorted(present):
            path=root/(ident+".cwp");side=root/(ident+".json");rec=index["packs"][ident]
            assert side.stat().st_size==rec["manifest_bytes"] and sha(side)==rec["manifest_sha256"]
            row=json.loads(side.read_text())
            assert row["id"]==ident and row["sha256"]==rec["sha256"]
            assert check_pack(path,row)["id"]==ident
            rows[ident]=(path,row)
            n=0
            for key,w in links(block(path,row,"links")):
                assert key not in merged,("duplicate link",city,ident,key)
                merged[key]=w;nodes.update(key[:2]);n+=1
            assert n==row["blocks"]["links"]["count"]
            cells=json.loads(block(path,row,"access"))
            assert len(cells)==row["blocks"]["access"]["count"] and len(set(cells))==len(cells)
            assert not access.intersection(cells),("duplicate access cell",city,ident)
            access.update(cells)
        for ident,(path,row) in rows.items():
            for label,info in row["blocks"].items():
                if not label.startswith("snap_"):continue
                raw=json.loads(block(path,row,label))
                assert len(raw)==info["count"]
                for x in raw:
                    assert len(x)==12
                    u,v,y1,x1,y2,x2,d,w,au,du,av,dv=x
                    k1=f"s{y1//250000}_{x1//250000}";k2=f"s{y2//250000}_{x2//250000}"
                    if k1!=k2 and k1 in present and k2 in present:
                        # Rounded snap coordinates at the exact boundary may not prove ownership.
                        if any(z%250000==0 for z in (y1,x1,y2,x2)):continue
                        assert (au,du,av,dv)==(u,0,v,0),("seam anchor",city,ident,u,v)
                        assert merged.get((u,v,d))==w,("seam link",city,ident,u,v)
                        cross+=1
                    elif k1 not in present or k2 not in present:outside+=1
                    if au not in nodes or av not in nodes:missing_anchors+=1
        report["cities"][city]={"requested_owners":sorted(requested),"missing_inventory_owners":sorted(missing),"verified_packs":len(rows),"links":len(merged),"cross_owner_raw_links_checked":cross,"raw_segments_outside_window":outside,"snap_rows_with_anchor_outside_loaded_graph_or_isolated":missing_anchors,"access_cells":len(access),"whole_pack_bytes":sum(row["bytes"] for _,row in rows.values()),"structural_checks_passed":True}
        save();print(city,json.dumps(report["cities"][city]),flush=True)
    report["status"]="seven-window-structural-checks-pass-not-live";save()
if __name__=="__main__":main()
