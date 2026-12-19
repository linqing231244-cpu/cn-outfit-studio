"""Compare complete looks and one-item alternatives. Never certifies visual quality."""
import argparse
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import sys

from design import digest, key, meaningful, pool, read, require

# Whole-look ratings are ordinal stylist judgments. No model probabilities.
WEIGHTS = (25, 20, 15, 15, 10, 10, 5)
DETAILS = ('coherence', 'fit', 'style', 'palette', 'material')


def strings(values, label):
    require(isinstance(values, list) and all(meaningful(x) for x in values), label)
    return values


def features(tags):
    values = strings(tags, 'tags')
    require(all(t.count('=') == 1 and all(key(x) for x in t.split('=')) for t in values),
            '标签写成 部位或维度=可见特征')
    return {tuple(key(s) for s in t.split('=')) for t in values}


def signals(events, person):
    """One save per look. Only explicit styling corrections apply to a specific part."""
    require(meaningful(person), 'person')
    saved, edits, revoked = {}, {}, set()
    for e in events:
        if e.get('person') != person:
            continue
        a, look = e['action'], e.get('look')
        if a in ('B','D','E','G','H','defect','pair','rating') or e.get('defect'):
            continue
        require(meaningful(look), 'look')
        if a == 'revoke':
            revoked.add(look)
        elif a in ('A','F') and e.get('saved') is True:
            tags = features(e.get('tags', []))
            if a == 'A':
                tags = {t for t in tags if t[0] != '风格'}
            if a == 'F' and meaningful(e.get('style')):
                tags |= features(['风格=' + e['style']])
            saved.setdefault(look, set()).update(tags)
        elif a in ('C','explicit') and e.get('intent') == 'taste':
            require(meaningful(e.get('target')), '只记录指定部位')
            for field, direction in [('avoid',-1), ('prefer',1)]:
                for tag in features(e.get(field, [])):
                    require(tag[0] == key(e['target']), '偏好越过了指定部位')
                    edits[tag] = direction
    result = Counter()
    for look, tags in saved.items():
        if look not in revoked:
            result.update(tags)
    result = {t:min(2,n) for t,n in result.items()}
    result.update({t:v*2 for t,v in edits.items()})
    return {'='.join(t):n for t,n in sorted(result.items())}


def outline(row):
    values = strings(row['shape'], 'shape')
    require(len(values) == 4 and all(key(v) for v in values), '依次给主角品类、上身轮廓、下身线条、鞋型')
    return tuple(map(key,values))


def distance(a,b):
    return sum(x != y for x,y in zip(a,b))


def validate_item(item, mode, aliases, top, gender, legacy):
    for field in ('label','type','feature','source','tone','family'):
        require(meaningful(item.get(field)), '候选缺少 '+field)
    require(item.get('area') in ('face','hand','torso_thigh','feet'), 'area')
    require(len(item['sha256']) == 64 and all(x in '0123456789abcdef' for x in item['sha256']),
            '缺实图指纹')
    if mode == 'wardrobe':
        require(item.get('owned') is True, '衣橱只能用自有件')
        return
    require(not item.get('text_only') and meaningful(item.get('brand')), '非衣橱必须有实物依据')
    if mode == 'top50':
        if not legacy:
            from g_boards import eligible
            return eligible(item, gender, aliases, top)
        b = key(item['brand'])
        b = aliases.get(b,b)
        require(b in top, '候选不属于 Top50 可穿戴品牌')
        require(top[b]['outside'] or meaningful(item.get('difference')), '写明重叠品牌识别点')


def infeasible(p, chosen, gap, families, prior, banned, marks):
    s, mode = p['selection'], p['mode']
    if not set(strings(s['required'], 'required')) <= {v['label'] for v in chosen.values()}:
        return '缺必需部位'
    if families & banned:
        return '命中用户否决款'
    if min(marks) < 2:
        return '整套基础条件不足'
    if mode == 'top50' or s.get('restyle'):
        repeated = {key(v['family']) for k,v in chosen.items() if k not in s.get('locked',[])} & prior
        if (gap == 0 or repeated) and not (mode=='wardrobe' and meaningful(s.get('limit_reason'))):
            return '重复轮廓或沿用未锁定的旧款'
    if mode != 'wardrobe' and p['budget'] is not None:
        cost = actual = Decimal(0)
        for item in chosen.values():
            n = Decimal(str(item['allocation']))
            require(n.is_finite() and (n>0 or n==0 and item.get('owned') is True), '分摊不合法')
            if s.get('buy_original') and not item.get('owned'):
                if not meaningful(item.get('price_source')) or item.get('original_price') is None:
                    return '缺原款价格依据'
                price = Decimal(str(item['original_price']))
                require(price.is_finite() and price > 0, '原款金额不合法')
                actual += price
            cost += n
        if max(cost, actual) > Decimal(str(p['budget'])):
            return '超过整套预算'
    return None


def compare(p, *, legacy=False):
    s, mode = p['selection'], p['mode']
    routes, trials, catalog = s['routes'], s.get('trials', []), s['catalog']
    require(mode in ('style','top50','wardrobe') and strings(s['required'],'required'), '选款模式或必需部位缺失')
    require(not s.get('buy_original') or mode != 'wardrobe', '衣橱不采购')
    require(isinstance(p['recent'],list), 'recent')
    limited = mode == 'wardrobe' or bool(s.get('locked'))
    require(isinstance(routes,list) and isinstance(trials,list) and routes, 'routes/trials')
    if len(routes) < 3:
        require(limited and meaningful(s.get('limit_reason')), '先比较三条不同路径，受限时写真实原因')
    require(len({key(r['idea']) for r in routes}) == len(routes), '重复构思')
    shapes = [outline(r) for r in routes]
    for i, shape in enumerate(shapes):
        for other in shapes[:i]:
            require(distance(shape,other) >= 2 or (limited and meaningful(s.get('limit_reason'))),
                    '方向太像，改变主角、上身轮廓、下装线条、鞋型中的至少两项')
    locked = set(strings(s.get('locked', []), 'locked'))
    require(locked <= catalog.keys(), '锁定件缺失')
    aliases, top = pool(legacy=legacy) if mode == 'top50' else ({},{})
    from g_picks import policy
    strict = p.get('strict_top50',False)
    require(type(strict) is bool, 'strict_top50 应为布尔值')
    focused = mode=='top50' and not legacy and (s.get('g_mix') or any('focus' in r for r in routes) or any(
        'extension_id' in x or 'pick_id' in x for x in catalog.values()))
    for item in catalog.values():
        policy(item,mode,strict,legacy)
        validate_item(item, mode, aliases, top, p.get('gender'), legacy)
    previous = [outline(r) for r in p['recent'][:3] if 'shape' in r]
    prior = {key(f) for r in p['recent'] for f in strings(r.get('families',[]),'recent.families')}
    banned = {key(f) for f in strings(s.get('exclude',[]),'exclude')}
    taste = s.get('signals',{})
    require(isinstance(taste,dict) and all(type(n) is int and -2 <= n <= 2 for n in taste.values()), 'signals')
    ratings, outcomes, tested, looks = [], [], set(), set()
    primary_compared = False
    for i,r in enumerate(routes + trials):
        require(meaningful(r['idea']), 'idea')
        if i < len(routes):
            root = i
            ids = strings(r.get('use',[]), 'use')
        else:
            root = r['base']
            require(type(root) is int and 0 <= root < len(routes) and not routes[root].get('reject'), '替换母方案')
            ids = list(routes[root]['use'])
            old, new = r.get('drop'), r.get('add')
            require((old or new) and (not old or old in ids and old not in locked)
                    and (not new or new in catalog and new not in ids), '每次仅换一件，锁定件不能动')
            if old and new:
                a,b = catalog[old],catalog[new]
                require(a['label'] == b['label'] and a['sha256'] != b['sha256'], '同一部位、不同实图')
            if old:
                ids.remove(old)
            if new:
                ids.append(new)
            require(meaningful(r.get('effect')), '写明单件变化对全身效果的影响')
            tested.add(root)
        if 'reject' in r:
            require(meaningful(r['reject']), 'reject')
            outcomes.append(dict(index=i, rejected=r['reject']))
            continue
        require(ids and len(set(ids)) == len(ids) and locked <= set(ids) <= catalog.keys(), '核对清单和锁定件')
        chosen = {k:catalog[k] for k in ids}
        if i < len(routes):
            require(frozenset(ids) not in looks, '不能把同一套单品改名充当多条路线')
            looks.add(frozenset(ids))
        families = {key(x['family']) for x in chosen.values()}
        require(len(families)==len(ids) and len({key(x['label']) for x in chosen.values()})==len(ids),
                '单品或部位重复')
        shape = outline(r)
        gap = min((distance(shape,x) for x in previous), default=None)
        marks = r['grades']
        require(isinstance(marks,list) and len(marks)==len(DETAILS)
                and all(type(n) is int and 0 <= n <= 4 for n in marks), '五个 0–4 整数')
        issue = infeasible(p,chosen,gap,families,prior,banned,marks)
        if issue:
            outcomes.append(dict(index=i, rejected=issue))
            continue
        for field in ('why','fit','weather','budget'):
            require(meaningful(r.get(field)), '补充整套判断 '+field)
        tags = features(r['tags'])
        hits = {'='.join(t) for t in tags} & taste.keys()
        preference = min(4,max(0,2+sum(taste[t] for t in hits)))
        novelty = 2 if gap is None else gap
        if families & prior:
            novelty = min(novelty,1)
        axes = marks + [preference,novelty]
        total = sum(w*m for w,m in zip(WEIGHTS,axes))
        # Never let an unrelated logo, watch or bag change the primary comparison.
        outside = primary = False
        outcome = dict(index=i, axes=axes, matched=sorted(hits), weighted=total/4)
        if focused:
            from g_picks import nearby, styles, tag
            require(r.get('focus') in chosen and type(r.get('near')) is int and r['near'] in styles()
                    and meaningful(r.get('contrast')), 'G 请写主件 focus、邻近风格 near 和整套差异 contrast')
            main = chosen[r['focus']]
            require(meaningful(main.get('difference')), 'G 主件须有具体设计差异')
            primary = not main.get('extension_id')
            primary_compared |= primary
            if primary:
                outside = top[aliases[key(main['brand'])]]['outside']
            outcome.update(origin=tag(main), neighbor=r['near'],
                           nearby=nearby([v['type'] for v in chosen.values()]))
        elif mode == 'top50':
            # Reproduce the ordering of older unmodified plans.
            brands = [key(x['brand']) for x in chosen.values()]
            outside = any(top[aliases.get(b,b)]['outside'] for b in brands)
        ratings.append(((total,marks[1],marks[0],primary,outside,-i), i, root, chosen))
        outcomes.append(outcome)
    require(ratings, '没有可行方向，按缺口补查；衣橱标待补 '+str(outcomes))
    if focused and not primary_compared:
        require(meaningful(s.get('primary_limit')), '先比较原榜主件，确无适配款写明实际限制')
    engine = s.get('engine','v83')
    require(engine in ('v83','fusion'), '未知排序版本')
    result = max(ratings)
    if engine == 'fusion' and not legacy:
        from fusion import choose
        result = choose(ratings,outcomes,routes+trials,s.get('learned',[]),taste)
    _, winner, root, chosen = result
    return dict(choice=winner, items=chosen, outcomes=outcomes, tested=root in tested)


def bind(p, result):
    s = p['selection']
    rows = s['routes'] + s.get('trials',[])
    p['concepts'] = [r['idea'] for r in rows]
    p['choice'] = result['choice']
    p['items'] = result['items']
    p['choice_reason'] = rows[p['choice']]['why']
    p['signature'] = ' × '.join(rows[p['choice']]['shape'])


def verify(p, references=None, *, legacy=False):
    require(isinstance(p.get('selection'), dict), '缺少选款记录，请先运行 selection.py rank 或 edit')
    s = p['selection']
    if s.get('target'):
        require(s['original_mode'] == p['mode'] and s['budget'] == p.get('budget'), '单点微调不能切换模式和预算')
        if 'prior_strict_top50' in s:
            require(p.get('strict_top50',False) is s['prior_strict_top50'], '单点微调不能切换原榜范围')
        if s.get('prior_gender'):
            require(p.get('gender') == s['prior_gender'], '微调不能更换成衣线')
        if s['target'] != '@hair':
            require(s['hair'] == p['hair'], '非发型微调不可更换发型方案')
        target, baseline = s['target'], s['baseline']
        require(meaningful(target) and meaningful(s.get('reason')) and baseline, '指定单点与原套')
        current = p['items']
        if target in current and references is not None and current[target].get('sha256'):
            require(references[target] == current[target]['sha256'], '微调实图有变化，更新目标件指纹')
        require(target in set(baseline)|set(current)|{'@hair','@face','@other'}, '未指定合法部位')
        for k in (set(baseline)|set(current)) - {target}:
            require(k in baseline and k in current and baseline[k]['item']==current[k], '微调越界 '+k)
            if references is not None:
                require(baseline[k]['sha256']==references[k], '非目标实图已变 '+k)
        return
    result = compare(p, legacy=legacy)
    require(result['tested'] or ((p['mode']=='wardrobe' or s.get('locked')) and meaningful(s.get('no_swap'))), '先做胜出方向的单件对照，确实无替代才记录原因')
    bind_with_selection = dict(selection=s)
    bind(bind_with_selection, result)
    for field in ('items','concepts','choice','choice_reason','signature'):
        require(p[field] == bind_with_selection[field], '方案与选款结果不一致 '+field)
    if references is not None:
        require(references == {k:v['sha256'] for k,v in p['items'].items()}, '胜出单品实图有变化，复核后重选')


def edit_seed(plan, decision, target, reason):
    require(decision['status']=='PASS' and decision['independent'] is True
            and decision['plan_sha256']==digest(plan), '请定位上一套已审方案与原件')
    p = read(plan)
    baseline = {k:dict(item=v.copy(), sha256=decision['references'][k]) for k,v in p['items'].items()}
    p['selection'] = dict(target=target, reason=reason, baseline=baseline,
                          original_mode=p['mode'],prior_gender=p.get('gender'),budget=p.get('budget'),hair=p['hair'].copy(),
                          original_sha256=decision['original_sha256'])
    if p['mode']=='top50':
        p['selection'].update(prior_strict_top50=p.get('strict_top50',False),g_mix=True)
    p['show_sections'] = []
    p['concepts'], p['choice'], p['choice_reason'] = [], 0, ''
    return p


def history(path, person):
    if not path:
        return {}
    events = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
    return signals(events, person)


def build(p, folder, preferences, learned=None):
    from PIL import Image
    s = p['selection']
    require(not s.get('target'), '微调直接校验单点，不重新选整套')
    for item in s['catalog'].values():
        path = folder / item.pop('ref')
        if item.get('text_only') and p['mode'] == 'wardrobe':
            require(path.read_text(encoding='utf-8').strip(), '空衣橱清单')
        else:
            with Image.open(path) as image:
                image.verify()
        item['sha256'] = digest(path)
    s['signals'] = preferences
    if s.setdefault('engine','fusion') == 'fusion':
        s['learned'] = learned or []
    else:
        s.pop('learned',None)
    if p['mode']=='top50':
        s['g_mix'] = True
    result = compare(p)
    bind(p,result)
    return {k:v for k,v in result.items() if k!='items'} | {'use':list(p['items'])}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest='command', required=True)
    for action in ('rank','profile','edit'):
        parser = commands.add_parser(action)
        if action == 'rank':
            parser.add_argument('--engine',choices=('fusion','v83'))
        if action != 'edit':
            parser.add_argument('--history', type=Path, required=action=='profile')
            parser.add_argument('--person', required=action=='profile')
        if action != 'profile':
            parser.add_argument('input',type=Path)
            parser.add_argument('--out',type=Path,required=action=='edit')
        if action == 'edit':
            parser.add_argument('--decision',type=Path,required=True)
            parser.add_argument('--target',required=True)
            parser.add_argument('--reason',required=True)
    a = cli.parse_args()
    if a.command == 'edit':
        data = edit_seed(a.input,read(a.decision),a.target,a.reason)
    else:
        prefs = history(a.history,a.person)
        if a.command == 'profile':
            print(json.dumps(prefs,ensure_ascii=False))
            return
        data = read(a.input)
        if a.engine:
            data['selection']['engine'] = a.engine
        from fusion import profile
        learned = profile([json.loads(line) for line in a.history.read_text(encoding='utf-8').splitlines()
                           if line.strip()],a.person) if a.history else []
        result = build(data,a.input.parent,prefs,learned)
        print(json.dumps(result,ensure_ascii=False))
        if not a.out:
            return
        verify(data)
    with a.out.open('x',encoding='utf-8') as f:
        json.dump(data,f,ensure_ascii=False,indent=2)
        f.write('\n')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, TypeError, AttributeError, KeyError, ArithmeticError) as exc:
        sys.exit('BLOCKED: '+str(exc))
