/* Atlas albums: stable membership and verified pedestrian access. */
(function(root){"use strict";
// Exclusive themes in the priority order validated by the nine-city simulation.
// Old village/littoral album IDs are deliberately retained in saved journals.
const themes=[
 ["art","Art dans la rue"],["musees","Musées"],["religieux","Patrimoine religieux"],
 ["pierres","Pierres et histoire"],["panoramas","Sommets et panoramas"],["eau","Au fil de l’eau"],
 ["jardins","Jardins et parcs"],["nature","Nature et curiosités"],["memoire","Places et mémoire"]
];
const radii=[1500,3000,4000,6000,8000,10000,12000],MAX_RADIUS=12000,MIN_SPACING=200,MAX_WALK=8000;
// Named policies allow reproducible comparisons without rewriting production modules.
const POLICIES=Object.freeze({current:Object.freeze({classic:4000,panorama:8000}),expanded:Object.freeze({classic:6000,panorama:10000}),horizon:Object.freeze({classic:8000,panorama:12000})});
const policyFor=name=>POLICIES[Object.hasOwn(POLICIES,name)?name:"horizon"];
const maxCost=name=>2*policyFor(name).panorama;
const valid=p=>p&&typeof p.id==="string"&&/^[a-zA-Z0-9][a-zA-Z0-9:_-]{0,127}$/.test(p.id)&&!["constructor","prototype","__proto__"].includes(p.id)&&typeof p.n==="string"&&p.n.trim()&&!p.unnamed&&!p.ret&&!p.private&&p.access!=="private"&&p.access!=="no"&&Number.isFinite(p.lat)&&Number.isFinite(p.lon??p.lng);
function theme(p){
 const c=p.c||p.t,t=p.t2||"",f=p.f;
 let key=null;
 if(["sculpture","art_urbain","statue"].includes(t)||["sculpture","statue","art_urbain"].includes(c))key="art";
 else if(t==="musee"||c==="musee")key="musees";
 else if(["eglise","chapelle","abbaye","temple","synagogue","mosquee","oratoire","calvaire"].includes(c))key="religieux";
 else if(["chateau","ruines","fort","tour","porte","moulin","pont"].includes(c)||c==="site"&&f==="patrimoine"||["manoir","hotel_particulier"].includes(t))key="pierres";
 else if(["sommet","col","belvedere","colline"].includes(c))key="panoramas";
 else if(["lac","source","cascade","fontaine","lavoir","canal","ecluse","port","plage","phare","calanque"].includes(c)||["port","plage","phare"].includes(t))key="eau";
 else if(["parc","jardin"].includes(c))key="jardins";
 else if(["grotte","reserve","arbre","curiosite","foret","marais","gorge","falaise"].includes(c)||c==="site"&&f==="nature"||["cap","dune"].includes(t))key="nature";
 else if(c==="monument"||["place","memorial"].includes(c))key="memoire";
 return themes.find(t=>t[0]===key);
}
function polygon(p){
 let pts=p.poly;try{if(typeof pts==="string")pts=JSON.parse(pts);}catch{return null;}
 if(!(Number(p.ha)>=.3)||!Array.isArray(pts)||pts.length<3||!pts.every(q=>Array.isArray(q)&&q.length>=2&&Number.isFinite(q[0])&&Number.isFinite(q[1])))return null;
 let s=90,w=180,n=-90,e=-180;for(const [lat,lon] of pts){s=Math.min(s,lat);w=Math.min(w,lon);n=Math.max(n,lat);e=Math.max(e,lon);}
 return {id:p.id,pts,s,w,n,e,ha:+p.ha};
}
function inSite(p,site){
 const y=p.lat,x=p.lon??p.lng,dy=40/110540,dx=40/(111000*Math.max(.2,Math.cos(y*Math.PI/180)));
 if(y<site.s-dy||y>site.n+dy||x<site.w-dx||x>site.e+dx)return false;
 let inside=false;
 for(let i=0,j=site.pts.length-1;i<site.pts.length;j=i++){
  const [a,b]=site.pts[j],[c,d]=site.pts[i];
  if((a>y)!==(c>y)&&x<(d-b)*(y-a)/(c-a)+b)inside=!inside;
  const ax=(b-x)/dx,ay=(a-y)/dy,bx=(d-x)/dx,by=(c-y)/dy,vx=bx-ax,vy=by-ay,n=vx*vx+vy*vy;
  const t=n?Math.max(0,Math.min(1,-(ax*vx+ay*vy)/n)):0;
  if(Math.hypot(ax+t*vx,ay+t*vy)<=1)return true;
 }
 return inside;
}
function candidates(catalogue,dist,center,used=new Set()){
 const seen=new Set(),out=[],near=[];
 for(const p of catalogue||[]){
  if(!valid(p)||seen.has(p.id))continue;
  const d=dist(center,[p.lat,p.lon??p.lng]);if(!Number.isFinite(d)||d>MAX_RADIUS)continue;
  seen.add(p.id);near.push({p,d});
 }
 // Larger enclosing sites win over nested polygons, including the parent itself.
 const sites=near.map(({p})=>polygon(p)).filter(Boolean).sort((a,b)=>b.ha-a.ha||a.id.localeCompare(b.id));
 for(const {p,d} of near){
  const t=theme(p);if(!t||used.has(p.id))continue;
  const site=sites.find(s=>s.id===p.id||inSite(p,s));
  const group=site?.id||p.siteId||p.museumId||p.parentMuseumId||p.venueId||p.id;
  out.push({id:p.id,name:p.n,kind:p.c||p.t,...(typeof p.img==="string"&&p.img.trim()?{image:p.img}:{}),theme:t[0],lat:p.lat,lon:p.lon??p.lng,d,group:String(group)});
 }
 return out.sort((a,b)=>a.d-b.d||a.id.localeCompare(b.id));
}
// Keep legacy duplicate religious albums and their cards; only one is active per camp.
// Resume a reserved album before generating a new one. Never unpause a manual pause.
function reconcileReligiousAlbums(previous,cards){
 const owned=new Set((cards||[]).map(c=>c.id)),groups=new Map();
 for(const a of previous||[]){
  if(a.escapade||!a.camp||String(a.id).split("|")[1]!=="religieux"||!Array.isArray(a.ids)||!a.ids.length||a.ids.every(id=>owned.has(id))||(a.paused&&!a.religiousReserve))continue;
  if(!groups.has(a.camp))groups.set(a.camp,[]);
  groups.get(a.camp).push(a);
 }
 const updates=new Map();
 for(const list of groups.values()){
  const ratio=a=>a.ids.filter(id=>owned.has(id)).length/a.ids.length;
  const active=list.filter(a=>!a.paused);
  const winner=(active.length?active:list).slice().sort((a,b)=>ratio(b)-ratio(a)||b.ids.filter(id=>owned.has(id)).length-a.ids.filter(id=>owned.has(id)).length)[0];
  for(const a of list){
   if(a===winner){if(a.religiousReserve){const next={...a};delete next.religiousReserve;delete next.paused;updates.set(a,next);}}
   else if(!a.paused||!a.religiousReserve)updates.set(a,{...a,paused:true,religiousReserve:true});
  }
 }
 return updates.size?previous.map(a=>updates.get(a)||a):previous;
}
function activeThemes(previous,cards,camp){
 const owned=new Set((cards||[]).map(c=>c.id));
 return new Set((previous||[]).filter(a=>!a.escapade&&!a.paused&&a.camp===camp&&!a.ids.every(id=>owned.has(id))).map(a=>String(a.id).split("|")[1]).filter(k=>k==="mixte"||themes.some(t=>t[0]===k)));
}
function activeThemeCount(previous,cards,camp){return [...activeThemes(previous,cards,camp)].filter(k=>k!=="mixte").length;}
function separated(p,q,dist){
 const d=dist([p.lat,p.lon],[q.lat,q.lon]);return (!p.group||p.group!==q.group)&&Number.isFinite(d)&&d>=MIN_SPACING-1e-6;
}
function diversePick(local,found,opt,size){
 const ordered=local.slice().sort((a,b)=>Number(found.has(b.id))-Number(found.has(a.id))||opt.verified.get(a.id)-opt.verified.get(b.id)||a.id.localeCompare(b.id));
 const picked=[];
 for(const p of ordered){
  if(picked.some(q=>!separated(p,q,opt.dist)))continue;
  picked.push(p);if(picked.length===size)break;
 }
 if(picked.length!==size)return [];
 if(picked.every(p=>found.has(p.id))){
  const rest=picked.slice(0,-1);
  const replacement=ordered.find(p=>!found.has(p.id)&&rest.every(q=>separated(p,q,opt.dist)));
  return replacement?[...rest,replacement]:[];
 }
 return picked;
}
// Generate deterministic alternative memberships, largest first, before checking routes.
// Prefer nearby members within each candidate size, then expand to the theme cap.
// The mixed rural fallback retains its tested 4 km eligibility rule.
function options(pool,found,active,opt){
 const choices=[],policy=policyFor(opt.distancePolicy);
 for(const [key,name] of themes){
  if(active.has(key)||opt.allowedThemes&&!opt.allowedThemes.includes(key))continue;
  const cap=key==="panoramas"?policy.panorama:policy.classic,limits=radii.filter(r=>r<=cap),maxWalk=opt.progressive?Math.min(2*cap,key==="panoramas"?16000:10000):2*cap;
  const available=pool.filter(p=>p.theme===key&&Number.isFinite(opt.verified.get(p.id))&&opt.verified.get(p.id)>=0&&opt.verified.get(p.id)<=limits.at(-1));
  const seen=new Set(),regular=[];
  for(const size of [6,5,4,3])for(const radius of limits){
   const picked=diversePick(available.filter(p=>opt.verified.get(p.id)<=radius),found,opt,size);
   if(picked.length!==size)continue;
   const signature=picked.map(p=>p.id).sort().join(",");
   if(seen.has(signature))continue;seen.add(signature);
   regular.push({key,name,radius,picked,maxWalk,maxOutings:2,progress:picked.filter(p=>found.has(p.id)).length/size});
  }
  choices.push(...regular);
  if(opt.rural||key==='panoramas')choices.push(...regular.filter(c=>c.picked.length===3).map(c=>({...c,maxOutings:3})));
 }
 // A single mixed fallback is only considered in low-density territories.
 // Enumerate small alternatives, still requiring three themes/sites/spacing and
 // real closed-loop proofs. Prefer the shortest candidate distances.
 if(opt.rural&&!active.has("mixte")&&active.size<2&&(!opt.allowedThemes||opt.allowedThemes.includes("mixte"))){
  const pool3=pool.filter(p=>Number.isFinite(opt.verified.get(p.id))&&opt.verified.get(p.id)>=0&&opt.verified.get(p.id)<=4000)
   .sort((a,b)=>opt.verified.get(a.id)-opt.verified.get(b.id)||a.id.localeCompare(b.id)).slice(0,24);
  const mixes=[];
  for(let i=0;i<pool3.length;i++)for(let j=i+1;j<pool3.length;j++)for(let k=j+1;k<pool3.length;k++){
   const picked=[pool3[i],pool3[j],pool3[k]];
   if(new Set(picked.map(p=>p.theme)).size<2||picked.every(p=>found.has(p.id))||!separated(picked[0],picked[1],opt.dist)||!separated(picked[0],picked[2],opt.dist)||!separated(picked[1],picked[2],opt.dist))continue;
   mixes.push({key:"mixte",name:"Premières découvertes",radius:4000,picked,maxWalk:opt.progressive?Math.min(2*policy.classic,10000):2*policy.classic,maxOutings:3,progress:picked.filter(p=>found.has(p.id)).length/3});
  }
  mixes.sort((a,b)=>a.picked.reduce((n,p)=>n+opt.verified.get(p.id),0)-b.picked.reduce((n,p)=>n+opt.verified.get(p.id),0)||b.progress-a.progress);
  choices.push(...mixes.slice(0,12));
 }
 return choices;
}
// Exact bounded partition of at most six places into closed walks. Distances are
// supplied by the pedestrian graph, not by geometric approximations.
function walkPlan(ids,cost,maxOutings,maxWalk=MAX_WALK){
 if(![8000,10000,12000,16000,20000,24000].includes(maxWalk))return null;
 if(!Array.isArray(ids)||ids.length<3||ids.length>6||new Set(ids).size!==ids.length||![2,3].includes(maxOutings)||maxOutings===3&&ids.length!==3)return null;
 const n=ids.length,full=(1<<n)-1,loops=Array(full+1).fill(null),d=(a,b)=>{const v=cost(a,b);return Number.isFinite(v)&&v>=0?v:Infinity;};
 function visit(mask,last,meters,order){
  const back=d(last,null),total=meters+back;
  if(mask&&total<=maxWalk&&(!loops[mask]||total<loops[mask].meters))loops[mask]={ids:order.slice(),meters:Math.ceil(total)};
  for(let i=0;i<n;i++)if(!(mask&(1<<i))){
   const step=d(last,ids[i]);if(meters+step<=maxWalk)visit(mask|(1<<i),ids[i],meters+step,[...order,ids[i]]);
  }
 }
 visit(0,null,0,[]);
 const memo=new Map();
 function split(mask,k){
  if(!mask)return [];if(k===0)return null;
  const key=mask+":"+k;if(memo.has(key))return memo.get(key);
  let best=null,score=Infinity,first=mask&-mask;
  for(let sub=mask;sub;sub=(sub-1)&mask){
   if(!(sub&first)||!loops[sub])continue;
   const rest=split(mask^sub,k-1);if(!rest)continue;
   const candidate=[loops[sub],...rest],total=candidate.reduce((sum,r)=>sum+r.meters,0);
   if(total<score){best=candidate;score=total;}
  }
  memo.set(key,best);return best;
 }
 for(let k=1;k<=maxOutings;k++){const result=split(full,k);if(result)return result;}
 return null;
}
function validPlan(walks,ids,maxOutings,maxWalk=MAX_WALK){
 if(!Array.isArray(walks)||!walks.length||walks.length>maxOutings||walks.some(w=>!Array.isArray(w.ids)||!w.ids.length||!Number.isFinite(w.meters)||w.meters<0||w.meters>maxWalk))return false;
 const seen=walks.flatMap(w=>w.ids);return seen.length===ids.length&&new Set(seen).size===ids.length&&ids.every(id=>seen.includes(id));
}
function propose(previous,catalogue,cards,opt){
 const state=Array.isArray(previous)?previous:[],found=new Set((cards||[]).map(c=>c.id)),used=new Set(state.flatMap(a=>a.ids));
 const pool=candidates(catalogue,opt.dist,opt.center,used),active=activeThemes(state,cards,opt.camp),choices=[],selectedIds=new Set();
 for(const choice of options(pool,found,active,opt)){
  if(active.has(choice.key)||choice.key==="mixte"&&active.size>=2||choice.picked.some(p=>selectedIds.has(p.id)))continue;
  const ids=choice.picked.map(p=>p.id),proof=opt.plans?.find(p=>p.key===choice.key&&Array.isArray(p.ids)&&p.ids.length===ids.length&&p.ids.every((id,i)=>id===ids[i])&&p.maxOutings===choice.maxOutings&&(!opt.progressive||p.distancePolicy===opt.distancePolicy));
  const walks=proof?.walks||(typeof opt.routeCost==="function"?walkPlan(ids,opt.routeCost,choice.maxOutings,choice.maxWalk):null);
  if(!validPlan(walks,ids,choice.maxOutings,choice.maxWalk))continue;
  choices.push({...choice,ids,walks});active.add(choice.key);ids.forEach(id=>selectedIds.add(id));
 }
 choices.sort((a,b)=>a.radius-b.radius||b.progress-a.progress||a.key.localeCompare(b.key));
 return [...state,...choices.map(choice=>({id:opt.camp+"|"+choice.key+"|"+choice.ids.join(","),camp:opt.camp,name:choice.name,subtitle:opt.label,ids:choice.ids,places:choice.picked.map(({id,name,kind,image})=>({id,name,kind,...(image?{image}:{})})),radius:choice.radius,walks:choice.walks,...(opt.progressive?{distancePolicy:opt.distancePolicy,maxWalk:choice.maxWalk}:{}),walkPolicy:policyFor(opt.distancePolicy)===POLICIES.horizon?4:policyFor(opt.distancePolicy)===POLICIES.expanded?5:choice.key==='panoramas'?3:2}))];
}
// Replay only the memberships actually proved by each CW5 stage, with its own
// verified distances and walking cap. Never recompute early memberships from
// the union of later stages, and never fall back to unproved geometry.
function proposeProgressive(previous,catalogue,cards,opt){
 let state=Array.isArray(previous)?previous:[],lastPolicy=-1;
 const order=["current","expanded","horizon"],known=new Set([...themes.map(t=>t[0]),"mixte"]);
 for(const stage of Array.isArray(opt.stages)?opt.stages:[]){
  if(stage?.reason||!Array.isArray(stage?.entries)||!Array.isArray(stage?.plans)||!Array.isArray(stage?.themes))continue;
  const rank=order.indexOf(stage.policy),mixed=stage.themes.length===1&&stage.themes[0]==="mixte";
  if(rank<0||(!mixed&&rank<lastPolicy)||!stage.themes.every(k=>known.has(k)))continue;
  if(mixed&&rank!==0)continue;
  if(!mixed)lastPolicy=rank;
  const verified=new Map(stage.entries.filter(row=>Array.isArray(row)&&row.length===2&&typeof row[0]==="string"&&Number.isFinite(row[1])&&row[1]>=0));
  const plans=stage.plans.filter(p=>p&&p.distancePolicy===stage.policy&&stage.themes.includes(p.key)&&Array.isArray(p.ids)&&p.ids.every(id=>verified.has(id)));
  state=propose(state,catalogue,cards,{...opt,routeCost:undefined,verified,plans,distancePolicy:stage.policy,allowedThemes:stage.themes,progressive:true});
 }
 return state;
}
// Reuse existing verified distances. Never infer a pedestrian connection from adjacent cells.
function cachedChecks(pool,cache,now=Date.now()){
 const verified=new Map(),attempted=new Set();
 for(const p of pool||[]){const item=cache?.[p.id];if(!item||item.lat!==p.lat||item.lon!==p.lon||!Number.isFinite(item.at)||item.at>now)continue;
  if(Number.isFinite(item.distance)&&item.distance>=0&&now-item.at<30*864e5)verified.set(p.id,item.distance);
  else if(now-item.at<864e5)attempted.add(p.id);
 }
 return {verified,attempted};
}
// Prefer a viable theme rather than spending all checks on scattered candidates.
function pendingChecks(pool,verified,attempted,limit=6){
 const groups=themes.map(([key])=>pool.filter(p=>p.theme===key)).filter(g=>g.length>=3);
 groups.sort((a,b)=>b.filter(p=>verified.has(p.id)).length-a.filter(p=>verified.has(p.id)).length||a[0].d-b[0].d);
 return groups.flatMap(g=>g.filter(p=>!verified.has(p.id)&&!attempted.has(p.id))).slice(0,limit);
}
// One compact destination album per official commune, independent of the four camp slots.
// Caller supplies only places whose administrative boundary was checked.
function escapadeCandidates(catalogue,dist,center,previous){
 const used=new Set((previous||[]).flatMap(a=>a.ids));
 return candidates(catalogue,dist,center,used).filter(p=>p.d<=5000);
}
function proposeEscapade(previous,pool,cards,opt){
 const state=Array.isArray(previous)?previous:[],code=String(opt.code||"");
 if(!/^(?:[0-9]{5}|2[AB][0-9]{3})$/.test(code)||!opt.label||state.some(a=>a.escapade===code))return state;
 const used=new Set(state.flatMap(a=>a.ids)),found=new Set((cards||[]).map(c=>c.id)),seen=new Set();
 const possible=pool.filter(p=>{
  if(used.has(p.id)||seen.has(p.id)||p.d>5000||opt.attempted.has(p.id)&&!opt.verified.has(p.id))return false;
  seen.add(p.id);return true;
 });
 const ready=possible.filter(p=>Number.isFinite(opt.verified.get(p.id))&&opt.verified.get(p.id)<=5000)
  .sort((a,b)=>opt.verified.get(a.id)-opt.verified.get(b.id)||a.id.localeCompare(b.id));
 const size=ready.length>=6?6:possible.length<6&&ready.length>=3?3:0;
 if(!size||!ready.some(p=>!found.has(p.id)))return state;
 const picked=ready.slice(0,size);
 if(picked.every(p=>found.has(p.id)))picked[size-1]=ready.find(p=>!found.has(p.id));
 const ids=picked.map(p=>p.id);
 return [...state,{id:"escapade:"+code,camp:"escapade:"+code,escapade:code,name:"Escapade à "+opt.label,subtitle:opt.label,ids,places:picked.map(({id,name,kind,image})=>({id,name,kind,...(image?{image}:{})})),radius:5000}];
}
function missingIds(album,cards){
 const owned=new Set((cards||[]).map(c=>c.id));
 return [...new Set(album?.ids||[])].filter(id=>!owned.has(id));
}
function collectionSuggestions(albums,cards,camp){
 return (albums||[]).filter(a=>!a.paused&&(a.camp===camp||a.escapade)).map(a=>({id:a.id,name:a.name,subtitle:a.subtitle,escapade:!!a.escapade,missing:missingIds(a,cards).length,total:a.ids.length}))
  .filter(a=>a.missing>0&&a.missing<=2).sort((a,b)=>Number(a.escapade)-Number(b.escapade)||a.missing-b.missing||String(a.id).localeCompare(String(b.id)));
}
function collectionPlan(album,cards,catalogue){
 const missing=missingIds(album,cards),byId=new Map((catalogue||[]).map(p=>[p.id,p]));
 const points=missing.map(id=>byId.get(id)).filter(valid);
 return {missing,points,available:missing.length>0&&points.length===missing.length};
}
root.CimesAtlasAlbums={reconcileReligiousAlbums,activeThemeCount,activeThemes,options,walkPlan,maxCost,themeCount:themes.length,cachedChecks,propose,proposeProgressive,candidates,valid,pendingChecks,escapadeCandidates,proposeEscapade,missingIds,collectionSuggestions,collectionPlan};
})(typeof window==="object"?window:globalThis);
