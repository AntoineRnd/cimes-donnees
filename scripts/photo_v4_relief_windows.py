"""Four 10 km x 10 km DEM windows for the relief art prototype. No publication."""
import argparse,contextlib,hashlib,json,math,pathlib,time,urllib.request
import numpy as np
import rasterio
from rasterio.merge import merge
from rasterio.warp import transform,transform_bounds,reproject,Resampling
from rasterio.transform import from_origin
from photo_v4_join_pilot import load_catalogue
from photo_v4_heritage_pilot import norm
from photo_v4_recover import coords,load_frozen
from rarity_frozen_delivery import EXPECTED
TARGETS=[
 ("chamechaude",{"chamechaude"},(45.20,5.65,45.37,5.86)),
 ("dent-de-crolles",{"dent de crolles","la dent de crolles"},(45.23,5.75,45.40,5.96)),
 ("moucherotte",{"moucherotte","le moucherotte"},(45.05,5.55,45.20,5.75)),
 ("saint-veran-chateau-renard",{"pic de chateau renard","pic du chateau renard","chateau renard"},(44.60,6.80,44.80,7.05))]
CRS="EPSG:2154";SIZE=333;RES=30;HALF=SIZE*RES/2
NOTICE="produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved"
DISCLAIMER="The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30."
def tile_name(y,x):
    return f"Copernicus_DSM_COG_10_{'N' if y>=0 else 'S'}{abs(y):02d}_00_{'E' if x>=0 else 'W'}{abs(x):03d}_00_DEM"
def get_tile(y,x,cache):
    name=tile_name(y,x);path=cache/(name+".tif")
    url=f"https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif"
    if not path.exists():
        temp=path.with_suffix(".part")
        req=urllib.request.Request(url,headers={"User-Agent":"CIMES-ReliefPrototype/1.0"})
        with urllib.request.urlopen(req,timeout=90) as r,temp.open("wb") as f:
            while chunk:=r.read(1024*1024):f.write(chunk)
        temp.replace(path)
    with rasterio.open(path) as src:
        assert src.crs and src.count==1 and src.width>1000
    return path,url
def select(places,names,box):
    s,w,n,e=box
    hits=[p for p in places.values() if p.get("c")=="sommet" and norm(p.get("n")) in names and coords(p) and s<=p["lat"]<=n and w<=p["lon"]<=e]
    assert len(hits)==1,f"Ambiguous or missing catalogue summit: {names}: {[(p['id'],p.get('n'),p.get('lat'),p.get('lon')) for p in hits]}"
    return hits[0]
def main():
    p=argparse.ArgumentParser()
    for arg in ("catalogue","registry","output","cache"):
        p.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True);a.cache.mkdir(parents=True,exist_ok=True)
    places=load_catalogue(a.catalogue);rarity=load_frozen(a.registry,EXPECTED)
    rows=[]
    errors=[]
    for slug,names,box in TARGETS:
        try:
            place=select(places,names,box);lat,lon=coords(place)
            x,y=transform("EPSG:4326",CRS,[lon],[lat]);cx,cy=x[0],y[0]
            bounds=(cx-HALF,cy-HALF,cx+HALF,cy+HALF)
            w,s,e,n=transform_bounds(CRS,"EPSG:4326",*bounds,densify_pts=21)
            # Pad by two source samples for reprojection at the edges.
            w-=.001;s-=.001;e+=.001;n+=.001
            tiles=[get_tile(yy,xx,a.cache) for yy in range(math.floor(s),math.floor(n)+1) for xx in range(math.floor(w),math.floor(e)+1)]
            # Reproject original source tiles directly. Avoid the intermediate
            # mosaic's rounded source windows; center the odd grid on the exact point.
            dst=np.full((SIZE,SIZE),-9999,dtype="float32")
            tr=from_origin(bounds[0],bounds[3],RES,RES)
            native=[]
            for tile_path,url in tiles:
                with rasterio.open(tile_path) as source:
                    assert source.crs.to_epsg()==4326
                    if source.bounds.left<=lon<=source.bounds.right and source.bounds.bottom<=lat<=source.bounds.top:
                        sample=next(source.sample([(lon,lat)],masked=True))[0]
                        if not np.ma.is_masked(sample) and np.isfinite(sample) and sample>-9999:native.append(float(sample))
                    part=np.full((SIZE,SIZE),-9999,dtype="float32")
                    reproject(rasterio.band(source,1),part,src_transform=source.transform,src_crs=source.crs,src_nodata=source.nodata,dst_transform=tr,dst_crs=CRS,dst_nodata=-9999,resampling=Resampling.bilinear)
                    take=np.isfinite(part)&(part>-9999)&(dst<=-9999)
                    dst[take]=part[take]
            assert native,"No native source cell at summit"
            valid=np.isfinite(dst)&(dst>-9999)
            assert valid.all(),f"Missing terrain cells for {slug}: {int(valid.sum())}/{dst.size}"
            path=a.output/(slug+".tif")
            with rasterio.open(path,"w",driver="GTiff",height=SIZE,width=SIZE,count=1,dtype="float32",crs=CRS,transform=tr,nodata=-9999,compress="deflate",predictor=3) as out:
                out.write(dst,1);out.update_tags(SOURCE="Copernicus GLO-30 Public / AWS 2021 release",ATTRIBUTION=NOTICE,TYPE="relief prototype, not photograph")
            center=float(dst[SIZE//2,SIZE//2]);expected=place.get("ele")
            # Record both the raw source pixel and the best local relief height.
            # Neither the summit location nor the elevation is modified to force a pass.
            axis=(np.arange(SIZE)-SIZE//2)*RES
            nearby=(axis[:,None]**2+axis[None,:]**2)<=300**2
            local_max=float(dst[nearby].max())
            delta=abs(center-expected) if isinstance(expected,(int,float)) else None
            altitude_status="unverified_catalogue_altitude" if delta is None else ("qualified" if delta<200 else "altitude_discrepancy")
            px,py=rasterio.transform.xy(tr,SIZE//2,SIZE//2)
            assert abs(px-cx)<.001 and abs(py-cy)<.001,"Incorrect center pixel"

            with rasterio.open(path) as f:assert f.crs.to_epsg()==2154 and f.shape==(SIZE,SIZE) and f.res==(30,30)
            row={"name":place["n"],"id":place["id"],"rarity":rarity.get(place["id"]),"center_wgs84":[lat,lon],"center_dem_m":round(center,1),"native_source_center_m":native,"max_within_300m":round(local_max,1),"catalogue_altitude_m":expected,"center_altitude_delta_m":round(delta,1) if delta is not None else None,"altitude_status":altitude_status,"min_m":float(dst.min()),"max_m":float(dst.max()),"dimensions":[SIZE,SIZE],"resolution_m":RES,"extent_m":[SIZE*RES,SIZE*RES],"crs":CRS,"file":path.name,"sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"source_tiles":[{"url":url,"sha256":hashlib.sha256(srcpath.read_bytes()).hexdigest()} for srcpath,url in tiles]}
            rows.append(row);print("RELIEF_WINDOW",json.dumps(row,ensure_ascii=False),flush=True)
        except Exception as exc:
            errors.append({"slug":slug,"error":str(exc)})
            print("RELIEF_WINDOW_ERROR",json.dumps(errors[-1],ensure_ascii=False),flush=True)
    (a.output/"manifest.json").write_text(json.dumps({"product":"Copernicus GLO-30 Public","source":"https://registry.opendata.aws/copernicus-dem/","license":"https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/DEM/resources/license/License-COPDEM-30.pdf","attribution":NOTICE,"disclaimer":DISCLAIMER,"windows":rows,"errors":errors,"qualification":"complete" if len(rows)==4 and not errors and all(r["altitude_status"]=="qualified" for r in rows) else "prototype_only_review_required"},ensure_ascii=False,indent=2))
    (a.output/"README.txt").write_text("CIMES — prototype de vue du relief\n4 GeoTIFF EPSG:2154, 333 x 333 cellules, 30 m, mètres d'altitude, nord en haut.\nLe produit source est un modèle numérique de surface (DSM), pas une photographie ni un terrain nu garanti.\nNe pas assimiler ces vues aux photos réelles. Préserver la provenance et la notice lors de toute adaptation.\n\n"+NOTICE+"\n"+DISCLAIMER+"\n\nLicence : https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/DEM/resources/license/License-COPDEM-30.pdf\n",encoding="utf-8")
    assert len(rows)==4 and not errors,errors
    assert all(r["altitude_status"]=="qualified" for r in rows),"Altitude witness discrepancies retained for review; do not mark as qualified"
if __name__=="__main__":main()
