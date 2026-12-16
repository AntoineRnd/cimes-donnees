"""V4 A: re-read exact OSM identities from the verified CW5 snapshot.
Only a separate evidence index. Never alter places, rarity, photos or CW5."""
import argparse,collections,hashlib,json,pathlib,re,subprocess
import osmium
from photo_v4_join_pilot import load_catalogue,file_key,photo_name
from photo_v4_recover import load_frozen,coords,distance
from rarity_frozen_delivery import EXPECTED
from photo_v4_heritage_pilot import norm
LABELS=("classique","remarquable","exceptionnelle")
FILTER_KEYS=("ref:mhs","wikidata","wikimedia_commons","image","subject:wikidata")
KEYS=FILTER_KEYS+("wikipedia","commons","heritage","heritage:operator","name","name:fr","official_name","alt_name")
SOURCE_SHA="bafdc4bc0c4fe7e33a9bc80ac8e55bdc075d84a3ae45624fbaae08da12ffd05a"
def osm_id(k):
    m=re.fullmatch(r"([nwra])([1-9]\d*)",str(k))
    if not m:return None
    t,n=m[1],int(m[2])
    if t=="a":
        # osmium export --add-unique-id=type_id: a=2*way or 2*relation+1.
        t,n=("r" if n%2 else "w"),n//2
    return f"{t}{n}" if n>0 else None
def refs(s):return sorted(set(re.findall(r"\bPA[0-9A-Z]{8}\b",str(s or "").upper())))
def qids(s):return sorted(set(re.findall(r"\bQ[1-9]\d*\b",str(s or ""))))
def images(tags):
    out=[]
    for k in ("wikimedia_commons","image","commons"):
        for v in str(tags.get(k,"")).split(";"):
            v=v.strip()
            if v.startswith(("File:","https://commons.wikimedia.org/wiki/File:")) or (k=="image" and re.fullmatch(r"[^:/\\]+\.(?:jpe?g|png|webp)",v,re.I)):
                if f:=photo_name(v):out.append({"file":f,"tag":k})
    return out
class Selected(osmium.SimpleHandler):
    def __init__(self,wanted):
        super().__init__();self.wanted=wanted;self.rows={}
    def add(self,t,obj):
        k=t+str(obj.id)
        if k not in self.wanted:return
        tags={key:obj.tags[key] for key in KEYS if key in obj.tags}
        record={"osm_id":k,"tags":tags,"version":int(obj.version)}
        if t=="n" and obj.location.valid():record.update(lat=obj.location.lat,lon=obj.location.lon)
        assert k not in self.rows,"Duplicate OSM ID in filtered snapshot"
        self.rows[k]=record
    def node(self,obj):self.add("n",obj)
    def way(self,obj):self.add("w",obj)
    def relation(self,obj):self.add("r",obj)
def identity(place,row):
    tags=row["tags"];pname=norm(place.get("n"))
    names={norm(tags.get(k)) for k in ("name","name:fr","official_name","alt_name") if tags.get(k)}
    q=place.get("wd");qs=qids(tags.get("wikidata"))
    if q and qs and q not in qs:return "qid_conflict"
    p,c=coords(place),coords(row)
    if p and c and distance(p,c)>2000:return "distance_conflict"
    if (pname and pname in names) or (q and q in qs):return "confirmed"
    return "name_not_confirmed"
def main():
    p=argparse.ArgumentParser()
    for arg in ("catalogue","registry","snapshot","heritage","output"):
        p.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    rarity=load_frozen(a.registry,EXPECTED);assert collections.Counter(rarity.values())=={0:122109,1:56086,2:3532}
    places=load_catalogue(a.catalogue);assert set(rarity)<=set(places)
    aliases=json.loads((a.catalogue/"atlas-v1-delivery/aliases.json").read_text())
    # Verify exact original IDs including Osmium area encoding. Keep aliases separate.
    originals=collections.defaultdict(list);unsupported=[]
    for k in rarity:
        if raw:=osm_id(k):originals[raw].append(k)
        else:unsupported.append(k)
    for k,v in aliases.items():
        if v in rarity and (raw:=osm_id(k)):originals[raw].append(k)
    subset=a.output/"selected.osm.pbf"
    # No geometry is needed. Omit referenced nodes/members to read the national
    # source only once. An unmatched catalogue ID may exist without these tags.
    subprocess.run(["osmium","tags-filter","--omit-referenced","-o",str(subset),"--overwrite",str(a.snapshot),*("nwr/"+key for key in FILTER_KEYS)],check=True)
    subset_bytes=subset.stat().st_size
    h=Selected(set(originals));h.apply_file(str(subset),locations=False)
    assert h.rows and set(h.rows)<=set(originals),"Empty or unexpected tagged selection"
    unjoined=sorted(set(originals)-set(h.rows))
    (a.output/"objects-without-tagged-match.json").write_text(json.dumps(unjoined))
    assert len(h.rows)+len(unjoined)==len(originals)
    print("OSM_TAG_JOIN",json.dumps({"requested":len(originals),"tagged_matches":len(h.rows),"without_tagged_match":len(unjoined),"filtered_bytes":subset_bytes}),flush=True)
    subset.unlink()
    heritage=collections.defaultdict(list)
    for r in json.loads(a.heritage.read_text()):
        heritage[r["ref"]].append(r)
    rows=[];stats=collections.Counter();by_tier=collections.defaultdict(collections.Counter)
    known_controls=[];wlm_controls=[];direct_new=[];wlm_new=[];area_controls=[];qid_controls=[]
    for k,v in rarity.items():
        place=places[k];raw=osm_id(k);row=h.rows.get(raw);tier=LABELS[v];t=by_tier[tier]
        missing=not bool(place.get("img"));t["total"]+=1;t["missing_reference"]+=missing
        if not row:
            t["no_tagged_match"]+=1;stats["no_tagged_match"]+=1;continue
        status=identity(place,row);stats[status]+=1;t[status]+=1
        tags=row["tags"]
        e={"id":k,"name":place.get("n"),"rarity":tier,"existing":place.get("img"),"catalogue_wd":place.get("wd"),"identity":status,**row}
        rows.append(e)
        rr=refs(tags.get("ref:mhs"));qq=qids(tags.get("wikidata"));direct=images(tags)
        for field,present in (("merimee",bool(rr)),("wikidata",bool(qq)),("direct_image",bool(direct))):
            if present:t[field+"_raw"]+=1
        if status!="confirmed":continue
        if place.get("wd") and place["wd"] in qq:
            witness={"id":k,"osm_id":raw,"name":place.get("n"),"known_qid":place["wd"],"source_qids":qq}
            qid_controls.append(witness)
            if k.startswith("a"):area_controls.append(witness)
        for field,present,old in (("merimee",bool(rr),bool(place.get("ref:mhs"))),("wikidata",bool(qq),bool(place.get("wd"))),("direct_image",bool(direct),False),("commons_tag",bool(tags.get("wikimedia_commons")),False),("subject_wikidata",bool(qids(tags.get("subject:wikidata"))),False)):
            if present:
                t[field]+=1
                if missing:t[field+"_missing"]+=1
                if not old:t[field+"_recovered"]+=1
        # The subject:wikidata field is retained but not treated as the place QID.
        if direct:
            d={"id":k,"name":place.get("n"),"rarity":tier,"osm_id":raw,"candidates":direct}
            if missing:direct_new.append(d)
            elif any(file_key(x["file"])==file_key(place["img"]) for x in direct):known_controls.append(d)
        hs=[r for ref in rr for r in heritage[ref]]
        if hs:
            d={"id":k,"name":place.get("n"),"rarity":tier,"osm_id":raw,"merimee":rr,"candidates":hs}
            if missing:wlm_new.append(d)
            elif any(file_key(x["file"])==file_key(place["img"]) for x in hs):wlm_controls.append(d)
    # Evidence may include an alias but it is never auto-promoted to the canonical record.
    alias_rows=[{"alias":k,"canonical":v,**h.rows[raw]} for k,v in aliases.items() if v in rarity and (raw:=osm_id(k)) in h.rows]
    percentages={tier:{field:{"all_pct":round(100*t[field]/t["total"],3),"missing_pct":round(100*t[field+"_missing"]/t["missing_reference"],3) if t["missing_reference"] else 0} for field in ("merimee","wikidata","direct_image")} for tier,t in by_tier.items()}
    summary={"frozen_sha256":EXPECTED,"snapshot_sha256":SOURCE_SHA,"catalogue_count":len(rarity),"requested_osm_objects":len(originals),"tagged_objects_joined":len(h.rows),"objects_without_tagged_match":len(unjoined),"filtered_bytes":subset_bytes,"unsupported_ids":len(unsupported),"identity_counts":dict(stats),"by_rarity":{k:dict(v) for k,v in by_tier.items()},"percentages_by_rarity":percentages,"known_qid_controls":len(qid_controls),"area_way_qid_controls":sum(r["osm_id"].startswith("w") for r in area_controls),"area_relation_qid_controls":sum(r["osm_id"].startswith("r") for r in area_controls),"direct_missing_candidates":len(direct_new),"heritage_missing_candidates":len(wlm_new),"unique_new_candidates":len({x["id"] for x in direct_new+wlm_new}),"known_direct_photo_controls":len(known_controls),"known_heritage_photo_controls":len(wlm_controls),"alias_evidence":len(alias_rows),"public_osm_requests":0,"wikidata_requests":0,"commons_requests":0,"validated":0,"published":0}
    for name,obj in (("summary.json",summary),("osm-tags.json",rows),("alias-evidence.json",alias_rows),("direct-candidates.json",direct_new),("heritage-candidates.json",wlm_new),("direct-positive-controls.json",known_controls),("heritage-positive-controls.json",wlm_controls),("known-qid-controls.json",qid_controls),("area-qid-controls.json",area_controls)):
        (a.output/name).write_text(json.dumps(obj,ensure_ascii=False,separators=(",",":")))
    print(json.dumps(summary,ensure_ascii=False),flush=True)
    assert stats["confirmed"]>0 and qid_controls,"No catalogue QID controls recovered"
    assert summary["area_way_qid_controls"]>0 and summary["area_relation_qid_controls"]>0,"Area decoding not confirmed against both real object types"
    assert known_controls,"No known direct photographs recovered"
    assert wlm_controls,"No known heritage photographs recovered"
if __name__=="__main__":main()
