import unittest, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
try:
 from collect import parse_csv, aggregate
 import collect
except ImportError:
 parse_csv=aggregate=None
HEADER='Exp or Imp,Year,HS,Unit1,Unit2,Quantity1-Year,Quantity2-Year,Value-Year,Quantity1-Jan,Quantity2-Jan,Value-Jan,Quantity1-Feb,Quantity2-Feb,Value-Feb\n'
class CollectorTests(unittest.TestCase):
 def test_monthly_not_annual_and_future_excluded(self):
  self.assertTrue(callable(parse_csv),'CSV parser must exist')
  rows=parse_csv(HEADER+"1,2026,'854232100',  ,NO,0,30,900,0,10,100,0,20,800\n",2026,1)
  self.assertEqual(len(rows),1)
  self.assertEqual(rows[0]['value'],100)
  self.assertEqual(rows[0]['month'],'2026-01')
 def test_sum_subcodes_without_duplication(self):
  self.assertTrue(callable(aggregate),'aggregator must exist')
  records=[dict(hs='854232100',month='2026-01',country='WORLD',value=100,quantity=10,unit='NO'),dict(hs='854232900',month='2026-01',country='WORLD',value=200,quantity=20,unit='NO')]
  a=aggregate(records,['854232','854232100'])
  self.assertEqual(a['WORLD']['2026-01']['value'],300)
  self.assertEqual(a['WORLD']['2026-01']['quantity'],30)
 def test_mixed_units_disable_quantity(self):
  self.assertTrue(callable(aggregate),'aggregator must exist')
  records=[dict(hs='910100000',month='2026-01',country='WORLD',value=100,quantity=10,unit='NO'),dict(hs='910200000',month='2026-01',country='WORLD',value=200,quantity=20,unit='KG')]
  self.assertIsNone(aggregate(records,['91'])['WORLD']['2026-01']['quantity'])
 def test_official_confidential_chapter_rows_are_not_assigned_to_specific_hs(self):
  row="1,2026,'85XXXXXXA',  ,NO,0,10,100,0,10,100,0,0,0\n"
  self.assertEqual(parse_csv(HEADER+row,2026,1),[])
 def test_history_must_include_latest_month_without_gaps(self):
  check=getattr(collect,'validate_history',None)
  self.assertTrue(callable(check))
  old={f'{y}-{m:02}':{} for y in range(2020,2026) for m in range(1,13)}
  with self.assertRaises(ValueError):check(old,'2026-08')
  full={f'{y}-{m:02}':{} for y in range(2020,2027) for m in range(1,13)}
  check(full,'2026-08')
  del full['2023-04']
  with self.assertRaises(ValueError):check(full,'2026-08')
 def test_invalid_csv_rejected(self):
  self.assertTrue(callable(parse_csv),'CSV parser must exist')
  with self.assertRaises(ValueError): parse_csv('<html>blocked</html>',2026,1)
 def test_duplicate_rows_rejected(self):
  self.assertTrue(callable(parse_csv),'CSV parser must exist')
  row="1,2026,'854232100',  ,NO,0,10,100,0,10,100,0,0,0\n"
  with self.assertRaises(ValueError): parse_csv(HEADER+row+row,2026,1)

 def doc(self):
  ms=[f'2025-{m:02}' for m in range(1,13)]+['2026-01']
  def rows(v,q=None,u=None):return {m:dict(value=v+i,quantity=None if q is None else q+i,unit=u) for i,m in enumerate(ms)}
  return dict(latestMonth='2026-01',checkedAt='a',valueUnit='천 엔',countries={'105':'중국','304':'미국'},sourceHome='https://h',calendar='https://c',
   sources=[dict(id='1',label='표',url='https://s',sha256='x')],items=[
    dict(id='one',name='하나',group='산업재',hs=['8703'],note='설명',series={'WORLD':rows(1000,10,'NO'),'105':rows(100,1,'NO'),'304':rows(700,7,'NO'),'999':rows(200,2,'NO')}),
    dict(id='mix',name='섞임',group='산업재',hs=['8482'],note='설명',series={'WORLD':rows(500),'304':rows(50,5,'KG')})])
 def test_screen_files_keep_source_values_and_only_verified_country_names(self):
  files=collect.screen_files(self.doc());main=files['main.json']
  self.assertEqual(set(files),{'main.json','country/105.json','country/304.json'})
  self.assertEqual(main['months'][-1],'2026-01');self.assertEqual(len(main['months']),13)
  one,mix=main['items']
  self.assertEqual((one['value'][0],one['value'][-1],one['quantity'][-1],one['unit']),(1000,1012,22,'NO'))
  self.assertEqual(one['share'],[['304',712],['105',112]])  # 이름 없는 999 는 「그 밖」— 큰 나라부터
  self.assertNotIn('999',str(main));self.assertNotIn('checkedAt',main)
  self.assertEqual(main['countries'],[['304','미국'],['105','중국']])
  self.assertNotIn('quantity',mix);self.assertNotIn('unit',mix)
  self.assertEqual(files['country/304.json']['items']['one']['value'][-1],712)
  self.assertEqual(files['country/304.json']['items']['one']['quantity'][-1],19)
  self.assertNotIn('quantity',files['country/304.json']['items']['mix'])  # 세계 합계의 단위가 섞이면 나라별도 뺀다
  self.assertEqual(list(files['country/105.json']['items']),['one'])
 def test_only_the_check_time_changing_is_not_a_new_snapshot(self):
  import gzip,json,tempfile
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/'x.gz';doc=self.doc()
   self.assertFalse(collect.same_data(p,doc))
   p.write_bytes(gzip.compress(json.dumps(doc).encode()))
   self.assertTrue(collect.same_data(p,{**doc,'checkedAt':'b'}))
   changed=json.loads(json.dumps(doc));changed['items'][0]['series']['304']['2025-03']['value']+=1  # 지난달 수정치
   self.assertFalse(collect.same_data(p,changed))
   p.write_bytes(b'broken');self.assertFalse(collect.same_data(p,doc))
 def test_write_screen_files(self):
  import json,tempfile
  with tempfile.TemporaryDirectory() as td:
   collect.write_screen_files(Path(td),self.doc())
   self.assertEqual(json.loads((Path(td)/'main.json').read_text(encoding='utf-8'))['items'][0]['name'],'하나')
   self.assertEqual(json.loads((Path(td)/'country/304.json').read_text(encoding='utf-8'))['name'],'미국')
   self.assertEqual(list(Path(td).rglob('*.tmp')),[])
if __name__=='__main__': unittest.main()
