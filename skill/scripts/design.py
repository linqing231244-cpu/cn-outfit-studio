"""Check a proposed look, bind its independent design decision, and resume local work."""
import argparse
import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

REF = Path(__file__).resolve().parents[1] / 'references'
AXES = ('style', 'fit', 'palette', 'material', 'proportion', 'coherence')
ZONES = ('face', 'hand', 'torso_thigh', 'feet')
STEPS = ('start', 'selection', 'design', 'render', 'hair', 'repair', 'outfit', 'white',
         'final', 'saved', 'blocked', 'resumed', 'feedback', 'revoked')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def meaningful(value):
    return isinstance(value, str) and value.strip().lower() not in (
        '', '-', '—', '...', '?', '无', '略', '待填', '待定', '同上', '通过', 'pass', 'ok', 'n/a', 'null', '未知')


def key(name):
    simple = unicodedata.normalize('NFKD', name.casefold())
    return ''.join(x for x in simple if x.isalnum())


def pool(*, legacy=False):
    if not legacy:
        from g_boards import catalog
        return catalog()
    # Only replay old evidence packages with their original combined list.
    styles = read(REF / 'style_master_table.json')['styles']
    brands = read(REF / 'style_brand_catalog.json')['global_luxury_top50']
    require(len(styles) == 63 and len(brands) == 50, '目录条数变化，先核对数据版本')
    aliases = {'lv': 'louisvuitton', 'ferragamo': 'salvatoreferragamo',
               'monclergrenoble': 'moncler', 'ysl': 'saintlaurent',
               'pradalinearossa': 'prada', 'diorhomme': 'dior',
               'bvlgari': 'bulgari', 'tiffany': 'tiffanyco'}
    available = {}
    for b in brands:
        if b['wearability'] not in ('fashion', 'jewelry_watch'):
            continue
        name = b['name']
        en, cn = name.rsplit(' ', 1)
        for token in (en, cn, name):
            aliases[key(token)] = key(en)
        available[key(en)] = (name, b['wearability'])
    master = {aliases.get(key(s), key(s)) for row in styles
              for side in ('mensBrands', 'womenBrands') for s in row.get(side, [])}
    return aliases, {k: dict(name=n, category=c, outside=k not in master)
                     for k, (n, c) in available.items()}


def validate(p, *, archived=False, references=None):
    mode = p['mode']
    require(mode in ('style', 'top50', 'wardrobe'), 'mode')
    extras = p.get('show_sections', [])
    choices = ('hair','review') if mode == 'wardrobe' else ('hair','review','white')
    require(isinstance(extras, list) and all(x in choices for x in extras)
            and len(set(extras)) == len(extras), 'show_sections')
    for field in ('scene', 'weather', 'preferences', 'choice_reason'):
        require(meaningful(p.get(field)), field)
    if not archived or 'selection' in p:
        from selection import verify
        verify(p, references, legacy=archived)
    minimum = 1 if (mode == 'wardrobe' or p.get('selection',{}).get('locked')) and not p.get('selection',{}).get('target') else 2
    require(isinstance(p['concepts'], list) and len(p['concepts']) >= minimum and
            all(meaningful(x) for x in p['concepts']) and
            len({key(x) for x in p['concepts']}) >= minimum, '请核对不同构思及衣橱余量')
    require(type(p['choice']) is int and 0 <= p['choice'] < len(p['concepts']), 'choice')
    for field in AXES:
        require(meaningful(p['aesthetic'].get(field)), 'aesthetic.' + field)
    hair = p['hair']
    for field in ('baseline', 'now', 'future', 'selected', 'reason', 'maintenance'):
        require(meaningful(hair.get(field)), 'hair.' + field)
    require(hair['action'] in ('调整', '保留', '留长预览', '回退'), 'hair.action')
    require(isinstance(p['items'], dict) and p['items'], '缺少单品')
    require(isinstance(p.get('recent'), list), 'recent')
    names, brands, results = set(), [], {}
    aliases, brand_pool = pool(legacy=archived) if mode == 'top50' else ({}, {})
    from g_picks import policy
    for ident, item in p['items'].items():
        policy(item, mode, p.get('strict_top50',False), archived)
        require(re.fullmatch(r'[a-z][a-z0-9_]*', ident) and
                not ident.startswith(('compare_', 'white_')) and ident not in
                {'original', 'candidate', 'delivery', 'plan', 'design_review'}, '单品编号不合法')
        for f in ('label', 'type', 'source', 'feature'):
            require(meaningful(item.get(f)), ident + '.' + f)
        require(item['area'] in ZONES and key(item['label']) not in names, ident + '.area/label')
        names.add(key(item['label']))
        if mode == 'wardrobe':
            require(item.get('owned') is True, '衣橱只能用自有衣物')
            continue
        require(meaningful(item.get('brand')), ident + '.brand')
        b = key(item['brand'])
        if mode == 'top50':
            b = aliases.get(b, b)
            edit = p.get('selection',{})
            if archived:
                require(b in brand_pool, '旧档品牌未匹配 ' + ident)
                if not brand_pool[b]['outside']:
                    require(meaningful(item.get('difference')), '母表重叠，说明独特设计 ' + ident)
                results[ident] = brand_pool[b]
            elif edit.get('target') and ident != edit['target'] and not item.get('board'):
                # verify() has frozen both the historical record and its file.
                results[ident] = dict(name=item['brand'],board='frozen_prior',outside=False)
            else:
                from g_boards import eligible
                results[ident] = eligible(item,p.get('gender'),aliases,brand_pool)
        brands.append(b)
    if mode == 'top50':
        require(meaningful(p.get('signature')), '说明主打品类、廓形和鞋包')
        if not p.get('selection',{}).get('target') and not any(x['outside'] for x in results.values()):
            require(meaningful(p.get('outside_reason')), '说明未采用表外款的适配原因')
        for last in p['recent'][:3]:
            previous = sorted(aliases.get(key(x), key(x)) for x in last['brands'])
            if previous == sorted(brands) or key(last['signature']) == key(p['signature']):
                require(meaningful(p.get('novelty')), '换构思或说明具体差异，换货号不够')
    if mode != 'wardrobe':
        if p['budget'] is not None:
            budget = Decimal(str(p['budget']))
            require(budget.is_finite() and budget > 0, '预算请用正金额或不限')
    return results


def design_proof(plan, decision, author, original, references, *, archived=False):
    p, d = read(plan), read(decision)
    validate(p, archived=archived, references=references)
    if p.get('selection',{}).get('target'):
        require(p['selection']['original_sha256']==original, '微调须沿用同一原始基准')
    require(d['status'] == 'PASS' and d['independent'] is True and meaningful(d['reviewer_id'])
            and key(d['reviewer_id']) != key(author) and meaningful(d['observed']),
            '缺少独立方案审核或仍需返工')
    require(d['plan_sha256'] == digest(plan) and d['original_sha256'] == original
            and d['references'] == references and set(references) == set(p['items']),
            '原图、方案或单品与方案审核不一致')
    return p


def draft(args):
    p = read(args.plan)
    refs = {}
    for x in args.reference:
        ident, filename = x.split('=', 1)
        require(ident not in refs, '重复单品')
        refs[ident] = digest(filename)
    require(set(refs) == set(p['items']), '清单与参考不一致')
    info = validate(p, references=refs)
    if p['selection'].get('target'):
        require(p['selection']['original_sha256']==digest(args.original), '微调须沿用同一原始基准')
    if args.decision:
        require(args.author_id, 'missing author')
        design_proof(args.plan, args.decision, args.author_id, digest(args.original), refs)
        return dict(status='DESIGN_RECORDS_ONLY', top50=info)
    require(args.out, 'missing --out')
    d = dict(status='PENDING', independent=False, reviewer_id='', observed='',
             plan_sha256=digest(args.plan), original_sha256=digest(args.original),
             references=refs)
    with args.out.open('x', encoding='utf-8') as stream:
        json.dump(d, stream, indent=2, ensure_ascii=False)
    return dict(status='AWAITING_DESIGN_REVIEW', top50=info)


def record(args):
    entry = dict(utc=datetime.now(timezone.utc).isoformat(), stage=args.stage, note=args.note)
    if args.stage in ('blocked', 'repair', 'feedback', 'revoked'):
        require(meaningful(args.note), '记录问题、范围及下一步')
    if args.package:
        entry.update(package=str(args.package.resolve()), sha256=digest(args.package))
    with args.log.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(entry, ensure_ascii=False) + '\n')
    return entry


def resume(path):
    rows = [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines() if x.strip()]
    require(rows, '没有记录')
    first, last = (datetime.fromisoformat(x['utc']) for x in (rows[0], rows[-1]))
    info = dict(last=rows[-1], elapsed_to_last_event=(last-first).total_seconds(),
                repairs=sum(x['stage'] == 'repair' for x in rows),
                interruptions=sum(x['stage'] == 'blocked' for x in rows),
                events=[x for x in rows if x['stage'] in ('feedback', 'repair', 'revoked', 'blocked')],
                next='重开原照，复核记录和未解决事项，不能据此签发合格')
    recent = next((x for x in reversed(rows) if 'package' in x), None)
    if recent:
        info['last_package'] = recent['package']
        info['unchanged'] = (Path(recent['package']).is_file() and
                             digest(recent['package']) == recent['sha256'])
        if info['unchanged']:
            info['changed_files'] = [k for k,v in read(recent['package'])['files'].items()
                                     if not Path(v['path']).is_file() or digest(v['path']) != v['sha256']]
    return info


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest='command', required=True)
    listing = subs.add_parser('pool')
    listing.add_argument('--board',choices=('men','women','jewelry_watch','shoes_bags'))
    listing.add_argument('--outside',action='store_true')
    listing.add_argument('--summary',action='store_true')
    setup = subs.add_parser('prepare')
    for field in ('plan', 'original'):
        setup.add_argument('--'+field, type=Path, required=True)
    setup.add_argument('--out', type=Path)
    setup.add_argument('--decision', type=Path)
    setup.add_argument('--author-id')
    setup.add_argument('--reference', action='append', required=True)
    log = subs.add_parser('mark')
    log.add_argument('log', type=Path)
    log.add_argument('stage', choices=STEPS)
    log.add_argument('--note', default='')
    log.add_argument('--package', type=Path)
    subs.add_parser('resume').add_argument('log', type=Path)
    a = cli.parse_args()
    try:
        from g_boards import directory
        value = {'pool': lambda: directory(a.board, a.outside, a.summary), 'prepare': lambda: draft(a),
                 'mark': lambda: record(a), 'resume': lambda: resume(a.log)}[a.command]()
        print(json.dumps(value, ensure_ascii=False, indent=2))
    except (KeyError, ValueError, AttributeError, TypeError, OSError, ArithmeticError) as exc:
        sys.exit('BLOCKED: '+str(exc))
