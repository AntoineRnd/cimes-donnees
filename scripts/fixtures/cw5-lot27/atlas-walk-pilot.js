/* CW4 pilot. Only public, immutable geography; never route or upload a camp/trace.
   All computation runs inside an isolated worker, outside GPS/navigation. */
(function(root){"use strict";
const BASE="https://raw.githubusercontent.com/AntoineRnd/cimes-donnees/b92f1b9cb6dda58831a80ec2f581f33781d1dcc2/walk/v4/";
const validCenter=p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite)&&Math.abs(p[0])<85&&Math.abs(p[1])<=180;
function area(center,radius,factor){
 if(!validCenter(center)||!Number.isFinite(radius)||radius<0||radius>13000||![40,200].includes(factor))return [];
 const [lat,lon]=center,dy=radius/110540,dx=radius/(111000*Math.max(.08,Math.cos(lat*Math.PI/180)));
 const names=[];
 for(let y=Math.floor((lat-dy)*factor);y<=Math.floor((lat+dy)*factor);y++)for(let x=Math.floor((lon-dx)*factor);x<=Math.floor((lon+dx)*factor);x++)names.push(y+"_"+x);
 return names;
}
function coverage(index,center,limit){
 if(!index||index.schema!==4||index.factor!==40||index.snapFactor!==200||index.resolution!==10||!/^[a-zA-Z0-9_-]{1,80}$/.test(index.version||"")||!Array.isArray(index.bounds)||index.bounds.length!==4||!index.bounds.every(Number.isFinite)||!validCenter(center)||!Number.isFinite(limit)||limit<=0||limit>12000)return false;
 const [s,w,n,e]=index.bounds,[lat,lon]=center,dy=(limit+150)/110540,dx=(limit+150)/(111000*Math.max(.08,Math.cos(lat*Math.PI/180)));
 return lat-dy>=s&&lat+dy<=n&&lon-dx>=w&&lon+dx<=e&&["transit","places","snap","access"].every(k=>index.tiles?.[k]&&typeof index.tiles[k]==="object"&&!Array.isArray(index.tiles[k]));
}
// Only use a fully covered concentric radius; never infer inaccessible from missing data.
function coveredRadius(index,center,limit){
 if(!Number.isFinite(limit)||limit<=0||limit>12000)return null;
 return [limit,8000,5000,3000,1500].filter((r,i,a)=>r<=limit&&a.indexOf(r)===i).find(r=>coverage(index,center,r))??null;
}
function plan(index,kind,names,maxTiles=300){
 const dict=index.tiles[kind];if(!dict||names.length>maxTiles)throw Error("Invalid pilot coverage");
 const rows=[];let count=0,bytes=0;
 for(const name of new Set(names)){
  if(!/^-?\d+_-?\d+$/.test(name))throw Error("Invalid tile");
  const v=dict[name];if(v===undefined)continue; // absent from complete immutable manifest = no data in tile.
  if(!Array.isArray(v)||v.length!==2||!v.every(x=>Number.isSafeInteger(x)&&x>0)||v[1]>2000000)throw Error("Invalid pilot manifest");
  rows.push({name,count:v[0],bytes:v[1]});count+=v[0];bytes+=v[1];
 }
 if(count>250000||bytes>3000000)throw Error("Pilot budget exceeded");return rows;
}
async function request(path){
 const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),16000);
 try{const res=await fetch(BASE+path,{cache:"force-cache",signal:ctl.signal});if(!res.ok)throw Error("Pilot unavailable");return new Uint8Array(await res.arrayBuffer());}finally{clearTimeout(timer);}
}
let manifestPromise=null;
function manifest(){
 if(!manifestPromise)manifestPromise=request("index.json").then(b=>{if(b.length>800000)throw Error("Manifest too large");return JSON.parse(new TextDecoder().decode(b));}).catch(e=>{manifestPromise=null;throw e;});
 return manifestPromise;
}
async function unzip(bytes,maximum=8000000){
 if(typeof DecompressionStream!=="function")throw Error("Gzip unavailable");
 const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip")),reader=stream.getReader(),parts=[];let len=0;
 try{for(;;){const {done,value}=await reader.read();if(done)break;len+=value.length;if(len>maximum)throw Error("Tile too large");parts.push(value);}}finally{await reader.cancel().catch(()=>{});}
 const out=new Uint8Array(len);let offset=0;for(const p of parts){out.set(p,offset);offset+=p.length;}return out;
}
async function fetchTiles(index,kind,entries,binary=false){
 const result=[];
 for(let i=0;i<entries.length;i+=8){
  const part=await Promise.all(entries.slice(i,i+8).map(async row=>{
   const bytes=await request(index.version+"/"+kind+"/"+row.name+".gz");
   if(bytes.length!==row.bytes)throw Error("Pilot tile size mismatch");
   const raw=await unzip(bytes);
   if(binary)return raw;
   const data=JSON.parse(new TextDecoder().decode(raw));if(!Array.isArray(data)||data.length!==row.count)throw Error("Pilot tile count mismatch");
   return data;
  }));result.push(...part);
 }
 return result;
}
const rowOK=(r,maxId=2000000000)=>Array.isArray(r)&&r.length===12&&r.every(Number.isSafeInteger)&&r[0]>0&&r[1]>0&&r[0]!==r[1]&&Math.abs(r[2])<=90000000&&Math.abs(r[4])<=90000000&&Math.abs(r[3])<=180000000&&Math.abs(r[5])<=180000000&&[-1,0,1].includes(r[6])&&r[7]>0&&r[7]<=3000&&r[8]>=0&&r[8]<=maxId&&r[9]>=0&&r[9]<=3000&&r[10]>=0&&r[10]<=maxId&&r[11]>=0&&r[11]<=3000;
function ends(hit,start){
 const {r,t,gap}=hit,d=r[6],w=r[7],out=[];
 if((start?d<=0:d>=0)||t===0)out.push([r[0],gap+t*w,r[8],r[9]]);
 if((start?d>=0:d<=0)||t===1)out.push([r[1],gap+(1-t)*w,r[10],r[11]]);
 return out;
}
function sourceAnchors(rows,center,maximum=100,maxId=2000000000){
 if(!validCenter(center)||!Array.isArray(rows)||rows.some(r=>!rowOK(r,maxId)))return null;
 const [lat,lon]=center,cos=Math.cos(lat*Math.PI/180),hits=[],adj=new Map(),seen=new Set();
 const project=(y,x)=>[(x/1e6-lon)*111320*cos,(y/1e6-lat)*111195];
 const add=(a,b,w)=>{if(!adj.has(a))adj.set(a,[]);adj.get(a).push([b,w]);};
 for(const r of rows){
  const key=r.slice(0,8).join(",");if(seen.has(key))continue;seen.add(key);
  if(r[6]>=0)add(r[0],r[1],r[7]);if(r[6]<=0)add(r[1],r[0],r[7]);
  const [x,y]=project(r[2],r[3]),[u,v]=project(r[4],r[5]),dx=u-x,dy=v-y,n=dx*dx+dy*dy;
  if(!n)continue;const t=Math.max(0,Math.min(1,-(x*dx+y*dy)/n)),gap=Math.hypot(x+t*dx,y+t*dy);
  if(gap<=maximum)hits.push({r,t,gap});
 }
 hits.sort((a,b)=>a.gap-b.gap||a.r[0]-b.r[0]||a.r[1]-b.r[1]||a.r[6]-b.r[6]||a.r[7]-b.r[7]||a.t-b.t);
 const first=hits[0];if(!first)return null;
 function reaches(from,to){
  const best=new Map(),queue=[];
  const push=(id,d)=>{if(d<=25&&d<(best.get(id)??Infinity)){best.set(id,d);queue.push([id,d]);}};
  for(const [id,d] of ends(from,true))push(id,d-from.gap);
  while(queue.length){queue.sort((a,b)=>b[1]-a[1]);const [id,d]=queue.pop();if(best.get(id)!==d)continue;for(const [v,w] of adj.get(id)||[])push(v,d+w);}
  return ends(to,false).some(([id,d])=>(best.get(id)??Infinity)+d-to.gap<=25);
 }
 for(const hit of hits.slice(1)){
  if(hit.gap-first.gap>=1)break;
  if(hit.r[0]===first.r[0]||hit.r[0]===first.r[1]||hit.r[1]===first.r[0]||hit.r[1]===first.r[1])continue;
  if(!reaches(first,hit)||!reaches(hit,first))return null;
 }
 const out=new Map();for(const [,d,id,inner] of ends(first,true))out.set(id,Math.min(out.get(id)??Infinity,Math.ceil(d+inner)));
 return [...out];
}
async function loadGraph(index,center,places,limit){
 const source=(await fetchTiles(index,"snap",plan(index,"snap",area(center,100,200),24))).flat();
 const seeds=sourceAnchors(source,center);if(!seeds?.length)return null;
 const names=area(center,limit+150,40),wanted=new Set();
 for(const p of places||[])if(Number.isFinite(p.lat)&&Number.isFinite(p.lon??p.lng))wanted.add(Math.floor(p.lat*40)+"_"+Math.floor((p.lon??p.lng)*40));
 const links=plan(index,"transit",names),attachments=plan(index,"places",names.filter(x=>wanted.has(x)));
 const [tiles,parts]=await Promise.all([fetchTiles(index,"transit",links,true),fetchTiles(index,"places",attachments)]);
 const map=new Map();for(const row of parts.flat())if(Array.isArray(row)&&typeof row[0]==="string")map.set(row[0],row);
 const api=root.CimesAtlasCorridors,adj=api.graph(tiles),verified=api.verify(tiles,seeds,places,map,limit,adj);
 return {source,seeds,map,adj,verified};
}
async function verify(center,places,limit){
 const index=await manifest();if(!coverage(index,center,limit))return null;
 const data=await loadGraph(index,center,places,limit);return data?.verified??null;
}
const reversed=rows=>rows.map(r=>r.map((v,i)=>i===6?-v:v));
function geographicDistance(a,b){
 const rad=Math.PI/180,dlat=(b[0]-a[0])*rad,dlon=(b[1]-a[1])*rad,h=Math.sin(dlat/2)**2+Math.cos(a[0]*rad)*Math.cos(b[0]*rad)*Math.sin(dlon/2)**2;
 return 6371000*2*Math.asin(Math.sqrt(Math.max(0,Math.min(1,h))));
}
// Arrival attachments in CW4 are directional; a departure is never inferred
// from them. Recheck public raw snap geometry at each selected place.
async function albumPlans(index,center,places,data,options){
 const api=root.CimesAtlasAlbums,graph=root.CimesAtlasCorridors;
 if(!api||!options)return [];
 const end=sourceAnchors(reversed(data.source),center);if(!end?.length)return [];
 const snaps=new Map(),anchors=new Map([[null,Promise.resolve({start:data.seeds,end})]]),costs=new Map();
 function snapTile(name){
  if(!snaps.has(name))snaps.set(name,fetchTiles(index,"snap",plan(index,"snap",[name],24)).then(parts=>parts.flat()));
  return snaps.get(name);
 }
 function anchor(p){
  if(!anchors.has(p.id))anchors.set(p.id,(async()=>{
   const arrival=data.map.get(p.id)?.[3];
   if(!Array.isArray(arrival)||!arrival.length)return null;
   const at=[p.lat,p.lon??p.lng],rows=(await Promise.all(area(at,60,200).map(snapTile))).flat();
   const start=sourceAnchors(rows,at,60),check=sourceAnchors(reversed(rows),at,60);
   if(!start?.length||!check?.length)return null;
   // Compare with the pinned arrival attachment; ties or changed coordinates fail closed.
   if(check.length!==arrival.length||!check.every(([id,d])=>arrival.some(([a,w])=>a===id&&Math.abs(w-d)<=1)))return null;
   return {start,end:arrival.map(([id,d])=>[id,Math.max(d,check.find(([a])=>a===id)[1])])};
  })().catch(()=>null));
  return anchors.get(p.id);
 }
 const plans=[],done=new Set(),found=new Set(options.found||[]),active=new Set(options.active||[]);
 const choices=api.options(places,found,active,{verified:data.verified,rural:!!options.rural,dist:geographicDistance,distancePolicy:options.distancePolicy});
 // Bound work by the deterministic alternatives from nine themes. All network
 // requests are public tile requests; no itinerary or personal trace is sent.
 for(const choice of choices){
  if(done.has(choice.key)||choice.key==="mixte"&&new Set([...active,...done]).size>=2||choice.picked.some(p=>plans.some(plan=>plan.ids.includes(p.id))))continue;
  const ids=choice.picked.map(p=>p.id),points=[null,...ids],rows=await Promise.all([anchors.get(null),...choice.picked.map(anchor)]);
  if(rows.some(a=>!a))continue;
  for(let i=0;i<points.length;i++){
   const from=points[i];if(!costs.has(from))costs.set(from,new Map());
   const row=costs.get(from),missing=points.map((id,j)=>({id,j})).filter(({id})=>id!==from&&!row.has(id));
   if(!missing.length)continue;
   // Use one consistent cost cache for all themes, including extended panorama walks.
   const distances=graph.distances(data.adj,rows[i].start,api.maxCost(options.distancePolicy));
   for(const {id,j} of missing){
    const meters=rows[j].end.reduce((m,[a,w])=>Math.min(m,(distances.get(a)??Infinity)+w),Infinity);
    row.set(id,meters);
   }
  }
  const walks=api.walkPlan(ids,(a,b)=>a===b?0:costs.get(a)?.get(b),choice.maxOutings,choice.maxWalk);
  if(walks){plans.push({key:choice.key,ids,maxOutings:choice.maxOutings,walks});done.add(choice.key);}
 }
 return plans;
}
async function verifyScoped(center,places,limit,options=null){
 const index=await manifest(),radius=coveredRadius(index,center,limit);
 if(radius===null)return {radius:null,reason:"coverage",entries:null,plans:[]};
 const data=await loadGraph(index,center,places,radius);
 if(!data)return {radius,reason:"verification",entries:null,plans:[]};
 const plans=options?await albumPlans(index,center,places,data,options):[];
 return {radius,reason:null,entries:[...data.verified],plans};
}
async function mask(center,limit){
 const index=await manifest();if(!coverage(index,center,limit))return null;
 const cells=(await fetchTiles(index,"access",plan(index,"access",area(center,limit+150,40)))).flat();
 if(cells.some(x=>typeof x!=="string"||!/^8a[a-f0-9]{13}$/.test(x)))throw Error("Invalid path mask");
 return {version:index.version,cells:[...new Set(cells)]};
}
root.CimesAtlasPilot={area,coverage,coveredRadius,plan,sourceAnchors,verify,verifyScoped,mask,unzip};
})(typeof self==="object"?self:globalThis);
