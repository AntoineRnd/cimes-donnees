"""Discover the official IRIS WFS layer, page deterministically, fail closed."""
import requests,xml.etree.ElementTree as ET,json
base="https://data.geopf.fr/wfs/ows"
def get(**kw):
    r=requests.get(base,params={"service":"WFS","version":"2.0.0",**kw},timeout=120);r.raise_for_status();return r
root=ET.fromstring(get(request="GetCapabilities").content)
layers=[n.text for n in root.findall(".//{*}FeatureType/{*}Name")]
candidates=[x for x in layers if x and "iris" in x.lower() and not any(s in x.lower() for s in ("statisticalunits.iris.pe","iris_ge","iris.ge","iris-pe","iris_pe","iris.ge."))]
print("IRIS layers:",candidates,flush=True)
layer=next((x for x in candidates if x.lower()=="statisticalunits.iris:contours_iris"),None)
if not layer:raise RuntimeError("Official layer not confirmed; inspect capabilities")
hits=ET.fromstring(get(request="GetFeature",typeNames=layer,resultType="hits").content)
total=int(hits.attrib["numberMatched"]);assert total>30000
features=[]
for offset in range(0,total,1000):
    d=get(request="GetFeature",typeNames=layer,outputFormat="application/json",srsName="EPSG:4326",count=1000,startIndex=offset).json()
    page=d["features"];assert len(page)==min(1000,total-offset),(offset,len(page));features.extend(page)
    print(offset,len(features),flush=True)
ids=[f.get("id") for f in features];assert None not in ids and len(set(ids))==total
with open("/tmp/iris.json","w") as f:json.dump({"type":"FeatureCollection","features":features},f)
