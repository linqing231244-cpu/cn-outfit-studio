"""Item leads for G. P illustrates the four rosters, X authorizes individual exceptions."""
import argparse
from functools import lru_cache
import json
import re
import sys

from design import REF, key, meaningful, read, require
from g_boards import BOARDS, LABELS, catalog, classify


@lru_cache(maxsize=1)
def styles():
    return {s['no']:s for s in read(REF/'style_master_table.json')['styles']}


def lines(row):
    return ('men','women') if row['gender'] in ('shared','unisex') else (row['gender'],)


def board_for(row, gender):
    return gender if row['board']=='apparel' else row['board']


@lru_cache(maxsize=2)
def index(series):
    aliases, houses = catalog()
    sources = {'P':'g_original_picks.json','X':'g_extensions.json'}
    master = {g:{aliases.get(key(b),key(b)) for s in styles().values() for b in s[col]}
              for g,col in [('men','mensBrands'),('women','womenBrands')]}
    rows, models, urls = {}, set(), set()
    for group in read(REF/sources[series])['groups']:
        for r in group['items']:
            code = r['id']
            identity = aliases.get(key(r['brand']),key(r['brand']))
            pair = (identity,key(r['model']))
            require(re.fullmatch(series+'[1-9][A-Z]',code) and code[:-1]==group['id']
                    and code not in rows and pair not in models, '重复或错误款号 '+code)
            require(r['gender'] in ('men','women','shared','unisex') and r['near'] in styles()
                    and r['board'] in ('apparel','shoes_bags','jewelry_watch'), '未知分类 '+code)
            require(r['source'].startswith('https://') and r['source'] not in urls
                    and all(meaningful(r[k]) for k in ('model','type','delta','risk'))
                    and len(r['uses'])==len(set(r['uses']))==2 and all(map(meaningful,r['uses'])),
                    '缺少来源、穿法或差异 '+code)
            for gender in lines(r):
                board = board_for(r,gender)
                require(classify(r['type'],gender)==board,'品类有误 '+code)
                on_board = board in houses.get(identity,{}).get('boards',{})
                if series == 'P':
                    require(on_board, '原榜示例与当期席位冲突 '+code)
                else:
                    candidates = master[gender] if r['gender'] in ('men','women') and board==gender else master['men'] | master['women']
                    require(not on_board and identity in candidates, '扩展仅能收母表内且未入对应原榜的款 '+code)
            rows[code] = dict(r, group=group['name'], style=styles()[r['near']]['name_cn'],
                              outside=series=='P' and houses[identity]['outside'])
            models.add(pair)
            urls.add(r['source'])
    return rows


def record(row,gender):
    require(gender in lines(row),'具体款与成衣线冲突 '+row['id'])
    board = board_for(row,gender)
    x = row['id'].startswith('X')
    template = {k:row[k] for k in ('brand','model','type','source')}
    template.update(board=board, family='G-'+row['id'], difference=row['delta'])
    template['extension_id' if x else 'pick_id'] = row['id']
    return dict(row,board=board,origin='扩展榜' if x else '原榜·'+LABELS[board],seed=template)


def qualify(item,gender):
    code = item.get('extension_id') or item.get('pick_id')
    require(isinstance(code,str) and code and code[0] in ('X','P') and code in index(code[0]),'单品编号不存在')
    r = record(index(code[0])[code],gender)
    for field,value in r['seed'].items():
        if field != 'difference':
            require(item.get(field)==value,'核对具体款 '+code+' / '+field)
    require(meaningful(item.get('difference')) and meaningful(item.get('mix_reason')),
            '说明设计差异和本次穿法 '+code)
    return r


def policy(item,mode,strict,legacy=False):
    if any(k in item for k in ('extension_id','pick_id')):
        require(mode=='top50' and not legacy,'指定榜单单品仅用于当前 G')
        require(('extension_id' in item) != ('pick_id' in item),'不能混写两种来源')
        if 'extension_id' in item:
            require(not strict and str(item['extension_id']).startswith('X'),'仅原榜或扩展编号错误')
        else:
            require(str(item['pick_id']).startswith('P'),'核对原榜示例号')


def tag(item):
    if item.get('extension_id'):
        return '〔扩展榜·'+item['extension_id']+'〕'
    return '〔原榜·'+LABELS.get(item.get('board'),'历史保留')+'〕' if item.get('board') else '〔历史保留〕'


def search(gender, board=None, group=None, strict=False, blocked=()):
    for series in ('P',) if strict else ('P','X'):
        for r in index(series).values():
            if group and not r['id'].startswith(group):
                continue
            if gender and gender not in lines(r):
                continue
            line = gender or (board if board in ('men','women') else lines(r)[0])
            if line not in lines(r) or board and board_for(r,line)!=board:
                continue
            if not {r['id'],r['source'],r['model'],'G-'+r['id']} & set(blocked):
                yield record(r,line)


# Look for nearby templates, not a claim of stylistic distance. Match one vote per garment.
TERMS = ('西装','西服','大衣','风衣','外套','夹克','马甲','背心','衬衫','卫衣','针织','开衫','毛衣',
         '短袖','T恤','牛仔裤','锥形裤','直筒裤','宽腿裤','阔腿裤','长裤','短裤','西裤','连衣裙','半裙',
         '乐福','德比','短靴','皮鞋','帆布鞋','运动鞋','跑鞋','小白鞋','凉鞋','托特','腰包','手袋','项链','腕表')


def nearby(types):
    terms = []
    for kind in dict.fromkeys(types):
        if not meaningful(kind):
            continue
        t = key(kind)
        terms.append({t} | {key(w) for w in TERMS if key(w) in t})
    matches = []
    for n,s in styles().items():
        corpus = key(' '.join([*s['core_items'],s['markers'],s['definition']]))
        found = [max((t for t in words if len(t)>1 and t in corpus),key=lambda t:(len(t),t),default='') for words in terms]
        hits = list(dict.fromkeys(filter(None,found)))
        if len(hits)>=2:
            matches.append(dict(no=n,style=s['name_cn'],hits=hits))
    return sorted(matches,key=lambda r:-len(r['hits']))[:3]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gender',choices=('men','women'))
    parser.add_argument('--board',choices=BOARDS)
    parser.add_argument('--group',help='P、X 或分组编号')
    parser.add_argument('--id')
    parser.add_argument('--strict-top50',action='store_true')
    parser.add_argument('--summary',action='store_true')
    parser.add_argument('--compare',help='用逗号分隔整套品类，查最接近的母表线索')
    a = parser.parse_args()
    if a.compare:
        return nearby(re.split('[,，、]',a.compare))
    rows = [r for r in search(a.gender,a.board,a.group,a.strict_top50) if not a.id or r['id']==a.id]
    if a.id:
        require(len(rows)==1,'本范围无该编号')
        return rows[0]
    if not a.summary:
        return rows
    totals = {}
    for series in ('P','X'):
        group = [r for r in rows if r['id'].startswith(series)]
        totals[series] = dict(items=len(group),brands=len({key(r['brand']) for r in group}),
                              master_overlap=sum(not r['outside'] for r in group))
    return totals


if __name__=='__main__':
    try:
        print(json.dumps(main(),ensure_ascii=False,indent=2))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit('BLOCKED: '+str(exc))
