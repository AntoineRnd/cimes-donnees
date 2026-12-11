"""Check optimized source preprocessing against the original CW5 builder."""
import json, pathlib, subprocess, tempfile
import atlas_walk_partition as cw5
import atlas_walk_cw5_fast_stage as fast

def fixture(path):
    nodes=[];ways=[]
    # Shared directed footway crossing the ownership boundary at longitude 5.25.
    # Include access/barrier tags on referenced nodes, which MUST survive filtering.
    for i in range(321):
        tags='<tag k="barrier" v="gate"/><tag k="foot" v="no"/>' if i==70 else ''
        nodes.append(f'<node id="{i+1}" version="1" lat="45.100000" lon="{5.20+i*.10/320:.7f}">{tags}</node>')
    for i in range(321):
        nodes.append(f'<node id="{1001+i}" version="1" lat="45.101000" lon="{5.20+i*.10/320:.7f}"/>')
    def way(ident,ids,tags):
        ways.append(f'<way id="{ident}" version="1">'+''.join(f'<nd ref="{i}"/>' for i in ids)+''.join(f'<tag k="{k}" v="{v}"/>' for k,v in tags.items())+'</way>')
    way(10001,range(1,322),{"highway":"footway","oneway:foot":"yes"})
    way(10002,range(1001,1322),{"highway":"path"})
    way(10003,[1,1001],{"highway":"footway"})
    way(10004,[321,1321],{"highway":"footway","access":"private"})
    way(10005,[100,1100],{"building":"yes"})
    path.write_text('<osm version="0.6" generator="CW5 test">'+''.join(nodes+ways)+'</osm>')
def test():
    groups={"west":[(180,20)],"east":[(180,21)]}
    assert fast.crop_bounds(groups["west"])[2]>5.25
    assert fast.crop_bounds(groups["east"])[0]<5.25
    # Deliberately use public synthetic catalogue entries, no private activities.
    def catalogue(work,bounds):
        dest=work/"data/rhone-alpes/lieux/all-regions.json";dest.parent.mkdir(parents=True)
        dest.write_text(json.dumps({"elements":[{"id":"n90001","lat":45.10001,"lon":5.24},{"id":"n90002","lat":45.10101,"lon":5.26}]}))
    cw5.stage_catalogue=catalogue
    with tempfile.TemporaryDirectory() as d:
        root=pathlib.Path(d);xml=root/"fixture.osm";source=root/"fixture.pbf";fixture(xml)
        subprocess.run(["osmium","cat",str(xml),"-o",str(source)],check=True)
        sha=fast.digest(source)
        optimized=fast.prepare(source,sha,groups,root/"prepared")
        report={}
        for ident,keys in groups.items():
            direct=cw5.build(source,root/"direct"/ident,"test",keys_override=keys,source_sha256=sha)
            new=cw5.build(optimized[ident],root/"fast"/ident,"test",keys_override=keys,source_sha256=sha)
            assert direct["packs"].keys()==new["packs"].keys()
            for k,row in direct["packs"].items():
                assert row["sha256"]==new["packs"][k]["sha256"],f"Different optimized pack {k}"
                report[k]=row["sha256"]
        print("CW5 preprocessing parity: exact pack hashes, including cross-border anchors, access restrictions, place snaps and masks",report)
        try:fast.prepare(source,"0"*64,groups,root/"invalid")
        except ValueError:pass
        else:raise AssertionError("Wrong source accepted")
    for v in ["x=s180_20,s180_20","../x=s180_20","x=s180_20,s184_20"]:
        try:fast.parse_group(v)
        except ValueError:pass
        else:raise AssertionError("Invalid group accepted")
if __name__=="__main__":test()
