"""Offline negative/positive regression checks. No persistent product writes."""
import unittest
from datetime import date,timedelta
import market as m
import choices,review_gate,delivery,g_boards
from selection import infeasible
from copy import deepcopy

class Research(unittest.TestCase):
    def setUp(self):
        self.end='2026-12-20'
        self.rows=[]
        for n in range(3):
            d=date.fromisoformat(self.end)-timedelta(days=89-30*n)
            self.rows.append(dict(platform='淘宝',scope='测试范围',product_id='X',sku='S',color='灰',metric='成交件数',unit='件',basis='示例',source_id='mock',evidence='fixture',verified=True,official=True,estimated=False,start=str(d),end=str(d+timedelta(days=29)),sales=n+1))

    def test_windows(self):
        r=self.rows
        self.assertEqual(m.window(r[::-1],self.end)['sales'],6)
        self.assertIsNone(m.window([dict(r[0],end=self.end)],self.end)['rank'])
        for change in [dict(start=r[0]['end']),dict(start=r[1]['end']),dict(sku='T'),dict(color='黑'),dict(scope='全站'),dict(basis='不同'),dict(metric='付款人数'),dict(metric='GMV'),dict(estimated=True),dict(official=False),dict(verified=False),dict(sales=-1)]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                m.window([r[0],dict(r[1],**change),r[2]],self.end)
        with self.assertRaises(ValueError):m.window(r,'2026-12-21')

    def test_affiliate(self):
        r=[dict(x,platform='淘宝联盟',scope='淘宝联盟覆盖/测试',authorized=True) for x in self.rows]
        self.assertEqual(m.window(r,self.end)['sales'],6)
        for c in [dict(scope='淘宝全站'),dict(authorized=False)]:
            with self.assertRaises(ValueError):m.window([dict(x,**c) for x in r],self.end)

    def test_levels(self):
        t=m.read('verified_products')['template']
        p=dict(t,product_id='mock',level='L1')
        m.product(p,t,['L1'],set())
        for c in [dict(qc_status='PASS'),dict(level='L2'),dict(actual_fabric='羊绒触感'),dict(level='L3')]:
            with self.assertRaises(ValueError):m.product(dict(p,**c),t,['L1','L2','L3'],set())
        p.update({k:'fixture' for k in 'product_name brand sku model color main_image official_source source'.split()})
        p.update(actual_images=['fixture'],verified_date=self.end,style=11,level='L2',qc_status='PASS',qc_evidence=dict.fromkeys('identity same_color_sku actual_image style_match original_gate'.split(),'fixture'))
        m.product(p,t,['L2'],set())
        with self.assertRaises(ValueError):m.product(dict(p,rank=1),t,['L2'],set())
        with self.assertRaises(ValueError):m.product(dict(p,level='L3'),t,['L3'],set())

    def test_links(self):
        m.check()
        self.assertEqual(m.diff(m.M),{})
        self.assertIn('CF03',[f['id'] for f in m.suggest(14,'冬')['formulas']])
        self.assertNotIn('OM06',[f['id'] for f in m.suggest(11,'冬')['formulas']])
        self.assertEqual(m.suggest(10,palette='C12')['palettes'][0]['name'],'柔光渐变')
        self.assertEqual(m.suggest(11,custom=['蓝','白','棕'])['palettes'][0]['accent'],'棕')

    def test_core(self):
        for i in range(1,64):self.assertEqual(choices.resolve(str(i))['no'],i)
        for k,v in choices.CODES.items():self.assertEqual(choices.resolve(k)['action'],v)
        self.assertEqual(choices.resolve('11+C')['style'],'老钱风')
        self.assertEqual(choices.resolve('14')['style'],'Clean Fit')
        g_boards.catalog()
        self.assertEqual(len(review_gate.HAND),11)
        for k in ('face','skin_realism','hair','hand_restoration','delivery_complete'):
            self.assertIn(k,review_gate.review_keys('final',False))
        self.assertEqual(review_gate.check({}, {})['release'],'BLOCKED')
        for mode in ['style','wardrobe','top50']:
            self.assertTrue(delivery.check('',dict(mode=mode,items={},budget=1000)))

    def test_tracks(self):
        p=dict(mode='style',budget=1000,selection=dict(required=['上衣']))
        x=dict(label='上衣',allocation=300,original_price=5000,price_source='fixture')
        def reject():return infeasible(p,{'x':x},1,set(),set(),set(),[4]*5)
        self.assertFalse(reject())
        p['selection']['buy_original']=True
        self.assertTrue(reject())
        p['selection']['buy_original']=False
        x['allocation']=1001
        self.assertTrue(reject())

if __name__=='__main__':
    unittest.main()
