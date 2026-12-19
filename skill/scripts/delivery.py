"""Check the actual outgoing Markdown against the approved item manifest."""
import re
import argparse
import json
from decimal import Decimal
from pathlib import Path
from urllib.parse import unquote
from design import digest, key, read, validate
from choices import MENU

TITLES = ('搭配思路', '本人全身试穿', '人脸并排比对', '品牌真款单品表', '品牌真实同款全貌图',
          '发型设计方案卡', '独立质检报告', '平替预算及搜款表', '平替白底搜款图', '下一步')
CLOSET = ('衣橱盘点', '搭配思路', '备选组合', '本人全身试穿', '人脸并排比对',
          '发型设计方案卡', '独立质检报告', '下一步')
# Keep stable semantic indices for the original template, independent of visible numbering.
EXTRAS = {TITLES[5]: 'hair', TITLES[6]: 'review', TITLES[8]: 'white'}
PRIVATE_LABELS = {
    'hair': r'发型(?:设计)?方案卡|发型卡|理发店话术|给理发师(?:说|的话)',
    'review': r'(?:独立)?(?:质检|终审)(?:报告|结论)|整手袖口对照|人脸部位[|｜]',
    'white': r'白底(?:单品|搜款|合辑|合集)?图|白底[.](?:png|jpe?g|webp)',
}
TABLE_A = '部位 品牌·品名 货号/色号 官网价 尺码建议 渠道/链接'.split()
TABLE_B = '部位 款式 分摊价 搜款关键词 尺码建议'.split()
LEGACY_OPTIONS = ('收藏.*(换|其他)', '同风格', '微调|局部', '63.*3', '结束|汇总', '收藏.*同风格', 'top50', '衣橱')
AMOUNT = r'([0-9]+(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)'
UNRESOLVED = re.compile(r'待(?:复核|核查|审查|视觉核验)|暂不合格|不合格|未通过|未解决|未过审|未完成|不通过|(?<![a-z])(?:pending|hold|fail(?:ed)?|reject)(?![a-z])', re.I)
LINK = re.compile(r'(!?)\[([^\]]*)\]\(([^)\s]+)\)')


def unresolved(line):
    matches = list(UNRESOLVED.finditer(line))
    if not matches:
        return False
    last = matches[-1]
    return not (len(matches)==1 and re.search('首版|初版|旧版|上一版|原先|此前|曾经|历史',line[:last.start()])
                and re.search('已修复|已更正|已解决|已消除|复审通过',line[last.end():]))


def clean(s):
    return re.sub(r'[\s*]', '', s).replace('／', '/').replace('，', ',')


def amount(raw):
    return Decimal(raw.replace(',', ''))


def tables(text):
    found = []
    for block in re.findall(r'(?m)(?:^\|[^\n]*\|[ \t]*(?:\n|$)){2,}', text):
        rows = [[clean(c) for c in row.strip().strip('|').split('|')]
                for row in block.strip().splitlines()]
        if len(rows[1]) == len(rows[0]) and all(re.fullmatch(':?-{2,}:?', x) for x in rows[1]):
            found.append((rows[0], rows[2:]))
    return found


def check(text, plan, files=None, *, archived=False, legacy_menu=False):
    """files=None is a draft lint only. The release check always supplies files."""
    errors = []
    def expect(condition, tag):
        if not condition:
            errors.append(tag)
    raw = re.sub(r'<!--.*?-->|^\x60{3}.*?^\x60{3}.*?$', '', text.replace('\r',''), flags=re.S|re.M)
    closet = plan['mode'] == 'wardrobe'
    scope = CLOSET if closet else TITLES
    # Only prior sealed packages use the old, expanded presentation.
    shown = set(EXTRAS.values()) if archived else set(plan.get('show_sections', []))
    titles = tuple(t for t in scope if t not in EXTRAS or EXTRAS[t] in shown)
    for name, pattern in PRIVATE_LABELS.items():
        if name not in shown:
            expect(not re.search(pattern, clean(unquote(raw)), re.I), '含隐藏内容:'+name)
    if files and not archived:
        hidden = {v['sha256'] for k, v in files.items()
                  if (k.startswith('white_') and 'white' not in shown)
                  or (k.startswith('compare_hand') and 'review' not in shown)}
        for _, _, url in LINK.findall(raw):
            if url.startswith('sandbox:/'):
                path = Path(unquote(url.removeprefix('sandbox:')))
                if path.is_file():
                    expect(digest(path) not in hidden, '引用了隐藏的内部图片')
    chunks = re.split(r'(?m)^#{1,4}[ \t]+([^\n]+)$', raw)
    present, sections = [], {}
    for head, body in zip(chunks[1::2], chunks[2::2]):
        tag = next((t for t in scope if t in clean(head)), None)
        if tag:
            present.append(tag)
            sections[tag] = body.strip()
        elif present:
            sections[present[-1]] += '\n' + body
    expect(tuple(present) == titles, '栏目缺失、重复或顺序错误')
    for tag in titles:
        expect(sections.get(tag, '').strip() not in ('', '略', '待填', '—', '...'), '缺正文:'+tag)
    sec = lambda i: sections.get(TITLES[i], '')
    items = {clean(v['label']): (k, v) for k, v in plan['items'].items()}
    expect(items and len(items) == len(plan['items']), '单品清单')
    brief = sec(0)
    for word in ('肩|腿|腰|胯|胸|身材|体型|比例', '色|黑|白|灰|棕|蓝|绿|粉|红'):
        expect(re.search(word, brief), '搭配依据:'+word)
    expect(re.search('版|定稿|返工', sec(1)), '试穿版本')
    def assets(n, inline=True):
        return [(name, path) for bang,name,path in LINK.findall(sec(n))
                if bool(bang) == inline and re.search(r'\.(?:png|jpe?g|webp)(?:\?.*)?$', path, re.I)]
    seen = set()
    def bind(matches, role):
        expect(len(matches) == 1, '缺图或角色不唯一:'+role)
        if len(matches) != 1:
            return
        target = matches[0][1]
        token = target
        if files is not None:
            path = Path(unquote(target.removeprefix('sandbox:')))
            if not target.startswith('sandbox:/') or not path.is_file() or role not in files:
                errors.append('图片不可用:'+role)
                return
            token = digest(path)
            expect(token == files[role]['sha256'], '图片版本错误:'+role)
        expect(token not in seen, '图片重复:'+role)
        seen.add(token)
    bind(assets(1), 'candidate')
    bind(assets(2), 'compare_face_final')
    if 'hair' in shown:
        hair = sec(5)
        for pattern in ('领口|领型', '发顶|头顶|顶部|长度', '方向|发流|向前|向后|侧后|前吹',
                        '纹理|发束', '发色|原生', '发泥|发蜡|造型品|免打理|不用产品',
                        '理发师|理发店', '保留|调整|预览|回退|采用|落地',
                        '吹|剪|梳|修|留到|留长|烫|推|抓|不动|维持'):
            expect(re.search(pattern, hair), '发型缺具体内容:'+pattern)
        expect(re.search('因为|为了|配合|适合|考虑|避开|沿着|保留.*[前后侧顶]|减少|呼应|控制|露出|理由|配高领|顺着|衬托|所以|依据', hair), '发型理由不足')
        if files is not None:
            expect(plan['hair']['action'] in hair and clean(plan['hair']['selected']) in clean(hair),
                   '发型未按已审方案交代')
    for line in re.split(r'[\n。！？]', raw):
        if unresolved(line):
            errors.append('当前有未决项:'+line[:46])
    if 'review' in shown:
        qa = sec(6)
        for word in ('原貌|人脸', '比例', '服装|图款|款式', '发型', '姿态|手势',
                     '指尖|指宽|指缝|手部不可见','袖口|手腕|腕袖|手部不可见','遮挡|不可见|限制|残留|未见新增'):
            expect(re.search(word, qa), '质检缺项:'+word)
        qtabs = tables(qa)
        expect(any('人脸' in h[0] and r and all(len(x)==len(h) and all(x) for x in r)
                   for h,r in qtabs), '人脸表')
        expect(any(('单品' in h[0] or '服装' in h[0]) and sorted(x[0] for x in r)==sorted(items)
                   and all(len(x)==len(h) and all(x) for x in r) for h,r in qtabs), '逐件核对表')
    if archived or legacy_menu:
        # Only rechecking signed v3/v4 output may use the old numeric list.
        pairs = re.findall(r'(?m)^[ \t]*([1-8])[.、)）][ \t]*([^\n]+)', sec(9))
        expect(''.join(n for n,_ in pairs)=='12345678' and
               all(re.search(pat,clean(s),re.I) for pat,(_,s) in zip(LEGACY_OPTIONS,pairs)), '菜单编号或用途')
    else:
        # Preserve all eight descriptions. Ignore only whitespace between lines.
        rows = [line.strip() for line in sec(9).splitlines() if line.strip()]
        expect(rows == MENU.splitlines(), '下一步必须原样使用固定 A–H 选项卡')
    if closet:
        expect(not any(x in raw for x in (TITLES[3],TITLES[4],TITLES[7],TITLES[8])), '衣橱混入购物栏目')
        for label in items:
            expect(label in clean(sections.get('衣橱盘点','')), '衣橱漏件:'+label)
        return errors
    bind(assets(4), 'compare_actual')
    if 'white' in shown:
        bind(assets(8), 'white_board')
        individual = assets(8,False)
        for label,(ident,_) in items.items():
            bind([(n,p) for n,p in individual if label in clean(n) and
                  not any(label in other and label!=other and other in clean(n) for other in items)],
                 'white_'+ident)
    sourced = plan['mode']=='top50' and (plan.get('selection',{}).get('g_mix') or any(
        x.get('extension_id') or x.get('pick_id') for x in plan['items'].values()))
    totals, wanted = [], plan['budget']
    for i,head in ((3,TABLE_A),(7,TABLE_B)):
        match = [r for h,r in tables(sec(i)) if h==head]
        if len(match)!=1:
            errors.append('表头或表数:'+head[1])
            continue
        rows = match[0]
        expect(sorted(x[0] for x in rows)==sorted(items), '清单不匹配:'+head[1])
        for row in rows:
            if len(row)!=len(head) or any(x in ('','—','-','待填','略','?','？') for x in row):
                errors.append('缺列或空值:'+head[1])
                continue
            if row[0] not in items:
                continue
            ident, detail = items[row[0]]
            if i==3:
                expect(key(detail['brand']) in key(row[1]) and key(detail['type']) in key(row[1]),
                       '品牌或品类与已审清单不符:'+ident)
                if sourced:
                    from g_picks import tag
                    marks = re.findall('〔(?:原榜|扩展榜|历史保留)[^〕]*〕',row[1])
                    expect(marks==[tag(detail)],'G 单品来源不符:'+ident)
                    if detail.get('extension_id') or detail.get('pick_id'):
                        expect(clean(detail['model']) in row[1]+row[2], 'G 具体款标识不符:'+ident)
            else:
                if wanted is None and row[2] in ('不限','不设上限','未分摊'):
                    continue
                m = re.fullmatch('[¥￥]?'+AMOUNT+'元?',row[2])
                if not m:
                    errors.append('金额格式:'+ident)
                    continue
                cost = amount(m[1])
                expect(cost>0 or detail.get('owned') is True, '零价缺自有依据:'+ident)
                if detail.get('allocation') is not None and 'selection' in plan:
                    expect(cost == Decimal(str(detail['allocation'])), '分摊与方案不符:'+ident)
                totals.append(cost)
    note = clean(sec(7))
    if wanted is not None:
        goals = re.findall(r'(?:目标预算|预算目标|预算上限)[为是共约人民币:：¥￥]*'+AMOUNT, note)
        expect(goals and all(amount(x)==Decimal(str(wanted)) for x in goals), '目标预算不符')
        expect(len(totals)==len(items) and sum(totals)<=Decimal(str(wanted)), '分摊缺项或超预算')
    sums = re.findall(r'(?:合计|总计|总额|分摊共)[为是共约人民币:：¥￥]*'+AMOUNT, note)
    expect(all(amount(x)==sum(totals) for x in sums), '合计与明细不符')
    if files is not None and wanted is not None:
        expect(sums, '缺实际分摊合计')
    return errors


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan', type=Path)
    parser.add_argument('draft', type=Path)
    opts = parser.parse_args()
    try:
        plan = read(opts.plan)
        validate(plan)
        errors = check(opts.draft.read_text(encoding='utf-8'), plan)
    except (ValueError, TypeError, OSError, KeyError, ArithmeticError, AttributeError) as exc:
        errors = [str(exc)]
    print(json.dumps(dict(stage='draft_only', issues=errors), ensure_ascii=False))
    raise SystemExit(int(bool(errors)))
