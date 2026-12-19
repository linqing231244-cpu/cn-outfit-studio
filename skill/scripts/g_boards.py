"""G's four editorial rosters. A house's membership never transfers to another category."""
import re
from design import REF, key, read, require, meaningful

BOARDS = ('men','women','jewelry_watch','shoes_bags')
LABELS = dict(zip(BOARDS, ('男装','女装','珠宝腕表','鞋包')))


def catalog():
    data = read(REF/'g_top50.json')
    styles = read(REF/'style_master_table.json')['styles']
    require(set(data['lists']) == set(BOARDS) and len(styles)==63, '核对四榜与 63 类母表版本')
    aliases, houses = {}, {}
    for name, meta in data['brands'].items():
        identity = key(name)
        require(identity and identity not in houses, '重复品牌 '+name)
        cn = meta['cn']
        houses[identity] = dict(name=name,cn=cn,boards={})
        for form in (name,cn,name+' '+cn,cn+' '+name,*meta['aliases']):
            token = key(form)
            require(token and aliases.setdefault(token,identity)==identity, '品牌别名冲突 '+form)
    master = {aliases.get(key(b),key(b)) for row in styles
              for side in ('mensBrands','womenBrands') for b in row[side]}
    for group in BOARDS:
        rows = data['lists'][group]
        require(len(rows)==50, group+' 应分配 50 席')
        for number, row in enumerate(rows,1):
            item = houses[key(row['name'])]
            require(item['name']==row['name'] and group not in item['boards'], '同榜重复或别名占位')
            require(meaningful(row['focus']) and row['refs'] and all(
                data['sources'][k]['url'].startswith('https://') for k in row['refs']), '缺选款依据')
            item['boards'][group] = dict(position=number,focus=row['focus'],refs=row['refs'])
    for identity,item in houses.items():
        require(item['boards'],'未使用的品牌 '+identity)
        item['outside'] = identity not in master
    return aliases,houses


def directory(board=None, outside=False, summary=False):
    _, houses = catalog()
    result = {}
    for g in ([board] if board else BOARDS):
        entries = sorted([dict(name=b['name'],cn=b['cn'],outside=b['outside'],**b['boards'][g])
                          for b in houses.values() if g in b['boards']], key=lambda x:x['position'])
        result[g] = dict(title=LABELS[g], seats=len(entries), outside=sum(b['outside'] for b in entries))
        if not summary:
            result[g]['rows'] = [b for b in entries if not outside or b['outside']]
    unique = [v for v in houses.values() if not board or board in v['boards']]
    return dict(basis='自编选款榜，按全球高端时尚影响力及品类专业度综合选取',
                unique=len(unique),unique_outside=sum(b['outside'] for b in unique),lists=result)


# High-confidence product nouns, not brand names, look descriptions or user search terms.
WATCH = re.compile(r'手表|腕表|怀表|计时表|机械表|石英表|潜水表|珠宝|首饰|戒指|指环|项链|手镯|手链|手串|耳饰|耳环|耳钉|耳坠|胸针|吊坠|袖扣|袖钉|领带夹|脚链|\b(?:watches|watch|jewel(?:ler|r)y|rings?|necklaces?|bracelets?|earrings?|brooch(?:es)?|pendants?|cufflinks?|bangles?)\b',re.I)
LEATHER = re.compile(r'鞋|靴|凉拖|运动拖|背包|手袋|钱包|钱夹|卡包|卡夹|名片夹|行李箱|旅行箱|拉杆箱|皮带|腰带|双肩包|双肩背|腰包|斜挎包|挎包|托特包|肩包|提包|拿包|腰包|胸包|水桶包|公文包|邮差包|旅行包|手包|皮包|包袋|包款|箱包|包$|\b(?:shoes?|boots?|sneakers?|loafers?|sandals?|heels?|pumps?|brogues?|mules?|slippers?|trainers?|derb(?:y|ies)|oxfords|bags?|handbags?|backpacks?|crossbody|totes?|clutches|clutch|wallets?|cardholders?|briefcases?|suitcases?|belts?|leather goods)\b',re.I)
CLOTHING = re.compile(r'衫|衣|外套|夹克|茄克|大衣|裤|裙|内搭|上装|下装|上衣|[TtＴｔ]恤|恤衫|西裤|背带裤|牛仔服|运动服|正装|连体服|中层|女装|男装|上身|外层|风衣|针织|西服|西装|马甲|背心|披肩|披风|斗篷|羽绒|夹棉|卫衣|短袖|长袖|领带|围巾|丝巾|帽|手套|眼镜|墨镜|\b(?:coats?|overcoats?|shirts?|t-shirts?|tees?|jackets?|suits?|blazers?|hoodies?|dresses|dress|trousers|pants|jeans|shorts|cardigans?|sweaters?|knitwear|polos?|tops?|vests?|skirts?|scarves|scarf|gloves|hats?|caps?|ties?|sunglasses)\b',re.I)


def classify(label, gender):
    value = label.strip()
    # A belted coat or bootcut trouser is still clothing.
    if re.search(r'(?:衫|外套|大衣|夹克|裤|裙|风衣|西服|西装|上衣|马甲|T恤)$',value,re.I):
        return gender
    if WATCH.search(value) or value in ('表','链坠','珠宝腕表'):
        return 'jewelry_watch'
    if LEATHER.search(value) or value in ('包','鞋包','皮具','托特','乐福','德比','高跟','切尔西'):
        return 'shoes_bags'
    if CLOTHING.search(value):
        return gender
    return None


def eligible(item, gender, aliases, houses):
    require(gender in ('men','women'), 'G 需要顶层 gender 为 men 或 women，按实际选用的成衣线确定')
    identity = aliases.get(key(item['brand']))
    board = item.get('board')
    require(board in (gender,'jewelry_watch','shoes_bags'), '请逐件指定对应的 board，不跨用男女装')
    if board in ('men','women'):
        wrong = (r"女装|女式|女士|女款|女版|\bwomen(?:['’]s|swear)?\b" if gender=='men'
                 else r"男装|男式|男士|男款|男版|\bmen(?:['’]s|swear)?\b")
        require(not re.search(wrong, item['type']+' '+item['label'],re.I),'品名与成衣线冲突')
    kind = classify(item['type'],gender)
    label = classify(item['label'],gender)
    require(not kind or kind==board, '品名与榜单不符 '+item['type'])
    require(not label or label==board, '部位与榜单不符 '+item['label'])
    require(kind or label,'请给出可识别的实际品类，不能只写“配饰”或款名')
    if 'extension_id' in item or 'pick_id' in item:
        from g_picks import policy, qualify
        policy(item,'top50',False)
        pick = qualify(item,gender)
        if 'extension_id' in item:
            return dict(name=item['brand'], board=board, outside=False, origin='扩展榜',
                        extension_id=pick['id'], group=pick['group'], model=pick['model'])
    require(identity in houses,'品牌未入选四榜，扩展榜仅限已收录的具体款 '+item['brand'])
    house = houses[identity]
    require(board in house['boards'],house['name']+' 未入选'+LABELS[board]+'榜')
    require(house['outside'] or meaningful(item.get('difference')), '母表重叠，写明具体设计差异')
    return dict(name=house['name'],board=board,outside=house['outside'],origin='原榜',**house['boards'][board])
