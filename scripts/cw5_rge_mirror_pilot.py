"""Independent archived IGN RGE ALTI test, strictly diagnostic.
Archive editions are old; never insert these samples into the existing cache."""
import argparse,hashlib,json,pathlib,re,subprocess,time,urllib.request
from cw5_ign_post_benchmark import read_fixture,SEED,MODEL
from cw5_rge_archive_pilot import sample_tiles,stats
BASE="https://files.opendatarchives.fr/professionnels.ign.fr/rgealti/"
FILES={
"RGEALTI_2-0_5M_ASC_LAMB93-IGN69_D075_2020-07-30.7z":13939995,
"RGEALTI_2-0_5M_ASC_LAMB93-IGN69_D092_2020-07-30.7z":19125413,
"RGEALTI_2-0_5M_ASC_LAMB93-IGN69_D093_2020-07-30.7z":23291756,
"RGEALTI_2-0_5M_ASC_LAMB93-IGN69_D094_2020-07-30.7z":23784381,
}
def get(url):
    assert url.startswith(BASE)
    return urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"CIMES-offline-terrain-diagnostic/1.0"}),timeout=60)
def main(a):
    pts,z=read_fixture(a.root,a.cache);pts,z=pts[700:],z[700:]
    a.out.mkdir(parents=True,exist_ok=True);a.work.mkdir(parents=True,exist_ok=True)
    report={"status":"mirror-pilot-running-not-certified","referenceModel":MODEL,"cacheSha256":SEED,"target":len(pts),"archives":[]}
    def save(): (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    save()
    with get(BASE+"all.md5") as response:raw=response.read(200000)
    digests={}
    for line in raw.decode().splitlines():
        m=re.fullmatch(r"([0-9a-fA-F]{32})\s+\*?(?:\./)?([^/]+)",line.strip())
        if m:digests[m[2]]=m[1].lower()
    assert set(FILES)<=set(digests),"Missing mirror checksum"
    tiles=a.work/"tiles";tiles.mkdir()
    for name,size in FILES.items():
        started=time.monotonic();md5=hashlib.md5();sha=hashlib.sha256();n=0;archive=a.work/name
        # Directory listing sizes were not independently verified. The published
        # exact MD5 remains mandatory; also verify the HTTP length when supplied.
        cap=100_000_000
        with get(BASE+name) as src,archive.open("wb") as dst:
            length=src.headers.get("Content-Length")
            content_type=src.headers.get("Content-Type","")
            if length is not None:
                length=int(length)
                assert 0<length<=cap,"Invalid or oversized HTTP content length"
            while True:
                b=src.read(1024*1024)
                if not b:break
                n+=len(b)
                assert n<=cap,"Archive exceeds bounded pilot cap"
                dst.write(b);md5.update(b);sha.update(b)
        check={"name":name,"listingBytesUnverified":size,"httpBytes":length,"receivedBytes":n,"expectedMD5":digests[name],"actualMD5":md5.hexdigest(),"sha256":sha.hexdigest(),"contentType":content_type}
        print("CW5_MIRROR_INTEGRITY",json.dumps(check),flush=True)
        report.setdefault("integrityChecks",[]).append(check);save()
        assert length is None or n==length,"Incomplete HTTP transfer"
        assert md5.hexdigest()==digests[name],"Published MD5 mismatch"
        with archive.open("rb") as f:assert f.read(6)==b"7z\xbc\xaf\x27\x1c","Not a 7z archive"
        target=tiles/name;target.mkdir()
        subprocess.run(["7z","x","-y","-r","-o"+str(target),str(archive),"*.asc"],check=True,stdout=subprocess.DEVNULL)
        row={"name":name,"edition":"2020-07-30","bytes":n,"md5":md5.hexdigest(),"sha256":sha.hexdigest(),"seconds":round(time.monotonic()-started,2)}
        report["archives"].append(row);save();print("CW5_MIRROR_ARCHIVE",json.dumps(row),flush=True)
    started=time.monotonic();values,n=sample_tiles(tiles,pts)
    report.update({"tiles":n,"comparisons":{k:stats(v,z) for k,v in values.items()},"samplingSeconds":round(time.monotonic()-started,3),"status":"mirror-pilot-measured-not-certified"})
    save();print("CW5_MIRROR_GATE",json.dumps(report),flush=True)
    assert any(v.get("covered",0)>0 for v in report["comparisons"].values()),"No overlap with reference points"
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("root","cache","out","work"):p.add_argument("--"+name,type=pathlib.Path,required=True)
    main(p.parse_args())
