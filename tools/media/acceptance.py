"""B3A checks adapted to current-source baseline and portable paths."""
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,urljoin,unquote
import json,html,re,xml.etree.ElementTree as ET
from html.parser import HTMLParser
import subprocess,tempfile
from html_probe import Doc,inspect_image,local
from media_support import fhash,atomic,data
BASE="https://bgzona.win/"

class Gallery(Doc):
 def __init__(self,s):
  self.current=None;self.media={};self.order=[];self.navigation=[];self.navlinks=[];self.numbers=[];self.navtext=[];self.in_pagination=False
  super().__init__(s)
 def handle_starttag(self,t,attrs):
  super().handle_starttag(t,attrs);a=dict(attrs)
  if t=='nav' and 'media-pagination' in a.get('class','').split():self.in_pagination=True;self.navigation.append(a)
  if self.in_pagination:
   if t=='a':self.navlinks.append(a)
   if t in ('a','span') and 'data-page' in a:self.numbers.append((t,a))
  if t=='figure' and a.get('data-media-id'):
   self.current=a['data-media-id'];self.order.append(self.current);self.media[self.current]={'links':[]}
  if self.current and t=='img':self.media[self.current].update(thumb=a.get('src'),image=a)
  if self.current and t=='a':self.media[self.current]['links'].append(a)
 def handle_data(self,s):
  if self.in_pagination:self.navtext.append(s)
 def handle_endtag(self,t):
  if t=='figure':self.current=None
  if t=='nav':self.in_pagination=False

def gallery_pages(out,rows,ck):
 """Native 50-card media pagers only; preserve production's historical aliases."""
 galleries={}
 for col in ('kolaji','poslaniya'):
  ordered=sorted((r for r in rows if r['collection']==col),key=lambda r:r['number'],reverse=True)
  ids=[r['stem'] for r in ordered];count=max(1,(len(ids)+49)//50)
  paths=[f'{col}/index.html']+[f'{col}/page/{n}/index.html' for n in range(2,count+1)]
  found=([f'{col}/index.html'] if (out/col/'index.html').is_file() else [])
  found += [p.relative_to(out).as_posix() for p in (out/col/'page').glob('*/index.html') if p.parent.name!='1']
  ck('gallery-pages:'+col,len(found)==count and set(found)==set(paths),{'expected':paths,'actual':found})
  combined=Gallery('');root_twitter=None
  pager_url=lambda n:BASE+col+('/' if n==1 else f'/page/{n}/')
  for number,rel in enumerate(paths,1):
   if not (out/rel).is_file():continue
   g=Gallery((out/rel).read_text(encoding='utf8'));url=pager_url(number)
   expected=ids[(number-1)*50:number*50]
   ck('gallery-page-order:'+rel,g.order==expected and len(g.order)==len(set(g.order)),{'expected':expected,'actual':g.order})
   ck('gallery-page-canonical:'+rel,g.metadata()['canonical']==[url])
   ck('gallery-page-OG:'+rel,[a.get('content') for a in g.select('meta',property='og:url')]==[url])
   ck('gallery-page-robots:'+rel,[a.get('content') for a in g.select('meta',name='robots')]==['index, follow'])
   twitter=[a for a in g.select('meta') if a.get('name','').startswith('twitter:') and a.get('name')!='twitter:url']
   if root_twitter is None:root_twitter=twitter
   ck('gallery-page-Twitter:'+rel,bool(g.select('meta',name='twitter:card')) and twitter==root_twitter
      and all(a.get('content','').startswith(BASE) for a in g.select('meta',name='twitter:image'))
      and all(a.get('content')==url for a in g.select('meta',name='twitter:url')))
   previous=[pager_url(number-1)] if number>1 else [];following=[pager_url(number+1)] if number<count else []
   ck('gallery-prev-next:'+rel,[a.get('href') for a in g.navlinks if a.get('rel')=='prev']==previous
      and [a.get('href') for a in g.navlinks if a.get('rel')=='next']==following
      and [a.get('href') for a in g.navlinks]==previous+following
      and len(g.navigation)==(1 if count>1 else 0)
      and all(a.get('aria-label')=='Страници на галерията' for a in g.navigation)
      and (not previous or 'Предишна' in ''.join(g.navtext)) and (not following or 'Следваща' in ''.join(g.navtext)))
   ck('gallery-current-page:'+rel,[(t,a.get('data-page'),a.get('aria-current')) for t,a in g.numbers]==([('span',str(number),'page')] if count>1 else []))
   ck('gallery-navigation-targets:'+rel,all(urlsplit(a.get('href','')).netloc==urlsplit(BASE).netloc
      and not urlsplit(a.get('href','')).query and not urlsplit(a.get('href','')).fragment
      and (out/urlsplit(a['href']).path.lstrip('/')/'index.html').is_file() for a in g.navlinks))
   for key,card in g.media.items():
    r=next((r for r in ordered if r['stem']==key),None);ck('gallery-card-known:'+key,r is not None)
    if r is None:continue
    page=BASE+col+'/'+('kolaj-' if col=='kolaji' else 'p-')+f'{r["number"]:05d}/'
    preview=[a for a in card['links'] if 'full-preview' in a.get('class','').split()]
    links=[a for a in card['links'] if 'media-page-link' in a.get('class','').split()]
    ck('gallery-card-page-original:'+key,len(preview)==len(links)==1 and preview[0].get('data-page')==links[0].get('href')==page
       and urljoin(BASE,preview[0].get('href',''))==urljoin(BASE,preview[0].get('data-full',''))==BASE+r['publicPath']+'?h='+r['sha256']
       and (out/urlsplit(page).path.lstrip('/')/'index.html').is_file())
    image=card.get('image',{})
    ck('gallery-card-lazy:'+key,image.get('loading')=='lazy' and str(image.get('width','')).isdigit() and str(image.get('height','')).isdigit())
   combined.order+=g.order;combined.media.update(g.media)
  ck('gallery-complete-order:'+col,combined.order==ids and len(combined.order)==len(set(combined.order)),{'expected':len(ids),'actual':len(combined.order)})
  alias=out/col/'page/1/index.html';expect_alias=(col=='kolaji' or count>1)
  ck('gallery-page-one-contract:'+col,alias.is_file()==expect_alias,{'expected_alias':expect_alias,'exists':alias.is_file()})
  if alias.is_file():
   d=Doc(alias.read_text(encoding='utf8'))
   ck('gallery-page-one-redirect:'+col,d.metadata()['canonical']==[pager_url(1)] and not d.select('meta',name='robots')
      and [a.get('content') for a in d.select('meta',**{'http-equiv':'refresh'})]==['0; url='+pager_url(1)])
  locs=[e.text for e in ET.parse(out/'sitemap.xml').iter() if e.tag.endswith('loc')]
  ck('gallery-sitemap-contract:'+col,locs.count(pager_url(1))==1 and all(pager_url(n) not in locs for n in range(2,count+1)),
     'Native Hugo sitemap retains collection root and individual media; pager URLs are discoverable through prev/next, not synthetic sitemap Pages.')
  galleries[col]=combined
 return galleries


class HomeCards(HTMLParser):
 """Only direct PaperMod article cards inside main, never introduction links."""
 def __init__(self,text):
  super().__init__(convert_charrefs=True);self.stack=[];self.cards=[];self.current=None;self.feed(text)
 def handle_starttag(self,tag,attrs):
  a=dict(attrs);classes=a.get('class','').split()
  if (tag=='article' and self.stack and self.stack[-1][0]=='main'
      and 'main' in self.stack[-1][1].get('class','').split()
      and {'first-entry','post-entry'}.intersection(classes)):
   self.current=[];self.cards.append(self.current)
  if tag=='a' and self.current is not None and 'entry-link' in classes:self.current.append(a.get('href',''))
  if tag not in {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}:self.stack.append((tag,a))
 def handle_endtag(self,tag):
  if tag=='article':self.current=None
  for i in range(len(self.stack)-1,-1,-1):
   if self.stack[i][0]==tag:self.stack=self.stack[:i];break

def homepage_article_cards(buildroot):
 """Ask Hugo for current eligible articles independently of the tested home HTML.

 The existing build receipt supplies the same source and pinned Hugo. The probe
 uses ordinary (media-disabled) content, Hugo publication/cascade/type rules,
 PaperMod's hiddenInHomeList filter and default ordering. Its JSON/layout/cache
 stay outside candidate/public and outside source; nothing enters the artifact.
 """
 command=json.loads((buildroot/'build-receipt.json').read_bytes())['command']
 site=Path(command[command.index('--source')+1]).resolve()
 config=command[command.index('--config')+1].split(',')[0]
 probe=Path(tempfile.mkdtemp(prefix='article-inventory-',dir=buildroot.parent))
 (probe/'layouts').mkdir()
 template='''{{- $pages := where site.RegularPages "Type" "statii" -}}
{{- $pages = where $pages "Params.hiddenInHomeList" "!=" "true" -}}
{{- $records := slice -}}
{{- range $pages -}}{{- $records = $records | append .Permalink -}}{{- end -}}
{{- $records | jsonify -}}
'''
 (probe/'layouts/home.json').write_text(template,encoding='utf8')
 overlay='resourceDir = '+json.dumps((probe/'resources').as_posix())+'\n[outputs]\nhome = ["JSON"]\n[params.media]\nenabled = false\n'
 for source in (probe/'layouts',site/'layouts'):
  overlay+='[[module.mounts]]\nsource = '+json.dumps(source.as_posix())+'\ntarget = "layouts"\n'
 (probe/'config.toml').write_text(overlay,encoding='utf8')
 cmd=[command[0],'--source',str(site),'--config',config+','+str(probe/'config.toml'),
      '--destination',str(probe/'public'),'--cacheDir',str(probe/'cache'),
      '--baseURL',BASE,'--environment','production','--noBuildLock']
 q=subprocess.run(cmd,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=120)
 (probe/'hugo.log').write_text(json.dumps(cmd)+'\n'+q.stdout+q.stderr,encoding='utf8')
 if q.returncode:return False,{'error':'article inventory Hugo failed','log':str(probe/'hugo.log')}
 eligible=json.loads((probe/'public/index.json').read_bytes())
 cards=HomeCards((buildroot/'public/index.html').read_text(encoding='utf8')).cards
 urls=[card[0] for card in cards if len(card)==1];expected=eligible[:10]
 valid=isinstance(eligible,list) and len(eligible)>0 and len(eligible)==len(set(eligible))
 valid=valid and len(cards)==min(10,len(eligible)) and len(urls)==len(cards) and len(urls)==len(set(urls)) and urls==expected
 bad=[];out=(buildroot/'public').resolve()
 for url in urls:
  u=urlsplit(url);target=(out/u.path.lstrip('/')/'index.html').resolve()
  if (u.scheme!='https' or u.netloc!=urlsplit(BASE).netloc or not u.path.startswith('/statii/')
      or u.query or u.fragment or not target.is_relative_to(out) or not target.is_file()):bad.append(url);continue
  doc=Doc(target.read_text(encoding='utf8'))
  if (doc.metadata()['canonical']!=[url] or not any('post-single' in a.get('class','').split() for a in doc.select('article'))):bad.append(url)
 return bool(valid and not bad),{'eligible':len(eligible),'expected':len(expected),'actual':len(cards),
        'expected_urls':expected,'actual_urls':urls,'invalid_targets':bad,'inventory':str(probe/'public/index.json')}

def current_only_public(out,manifest,states):
 """Check the final tree, including files contributed by static mounts."""
 expected={r['publicPath'] for r in manifest['items'] if r['collection']!='videa'}
 actual={p.relative_to(out).as_posix() for col in ('kolaji','poslaniya')
         for p in (out/col/'full').rglob('*') if p.is_file()}
 hidden={key for key,state in states.items() if state!='published'}
 prefixes={'p':'kolaji/kolaj-', 'm':'poslaniya/p-', 'v':'videa/v-'}
 hidden_pages={prefixes[key[7]]+key[-5:]+'/' for key in hidden}
 bad_pages=sorted(rel for rel in hidden_pages if (out/rel).exists())
 stale=[]
 for p in out.rglob('*'):
  if not p.is_file() or p.suffix not in ('.html','.xml','.json','.txt'):continue
  text=html.unescape(p.read_text(encoding='utf8'))
  refs=re.findall(r'(?<!bgz-media)/(?:kolaji|poslaniya)/full/[^\s"<>?&#\\\\]+',text)
  if any(ref.lstrip('/') not in expected for ref in refs) or any('/'+rel in text for rel in hidden_pages) or any(key in text for key in hidden):
   stale.append(p.relative_to(out).as_posix())
 detail={'unexpected_originals':sorted(actual-expected),'missing_originals':sorted(expected-actual),
         'archived_pages':bad_pages,'stale_references':sorted(stale)}
 return not any(detail.values()),detail

def validate(buildroot,baseline_output,report):
 manifest=json.loads((buildroot/'validated-manifest.json').read_bytes())
 receipt=json.loads((buildroot/'build-receipt.json').read_bytes())
 states=receipt['states']
 command=receipt['command']
 site=Path(command[command.index('--source')+1])
 out=buildroot/'public';rows=manifest['items'];result=[];pages={}
 def ck(label,ok,detail=None):result.append({'test':label,'status':'PASS' if ok else 'FAIL','detail':detail})
 current_ok,current_detail=current_only_public(out,manifest,states)
 ck('current-only-public-file-set-and-archive-hiding',current_ok,current_detail)
 home_ok,home_detail=homepage_article_cards(buildroot)
 ck('homepage-article-cards',home_ok,home_detail)
 galleries=gallery_pages(out,rows,ck)
 locs=[x.text for x in ET.parse(out/'sitemap.xml').iter() if x.tag.endswith('loc')]
 slides=[urljoin(BASE,u) for u in json.loads((out/'media/slideshow.json').read_text(encoding='utf8'))['images']]
 expected_slides=[]
 for r in rows:
  key=r['stem'];col=r['collection'];prefix={'kolaji':'kolaj-','poslaniya':'p-','videa':'v-'}[col]
  url=f'{col}/{prefix}{r["number"]:05d}/';expected=BASE+url
  path=out/url/'index.html';ck('page:'+key,path.exists())
  if not path.exists():continue
  text=path.read_text(encoding='utf8');d=Doc(text);ck('canonical:'+key,d.metadata()['canonical']==[expected])
  art=d.select('article',**{'data-media-id':key});ck('identity-revision:'+key,len(art)==1 and art[0].get('data-revision')==str(r['revision']))
  if col=='videa':
   ogs=d.select('meta',property='og:image')
   og=ogs[0]['content'] if len(ogs)==1 else ''
   poster_source=site/'static'/'images/og-default.jpg' if r['ogPublicPath']=='images/og-default.jpg' else buildroot/'media'/r['og']
   ck('video-local-OG:'+key,og==BASE+r['ogPublicPath']
      and (out/r['ogPublicPath']).is_file()
      and fhash(out/r['ogPublicPath'])==fhash(poster_source))
   anchors={a.get('href') for a in d.select('a')}
   ck('video-links:'+key,set(r['links'].values())<=anchors)
   buttons={a['data-video-embed'] for a in d.select('button') if 'data-video-embed' in a}
   ck('video-load-on-demand:'+key,buttons==set(r['frames'].values()) and not d.select('iframe'))
   titles=d.select('meta',property='og:title');descriptions=d.select('meta',property='og:description')
   txt=(buildroot/'media'/r['txt']).read_text('utf8')
   ck('video-OG-text:'+key,[tag['content'] for tag in titles]==[r['title']]
      and [tag['content'] for tag in descriptions]==([txt] if txt else []))
   ck('sitemap:'+key,locs.count(expected)==1)
   pages[key]={'url':expected,'og':og,'description':txt,'revision':r['revision'],'slideshow':False}
   continue
  full=d.select('a',id='open-original')[0]['href'];fp=local(out,full)
  ck('exact-original-reference:'+key,urlsplit(full).path=='/'+r['publicPath'] and parse_qs(urlsplit(full).query).get('h')==[r['sha256']])
  ck('original-SHA256:'+key,fp.is_file() and fhash(fp)==r['sha256'])
  source=buildroot/'media'/r['source'];sp=inspect_image(source);op=inspect_image(fp)
  ck('format-animation:'+key,all(sp[k]==op[k] for k in ('format','frames','durations_ms','loop','frame_pixel_hashes')))
  tu=galleries[col].media.get(key,{}).get('thumb');ck('thumbnail-present:'+key,bool(tu))
  tp=inspect_image(local(out,tu));w,h=sp['size'];tw,th=tp['size'];scale=min(1,800/w,800/h)
  ck('thumbnail-fit-no-crop-upscale:'+key,tw<=800 and th<=800 and tw<=w and th<=h and abs(tw-w*scale)<=1 and abs(th-h*scale)<=1)
  ck('thumbnail-separate-static:'+key,local(out,tu)!=fp and tp['frames']==1 and tp['format']==('PNG' if r['alpha'] else 'JPEG'))
  if r['alpha']:ck('thumbnail-alpha:'+key,tp['alpha_range'][0]<255)
  og=d.select('meta',property='og:image');twitter=d.select('meta',name='twitter:image')
  ck('OG-Twitter:'+key,len(og)==1 and len(twitter)==1 and og[0]['content']==twitter[0]['content'])
  ogurl=og[0]['content'];ogp=local(out,ogurl);ogprops=inspect_image(ogp)
  ck('OG-local-absolute:'+key,ogurl.startswith(BASE) and ogp.is_file())
  if r.get('og'):ck('own-OG-exact-path-bytes:'+key,urlsplit(ogurl).path=='/'+r['ogPublicPath'] and fhash(ogp)==fhash(buildroot/'media'/r['og']))
  elif r['ext'] in ('.gif','.webp'):ck('static-fallback:'+key,ogprops['format']=='JPEG' and ogprops['frames']==1)
  else:ck('original-OG:'+key,fhash(ogp)==r['sha256'])
  desc=(buildroot/'media'/r['txt']).read_text(encoding='utf8').strip() or (('Колаж' if r['collection']=='kolaji' else 'Послание')+f' {r["number"]:05d}')
  ck('TXT-render:'+key,html.escape(desc,quote=False).replace('\r\n','\n') in text.replace('\r\n','\n'))
  ck('social-description:'+key,all(d.select('meta',**{attr:tag})[0]['content']==desc for attr,tag in [('property','og:description'),('name','twitter:description')]))
  ck('share-copy-page-url:'+key,parse_qs(urlsplit(d.select('a',id='facebook-share')[0]['href']).query).get('u')==[expected] and d.select('button',id='copy-link')[0]['data-url']==expected)
  ck('sitemap:'+key,locs.count(expected)==1)
  if col=='kolaji' and r['slideshow']:expected_slides.append(full)
  ck('slideshow-membership:'+key,(full in slides)==(col=='kolaji' and r['slideshow']))
  pages[key]={'url':expected,'full':full,'thumbnail':tu,'og':ogurl,'description':desc,'revision':r['revision'],'original':op,'thumb_properties':tp,'og_properties':ogprops,'slideshow':r['slideshow']}
 for col,g in galleries.items():ck('gallery:'+col,set(g.media)=={r['stem'] for r in rows if r['collection']==col})
 ck('slideshow-exact-set',len(slides)==len(expected_slides) and set(slides)==set(expected_slides))
 actual_pages={a['data-media-id'] for p in out.rglob('*.html') for a in Doc(p.read_text(encoding='utf8')).select('article') if a.get('data-media-id')}
 ck('exact-individual-page-set',actual_pages=={r['stem'] for r in rows})
 bad=[]
 redirects=[]
 for p in out.rglob('*.html'):
  doc=Doc(p.read_text(encoding='utf8'));rr=doc.select('meta',name='robots')
  refresh=doc.select('meta',**{'http-equiv':'refresh'});rel=p.relative_to(out)
  if refresh:
   # Preserve production's existing Hugo redirect contract, never DEV noindex.
   previous=baseline_output/rel;canonical=doc.metadata()['canonical']
   native_media_alias=any(rel.as_posix()==col+'/page/1/index.html' and (col=='videa' or sum(r['collection']==col for r in rows)>50)
                          and canonical==[BASE+col+'/'] and not rr for col in ('kolaji','poslaniya','videa'))
   valid=((previous.is_file() and doc.metadata()==Doc(previous.read_text(encoding='utf8')).metadata() or native_media_alias)
          and len(refresh)==1 and len(canonical)==1 and canonical[0].startswith(BASE)
          and refresh[0].get('content')=='0; url='+canonical[0])
   if valid:
    target=(out/unquote(urlsplit(canonical[0]).path).lstrip('/')/'index.html').resolve()
    valid=target.is_relative_to(out.resolve()) and target.is_file()
   if valid:redirects.append(rel.as_posix())
   else:bad.append(rel.as_posix())
  elif len(rr)!=1 or rr[0].get('content')!='index, follow':bad.append(rel.as_posix())
 ck('production-indexability-and-redirects',not bad,{'invalid':bad,'preserved_redirects':len(redirects)})
 baseline={p.relative_to(baseline_output).as_posix():Doc(p.read_text(encoding='utf8')).metadata() for p in (baseline_output/'statii').rglob('*.html')};regress=[]
 for rel,metadata in baseline.items():
  other=out/rel
  if not other.is_file() or metadata!=Doc(other.read_text(encoding='utf8')).metadata():regress.append(rel)
 ck('article-canonical-OG-Twitter-robots-unchanged',not regress,{'count':len(baseline),'changed':regress})
 menu=(out/'index.html').read_text(encoding='utf8');positions=[menu.find('href="'+BASE+c+'/"') for c in ('videa','poslaniya','kolaji')]
 ck('menu-order',min(positions)>=0 and positions==sorted(positions),positions)
 forbidden={'incoming','replace','library','registry','automation-state','objects','.git','.github'}
 ck('no-private-files',not any(forbidden.intersection(p.relative_to(out).parts) for p in out.rglob('*')))
 ck('no-v2',not (out/'v2').exists())
 images=[]
 for p in baseline_output.rglob('*'):
  if p.is_file() and 'statii' in p.relative_to(baseline_output).parts and p.suffix.lower() in ('.jpg','.jpeg','.png','.gif','.webp'):
   rel=p.relative_to(baseline_output);images.append(rel.as_posix())
   ck('article-local-image:'+rel.as_posix(),(out/rel).is_file() and fhash(p)==fhash(out/rel))
 ck('404-metadata-unchanged',Doc((out/'404.html').read_text(encoding='utf8')).metadata()==Doc((baseline_output/'404.html').read_text(encoding='utf8')).metadata())
 ck('no-input-bundle-or-manifest-leak',not any(p.name in {'expected-files.json','provenance.json','input-lock.json','site-seal.json','delivery-receipt.json'} or p.suffix.lower()=='.zip' for p in out.rglob('*') if p.is_file()))
 value={'status':'PASS' if all(c['status']=='PASS' for c in result) else 'FAIL','checks':result,'pages':pages,'slideshow':slides,'published':len(rows),'states':states}
 atomic(report,data(value))
 if value['status']!='PASS':raise AssertionError([c for c in result if c['status']=='FAIL'])
 return value
