/* CW5 reader. Staged and certified-live indexes use separate explicit entry points.
   Caller pins the root hash; all distances are computed locally. */
(function(root){"use strict";
const SHA=/^[a-f0-9]{64}$/,MAX_ID=Number.MAX_SAFE_INTEGER,MAX_LINKS=1200000,MAX_FETCH=24000000;
const idOK=x=>typeof x==="string"&&/^s-?\d{1,4}_-?\d{1,4}$/.test(x);
const parse=b=>JSON.parse(new TextDecoder().decode(b));
const int=(x,min,max)=>Number.isSafeInteger(x)&&x>=min&&x<=max;
const point=p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite)&&Math.abs(p[0])<85&&Math.abs(p[1])<=180;
const rev=rows=>rows.map(r=>r.map((v,i)=>i===6?-v:v));
async function digest(bytes){return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),x=>x.toString(16).padStart(2,"0")).join("");}
function area(center,radius,factor,prefix=""){
 if(!point(center)||!Number.isFinite(radius)||radius<0||radius>13000)throw Error("Invalid CW5 query");
 const [lat,lon]=center,dy=radius/110540,dx=radius/(111000*Math.max(.08,Math.cos(lat*Math.PI/180))),out=[];
 for(let y=Math.floor((lat-dy)*factor);y<=Math.floor((lat+dy)*factor);y++)for(let x=Math.floor((lon-dx)*factor);x<=Math.floor((lon+dx)*factor);x++)out.push(prefix+y+"_"+x);
 return out;
}
const owner=p=>"s"+Math.floor(p[0]*4)+"_"+Math.floor(p[1]*4);
function distance(a,b){const r=Math.PI/180,d=Math.sin((b[0]-a[0])*r/2)**2+Math.cos(a[0]*r)*Math.cos(b[0]*r)*Math.sin((b[1]-a[1])*r/2)**2;return 6371000*2*Math.asin(Math.sqrt(Math.max(0,Math.min(1,d))));}
// Camp coordinates are approximate graph attachment points, not extra pedestrian edges.
// Ignore only proven two-node fragments, never a substantive disconnected component,
// a point directly on a path, or an ambiguous attachment.
function nearbyRows(rows,center,maximum=100){
 const [lat,lon]=center,cos=Math.cos(lat*Math.PI/180);
 return rows.map(r=>{
  const x=(r[3]/1e6-lon)*111320*cos,y=(r[2]/1e6-lat)*111195,u=(r[5]/1e6-lon)*111320*cos,v=(r[4]/1e6-lat)*111195,dx=u-x,dy=v-y,n=dx*dx+dy*dy;
  if(!n)return {r,gap:Infinity,t:0};
  const t=Math.max(0,Math.min(1,-(x*dx+y*dy)/n));
  return {r,gap:Math.hypot(x+t*dx,y+t*dy),t};
 }).filter(x=>x.gap<=maximum).sort((a,b)=>a.gap-b.gap||a.r[0]-b.r[0]||a.r[1]-b.r[1]||a.r[6]-b.r[6]||a.r[7]-b.r[7]||a.t-b.t);
}
// A suggested departure is an independent point ON the graph. It does not
// assert any walkable link from the camp. Automatic album origins require a separate network proof.
function validateDeparture(rows,center,at,adj,max=250){
 if(!point(center)||!point(at)||![250,1000].includes(max)||distance(center,at)>max)return null;
 const pilot=root.CimesAtlasPilot,graph=root.CimesAtlasCorridors;
 const nearest=nearbyRows(rows,at,1)[0];
 if(!nearest||nearest.r[6]!==0)return null;
 const start=pilot.sourceAnchors(rows,at,100,MAX_ID),end=pilot.sourceAnchors(rev(rows),at,100,MAX_ID);
 if(!start?.length||!end?.length||!end.some(([id])=>adj.has(id)))return null;
 // Count physical length instead of intersections; keep the old node metric
 // for comparison only. The album proof still checks all directed walks.
 const reachableMeters=Math.min(graph.reachableLength(adj,start,1500,5),graph.reachableLength(adj,end,1500,5));
 if(reachableMeters<500)return null;
 const reachable1km=graph.distances(adj,start,1000,5).size;
 return {start,end,mode:"explicit-departure",departure:[...at],gap:distance(center,at),reachable1km,reachableMeters};
}
// Rank only independently valid manual suggestions. Reachable reciprocal length
// is a heuristic, not evidence that an album exists or that the camp can reach
// the suggested point. Retain the closest option alongside the best network.
function rankManualDepartures(candidates){
 const nearest=candidates.slice().sort((a,b)=>a.distance-b.distance||b.reachableMeters-a.reachableMeters);
 const strongest=nearest.slice().sort((a,b)=>b.reachableMeters-a.reachableMeters||a.distance-b.distance);
 const result=[];
 for(const candidate of [strongest[0],nearest[0],...strongest]){
  if(candidate&&!result.includes(candidate))result.push(candidate);
  if(result.length===3)break;
 }
 return result;
}
function departureCandidates(rows,center,adj,max=250){
 if(!point(center)||![250,1000].includes(max))return [];
 const candidates=[],seen=new Set();let attempts=0;
 for(const hit of nearbyRows(rows,center,max)){
  if(candidates.length>=8||attempts>=80)break;
  const r=hit.r;if(r[6]!==0)continue;
  const t=Math.max(.15,Math.min(.85,hit.t)),at=[(r[2]+t*(r[4]-r[2]))/1e6,(r[3]+t*(r[5]-r[3]))/1e6];
  const gap=distance(center,at);
  if(gap>max||candidates.some(c=>distance(c.center,at)<20))continue;
  const key=at.map(v=>v.toFixed(6)).join(",");if(seen.has(key))continue;seen.add(key);attempts++;
  const snap=validateDeparture(rows,center,at,adj,max);
  if(snap)candidates.push({center:at,distance:Math.round(gap),reachable1km:snap.reachable1km,reachableMeters:snap.reachableMeters});
 }
 return rankManualDepartures(candidates);
}
// Only compare independently verified points on actual bidirectional segments.
 // Do not merge seed sets from unrelated roads: that would certify a walk using
 // the best of several possible origins instead of a real chosen departure.
// Enumerate every plausible tied raw segment, or fail closed. No truncated
// list may be used for a proof. Only reciprocal origins are eligible here;
// directed or unvalidated ties still require a human choice.
function tiedOrigins(rows,center,adj,hits){
 const pilot=root.CimesAtlasPilot,graph=root.CimesAtlasCorridors,first=hits[0];
 if(!first)return null;
 const unique=new Map();
 for(const hit of hits){
  if(hit.gap-first.gap>Math.max(2,.1*first.gap))break;
  const r=hit.r;unique.set(r.join(","),r);
  if(unique.size>8)return null;
 }
 if(unique.size<2)return null;
 const origins=[];
 for(const r of unique.values()){
  if(r[6]!==0)return null;
  const start=pilot.sourceAnchors([r],center,100,MAX_ID),end=pilot.sourceAnchors(rev([r]),center,100,MAX_ID);
  if(!start?.length||!end?.length||![...start,...end].every(([id])=>adj.has(id)))return null;
  if(Math.min(graph.reachableLength(adj,start,1500,5),graph.reachableLength(adj,end,1500,5))<500)return null;
  const key=JSON.stringify([start.slice().sort((a,b)=>a[0]-b[0]),end.slice().sort((a,b)=>a[0]-b[0])]);
  if(!origins.some(x=>x.key===key))origins.push({start,end,key});
 }
 if(origins.length<2)return null;
 // Require reciprocal reachability between all possible origins within
 // the local window. Unresolved or distant connections require a choice.
 for(const a of origins){
  const best=graph.distances(adj,a.start,1500,5);
  for(const b of origins)if(a!==b&&!b.end.some(([id,w])=>(best.get(id)??Infinity)+w<=1500))return null;
 }
 return origins.map(({start,end})=>({start,end}));
}
function verifiedForOrigins(graph,adj,origins,places,attachments,limit){
 let common=null;
 for(const origin of origins){
  const next=graph.verify([],origin.start,places,attachments,limit,adj,5);
  if(common===null)common=next;
  else for(const [id,d] of common){
   if(!next.has(id))common.delete(id);
   else common.set(id,Math.max(d,next.get(id)));
  }
  if(!common.size)break;
 }
 return common??new Map();
}
// For a camp leg, take the maximum shortest cost over every independent
// source and destination alternative. A missing leg is Infinity, never zero.
function pessimisticCosts(graph,adj,from,toList,limit){
 const sourceSets=from.origins??[from],targetSets=toList.map(x=>x.origins??[x]);
 const targets=new Set(targetSets.flatMap(xs=>xs.flatMap(x=>x.end.map(([id])=>id))));
 const result=toList.map(()=>0);
 for(const source of sourceSets){
  const d=graph.distances(adj,source.start,limit,5,targets);
  targetSets.forEach((xs,i)=>{
   for(const target of xs)result[i]=Math.max(result[i],target.end.reduce((m,[v,w])=>Math.min(m,(d.get(v)??Infinity)+w),Infinity));
  });
 }
 return result;
}
function campAttachmentDecision(rows,center,adj){
 const pilot=root.CimesAtlasPilot,graph=root.CimesAtlasCorridors;
 const hits=nearbyRows(rows,center,100),first=hits[0];
 if(!first)return {snap:null,reason:"no-segment-within-100m",choices:[]};
 const start=pilot.sourceAnchors(rows,center,100,MAX_ID),end=pilot.sourceAnchors(rev(rows),center,100,MAX_ID);
 const normal=start?.length?{start,end,mode:"nearest"}:null;
 const length=s=>s?.length?graph.reachableLength(adj,s,1500,5):0;
 const firstLength=Math.min(length(start),length(end));
 if(normal&&firstLength>=500)return {snap:normal,reason:null,choices:[]};
 const choices=[],seen=new Set(),maxGap=Math.min(100,first.gap+30);
 // Candidate points may need to be shifted along the same mapped segment to
 // resolve a grade-separated intersection. Never shift the camp itself.
 const compatible=(a,b)=>a?.length===b?.length&&a.every(([id,d])=>b.some(([v,w])=>v===id&&Math.abs(d-w)<=1));
 let attempts=0;
 for(const hit of hits){
  if(hit.gap>maxGap||attempts>=80||choices.length>=3)break;
  const r=hit.r;if(r[6]!==0)continue;
  // A raw segment alone must reach a substantial reciprocal network.
  const atCamp=pilot.sourceAnchors([r],center,100,MAX_ID);
  if(length(atCamp)<500)continue;
  for(const t of [Math.max(.15,Math.min(.85,hit.t)),.5,.25,.75,.15,.85]){
   if(attempts++>=80)break;
   const at=[(r[2]+t*(r[4]-r[2]))/1e6,(r[3]+t*(r[5]-r[3]))/1e6],gap=distance(center,at);
   if(gap>maxGap+1)continue;
   const snap=validateDeparture(rows,center,at,adj);
   if(!snap||!compatible(snap.start,pilot.sourceAnchors([r],at,100,MAX_ID))||!compatible(snap.end,pilot.sourceAnchors(rev([r]),at,100,MAX_ID)))continue;
   const key=snap.start.map(([id])=>id).sort((a,b)=>a-b).join(",");
   if(seen.has(key))continue;seen.add(key);
   choices.push({center:at,distance:Math.round(gap),reachable1km:snap.reachable1km,reachableMeters:snap.reachableMeters});
   break;
  }
 }
 if(!normal){
  const origins=tiedOrigins(rows,center,adj,hits);
  if(origins)return {snap:{...origins[0],origins,mode:"pessimistic-origins"},reason:null,choices};
  return {snap:null,reason:"ambiguous-or-invalid-anchor",choices};
 }
 // Preserve a direct attachment, even to a short road; offer a separate
 // departure rather than invent a connection through an unverified gap.
 if(first.gap>15&&choices.length)return {snap:null,reason:"nearby-network-choice",choices};
 return {snap:normal,reason:null,choices:[]};
}
// Only for album calculation, not navigation: an independent mapped departure.
// Examine every nearby raw segment, not a truncated list of UI suggestions.
// A substantive separate or unproved network always requires a user choice.
function automaticAlbumDeparture(rows,center,adj,decision){
 if(decision.snap||!decision.choices?.length||!point(center))return null;
 const hits=nearbyRows(rows,center,100),unique=new Map();
 for(const h of hits)unique.set(h.r.join(","),h);
 if(!unique.size||unique.size>40)return null;
 const pilot=root.CimesAtlasPilot,graph=root.CimesAtlasCorridors;
 const candidate=decision.choices.slice().sort((a,b)=>distance(center,a.center)-distance(center,b.center))[0];
 if(distance(center,candidate.center)>100)return null;
 const snap=validateDeparture(rows,center,candidate.center,adj);
 if(!snap||snap.gap>100)return null;
 const from=graph.distances(adj,snap.start,1500,5),targets=new Set(snap.end.map(([id])=>id));
 for(const {r,gap} of unique.values()){
  if(r[6]!==0)return null;
  const start=pilot.sourceAnchors([r],center,100,MAX_ID),end=pilot.sourceAnchors(rev([r]),center,100,MAX_ID);
  if(!start?.length||!end?.length||![...start,...end].every(([id])=>adj.has(id)))return null;
  if(end.some(([id,w])=>(from.get(id)??Infinity)+w<=1500)){
   const inbound=graph.distances(adj,start,1500,5,targets);
   if(snap.end.some(([id,w])=>(inbound.get(id)??Infinity)+w<=1500))continue;
  }
  // An isolated short fragment away from the camp is not an alternative
  // substantial network. Never bypass it when the camp is on or near it.
  const ids=[...new Set([...start,...end].map(([id])=>id))];
  if(gap<=15||ids.length!==2)return null;
  const [a,b]=ids,wa=adj.get(a)?.get(b),wb=adj.get(b)?.get(a);
  if(!Number.isFinite(wa)||wa!==wb||wa>30||adj.get(a)?.size!==1||adj.get(b)?.size!==1)return null;
 }
 return {...snap,mode:"automatic-album-departure"};
}
function campAnchors(rows,center,adj){
 const pilot=root.CimesAtlasPilot,graph=root.CimesAtlasCorridors;
 const start=pilot.sourceAnchors(rows,center,100,MAX_ID);
 if(!start?.length)return null;
 const end=pilot.sourceAnchors(rev(rows),center,100,MAX_ID),normal={start,end,mode:"nearest"};
 if(!end?.length)return normal;
 const first=nearbyRows(rows,center)[0];if(!first||first.gap<=15)return normal;
 // A corridor may compress several raw segments into a single two-node edge.
 // Prove the entire component is isolated and tiny, including all raw snap rows,
 // rather than requiring the nearest raw segment itself to be that edge.
 const a=start[0][0],neighbors=adj.get(a);
 if(neighbors?.size!==1)return normal;
 const [b,w]=[...neighbors][0],pair=new Set([a,b]);
 if(a===b||!Number.isFinite(w)||w<=0||w>20||adj.get(b)?.size!==1||adj.get(b).get(a)!==w)return normal;
 if(![start,end].every(list=>list.length<=2&&list.every(([id])=>pair.has(id))))return normal;
 for(const [id,edges] of adj)if(!pair.has(id)&&(edges.has(a)||edges.has(b)))return normal;
 const fragment=q=>pair.has(q[8])&&pair.has(q[10]);
 if(!fragment(first.r))return normal;
 const members=rows.filter(fragment),rawNodes=new Set(),rawEdges=new Map();
 for(const q of members){
  if(q[6]!==0||!Number.isFinite(q[7])||q[7]<=0)return normal;
  rawNodes.add(q[0]);rawNodes.add(q[1]);
  const key=[Math.min(q[0],q[1]),Math.max(q[0],q[1])].join(",");
  rawEdges.set(key,Math.max(rawEdges.get(key)||0,q[7]));
 }
 if(!members.length||[...rawEdges.values()].reduce((sum,n)=>sum+n,0)>20)return normal;
 if(rows.some(q=>!fragment(q)&&(pair.has(q[8])||pair.has(q[10])||rawNodes.has(q[0])||rawNodes.has(q[1]))))return normal;
 const filtered=rows.filter(q=>!fragment(q)),next=nearbyRows(filtered,center,60)[0];
 if(!next||next.gap-first.gap>20)return normal;
 const nextStart=pilot.sourceAnchors(filtered,center,60,MAX_ID),nextEnd=pilot.sourceAnchors(rev(filtered),center,60,MAX_ID);
 if(!nextStart?.length||!nextEnd?.length||graph.distances(adj,nextStart,1000,5).size<10)return normal;
 return {start:nextStart,end:nextEnd,mode:"isolated-fragment",originalGap:first.gap,gap:next.gap};
}
// Only immutable pack names go over HTTPS, never exact coordinates or traces.
function httpReader(base,fetcher=fetch){
 const prefix=new URL(base);
 if(prefix.protocol!=="https:"||prefix.username||prefix.password||prefix.search||prefix.hash||!(/\/cw5\/[a-f0-9]{64}\/$/.test(prefix.pathname)))throw Error("Invalid CW5 host prefix");
 return async(name,offset,length)=>{
  if(typeof name!=="string"||!(/^(index\.json|s-?\d{1,4}_-?\d{1,4}\.(json|cwp))$/.test(name)))throw Error("Invalid CW5 object name");
  const pack=name.endsWith(".cwp"),cap=pack?length:length??1000000;
  if(pack?(!int(offset,0,MAX_FETCH)||!int(length,1,MAX_FETCH)||offset+length>MAX_FETCH):((offset!==undefined&&offset!==0)||!int(cap,1,1000000)))throw Error("Invalid CW5 read range");
  const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),16000);
  try{
   const res=await fetcher(new URL(name,prefix).href,{method:"GET",credentials:"omit",redirect:"error",referrerPolicy:"no-referrer",cache:"force-cache",signal:ctl.signal,...(pack?{headers:{Range:"bytes="+offset+"-"+(offset+length-1)}}:{})});
   if(!res.ok||res.status!==(pack?206:200))throw Error("CW5 object unavailable");
   if(pack){
    const range=/^bytes (\d+)-(\d+)\/(\d+)$/.exec(res.headers.get("content-range")||""),encoding=res.headers.get("content-encoding");
    if(!range||+range[1]!==offset||+range[2]!==offset+length-1||!int(+range[3],offset+length,MAX_FETCH)||encoding&&encoding.toLowerCase()!=="identity")throw Error("Invalid CW5 range response");
   }
   const reader=res.body?.getReader();if(!reader)throw Error("CW5 streaming unavailable");
   const parts=[];let total=0;
   try{for(;;){const {done,value}=await reader.read();if(done)break;total+=value.length;if(total>cap)throw Error("CW5 response exceeds budget");parts.push(value);}}
   finally{await reader.cancel().catch(()=>{});}
   if(length!==undefined&&total!==length)throw Error("CW5 response length mismatch");
   const bytes=new Uint8Array(total);let at=0;for(const p of parts){bytes.set(p,at);at+=p.length;}return bytes;
  }finally{clearTimeout(timer);}
 };
}
async function createReader(read,expectedRoot,live,localQualification=false,expectedCatalogueCommit=null){
 if(typeof read!=="function"||!SHA.test(expectedRoot))throw Error("Invalid CW5 source");
 const bytes=await read("index.json");
 if(!(bytes instanceof Uint8Array)||bytes.length>1000000||await digest(bytes)!==expectedRoot)throw Error("CW5 index integrity");
 const index=parse(bytes);
 if(localQualification&&(!/^[a-f0-9]{40}$/.test(expectedCatalogueCommit??"")||index.catalogue_commit!==expectedCatalogueCommit))throw Error("CW5 catalogue version mismatch");
 if(index.schema!==5||index.status!==(localQualification?"local-qualification-not-live":live?"certified-live":"staged-not-live")||(live&&index.certificate_12km!==true)||index.missing_inventory_count!==0||!SHA.test(index.source_sha256)||!SHA.test(index.boundary_sha256)||!Array.isArray(index.empty)||!index.packs||Array.isArray(index.packs)||(localQualification?(!int(Object.keys(index.packs).length,1,100)||!["discovery-witness-v1-experimental","discovery-witness-v2-experimental"].includes(index.attachment_policy)||index.empty.length!==0):Object.keys(index.packs).length!==1594))throw Error("Invalid staged CW5 index");
 // A missing owner is never inferred empty. Only the explicit list in a
 // hash-pinned, source-qualified index can be skipped (legacy indexes use []).
 const empty=new Set(index.empty),hasPack=id=>Object.hasOwn(index.packs,id);
 if(empty.size!==index.empty.length||[...empty].some(id=>!idOK(id)||hasPack(id))||
    (empty.size!==0&&(empty.size!==136||!SHA.test(index.base_index_sha256)||!SHA.test(index.empty_proof_sha256))))throw Error("Invalid CW5 empty-owner proof");
 const cache=new Map();
 async function checked(name,offset,length,hash){
  if(!SHA.test(hash)||!int(length,1,MAX_FETCH))throw Error("CW5 invalid object length");
  const data=await read(name,offset,length);
  if(!(data instanceof Uint8Array)||data.length!==length||await digest(data)!==hash)throw Error("CW5 object integrity: "+name);
  return data;
 }
 async function header(id){
  if(!idOK(id)||!hasPack(id))throw Error("Missing CW5 owner");
  if(!cache.has(id))cache.set(id,(async()=>{
   const r=index.packs[id],row=parse(await checked(id+".json",0,r.manifest_bytes,r.manifest_sha256));
   if(row.id!==id||row.file!==id+".cwp"||row.source_sha256!==index.source_sha256||row.catalogue_commit!==index.catalogue_commit||row.sha256!==r.sha256||row.header_sha256!==r.header_sha256||row.bytes!==r.bytes||row.header_bytes!==r.header_bytes||!int(row.bytes,8,MAX_FETCH))throw Error("CW5 sidecar mismatch");
   const head=await checked(row.file,0,row.header_bytes,row.header_sha256);
   if(head[0]!==67||head[1]!==87||head[2]!==80||head[3]!==53||new DataView(head.buffer,head.byteOffset,head.byteLength).getUint32(4,true)!==head.length-8)throw Error("CW5 header");
   const h=parse(head.slice(8)),[y,x]=id.slice(1).split("_").map(Number),bounds=[y/4,x/4,(y+1)/4,(x+1)/4];
   if(h.schema!==5||h.id!==id||JSON.stringify(h.bounds)!==JSON.stringify(bounds)||JSON.stringify(row.bounds)!==JSON.stringify(bounds)||!h.blocks||!row.blocks)throw Error("CW5 owner mismatch");
   const keys=Object.keys(h.blocks);if(keys.length!==Object.keys(row.blocks).length||!["links","places","access"].every(k=>keys.includes(k)))throw Error("CW5 block table");
   let off=0;
   for(const k of keys.sort((a,b)=>h.blocks[a].offset-h.blocks[b].offset)){
    const b=h.blocks[k],s=row.blocks[k];
    if(!/^(links|places|access|snap_-?\d+_-?\d+)$/.test(k)||!s||!["offset","bytes","count","sha256"].every(v=>b[v]===s[v])||b.offset!==off||!int(b.bytes,1,MAX_FETCH)||!int(b.count,0,MAX_LINKS)||!SHA.test(b.sha256))throw Error("CW5 invalid block");
    off+=b.bytes;
   }
   if(row.header_bytes+off!==row.bytes)throw Error("CW5 length mismatch");
   return row;
  })());
  return cache.get(id);
 }
 const unzip=root.CimesAtlasPilot.unzip,graph=root.CimesAtlasCorridors;
 async function raw(row,k){
  const b=row.blocks[k];
  return unzip(await checked(row.file,row.header_bytes+b.offset,b.bytes,b.sha256),MAX_FETCH);
 }
 async function json(row,k){const v=parse(await raw(row,k));if(!Array.isArray(v)||v.length!==row.blocks[k].count)throw Error("CW5 count mismatch");return v;}
 async function window(center,limit,places,options=null){
  if(!point(center)||!Number.isFinite(limit)||limit<=0||limit>12000)return {reason:"coverage",radius:null,entries:null,plans:[]};
  // For a separately selected departure, cover the union of both query windows.
  // Never silently change the original catalogue origin or camp coordinates.
  const explicitPoint=options?.departure;
  if(explicitPoint!=null&&(!point(explicitPoint)||distance(center,explicitPoint)>250))return {reason:"verification",radius:limit,entries:null,plans:[]};
  const ids=explicitPoint!=null?[...new Set([...area(center,limit+150,4,"s"),...area(explicitPoint,limit+150,4,"s")])]:area(center,limit+(options?.automaticDeparture===true?250:150),4,"s");
  if(ids.some(id=>!hasPack(id)&&!empty.has(id)))return {reason:"coverage",radius:null,entries:null,plans:[]};
  const realIds=ids.filter(hasPack);
  if(!realIds.length)return {reason:"verification",radius:limit,entries:null,plans:[],linksCount:0,bytesRead:0};
  const rows=await Promise.all(realIds.map(header));
  const linksCount=rows.reduce((n,r)=>n+r.blocks.links.count,0),linkBytes=rows.reduce((n,r)=>n+r.blocks.links.bytes,0);
  if(linksCount>MAX_LINKS||linkBytes>MAX_FETCH)return {reason:"budget",radius:null,entries:null,plans:[]};
  const wanted=new Set(places.map(p=>p.id)),tiles=[],attachments=new Map(),snapCache=new Map();
  let bytesRead=rows.reduce((n,r)=>n+r.header_bytes+index.packs[r.id].manifest_bytes,0);
  for(const row of rows){
   const b=await raw(row,"links");
   if(graph.scan(b,5)!==row.blocks.links.count)throw Error("CW5 link count mismatch");
   tiles.push(b);bytesRead+=row.blocks.links.bytes;
   if(places.some(p=>point([p.lat,p.lon??p.lng])&&owner([p.lat,p.lon??p.lng])===row.id)){
    for(const a of await json(row,"places"))if(wanted.has(a[0])){
     if(attachments.has(a[0]))throw Error("Duplicate CW5 place");
     attachments.set(a[0],a);
    }
    bytesRead+=row.blocks.places.bytes;
   }
  }
  async function snaps(at,radius){
   // Pack snap blocks are keyed by raw segment MIDPOINT (not endpoint).
   const labels=area(at,radius+1500,100,"snap_"),out=[];
   for(const row of rows)for(const label of labels)if(row.blocks[label]){
    const key=row.id+"/"+label;
    if(!snapCache.has(key)){bytesRead+=row.blocks[label].bytes;if(bytesRead>MAX_FETCH)throw Error("CW5 read budget");snapCache.set(key,json(row,label));}
    out.push(...await snapCache.get(key));
   }
   return out;
  }
  const explicit=options?.departure!=null,wantDepartures=options?.suggestDepartures===true;
  const source=await snaps(center,explicit||wantDepartures?350:100);
  // Report actual attachment failures through the normal API, not test-source substitutions.
  const failureDetails=(fallback)=>{
   if(!options?.diagnostics)return {};
   const nearest=nearbyRows(source,center,100);
   return {diagnostics:{failure:explicit?"invalid-explicit-departure":!nearest.length?"no-segment-within-100m":fallback,rawRows:source.length,nearbyRows:nearest.length,nearestGap:nearest[0]?.gap??null}};
  };
  const adj=graph.compactGraph(tiles,5);
  const decision=explicit?{snap:validateDeparture(source,center,options.departure,adj),choices:[],reason:"invalid-explicit-departure"}:campAttachmentDecision(source,center,adj);
  const automatic=!explicit&&options?.automaticDeparture===true?automaticAlbumDeparture(source,center,adj,decision):null;
  const snap=decision.snap||automatic,start=snap?.start;
  const suggestions=()=>!explicit&&(decision.choices.length||wantDepartures)?{departureCandidates:decision.choices.length?rankManualDepartures(decision.choices):departureCandidates(source,center,adj)}:{};
  if(!start?.length)return {reason:"verification",radius:limit,entries:null,plans:[],linksCount,bytesRead,...failureDetails(decision.reason||"no-usable-anchor"),...suggestions()};
  // Experimental witness records are never interpreted by a live or old staged reader.
  const chosenWitnesses=new Map();
  const witnessAnchor=p=>chosenWitnesses.get(p.id)??null;
  const witnessAudit=[];
  let verified;
  if(localQualification){
   verified=new Map();
   const max=options?.maxWitnesses??3;
   if(![1,3].includes(max))throw Error("Invalid witness comparison limit");
   const validList=v=>Array.isArray(v)&&v.length>0&&v.length<=64&&v.every(r=>Array.isArray(r)&&r.length===2&&int(r[0],1,MAX_ID)&&int(r[1],0,100000)&&adj.has(r[0]));
   // Compute each camp's outbound distance map once. Return costs keep the
   // same witness paired with its own departure, never mix alternatives.
   const originMaps=(snap.origins??[snap]).map(o=>graph.distances(adj,o.start,limit,5));
   for(const p of places){
    const a=attachments.get(p.id),at=[p.lat,p.lon??p.lng];
    let best=null,alternatives=0;
    const validRow=Array.isArray(a)&&a[1]===Math.round(at[0]*1e6)&&a[2]===Math.round(at[1]*1e6)&&((index.attachment_policy==="discovery-witness-v1-experimental"&&a.length===6)||(index.attachment_policy==="discovery-witness-v2-experimental"&&a.length===7&&Array.isArray(a[6])&&a[6].length<=2));
    if(validRow){
     const rows=[[a[3],a[4],a[5]],...(a[6]??[])].slice(0,max);
     for(const [i,w] of rows.entries()){
      if(!Array.isArray(w)||w.length!==3||!validList(w[0])||!validList(w[1])||w[2]?.rule!=="discovery-witness-v1"||!Number.isFinite(w[2].sampledMeters)||w[2].sampledMeters<20||w[2].sampledMeters>25)continue;
      alternatives++;
      const anchor={start:w[1],end:w[0]};
      const arrival=Math.max(...originMaps.map(d=>anchor.end.reduce((m,[v,c])=>Math.min(m,(d.get(v)??Infinity)+c),Infinity)));
      const back=snap.end?.length?pessimisticCosts(graph,adj,anchor,[snap],limit)[0]:Infinity;
      if(!Number.isFinite(arrival)||!Number.isFinite(back)||arrival>limit||back>limit)continue;
      if(!best||arrival+back<best.arrival+best.back||arrival+back===best.arrival+best.back&&arrival<best.arrival)best={anchor,arrival,back,i};
     }
    }
    if(best){verified.set(p.id,Math.ceil(best.arrival));chosenWitnesses.set(p.id,best.anchor);}
    witnessAudit.push({id:p.id,arrivalMeters:best?Math.ceil(best.arrival):null,returnMeters:best?Math.ceil(best.back):null,qualified:!!best,selectedWitness:best?.i??null,alternatives});
   }
  }else verified=verifiedForOrigins(graph,adj,snap.origins??[snap],places,attachments,limit);
  if(snap.origins&&!verified.size)return {reason:"verification",radius:limit,entries:null,plans:[],linksCount,bytesRead,...failureDetails("no-common-reachable-place"),...suggestions()};
  let diagnostics=null;
  if(options?.diagnostics){
   const reachable=graph.distances(adj,start,limit,5);
   const nearby=nearbyRows(source,center).slice(0,12);
   diagnostics={start,originCount:snap.origins?.length??1,campSnap:snap.mode,originalGap:snap.originalGap??null,gap:snap.gap??null,reachableNodes:reachable.size,graphNodes:adj.size,attachments:attachments.size,reachableAttachments:[...attachments.values()].filter(r=>r[3]?.some(([id])=>reachable.has(id))).length,
    seeds:start.map(([id,cost])=>({id,cost,degree:adj.get(id)?.size??null,nearbyLinks:[...(adj.get(id)||[])].slice(0,12)})),
    nearest:nearby.map(({r,gap})=>{const seeds=root.CimesAtlasPilot.sourceAnchors([r],center,100,MAX_ID);return {row:r,gap:Math.round(gap*100)/100,seeds,reach1km:seeds?.length?graph.distances(adj,seeds,1000,5).size:null};})};
  }
  const plans=[];
  if(options){
   const end=snap.end,api=root.CimesAtlasAlbums;
   if(end?.length&&api){
    const anchors=new Map([[null,snap]]),costs=new Map(),done=new Set(),active=new Set(options.active||[]),found=new Set(options.found||[]);
    async function anchor(p){
     if(!anchors.has(p.id)){
      if(localQualification){anchors.set(p.id,witnessAnchor(p));return anchors.get(p.id);}
      const arrival=attachments.get(p.id)?.[3],at=[p.lat,p.lon??p.lng],raw=await snaps(at,60),depart=root.CimesAtlasPilot.sourceAnchors(raw,at,60,MAX_ID),check=root.CimesAtlasPilot.sourceAnchors(rev(raw),at,60,MAX_ID);
      const ok=Array.isArray(arrival)&&depart?.length&&check?.length===arrival.length&&check.every(([id,d])=>arrival.some(([a,w])=>a===id&&Math.abs(w-d)<=1));
      anchors.set(p.id,ok?{start:depart,end:arrival.map(([id,d])=>[id,Math.max(d,check.find(([a])=>a===id)[1])])}:null);
     }
     return anchors.get(p.id);
    }
    for(const choice of api.options(places,found,active,{verified,rural:!!options.rural,dist:distance,distancePolicy:options.distancePolicy,allowedThemes:options.allowedThemes,progressive:options.progressive===true})){
     if(done.has(choice.key)||choice.key==="mixte"&&new Set([...active,...done]).size>=2||choice.picked.some(p=>plans.some(plan=>plan.ids.includes(p.id))))continue;
     const ids=choice.picked.map(p=>p.id),points=[null,...ids],a=[anchors.get(null)];
     for(const p of choice.picked)a.push(await anchor(p));
     if(a.some(x=>!x))continue;
     for(let i=0;i<points.length;i++){
      const from=points[i];if(!costs.has(from))costs.set(from,new Map());
      const row=costs.get(from),missing=points.map((id,j)=>({id,j})).filter(({id})=>id!==from&&!row.has(id));
      if(!missing.length)continue;
      const worst=pessimisticCosts(graph,adj,a[i],missing.map(({j})=>a[j]),options.progressive?Math.min(16000,api.maxCost(options.distancePolicy)):api.maxCost(options.distancePolicy));
      missing.forEach(({id},k)=>row.set(id,worst[k]));
     }
     const walks=api.walkPlan(ids,(a,b)=>a===b?0:costs.get(a)?.get(b),choice.maxOutings,choice.maxWalk);
     if(walks){plans.push({key:choice.key,ids,maxOutings:choice.maxOutings,walks});done.add(choice.key);}
    }
   }
  }
  return {reason:null,radius:limit,entries:[...verified],plans,linksCount,bytesRead,...(localQualification?{witnessAudit}:{}),...((explicit||automatic)?{departure:snap.departure,departureOffset:snap.gap,departureMode:automatic?"automatic":"explicit"}:{}),...(!plans.length?suggestions():{}),...(diagnostics?{diagnostics}:{})};
 }
 async function scoped(center,limit,places,options=null){
  if(options?.progressive===true)return progressiveScopes(window,center,limit,places,options);
  if(!Number.isFinite(limit)||limit<=0||limit>12000)return {reason:"coverage",radius:null,entries:null,plans:[]};
  let result;
  for(const radius of [limit,8000,5000,3000,1500].filter((r,i,a)=>r<=limit&&a.indexOf(r)===i)){
   result=await window(center,radius,places,options);
   if(result.reason!=="coverage"&&result.reason!=="budget")return result;
  }
  return result;
 }
 return {window,scoped,version:expectedRoot};
}
// Experimental orchestration. Preserve each stage's exact membership proof.
// A budget/coverage error is not proof that no closer album exists.
async function progressiveScopes(runWindow,center,limit,places,options){
 if(!point(center)||!Number.isFinite(limit)||limit<=0||limit>12000)return {reason:"coverage",radius:null,entries:null,plans:[],stages:[]};
 const active=new Set(options.active||[]),used=new Set(),verified=new Map(),plans=[],stages=[],blocked=new Set();
 const themes=["art","musees","religieux","pierres","panoramas","eau","jardins","nature","memoire"];
 let last=null,confirmedDeparture=null,confirmedOffset=null,departureMode=null,originLocked=false;
 const explicit=options.departure!=null;
 if(explicit&&(!point(options.departure)||distance(center,options.departure)>250))return {reason:"verification",radius:null,entries:null,plans:[],stages:[]};
 const validPoint=p=>point([p.lat,p.lon??p.lng]);
 async function runStage(policy,radius,local,pending){
  const expected=explicit?options.departure:confirmedDeparture;
  let result=await runWindow(center,radius,local,{...options,automaticDeparture:options.automaticDeparture===true&&!originLocked&&!expected,...(expected?{departure:expected}:{}),distancePolicy:policy,allowedThemes:pending,active:[...active],progressive:true});
  if(!result.reason){
   if(expected){
    if(JSON.stringify(result.departure)!==JSON.stringify(expected)||!Number.isFinite(result.departureOffset)||result.departureOffset<0||result.departureOffset>250)result={reason:"verification",entries:null,plans:[]};
    else{confirmedDeparture=result.departure;confirmedOffset=result.departureOffset;departureMode=departureMode||"explicit";}
   }else if(result.departure!=null){
    if(originLocked||options.automaticDeparture!==true||result.departureMode!=="automatic"||!point(result.departure)||distance(center,result.departure)>100||!Number.isFinite(result.departureOffset)||result.departureOffset<0||result.departureOffset>100)result={reason:"verification",entries:null,plans:[]};
    else{confirmedDeparture=result.departure;confirmedOffset=result.departureOffset;departureMode="automatic";}
   }
   if(!result.reason)originLocked=true;
  }
  last=result;
  if(result.reason){
   for(const k of pending)blocked.add(k);
   stages.push({policy,radius,reason:result.reason,themes:pending,entries:[],plans:[]});
   return result.reason;
  }
  for(const [id,d] of result.entries||[])verified.set(id,d);
  const accepted=[],localIds=new Set(local.map(p=>p.id));
  for(const plan of result.plans||[]){
   if(!pending.includes(plan.key)||active.has(plan.key)||!Array.isArray(plan.ids)||plan.ids.length<3||plan.ids.length>6||new Set(plan.ids).size!==plan.ids.length||plan.ids.some(id=>used.has(id)||!localIds.has(id)))continue;
   const cap=plan.key==="panoramas"?16000:policy==="current"?8000:10000;
   if(!Array.isArray(plan.walks)||!plan.walks.length||plan.walks.some(w=>!Number.isFinite(w.meters)||w.meters<0||w.meters>cap))continue;
   const traversed=plan.walks.flatMap(w=>w.ids||[]);
   if(traversed.length!==plan.ids.length||new Set(traversed).size!==traversed.length||plan.ids.some(id=>!traversed.includes(id)))continue;
   active.add(plan.key);plan.ids.forEach(id=>used.add(id));
   const proof={...plan,distancePolicy:policy};accepted.push(proof);plans.push(proof);
  }
  stages.push({policy,radius,reason:null,themes:pending,entries:result.entries||[],plans:accepted});
  return null;
 }
 for(const [policy,classic,panorama] of [["current",4000,8000],["expanded",6000,10000],["horizon",8000,12000]]){
  const pool=places.filter(p=>!used.has(p.id)&&!active.has(p.theme)&&!blocked.has(p.theme)&&themes.includes(p.theme)&&validPoint(p)&&distance(center,[p.lat,p.lon??p.lng])<=Math.min(limit,p.theme==="panoramas"?panorama:classic));
  const pending=themes.filter(k=>!active.has(k)&&!blocked.has(k)&&pool.filter(p=>p.theme===k).length>=3);
  if(!pending.length)continue;
  const radius=Math.min(limit,pending.includes("panoramas")?panorama:classic);
  const reason=await runStage(policy,radius,pool.filter(p=>pending.includes(p.theme)),pending);
  if(reason==="verification")return {reason,radius,entries:null,plans:[],stages,departureCandidates:last?.departureCandidates||[]};
 }
 // Mixed rural fallback is proximity-only, after thematic possibilities.
 if(options.rural&&active.size<2&&!active.has("mixte")&&!blocked.size){
  const local=places.filter(p=>!used.has(p.id)&&validPoint(p)&&distance(center,[p.lat,p.lon??p.lng])<=Math.min(limit,4000));
  if(local.length>=3){
   const radius=Math.min(limit,4000),reason=await runStage("current",radius,local,["mixte"]);
   if(reason==="verification")return {reason,radius,entries:null,plans:[],stages,departureCandidates:last?.departureCandidates||[]};
  }
 }
 const failure=blocked.size&&!plans.length?(stages.find(s=>s.reason)?.reason||"verification"):null;
 return {reason:failure,radius:stages.length?Math.max(...stages.map(s=>s.radius)):null,entries:failure?null:[...verified],plans,stages,unresolvedThemes:[...blocked],departureCandidates:last?.departureCandidates||[],departure:confirmedDeparture,departureOffset:confirmedOffset,departureMode};
}
root.CimesAtlasCW5={progressiveScopes,create:(read,sha)=>createReader(read,sha,false),createLive:(read,sha)=>createReader(read,sha,true),createLocalQualification:(read,sha,catalogueCommit)=>createReader(read,sha,false,true,catalogueCommit),httpReader,area,owner,distance,campAnchors,campAttachmentDecision,automaticAlbumDeparture,rankManualDepartures,verifiedForOrigins,pessimisticCosts,validateDeparture,departureCandidates};
})(typeof self==="object"?self:globalThis);
