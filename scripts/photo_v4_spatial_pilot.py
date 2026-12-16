"""V4 spatial pilot: a single bulk Commons geotag export, local distances, bounded metadata.
No photo publication. Coordinates of camera and subject are distinct evidence."""
import argparse,collections,gzip,hashlib,json,math,pathlib,re,time
import numpy as np
from scipy.spatial import cKDTree
from photo_v4_join_pilot import load_catalogue,BatchAPI,COMMONS,chunks,file_key,licence
from photo_v4_heritage_pilot import norm
from photo_v4_recover import coords,load_frozen,distance
from rarity_frozen_delivery import EXPECTED
RADII={"lac":600,"cascade":200,"cap":400,"chateau":250,"chapelle":120,"parc":300}
LABELS=("classique","remarquable","exceptionnelle")
# Compile a row parser from the declared schema, not guessed field positions.
# The same exact column set can appear in either order. SQL escapes are kept intact.
EXPECTED_COLS=["gt_id","gt_page_id","gt_globe","gt_primary","gt_lat","gt_lon","gt_dim","gt_type","gt_name","gt_country","gt_region","gt_lat_int","gt_lon_int"]
NUM=rb"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
SQL_STRING=rb"'(?:[^'\\]|\\.|'')*'"
INTEGER=rb"-?\d+"
def row_pattern(cols):
    assert len(cols)==len(EXPECTED_COLS) and set(cols)==set(EXPECTED_COLS),f"Unknown geotag schema {cols}"
    parts=[]
    for col in cols:
        if col in ("gt_lat","gt_lon"):p=NUM
        elif col in ("gt_id","gt_page_id"):p=INTEGER
        elif col in ("gt_lat_int","gt_lon_int"):p=rb"(?:"+INTEGER+rb"|NULL)"
        elif col=="gt_primary":p=rb"[01]"
        elif col=="gt_dim":p=rb"(?:"+NUM+rb"|NULL)"
        else:p=rb"(?:"+SQL_STRING+rb"|NULL)"
        parts.append(b"(?P<"+col.encode()+b">"+p+b")")
    return re.compile(rb"\("+b",".join(parts)+rb"\)")
INSERT_PREFIX=re.compile(rb"^INSERT\s+INTO\s+\x60?geo_tags\x60?\s+VALUES\s*",re.I)
def insert_chunks(lines):
    """Stream multiline dumps without holding the entire statement in RAM."""
    active=False
    for line in lines:
        if not active:
            if not line.startswith(b"INSERT INTO "):continue
            m=INSERT_PREFIX.match(line)
            if not m:raise ValueError(f"Unknown geo_tags INSERT prefix: {line[:160]!r}")
            active=True
            line=line[m.end():]
        body=line.strip()
        if not body:continue
        terminal=body.endswith(b";")
        if terminal:body=body[:-1].rstrip()
        # A dump tuple line can end with a comma. Inner SQL quotes are handled by row_pattern.
        if body.endswith(b","):body=body[:-1].rstrip()
        if body:yield body
        if terminal:active=False
    assert not active,"Incomplete SQL INSERT at EOF"
def parse_geo_rows(lines,cols):
    pattern=row_pattern(cols)
    for body in insert_chunks(lines):
        end=0
        for m in pattern.finditer(body):
            assert body[end:m.start()].strip() in (b"",b","),f"Unparsed geotag SQL row near offset {end}: {body[end:end+240]!r}"
            end=m.end()
            yield m
        assert end==len(body),f"Incomplete SQL parsing near {end}: {body[end:end+240]!r}"
def read_geo(path,out):
    import itertools
    cols=[];in_schema=False;stats=collections.Counter();types=collections.Counter()
    with gzip.open(path,"rb") as stream,gzip.open(out,"wt",encoding="utf-8") as dest:
        first=None
        for line in stream:
            if line.startswith(b"CREATE TABLE"):
                in_schema=True
            elif in_schema:
                m=re.match(rb"\s*\x60(gt_[a-z_]+)\x60",line)
                if m:cols.append(m[1].decode())
                if line.startswith(b")"):in_schema=False
            if line.startswith(b"INSERT INTO "):
                first=line
                break
        assert first is not None,"No geotag INSERT found"
        print('COMMONS_SQL_SCHEMA',json.dumps(cols),flush=True)
        for m in parse_geo_rows(itertools.chain([first],stream),cols):
            stats["world_rows"]+=1
            if m["gt_globe"]!=b"'earth'":continue
            lat,lon=float(m["gt_lat"]),float(m["gt_lon"])
            if not (41<=lat<=52 and -6<=lon<=10):continue
            kind=m["gt_type"].strip(b"'").decode("utf-8",errors="replace")
            r=[int(m["gt_page_id"]),lat,lon,kind,int(m["gt_primary"])]
            dest.write(json.dumps(r,separators=(",",":"))+"\n")
            stats["france_bbox_rows"]+=1;types[kind]+=1
    assert stats["world_rows"]>100000 and stats["france_bbox_rows"]>10000,dict(stats)
    return {**stats,"coordinate_types":dict(types)}
def sphere(lat,lon):
    a,b=np.radians(lat),np.radians(lon)
    return np.column_stack((np.cos(a)*np.cos(b),np.cos(a)*np.sin(b),np.sin(a)))
def chord(m):return 2*math.sin(m/(2*6371000))
def load_index(path):
    ids=[];lat=[];lon=[];kind=[];primary=[]
    with gzip.open(path,"rt") as f:
        for line in f:
            p,a,b,t,s=json.loads(line);ids.append(p);lat.append(a);lon.append(b);kind.append(t);primary.append(s)
    xyz=sphere(lat,lon)
    return cKDTree(xyz),ids,lat,lon,kind,primary
def tokens(name):
    stop={"de","du","des","la","le","les","l","d","chateau","chapelle","lac","cascade","parc","cap","saint","sainte","france","photo","vue","jpg","jpeg","png"}
    return {x for x in norm(name).split() if len(x)>=4 and x not in stop}
def main():
    p=argparse.ArgumentParser()
    for arg in ("catalogue","registry","departments","dump","output"):
        p.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True);start=time.monotonic()
    rarity=load_frozen(a.registry,EXPECTED);assert collections.Counter(rarity.values())=={0:122109,1:56086,2:3532}
    places=load_catalogue(a.catalogue);deps=json.loads(a.departments.read_text())
    assert deps["registry_sha256"]==EXPECTED
    index=a.output/"france-geotags.jsonl.gz";stats=read_geo(a.dump,index)
    print("GEO_INDEX",json.dumps(stats),flush=True)
    tree,ids,lat,lon,kind,primary=load_index(index)
    target=[];controls=[];seen=set();eligible_counts=collections.Counter()
    for dep,keys in deps["departments"].items():
        subset=[k for k in keys if k in rarity and k not in seen and places[k].get("c") in RADII and coords(places[k])]
        seen.update(subset)
        missing=[k for k in subset if not places[k].get("img")]
        existing=[k for k in subset if places[k].get("img")]
        for k in missing:eligible_counts[LABELS[rarity[k]]]+=1
        missing.sort(key=lambda k:(rarity[k]!=2,hashlib.sha256(k.encode()).hexdigest()))
        existing.sort(key=lambda k:hashlib.sha256(k.encode()).hexdigest())
        target.extend(missing[:350]);controls.extend(existing[:75])
    def local(k):
        p=places[k];a,b=coords(p);r=RADII[p["c"]]
        indexes=tree.query_ball_point(sphere([a],[b])[0],chord(r))
        hits={}
        for i in indexes:
            d=distance((a,b),(lat[i],lon[i]))
            if d>r:continue
            row={"pageid":ids[i],"distance_m":round(d,1),"lat":lat[i],"lon":lon[i],"coordinate_type":kind[i],"primary":primary[i]}
            old=hits.get(ids[i])
            if not old or d<old["distance_m"]:hits[ids[i]]=row
        return sorted(hits.values(),key=lambda x:(x["distance_m"],x["pageid"]))
    selected={};geo_rows=[]
    for k in target:
        hits=local(k)
        geo_rows.append({"id":k,"name":places[k].get("n"),"rarity":LABELS[rarity[k]],"type":places[k]["c"],"nearby_pages":len(hits),"nearest":hits[:10]})
        selected[k]=hits[:2] # pilot shortlist; not full recall
    (a.output/"nearby-pilot.json").write_text(json.dumps(geo_rows,ensure_ascii=False))
    (a.output/"index-summary.json").write_text(json.dumps({"dump":stats,"eligible_missing_by_rarity":dict(eligible_counts),"sample":len(target),"places_with_nearby_pages":sum(bool(v) for v in selected.values())},ensure_ascii=False))
    api=BatchAPI(a.output/"metadata-cache",budget=50);control_pages={}
    # Known existing filename -> page ID (positive control, not a new search).
    for group in chunks([str(places[k]["img"]).removeprefix("File:") for k in controls],50):
        j=api(COMMONS,{"action":"query","titles":"|".join("File:"+n for n in group),"redirects":"1"})
        q=j.get("query",{})
        for pg in q.get("pages",{}).values():
            if pg.get("ns")==6 and pg.get("pageid"):control_pages[file_key(pg["title"])]=pg["pageid"]
        for e in q.get("normalized",[])+q.get("redirects",[]):
            if file_key(e["to"]) in control_pages:control_pages[file_key(e["from"])]=control_pages[file_key(e["to"])]
    witnesses=[]
    for k in controls:
        pid=control_pages.get(file_key(places[k]["img"]))
        if pid is None:continue
        for hit in local(k):
            if hit["pageid"]==pid:
                witnesses.append({"id":k,"name":places[k]["n"],"file":places[k]["img"],**hit});break
    (a.output/"positive-controls.json").write_text(json.dumps(witnesses,ensure_ascii=False))
    pages={}
    for group in chunks([h["pageid"] for v in selected.values() for h in v],50):
        j=api(COMMONS,{"action":"query","pageids":"|".join(map(str,group)),"prop":"imageinfo","iiprop":"url|size|mime|extmetadata","iiextmetadatafilter":"Artist|LicenseShortName|LicenseUrl|Restrictions","iiurlwidth":"330"})
        for pg in j.get("query",{}).get("pages",{}).values():
            if pg.get("ns")==6 and pg.get("imageinfo"):pages[pg["pageid"]]=pg
    rows=[];by=collections.defaultdict(collections.Counter)
    for k in target:
        p=places[k];t=LABELS[rarity[k]];by[t]["sample"]+=1
        if selected[k]:by[t]["nearby_page"]+=1
        for h in selected[k]:
            pg=pages.get(h["pageid"]);row={"id":k,"name":p["n"],"rarity":t,"category":p["c"],**h,"status":"metadata_unavailable"}
            if pg:
                ii=pg["imageinfo"][0];f=pg["title"].removeprefix("File:")
                row.update(file=f,page=ii.get("descriptionurl"),thumb=ii.get("thumburl"))
                meaningful=tokens(p["n"]);match=bool(meaningful) and meaningful<=tokens(f)
                rights=licence(ii.get("extmetadata",{}))
                if not match:row["status"]="identity_unconfirmed"
                elif not rights:row["status"]="licence_unconfirmed"
                elif min(ii.get("width",0),ii.get("height",0))<400 or ii.get("mime") not in ("image/jpeg","image/png","image/webp"):row["status"]="image_quality_hold"
                else:row.update(rights,status="candidate_pending_visual_review")
            rows.append(row)
        if any(r["id"]==k and r["status"]=="candidate_pending_visual_review" for r in rows):by[t]["licensed_identity_candidate"]+=1
    summary={"frozen_sha256":EXPECTED,"eligible_missing_by_rarity":dict(eligible_counts),"sample_size":len(target),"by_rarity":{k:dict(v) for k,v in by.items()},"positive_controls_attempted":len(controls),"positive_controls_resolved":len(control_pages),"positive_controls_recovered":len(witnesses),"candidate_places":len({r["id"] for r in rows if r["status"]=="candidate_pending_visual_review"}),"candidate_statuses":dict(collections.Counter(r["status"] for r in rows)),"api_calls":api.calls,"api_errors":api.errors,"elapsed_seconds":round(time.monotonic()-start,1),"visual_validated":0,"published":0,"displayed":0}
    (a.output/"candidates.json").write_text(json.dumps(rows,ensure_ascii=False))
    (a.output/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2))
    print("SPATIAL_PILOT",json.dumps(summary,ensure_ascii=False),flush=True)
    assert witnesses,"No actual known-photo witness"
    assert not api.errors,"Partial evidence retained; metadata service unavailable"
if __name__=="__main__":main()
