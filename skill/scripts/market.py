"""Read-only research index and weekly integrity checks. Never grants a release."""
from pathlib import Path
from datetime import date,timedelta
import json,argparse,math

ROOT=Path(__file__).resolve().parents[1]/'references'
M=ROOT/'market_research'

def read(name,root=M):
    return json.loads((root/(name+'.json')).read_text(encoding='utf8'))

def need(condition,message):
    if not condition:
        raise ValueError(message)

def valid(x):
    return isinstance(x,str) and x.strip() not in ('','未知','待核验','未核验','null')

def whole(v):
    return type(v) is int and v>=0

def window(rows,end):
    """Inclusive days, exact coverage, no inference from rolling windows."""
    end=date.fromisoformat(end)
    need(len(rows) in (1,3),'仅支持一个90天窗口或三个连续30天窗口')
    keys='platform scope product_id sku color metric unit basis source_id'.split()
    identity={k:rows[0][k] for k in keys}
    need(all(valid(v) for v in identity.values()),'身份与统计口径不可为空')
    need(identity['metric']=='成交件数' and identity['unit']=='件','不是成交件数')
    need(identity['platform'] in ('淘宝','淘宝联盟'),'平台须单独核实')
    if identity['platform']=='淘宝联盟':
        need(identity['scope'].startswith('淘宝联盟覆盖/') and valid(identity['scope'].split('/',1)[1])
             and not any(k in identity['scope'] for k in ('全站','全网','全淘')),'联盟不可外推')
    first=cursor=end-timedelta(days=89)
    total=0
    for x in sorted(rows,key=lambda r:r['start']):
        need(all(x[k]==v for k,v in identity.items()),'商品、渠道或口径不同')
        need(x['verified'] is True and x['official'] is True and x['estimated'] is False
             and valid(x['evidence']) and whole(x['sales']),'仅可汇总官方核实且非估算的整数件数')
        if x['platform']=='淘宝联盟':
            need(x['authorized'] is True,'未核授权')
        stop=date.fromisoformat(x['end'])
        need(date.fromisoformat(x['start'])==cursor and stop==cursor+timedelta(days=90//len(rows)-1),
             '缺口、重叠或非完整周期')
        cursor=stop+timedelta(days=1)
        total+=x['sales']
    need(cursor==end+timedelta(days=1),'非指定截止日')
    return dict(identity,start=first.isoformat(),end=end.isoformat(),sales=total,rank=None)

def product(p,template,levels,ids):
    need(set(template)<=set(p) and p['level'] in levels,'商品字段或等级错误')
    need(valid(p['product_id']) and p['product_id'] not in ids,'商品ID重复或缺失')
    ids.add(p['product_id'])
    for name in ('price_history','sales_history','rank_history'):
        need(isinstance(p[name],list),'缺历史数组')
    if p['price'] is not None:
        need(type(p['price']) in (float,int) and math.isfinite(p['price']) and p['price']>=0 and valid(p['currency']),'价格或币种错误')
        date.fromisoformat(p['price_date'])
    if p['actual_fabric'] is not None:
        need(valid(p['composition_source']),'实物成分必须有成分依据')
    if p['level'] in ('L0','L1'):
        need(p['qc_status']!='PASS' and p['rank'] is None,'候选不可认证或排名')
        return
    for field in 'product_name brand sku model color main_image official_source source'.split():
        need(valid(p[field]),'未核实 '+field)
    need(isinstance(p['actual_images'],list) and p['actual_images'] and all(map(valid,p['actual_images'])),'同款全貌缺失')
    date.fromisoformat(p['verified_date'])
    need(p['qc_status']=='PASS' and whole(p['style']) and 1<=p['style']<=63,'缺核验或母表风格')
    for key in ('identity','same_color_sku','actual_image','style_match','original_gate'):
        need(valid(p['qc_evidence'][key]),'缺原门禁证据 '+key)
    if p['level']=='L2':
        need(p['rank'] is None,'L2不可宣称排名')
    else:
        need(all(valid(p[k]) for k in ('category','gender','season')),'缺排名分类维度')
        need(whole(p['rank']) and p['rank'] and valid(p['rank_scope']) and valid(p['rank_evidence'])
             and whole(p['sales']) and p['sales_metric']=='成交件数','缺正式排名或销量')
        need(date.fromisoformat(p['start'])<=date.fromisoformat(p['end']),'统计日期')
        need(not any(k in p['rank_scope'] for k in ('全站','全网')) or p['platform']!='淘宝联盟','禁止联盟外推')
        need(valid(p['platform']) and p['estimated'] is False and p['official'] is True and valid(p['sales_evidence']),'销量无官方证据')
        if p['platform']=='淘宝联盟':
            need(p['authorized'] is True and p['rank_scope'].startswith('淘宝联盟覆盖/') and valid(p['rank_scope'].split('/',1)[1]) and not any(k in p['rank_scope'] for k in ('全站','全网','全淘')),'联盟范围错误')

def unique(records,k):
    values=[str(r[k]).casefold().replace(' ','') for r in records]
    need(len(set(values))==len(values),'重复 '+k)

def check(root=M):
    get=lambda k:read(k,root)
    styles=read('style_master_table',ROOT)['styles']
    ids={r['no']:r['name_cn'] for r in styles}
    need(len(ids)==63 and ids[11]=='老钱风' and ids[14]=='Clean Fit','母表映射不一致')
    idx=get('trend_index')
    date.fromisoformat(idx['date'])
    src=get('sources')
    unique(src['records'],'id')
    for r in src['records']:
        need(date.fromisoformat(r['published'])<=date.fromisoformat(r['checked']) and r['url'].startswith('https://'),'来源日期或地址')
    for e in src['evidence'].values():
        need(set(e['sources'])<={r['id'] for r in src['records']},'未知来源')
        if e.get('start') or e.get('end'):
            need(date.fromisoformat(e['start'])<=date.fromisoformat(e['end']),'来源统计期')
    styles=get('style_candidates')
    unique(styles['watch'],'name')
    facets=[x for a in styles['parents'].values() for x in a['facets']]
    unique(facets,'name')
    for r in facets+styles['watch']:
        need(set(r['related'])<=ids.keys(),'未知风格')
    for k in styles['parents']:need(int(k) in ids,'母表编号无效')
    for name in ('brand_watchlist','fabric_catalog','color_palettes'):
        unique(get(name)['records'],'name')
    palettes=get('color_palettes')['records'];unique(palettes,'id')
    formulas=get('outfit_formulas')['records'];unique(formulas,'id')
    for r in formulas:
        need(r['style'] in ids and r['palette'] in {p['id'] for p in palettes},'公式引用无效')
    for r in get('product_candidates')['types'].values():
        need(r['level']=='L0' and r['sku'] is None and set(r['style_refs'])<=ids.keys(),'品类不可升为SKU')
    for x in get('fabric_catalog')['records']:
        need(set(x['styles'])<=ids.keys() and len(x)>=12 and x['actual_composition'] is None,'面料知识不代表商品成分')
    for b in get('brand_watchlist')['records']:
        for source in b['evidence']:
            k,group=source.split('/',1)
            e=src['evidence'][k]
            need(b['name'] in e.get('top3',e.get('top20_members_no_order',{}))[group],'观察品牌未匹配证据')
    catalog=get('verified_products');products=catalog['products'];seen=set()
    for n,levels in [(get('product_candidates')['products'],('L0','L1')),(products,('L2','L3'))]:
        for p in n:product(p,catalog['template'],levels,seen)
    sales=get('sales_rankings')
    unique(sales['snapshots'],'id')
    unique(sales['rankings'],'product_id')
    for r in sales['snapshots']:
        need(all(valid(r[k]) for k in 'platform scope product_id sku color metric unit basis source_id evidence'.split()) and whole(r['sales']),'缺商品快照字段')
        need(r['verified'] is True and r['estimated'] is False and r['official'] is True and r['unit']=='件' and r['metric']=='成交件数','非官方快照')
        if r['platform']=='淘宝联盟':
            need(r['authorized'] is True and r['scope'].startswith('淘宝联盟覆盖/') and not any(k in r['scope'] for k in ('全站','全网','全淘')),'联盟快照越界')
        need(valid(r['source_id']) and date.fromisoformat(r['start'])<=date.fromisoformat(r['end']),'快照无来源或周期错误')
    ranked={p['product_id']:p for p in products if p['level']=='L3'}
    need(set(ranked)=={r['product_id'] for r in sales['rankings']},'L3与正式排名索引不同步')
    for r in sales['rankings']:
        p=ranked[r['product_id']]
        need(all(r[f]==p[f] for f in ('sku','platform','start','end','rank_scope','rank','sales','sales_metric')),'排名与商品不一致')
    return dict(issue=idx['issue'],facets=len(facets),formulas=len(formulas),palettes=len(palettes),fabrics=len(get('fabric_catalog')['records']),brands=len(get('brand_watchlist')['records']),types=len(get('product_candidates')['types']),L2=len(products)-len(ranked),L3=len(ranked))

def suggest(style,season=None,palette=None,custom=None):
    styles=read('style_candidates')
    need(style in range(1,64),'母表编号')
    parent=styles['parents'].get(str(style))
    formulas=[x for x in read('outfit_formulas')['records'] if x['style']==style and (not season or season in x['seasons'])]
    palettes=read('color_palettes')['records']
    if palette:
        palettes=[x for x in palettes if palette in (x['name'],x['id'])]
        need(palettes,'未找到配色')
    if custom:
        need(len(custom)==3 and all(map(valid,custom)),'请给主色、辅色、点缀色')
        palettes=[dict(zip(['main','secondary','accent'],custom),name='本人指定')]
    return dict(level='L0',style=style,parent=parent,watch=[r for r in styles['watch'] if style in r['related']],
                formulas=formulas,palettes=palettes,types=[k for k,v in read('product_candidates')['types'].items() if style in v['style_refs']],
                fabrics=[x for x in read('fabric_catalog')['records'] if style in x['styles'] and (not season or season in x['seasons'] or x['seasons']=='四季')],
                climate_check=read('trend_index')['climate'])

def diff(old,new=M):
    check(old);check(new)
    get=lambda name,root:read(name,root)
    need(get('trend_index',old)['date']<=get('trend_index',new)['date'],'新版日期回退')
    changes={}
    def compare(path,a,b):
        if isinstance(a,dict) and isinstance(b,dict):
            for k in sorted(a.keys()|b.keys()):
                if k not in a:changes[path+'/'+k]='新增'
                elif k not in b:changes[path+'/'+k]='缺失，复核后标淘汰'
                else:compare(path+'/'+k,a[k],b[k])
        elif isinstance(a,list) and isinstance(b,list):
            for key in ('id','product_id','name'):
                if a+b and all(isinstance(r,dict) and key in r for r in a+b):
                    compare(path,{r[key]:r for r in a},{r[key]:r for r in b});return
            if a!=b:changes[path]='变更'
        elif a!=b:changes[path]='变更'
    for name in sorted({f.name for folder in (new,old) for f in folder.glob('*.json')} - {'changelog.json'}):
        if not (new/name).exists():
            changes[name]='缺失，检查文件'
        else:
            compare(name,read(name[:-5],old) if (old/name).exists() else {},read(name[:-5],new))
    return changes

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    sub=cli.add_subparsers(dest='op',required=True)
    sub.add_parser('check')
    q=sub.add_parser('suggest');q.add_argument('style',type=int);q.add_argument('--season',choices=list('春夏秋冬'))
    q.add_argument('--palette');q.add_argument('--custom',nargs=3)
    q=sub.add_parser('diff');q.add_argument('old',type=Path)
    q=sub.add_parser('sales90');q.add_argument('rows',type=Path);q.add_argument('end')
    args=cli.parse_args()
    if args.op=='check':out=check()
    elif args.op=='suggest':out=suggest(args.style,args.season,args.palette,args.custom)
    elif args.op=='diff':out=diff(args.old)
    else:out=window(json.loads(args.rows.read_text()),args.end)
    print(json.dumps(out,ensure_ascii=False,indent=2))
