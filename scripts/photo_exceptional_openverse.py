"""Small, anonymous Openverse pilot limited to six identified missing places, Flickr only."""
import json,time,urllib.request,urllib.parse,urllib.error,pathlib
spots=[("n5375778209","Pic d'Aret"),("n2204964547","Pic de la Cabaneta"),("n35308286","Canigou"),("n8997084439","Pointe Chevrière"),("n10870208658","Pointe de Bron"),("a247184648","Fort Hoedic")]
out=pathlib.Path("delivery");out.mkdir(exist_ok=True)
results=[]
for i,(id,name) in enumerate(spots):
 q={'q':name,'source':'flickr','license':'by,by-sa,cc0,pdm','page_size':10,'mature':'false'}
 url='https://api.openverse.org/v1/images/?'+urllib.parse.urlencode(q)
 try:
  req=urllib.request.Request(url,headers={'User-Agent':'CIMES bounded photo pilot (https://github.com/AntoineRnd/cimes-donnees)','Accept':'application/json'})
  with urllib.request.urlopen(req,timeout=20) as res:data=json.load(res)
  rows=[{k:r.get(k) for k in ('title','creator','foreign_landing_url','url','license','license_version','license_url','source','width','height')} for r in data['results']]
  results.append({'id':id,'nom':name,'result_count':data.get('result_count'),'candidates':rows,'status':'unverified'})
  print(name,len(rows),flush=True)
 except urllib.error.HTTPError as e:
  results.append({'id':id,'nom':name,'error':str(e),'status':'unavailable'})
  print(name,e,flush=True)
  if e.code in (403,429,503):break
 except Exception as e:
  results.append({'id':id,'nom':name,'error':str(e),'status':'unavailable'})
  print(name,e,flush=True)
  break
 (out/'openverse-flickr.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
 if i<len(spots)-1:time.sleep(13)
(out/'openverse-flickr.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
