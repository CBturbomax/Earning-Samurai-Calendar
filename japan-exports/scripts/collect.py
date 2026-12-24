"""Japan MOF official e-Stat monthly exports; no API key or third-party estimates."""
import calendar,csv,datetime as dt,gzip,hashlib,html,io,json,re,sys,time,urllib.request
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parents[1]
BASE='https://www.e-stat.go.jp/stat-search/files?page=1&layout=datalist&toukei=00350300&tstat=000001013141&cycle=1&metadata=1&data=1&tclass3val=0'
ITEMS=[
 ('memory','메모리 반도체','반도체·전자',['854232'],'메모리 IC 전체. NAND·DRAM 등을 포함하며 특정 기업 매출과 다릅니다.'),
 ('cards','놀이용 카드','소비재',['950440'],'트레이딩 카드와 트럼프 등 포함. 포켓몬 카드만의 수출액은 아닙니다.'),
 ('semiequip','반도체 제조장비','반도체·전자',['848620'],'반도체 디바이스·집적회로 제조용 장비.'),
 ('wafer','반도체용 도핑 소재','반도체·전자',['381800'],'도핑한 원소·화합물. 실리콘 웨이퍼만의 통계는 아닙니다.'),
 ('mlcc','적층 세라믹 커패시터','반도체·전자',['853224'],'다층 세라믹 유전체의 고정식 커패시터.'),
 ('pcb','인쇄회로 기판','반도체·전자',['853400'],'인쇄회로 전체. ABF 기판만을 분리한 수치가 아닙니다.'),
 ('logic','프로세서·컨트롤러','반도체·전자',['854231'],'프로세서·컨트롤러 IC.'),
 ('watches','손목시계 등','소비재',['9101','9102'],'손목시계·회중시계 등. 일본에서 수출된 금액으로 해외 현지생산은 제외.'),
 ('beauty','화장품','소비재',['3304'],'메이크업·스킨케어·선케어·매니큐어 등의 제품.'),
 ('games','게임기·관련 제품','소비재',['950450'],'게임기와 해당 분류 부속품. 특정 플랫폼만의 수치는 아닙니다.'),
 ('robots','산업용 로봇','산업재',['847950'],'별도로 분류되지 않은 산업용 로봇.'),
 ('bearings','베어링','산업재',['8482'],'볼·롤러 베어링과 해당 부품. 혼합 수량 단위는 단가를 표시하지 않습니다.'),
 ('optics','광학 렌즈 등','산업재',['9002'],'장착된 렌즈·프리즘·거울 등 광학 요소.'),
 ('auto','승용차','산업재',['8703'],'주로 사람 수송용 승용차 등. 엔진·전기차를 포함합니다.'),
 ('auto_parts','자동차 부품','산업재',['8708'],'자동차용 부분품·부속품.'),
 ('sake','사케','소비재',['220600200'],'청주(Sake), 일본 수출통계 9자리 코드 기준.'),
 ('chocolate', '초콜릿·코코아 조제품', '소비재', ['1806'], '초콜릿 및 코코아를 함유한 식품 조제품.'),
 ('bakery', '비스킷·베이커리', '소비재', ['1905'], '빵·비스킷·케이크 등 베이커리 제품.'),
 ('sauces', '소스·조미료', '소비재', ['2103'], '소스·혼합 조미료·겨자 등의 제품.'),
 ('whisky', '위스키', '소비재', ['220830'], '위스키 수출 전체. 특정 브랜드 매출과 다릅니다.'),
 ('beer', '맥주', '소비재', ['2203'], '맥아로 만든 맥주.'),
 ('haircare', '샴푸·헤어케어', '소비재', ['3305'], '샴푸·헤어스프레이 등 모발용 제품.'),
 ('oralcare', '치약·구강관리', '소비재', ['3306'], '치약·치실 등 구강·치과 위생용 제품.'),
 ('soap', '비누·피부세정제', '소비재', ['3401'], '비누와 이 분류에 해당하는 피부세정 제품.'),
 ('pens', '펜·필기구', '소비재', ['9608'], '볼펜·사인펜·만년필 등과 해당 부품.'),
 ('toys', '완구·모형', '소비재', ['9503'], '인형·조립모형·퍼즐 등 완구. 카드·게임기와 별도 분류.'),
 ('fishing', '낚시용품', '소비재', ['9507'], '낚싯대·낚싯바늘·릴 등과 기타 해당 수렵용구.'),
 ('instruments', '전자악기', '소비재', ['9207'], '전자 키보드·기타 등 전기적으로 소리를 내거나 증폭하는 악기.'),
 ('diesel', '디젤 엔진', '산업재', ['8408'], '압축점화식 피스톤 내연기관. 차량·선박·산업용 포함.'),
 ('pumps', '액체 펌프', '산업재', ['8413'], '액체 펌프·액체 엘리베이터 및 해당 부품.'),
 ('compressors', '압축기·팬·진공펌프', '산업재', ['8414'], '기체 압축기·진공펌프·팬 등과 해당 부품.'),
 ('aircon', '에어컨', '산업재', ['8415'], '공기조절기와 해당 부품. 가정·상업·차량용 포함.'),
 ('excavators', '굴착기', '산업재', ['842952'], '상부 구조가 360도 회전하는 자주식 굴착기 등.'),
 ('machine_tools', '금속 가공 공작기계', '산업재', ['8456', '8457', '8458', '8459', '8460', '8461'], '절삭·연삭·방전 등 공작기계. 프레스·단조기와 부품은 제외.'),
 ('batteries', '축전지', '산업재', ['8507'], '리튬이온·납축전지 등과 해당 부품. 단위가 혼합되면 단가 미표시.'),
 ('motors', '전동기·발전기', '산업재', ['8501'], '전동기와 발전기. 발전세트는 제외.'),
 ('transformers', '변압기·전력변환기', '산업재', ['8504'], '변압기·정지형 변환기·인덕터 및 해당 부품.'),
 ('switchgear', '스위치·커넥터', '산업재', ['8536'], '1,000V 이하 회로의 개폐·보호·접속용 전기기기.'),
 ('trucks', '화물차', '산업재', ['8704'], '화물 수송용 자동차.'),
 ('motorcycles', '모터사이클', '산업재', ['8711'], '모터사이클·모페드 등과 보조모터 부착 사이클.'),
 ('medical', '의료기기', '산업재', ['9018'], '의료·외과·치과·수의용 기기. 영상진단장비 등 다른 HS는 제외.'),
 ('measurement', '측정·검사기기', '산업재', ['9031'], '다른 호에 분류되지 않은 측정·검사기기 및 해당 부품.'),
 ('semi_testers','반도체·웨이퍼 검사장비','반도체·전자',['903082'],'반도체 웨이퍼·디바이스 측정·검사용 기기. AI용 테스터만의 통계는 아닙니다.'),
 ('fiber','광섬유·광섬유 다발','산업재',['900110'],'HS 900110의 광섬유·다발. 개별 피복 광섬유 케이블(854470)은 별도.'),
 ('fiber_cable','개별 피복 광섬유 케이블','산업재',['854470'],'개별 피복 광섬유로 만든 케이블. 데이터센터 전용을 분리할 수 없습니다.'),
 ('camera_lenses','카메라·프로젝터용 대물렌즈','소비재',['900211'],'사진기·영사기·사진 확대기·축소기용 대물렌즈. 카메라용만의 통계는 아닙니다.'),
 ('contact_lenses','콘택트렌즈','소비재',['900130'],'콘택트렌즈 제품군. 브랜드·일회용·다회용을 분리하지 않습니다.'),
 ('fishing_reels','낚시 릴','소비재',['950730'],'낚시 릴 완제품. 브랜드와 해외 현지생산은 구분해 해석해야 합니다.'),
 ('mechanical_watches','기계식 손목시계','소비재',['910121','910129','910221','910229'],'전기식이 아닌 손목시계. 자동·수동 및 귀금속제 케이스를 포함합니다.'),
]
MONTHS=list(calendar.month_abbr)[1:]
PREFIXES=tuple(p for item in ITEMS for p in item[3])
CATALOG_SIGNATURE=hashlib.sha256(json.dumps([(i[0],i[3]) for i in ITEMS]).encode()).hexdigest()
SECTIONS=('28-38','84-85','86-89','90-92','94-96','16-24')
# 재무성 국가 코드. 2026-12-24 에 45곳을 더했다 — 공식 品別国別表의 「코드_나라이름」을 승용차·화물차 금액과 하나씩 맞춰 확인한 것만 넣었다
# (전에는 화물차 수출의 45%가 이름 없는 나라였다). 확인하지 못한 나라는 화면에서 「그 밖」이다. 이름을 짐작해 넣지 말 것.
COUNTRIES={'103':'한국','105':'중국','106':'대만','107':'몽골','108':'홍콩','110':'베트남','111':'태국','112':'싱가포르','113':'말레이시아','117':'필리핀','118':'인도네시아','120':'캄보디아','123':'인도','124':'파키스탄','125':'스리랑카','127':'방글라데시','129':'마카오','134':'이라크','137':'사우디아라비아','138':'쿠웨이트','140':'카타르','141':'오만','143':'이스라엘','144':'요르단','147':'아랍에미리트','153':'카자흐스탄','157':'조지아',
 '202':'노르웨이','203':'스웨덴','204':'덴마크','205':'영국','206':'아일랜드','207':'네덜란드','208':'벨기에','209':'룩셈부르크','210':'프랑스','213':'독일','215':'스위스','217':'포르투갈','218':'스페인','220':'이탈리아','223':'폴란드','224':'러시아','225':'오스트리아','227':'헝가리','230':'그리스','231':'루마니아','233':'키프로스','234':'튀르키예','238':'우크라이나','245':'체코',
 '302':'캐나다','304':'미국','305':'멕시코','306':'과테말라','312':'파나마','324':'푸에르토리코','401':'콜롬비아','407':'페루','409':'칠레','410':'브라질','413':'아르헨티나','501':'모로코','506':'이집트','524':'나이지리아','541':'케냐','543':'탄자니아','551':'남아프리카공화국','601':'호주','606':'뉴질랜드'}
def fetch(url):
 for attempt in range(3):
  try:
   req=urllib.request.Request(url,headers={'User-Agent':'JapanExportTracker/1.0 (official statistics research)'})
   with urllib.request.urlopen(req,timeout=75) as r: return r.read()
  except Exception:
   if attempt==2: raise
   time.sleep(2+attempt*3)
def listing(year=None,month=None,country=False):
 a,b=('000001013180','000001013181') if country else ('000001013183','000001013184')
 url=BASE+f'&tclass1={a}&tclass2={b}'
 if year: url+=f'&year={year}0'
 if month: url+='&month='+['110103','120406','230709','241012'][(month-1)//3]+f'{month:02}'
 return url,fetch(url).decode('utf-8')
def links_in(text):
 out=[]
 for block in re.findall(r'<article\b.*?</article>',text,re.S):
  ids=re.findall(r'file-download\?statInfId=(\d+)&(?:amp;)?fileKind=1',block)
  if not ids: continue
  label=re.sub(r'\s+',' ',re.sub('<[^>]+>',' ',html.unescape(block))).strip()
  dates=re.findall(r'\b\d{4}-\d{2}-\d{2}\b',label)
  out.append({'id':ids[0],'label':label,'published':dates[-1] if dates else None,'url':f'https://www.e-stat.go.jp/stat-search/file-download?statInfId={ids[0]}&fileKind=1'})
 return out
def parse_csv(text,year,through_month):
 reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
 if not reader.fieldnames or not {'HS','Year','Exp or Imp','Value-Jan'}.issubset(reader.fieldnames): raise ValueError('Invalid official CSV header')
 rows=[]; seen=set()
 for row in reader:
  if row['Exp or Imp']!='1' or int(row['Year'])!=year: raise ValueError('Wrong trade direction or year')
  hs=row['HS'].strip("' ")
  if re.fullmatch(r'\d{2}X{6}[A-Z]',hs): continue  # Official chapter-level confidential aggregate, not a specific HS
  if not re.fullmatch(r'\d{9}',hs): raise ValueError(f'Invalid HS: {hs}')
  country=row.get('Country','WORLD').strip()
  key=(hs,country)
  if key in seen: raise ValueError('Duplicate source row')
  seen.add(key)
  if not hs.startswith(PREFIXES): continue
  unit1=row.get('Unit1','').strip(); unit2=row.get('Unit2','').strip()
  unit=unit1 or unit2
  qcol='Quantity1-' if unit1 else 'Quantity2-'
  # Published months only: official future month columns contain zeros.
  for m in range(1,through_month+1):
   field='Value-'+MONTHS[m-1]; value=row[field].strip()
   if not value or not value.isdigit(): raise ValueError('Missing/invalid published value')
   q=row[qcol+MONTHS[m-1]].strip()
   rows.append(dict(hs=hs,country=country,month=f'{year}-{m:02}',value=int(value),quantity=int(q) if q.isdigit() and unit else None,unit=unit or None))
 return rows

def aggregate(records,prefixes):
 out={}
 for r in records:
  if not any(r['hs'].startswith(p) for p in prefixes):continue
  a=out.setdefault(r['country'],{}).setdefault(r['month'],dict(value=0,quantity=0,unit=r['unit']))
  a['value']+=r['value']
  if a['unit']!=r['unit'] or r['quantity'] is None or a['quantity'] is None:
   a['quantity']=None; a['unit']=None
  else:a['quantity']+=r['quantity']
 return out

def read_source(meta,year,month):
 path=ROOT/'raw'/f"{meta['id']}.csv";path.parent.mkdir(exist_ok=True)
 blob=fetch(meta['url'])  # Revalidate even when the publisher revises the same statInfId
 text=blob.decode('utf-8-sig')
 records=parse_csv(text,year,month)
 path.write_bytes(blob)
 return records,{**meta,'sha256':hashlib.sha256(blob).hexdigest(),'bytes':len(blob)}

def collect_year(args):
 year,month=args
 print(f'Collect {year}-{month:02}',flush=True)
 _,page=listing(year,month); meta=links_in(page)
 if len(meta)!=1: raise ValueError(f'{year}: expected one national CSV, got {len(meta)}')
 national,nsource=read_source(meta[0],year,month)
 _,page=listing(year,month,True)
 cmeta=[x for x in links_in(page) if any(s+'類' in x['label'] for s in SECTIONS)]
 if len(cmeta)!=len(SECTIONS): raise ValueError(f'{year}: incomplete country source sections ({len(cmeta)})')
 source=[nsource]; countries=[]
 for records,s in ThreadPoolExecutor(max_workers=3).map(lambda m:read_source(m,year,month),cmeta):
  countries.extend(records);source.append(s)
 result={}
 for item_id,name,group,prefixes,note in ITEMS:
  a=aggregate(national,prefixes);a.update(aggregate(countries,prefixes))
  # Reconcile independently sourced country totals against national total.
  for ym,n in a.get('WORLD',{}).items():
   total=sum(v.get(ym,{}).get('value',0) for c,v in a.items() if c!='WORLD')
   if total!=n['value']:raise ValueError(f'National/country mismatch {year} {item_id} {ym}: {n["value"]}!={total}')
  result[item_id]=a
 snapshot=dict(catalogSignature=CATALOG_SIGNATURE,year=year,throughMonth=month,sources=source,series=result)
 print(f'Validated {year}: {len(national)} national + {len(countries)} country observations',flush=True)
 return snapshot

def validate_history(world,latest):
 y,m=map(int,latest.split('-'));end=y*12+m-1
 required={f'{i//12}-{i%12+1:02}' for i in range(end-71,end+1)}
 missing=required-set(world)
 if missing:raise ValueError(f'Missing published history: {sorted(missing)}')

def same_data(path,doc):
 """확인 시각만 다르면 같은 자료다 — 그때는 다시 쓰지 않는다(2MB 파일이 30분마다 커밋으로 쌓였다).
 확인 시각은 status.json 에 있다. 파일이 없거나 깨졌으면 새로 쓴다."""
 try:old=json.loads(gzip.decompress(path.read_bytes()))
 except Exception:return False
 return {k:v for k,v in old.items() if k!='checkedAt'}=={k:v for k,v in doc.items() if k!='checkedAt'}

def screen_files(doc):
 """화면이 받는 가벼운 자료. main.json = 첫 화면(세계 합계 + 최신월 나라 비중), country/<코드>.json = 나라를 골랐을 때만.
 이름 없는 나라까지 든 전체 자료(exports.json.gz, 2MB)는 화면이 받지 않는다. 값은 원자료 그대로(천 엔)다."""
 latest=doc['latestMonth'];months=sorted({m for item in doc['items'] for m in item['series']['WORLD']})
 def cell(rows,m,key):return rows.get(m,{}).get(key)
 items=[];units={}
 for item in doc['items']:
  world=item['series']['WORLD'];found={r['unit'] for r in world.values()}
  # 단위가 하나로 일정한 품목만 수량을 싣는다 — 섞이면 수량·단가를 견줄 수 없다.
  units[item['id']]=unit=found.pop() if len(found)==1 else None
  share=[[c,cell(item['series'].get(c,{}),latest,'value')] for c in doc['countries']]
  out={k:item[k] for k in ('id','name','group','hs','note')}
  out['value']=[cell(world,m,'value') for m in months]
  if unit:out.update(unit=unit,quantity=[cell(world,m,'quantity') for m in months])
  out['share']=sorted(([c,v] for c,v in share if v),key=lambda x:-x[1])
  items.append(out)
 recent=months[-12:];size={c:sum(cell(i['series'].get(c,{}),m,'value') or 0 for i in doc['items'] for m in recent) for c in doc['countries']}
 files={'main.json':dict(latestMonth=latest,valueUnit=doc['valueUnit'],months=months,
  countries=[[c,doc['countries'][c]] for c in sorted(size,key=lambda c:-size[c])],items=items,
  sources=[dict(label=s['label'],url=s['url']) for s in doc['sources']],sourceHome=doc['sourceHome'],calendar=doc['calendar'])}
 for c,name in doc['countries'].items():
  rows={}
  for item in doc['items']:
   mine=item['series'].get(c,{})
   if not any(r['value'] for r in mine.values()):continue
   rows[item['id']]={'value':[cell(mine,m,'value') for m in months]}
   if units[item['id']]:rows[item['id']]['quantity']=[cell(mine,m,'quantity') for m in months]
  files[f'country/{c}.json']=dict(code=c,name=name,latestMonth=latest,months=months,items=rows)
 return files

def write_screen_files(data,doc):
 (data/'country').mkdir(exist_ok=True)
 for name,body in screen_files(doc).items():
  path=data/name;temp=path.with_suffix('.tmp')
  temp.write_text(json.dumps(body,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8');temp.replace(path)

def main():
 data=ROOT/'data';data.mkdir(exist_ok=True)
 now=dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
 status={'checkedAt':now.isoformat(),'ok':False}
 try:
  _,page=listing()
  ym=re.findall(r'year=(\d{4})0(?:&amp;|&).*?month=(\d{8})',html.unescape(page))
  if not ym:raise ValueError('No publication period discovered')
  latest=max((int(y),int(m[-2:])) for y,m in ym)
  # If local clock trails data publication, follow official publication metadata.
  year,month=latest
  snapshots=[]; jobs=[]
  for y in range(year-6,year+1):
   p=data/f'year-{y}.json.gz'
   # Re-read current/prior year on every run, older revisions weekly.
   cached=json.loads(gzip.decompress(p.read_bytes())) if p.exists() else None
   if cached and cached.get('catalogSignature')==CATALOG_SIGNATURE and y<year-1 and now.weekday()!=0: snapshots.append(cached)
   else:jobs.append((y,month if y==year else 12))
  for snap in ThreadPoolExecutor(max_workers=2).map(collect_year,jobs):snapshots.append(snap)
  snapshots.sort(key=lambda x:x['year'])
  items=[]
  for item_id,name,group,prefixes,note in ITEMS:
   series={}
   for snap in snapshots:
    for c,months in snap['series'][item_id].items():series.setdefault(c,{}).update(months)
   world=series.get('WORLD',{})
   validate_history(world,f'{year}-{month:02}')
   months=sorted(world)
   # Missing country rows imply no declared trade in a validated complete national source section.
   for c,values in series.items():
    if c=='WORLD':continue
    for m in months:
     if m not in values:values[m]={'value':0,'quantity':None,'unit':None}
   items.append(dict(id=item_id,name=name,group=group,hs=prefixes,note=note,series=series))
  doc=dict(title='일본 수출 트래커',latestMonth=f'{year}-{month:02}',checkedAt=now.isoformat(),valueUnit='천 엔',displayMonths=60,countries=COUNTRIES,items=items,sources=[s for snap in snapshots for s in snap['sources']],sourceHome='https://www.customs.go.jp/toukei/info/tsdl.htm',calendar='https://www.customs.go.jp/toukei/calendar/calend.htm')
  for snap in snapshots:(data/f'year-{snap["year"]}.json.gz').write_bytes(gzip.compress(json.dumps(snap,ensure_ascii=False,separators=(',',':')).encode(),mtime=0))
  target=data/'exports.json.gz'
  if not same_data(target,doc):
   temp=data/'exports.tmp';temp.write_bytes(gzip.compress(json.dumps(doc,ensure_ascii=False,separators=(',',':')).encode(),mtime=0));temp.replace(target)
  write_screen_files(data,doc)
  status.update(ok=True,latestMonth=doc['latestMonth'],items=len(items))
  print(json.dumps(status,ensure_ascii=False))
 except Exception as e:
  status['error']=str(e);print(json.dumps(status,ensure_ascii=False),file=sys.stderr)
  (data/'status.json').write_text(json.dumps(status,ensure_ascii=False));raise
 (data/'status.json').write_text(json.dumps(status,ensure_ascii=False))
if __name__=='__main__':main()
