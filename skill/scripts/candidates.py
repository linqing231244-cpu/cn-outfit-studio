"""Retrieve leads by garment role; keep wardrobe and brand scopes separate."""
import argparse
from collections import defaultdict
import json
import sys
import re

from g_boards import classify, LABELS
from design import REF, key, pool, read, require

DEFAULTS = ('外层=夹克|大衣|羽绒服|风衣|外套|西装|派克|茄克',
            '上装=针织|衬衫|毛衣|T恤|卫衣|polo|背心|开衫',
            '下装=裤|裙', '鞋=鞋|靴|乐福|凉拖|sneaker|loafer|boot')


# Signals in names are for retrieval only. Construction must be checked on the product.
STRUCTURE = re.compile('扭缝|压褶|褶裥|飞行员开衫|绗缝|软壳|拼接|拼皮|拼针织|灯笼|桶形|弧形|斜摆|不对称|可拆|两用|多用|翻转|双向拉链|连围巾|立体裁剪|变形|解构|披肩式|风琴褶')


def retrieve(mode, gender, roles=(), exclude=(), limit=3, board=None, strict_top50=False):
    require(gender in ('men', 'women') and 0 < limit <= 30, 'gender/limit')
    top_only = mode == 'G'
    require(not board or top_only and board in (gender,'jewelry_watch','shoes_bags'), 'G 选择对应成衣线或共用的珠宝腕表、鞋包榜')
    aliases, top = pool() if top_only else ({},{})
    if top_only:
        names, brands = set(), set()
    else:
        require(str(mode).isdigit() and 1 <= int(mode) <= 63, '请用风格编号或 G。衣橱仅盘点自有件')
        style = next(r for r in read(REF/'style_master_table.json')['styles'] if r['no'] == int(mode))
        names = {key(s) for s in [style['name_cn'], style['name_en'], *style['aliases']] if s}
        brands = {key(b) for b in style['mensBrands' if gender == 'men' else 'womenBrands']}
    snapshot = read(REF/'product_pool_snapshot.json')
    blocked = set(map(str, exclude))
    rows, seen = [], set()
    for r in snapshot['products']:
        if r.get('gender') != gender or not r.get('sourceImageUrl'):
            continue
        b = key(r['brand'])
        canonical = aliases.get(b, b)
        same = key(r['style']) in names
        if top_only:
            actual = classify(r['productName'],gender)
            if (canonical not in top or actual not in top[canonical]['boards']
                    or board and actual != board):
                continue
        elif not same and b not in brands:
            continue
        url = r.get('productUrl') or r['sourceImageUrl']
        if url in seen or str(r['id']) in blocked or url in blocked:
            continue
        seen.add(url)
        rows.append((r, canonical, same))
    groups = {}
    shared = {'jewelry_watch': ('腕表=腕表|手表|计时表|watch','珠宝=戒指|耳环|项链|手链|手镯|吊坠|耳饰'),
              'shoes_bags': (DEFAULTS[-1],'包=包|手袋|钱包|卡夹|公文包|托特')}
    default = shared.get(board,DEFAULTS[:-1] if board else DEFAULTS)
    picks, expansion, queries = [], {}, []
    if top_only:
        from g_picks import search
        picks = list(search(gender,board,strict=strict_top50,blocked=blocked))
    for spec in roles or default:
        title, sep, terms = spec.partition('=')
        words = [w.strip().casefold() for w in terms.split('|') if w.strip()]
        require(sep and title and words and title not in groups, '每个角色使用不同的 名称=关键词|同义词')
        if top_only and not roles and title=='上装':
            words = words+['上衣','吊带','抹胸']
        def matches(name):
            if top_only and not roles and title=='上装' and re.search('裙|裤|靴|鞋|包$',name):
                return False
            return any(w in name.casefold() for w in words)
        queries.extend(words)
        hits = [(r,b,s) for r,b,s in rows if matches(r['productName'])]
        # Interleave brands within each priority group. Never turn missing color tags into exclusions.
        count = defaultdict(int)
        order = []
        # A P lead is original even when the brand appears throughout the style table.
        for r in picks:
            if r['id'][0]!='P' or not matches(r['type']):
                continue
            b = key(r['brand'])
            lead = dict(id=r['id'], brand=r['brand'], productName=r['type'], model=r['model'],
                        board=r['board'], outside=r['outside'], origin=r['origin'],
                        productUrl=r['source'], sourceImageUrl=None, difference=r['delta'])
            order.append((0,count[b],len(order),lead))
            count[b] += 1
        linked = {v[-1]['productUrl'] for v in order}
        for r,b,same in sorted(hits, key=lambda x: not x[2]):
            if r.get('productUrl') in linked:
                continue
            priority = 1 if top_only and not STRUCTURE.search(r['productName']) else 0
            lead = {k:r.get(k) for k in ('id','brand','style','productName','productUrl','sourceImageUrl')}
            if top_only:
                lead['structure_hint'] = bool(STRUCTURE.search(r['productName']))
                lead['board'] = classify(r['productName'],gender)
                lead['outside'] = top[b]['outside']
                lead['origin'] = '原榜·'+LABELS[lead['board']]
            order.append((priority, count[b], len(order), lead))
            count[b] += 1
        groups[title] = dict(total=len(order), brands=len(count),
                             leads=[e[-1] for e in sorted(order)[:limit]])
    result = dict(scope=mode, snapshot=snapshot['updated'], pool=len(rows),
                same_label=None if top_only else sum(s for _,_,s in rows),
                fill_first=sorted(groups, key=lambda g: (groups[g]['total'],groups[g]['brands'])),
                expand=[g for g in groups if groups[g]['total'] < 2],
                groups=groups, use='只作检索线索。补查薄弱品类，核对实图、目标色、结构及使用限制。')

    if top_only:
        result['strict_top50'] = strict_top50
        result['original_picks'] = []
        for r in picks:
            if roles and not any(w in r['type'].casefold() for w in queries):
                continue
            info = {k:r[k] for k in ('id','brand','board','type','model','origin','delta')}
            if r['id'][0]=='P':
                result['original_picks'].append(info)
            else:
                sub = expansion.setdefault(r['id'][:-1],[])
                if len(sub)<limit:
                    sub.append(info)
        if not strict_top50:
            result['extension_leads'] = expansion
        result['use'] = ('主选查原榜差异款，含母表内品牌，P 仅举例。' +
                         ('本轮仅原榜。' if strict_top50 else 'X 按款另列。') +
                         'pool 仅指快照，榜单或网页不代替同款实图。按款号用 g_picks.py --id 查穿法。')
        # Keep both brand pools accessible independently of old SKU coverage.
        result['overlap_search'] = {g:[h['name'] for h in top.values()
                                        if g in h['boards'] and not h['outside']]
                                    for g in ([board] if board else (gender,'shoes_bags','jewelry_watch'))}
        result['outside_search'] = {
            g: [h['name'] for h in sorted(top.values(), key=lambda h:h['boards'].get(g,{}).get('position',51))
                if g in h['boards'] and h['outside']]
            for g in ([board] if board else (gender,'shoes_bags','jewelry_watch'))}
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', help='1–63 或 G')
    parser.add_argument('gender', choices=['men','women'])
    parser.add_argument('--board',choices=tuple(LABELS))
    parser.add_argument('--role', action='append', default=[])
    parser.add_argument('--exclude', action='append', default=[], help='记录编号或原页网址，可重复')
    parser.add_argument('--strict-top50',action='store_true',help='G 仅四张原榜，保留原榜差异款')
    parser.add_argument('--limit', type=int, default=3)
    args = parser.parse_args()
    try:
        print(json.dumps(retrieve(args.mode, args.gender, args.role, args.exclude, args.limit, args.board, args.strict_top50),
                         ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError, StopIteration) as exc:
        sys.exit('BLOCKED: ' + str(exc))
