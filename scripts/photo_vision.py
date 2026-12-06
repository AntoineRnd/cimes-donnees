"""Experimental CLIP classification of public Commons thumbnails; never publishes."""
import argparse, collections, io, json, pathlib, time, urllib.request, urllib.parse
from PIL import Image
import torch
from transformers import CLIPModel, CLIPProcessor

p=argparse.ArgumentParser()
p.add_argument('--input',default='photo-audit.json')
p.add_argument('--limit',type=int,default=200)
a=p.parse_args()
data=json.loads(pathlib.Path(a.input).read_text())
model_id='openai/clip-vit-base-patch32'
torch.set_num_threads(2)
model=CLIPModel.from_pretrained(model_id).eval()
processor=CLIPProcessor.from_pretrained(model_id)
types={'sommet':'mountain summit or mountain landscape','col':'mountain pass in a landscape','belvedere':'scenic viewpoint or panoramic landscape','parc':'public park with lawns trees and paths','jardin':'public garden with plants and paths','lac':'lake or pond in a landscape','cascade':'waterfall','grotte':'natural cave entrance','fort':'historic fortress or fortifications','chateau':'historic castle or manor building','eglise':'church exterior','chapelle':'chapel exterior','musee':'museum building exterior','pont':'bridge spanning a river or road','place':'public square','fontaine':'public fountain','monument':'outdoor monument or memorial','statue':'outdoor statue or sculpture','tour':'historic tower','ruines':'historic ruins','lavoir':'historic public washhouse','moulin':'historic mill','source':'natural spring','arbre':'notable tree in a landscape','colline':'hill in a landscape'}
families={'cime':'mountain landscape or scenic viewpoint','nature':'natural landscape or public park','patrimoine':'historic landmark or building exterior','curiosite':'outdoor local landmark'}
negative=['a close-up of street furniture, bench, sign, book exchange box or playground equipment','a concert, sporting event, crowd or festival','a portrait of a person or selfie','a painting, drawing, map, logo or coat of arms','construction works, demolition or scaffolding','a close-up of a small object or plaque','an indoor room or interior unrelated to the exterior landmark','an unrelated street or parking lot']
cache={}
ALLOWED_HOSTS={'upload.wikimedia.org','thumb.wikimedia.org'}
def allowed_url(url):
    u=urllib.parse.urlparse(url)
    return u.scheme=='https' and u.hostname in ALLOWED_HOSTS and not u.username and not u.password and u.port in (None,443)
class CommonsRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed_url(newurl):raise ValueError('redirect outside Commons')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
opener=urllib.request.build_opener(CommonsRedirect())
def load(url):
    if url in cache:return cache[url]
    u=urllib.parse.urlparse(url)
    if not allowed_url(url):raise ValueError('not Commons')
    time.sleep(.35)
    req=urllib.request.Request(url,headers={'User-Agent':'CimesPhotoAudit/1.0 (contact@novsite.fr)'})
    with opener.open(req,timeout=20) as r:
        if not allowed_url(r.geturl()):raise ValueError('redirect')
        raw=r.read(3_000_001)
    if len(raw)>3_000_000:raise ValueError('thumbnail too large')
    im=Image.open(io.BytesIO(raw)).convert('RGB')
    if len(cache)>=64:cache.pop(next(iter(cache)))
    cache[url]=im
    return im

# Stratify by existing/new and textual quality; deterministic round-robin.
groups=collections.defaultdict(list)
for row in data['results']:
    for c in row['candidates']:
        if not c.get('thumb'):continue
        groups[(bool('existing' in c.get('sources',[])),c.get('quality','weak'))].append((row,c))
sample=[]
while len(sample)<a.limit and any(groups.values()):
    for key in sorted(groups):
        if groups[key] and len(sample)<a.limit:sample.append(groups[key].pop(0))
out=[]
for row,c in sample:
    result={'id':row['id'],'name':row['name'],'type':row['type'],'file':c.get('file'),'page':c.get('page'),'thumb':c['thumb'],'text_quality':c.get('quality'),'sources':c.get('sources',[])}
    try:
        im=load(c['thumb'])
        target=types.get(row['type'],families.get(row.get('family'),'outdoor landmark'))
        labels=['a photograph of '+target]+negative
        inputs=processor(text=labels,images=im,return_tensors='pt',padding=True)
        with torch.inference_mode():
            logits=model(**inputs).logits_per_image[0]
        scores=logits.softmax(dim=0).tolist()
        best=max(range(len(scores)),key=scores.__getitem__)
        margin=float(logits[0]-max(logits[1:]))
        result.update(target=target,score=round(scores[0],4),margin=round(margin,3),best_label=labels[best],visual='compatible' if best==0 and margin>=1 else 'uncertain' if best==0 or margin>=-1 else 'suspect')
    except Exception as e:result.update(visual='error',error=str(e)[:200])
    out.append(result)
    if len(out)%20==0:print('Processed',len(out),flush=True)
report={'model':model_id,'sample_size':len(out),'visual_counts':dict(collections.Counter(r['visual'] for r in out)),'automatically_approved':0,'results':out}
pathlib.Path('photo-vision.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
import html
def esc(s):return html.escape(str(s or ''),quote=True)
parts=['<!doctype html><meta charset="utf-8"><title>CIMES vision test</title><style>body{font:16px system-ui;background:#f8f3ea;color:#173d30}.grid{display:flex;flex-wrap:wrap;gap:12px}article{width:250px;background:white;padding:12px}img{width:250px;height:160px;object-fit:contain}small{display:block;overflow-wrap:anywhere}</style><h1>Test visuel CIMES — aucune validation automatique</h1><div class="grid">']
for r in out:
    parts.append('<article><a href="'+esc(r['page'])+'"><img loading="lazy" src="'+esc(r['thumb'])+'"></a><b>'+esc(r['name'])+'</b><small>'+esc(r['file'])+'</small><small>'+esc(r['text_quality'])+' / '+esc(r['visual'])+' / '+esc(r.get('margin'))+'</small><small>'+esc(r.get('best_label'))+'</small></article>')
pathlib.Path('photo-vision.html').write_text(''.join(parts)+'</div>',encoding='utf-8')
print({k:v for k,v in report.items() if k!='results'})

if not any(r['visual']!='error' for r in out):raise SystemExit('No successful image analysis')
