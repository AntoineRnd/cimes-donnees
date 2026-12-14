"""Direct IGN archive pilot; keep reference model and all national outputs untouched."""
import argparse,collections,hashlib,json,math,pathlib,re,sqlite3,subprocess,time,urllib.parse,urllib.request,xml.etree.ElementTree as ET
from cw5_ign_post_benchmark import read_fixture,SEED,MODEL
BASE="https://data.geopf.fr/telechargement"
NS={"a":"http://www.w3.org/2005/Atom"}
MAX_BYTES=1_500_000_000
def get(url):
    assert urllib.parse.urlparse(url).hostname=="data.geopf.fr"
    return urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"CIMES-RGEALTI-archive-pilot/1.0"}),timeout=90)
def inventory(zone):
    found={}
    for page in range(1,11):
        url=BASE+"/resource/RGEALTI?"+urllib.parse.urlencode({"zone":zone,"limit":50,"page":page})
        with get(url) as f:raw=f.read(8_000_000)
        root=ET.fromstring(raw);entries=root.findall("a:entry",NS)
        for ent in entries:
            title=ent.findtext("a:title",default="",namespaces=NS)
            body=ET.tostring(ent,encoding="unicode")
            for m in re.finditer(r"RGEALTI_2-0_(1|5)M_ASC_LAMB93-IGN69_"+zone+r"_(\d{4}-\d{2}-\d{2})(?:_([A-Za-z0-9]+))?",body):
                name=m.group(0);found[name]={"name":name,"resolution":int(m[1]),"edition":m[2],"title":title}
        if len(entries)<50:break
        time.sleep(1)
    return list(found.values())
def download(row,root):
    name=row["name"]
    # Documented GetSubResource endpoint lists the actual downloadable files.
    with get(BASE+"/resource/RGEALTI/"+name+"?limit=50") as f:raw=f.read(8_000_000)
    entries=ET.fromstring(raw).findall("a:entry",NS)
    urls=[]
    for e in entries:
        for l in e.findall("a:link",NS):
            u=l.attrib.get("href","")
            if u.startswith(BASE+"/download/RGEALTI/") and urllib.parse.urlparse(u).path.endswith(".7z"):
                urls.append(u)
    urls=sorted(set(urls))
    if not urls:raise ValueError("No direct .7z link in official subresource "+name)
    if len(urls)!=1:raise ValueError("Multipart archive not supported by bounded pilot "+name)
    archive=root/(name+".7z");started=time.monotonic();h=hashlib.sha256();n=0
    with get(urls[0]) as src,archive.open("wb") as dst:
        length=src.headers.get("Content-Length")
        if length and int(length)>MAX_BYTES:raise ValueError("Archive exceeds pilot byte cap")
        while True:
            data=src.read(1024*1024)
            if not data:break
            n+=len(data)
            if n>MAX_BYTES:raise ValueError("Archive exceeds pilot byte cap")
            dst.write(data);h.update(data)
        if length and n!=int(length):raise ValueError("Incomplete download")
    print("CW5_RGE_ARCHIVE",json.dumps({"name":name,"url":urls[0],"bytes":n,"sha256":h.hexdigest(),"seconds":round(time.monotonic()-started,2)}),flush=True)
    target=root/name;target.mkdir()
    subprocess.run(["7z","x","-y","-r","-o"+str(target),str(archive),"*.asc"],check=True,stdout=subprocess.DEVNULL)
    return target,{"name":name,"url":urls[0],"bytes":n,"sha256":h.hexdigest()}
def sample_tiles(root,points):
    import rasterio
    from rasterio.windows import Window
    from pyproj import Transformer
    from numpy import isfinite
    transform=Transformer.from_crs("EPSG:4326","EPSG:2154",always_xy=True)
    xy=[transform.transform(p[1],p[0]) for p in points]
    results=[{} for _ in xy];tiles=sorted(root.rglob("*.asc"))
    # Select only MNT directories; exclude precision, source, distance layers.
    tiles=[p for p in tiles if any("RGEALTI_MNT" in x.upper() for x in p.parts)]
    if not tiles:raise ValueError("No identified MNT tiles")
    for p in tiles:
        with rasterio.open(p) as ds:
            # Official LAMB93/IGN69 archive; ASC itself may have no CRS.
            if ds.crs is not None and ds.crs.to_epsg()!=2154:raise ValueError("Unexpected CRS")
            assert ds.count==1 and ds.transform.b==0 and ds.transform.d==0
            for i,(x,y) in enumerate(xy):
                if not(ds.bounds.left<=x<ds.bounds.right and ds.bounds.bottom<y<=ds.bounds.top):continue
                r,c=ds.index(x,y)
                if not(0<=r<ds.height and 0<=c<ds.width):continue
                v=ds.read(1,window=Window(c,r,1,1),masked=True)
                if not bool(v.mask.any()) and isfinite(v[0,0]) and v[0,0]>-9999:
                    results[i].setdefault("nearest",[]).append(float(v[0,0]))
                cf,rf=(~ds.transform)*(x,y);cf-=.5;rf-=.5
                c0,r0=math.floor(cf),math.floor(rf)
                if 0<=c0<ds.width-1 and 0<=r0<ds.height-1:
                    a=ds.read(1,window=Window(c0,r0,2,2),masked=True)
                    if not a.mask.any() and isfinite(a).all() and (a>-9999).all():
                        dx,dy=cf-c0,rf-r0
                        z=float(a[0,0]*(1-dx)*(1-dy)+a[0,1]*dx*(1-dy)+a[1,0]*(1-dx)*dy+a[1,1]*dx*dy)
                        results[i].setdefault("bilinear",[]).append(z)
    def unique(rows):
        if not rows:return None
        if max(rows)-min(rows)>1e-6:return None # conflicting overlaps never silently resolved
        return rows[0]
    return {k:[unique(x.get(k,[])) for x in results] for k in ("nearest","bilinear")},len(tiles)
def stats(values,expected):
    ds=sorted(abs(a-b) for a,b in zip(values,expected) if a is not None)
    if not ds:return {"covered":0,"missing":len(values)}
    return {"covered":len(ds),"missing":len(values)-len(ds),"exact":sum(d<=1e-6 for d in ds),"within0_01m":sum(d<=.01 for d in ds),"within1m":sum(d<=1 for d in ds),"meanAbs":sum(ds)/len(ds),"p95":ds[math.ceil(.95*len(ds))-1],"maxAbs":ds[-1]}
def main(a):
    pts,z=read_fixture(a.root,a.cache);pts,z=pts[700:],z[700:]
    a.out.mkdir(parents=True,exist_ok=True);a.work.mkdir(parents=True,exist_ok=True)
    report={"status":"archive-pilot-not-certified","referenceModel":MODEL,"cacheSha256":SEED,"target":len(pts),"archives":[]}
    def save(): (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    rows=inventory("D075");report["inventory"]=rows;save()
    print("CW5_RGE_INVENTORY",json.dumps(rows),flush=True)
    assert rows,"No official Paris RGE ALTI archive discovered"
    for res in (5,1):
        candidates=sorted([r for r in rows if r["resolution"]==res],key=lambda r:r["edition"],reverse=True)
        if not candidates:continue
        row=candidates[0];started=time.monotonic()
        try:
            root,meta=download(row,a.work);values,n=sample_tiles(root,pts)
            result={**meta,"resolution":res,"tiles":n,"comparisons":{k:stats(v,z) for k,v in values.items()},"seconds":round(time.monotonic()-started,2)}
        except Exception as e:
            result={**row,"error":type(e).__name__+":"+str(e)[:250]}
        report["archives"].append(result);save();print("CW5_RGE_COMPARE",json.dumps(result),flush=True)
    report["status"]="archive-pilot-measured-not-certified" if any(any(v.get("covered",0)>0 for v in x.get("comparisons",{}).values()) for x in report["archives"]) else "archive-pilot-no-samples"
    save();print("CW5_RGE_GATE",json.dumps({"status":report["status"],"archives":report["archives"]}),flush=True)
    assert report["status"]=="archive-pilot-measured-not-certified","No valid offline samples"
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("root","cache","out","work"):p.add_argument("--"+name,type=pathlib.Path,required=True)
    main(p.parse_args())
