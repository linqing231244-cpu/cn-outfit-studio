"""Render the fixed try-on menu and disambiguate short actions and style codes."""
import argparse
import json
from pathlib import Path
import re
import unicodedata

REF = Path(__file__).resolve().parents[1] / 'references'
MENU = (REF / 'next_steps.md').read_text(encoding='utf-8').strip()
ACTIONS = ('save_switch', 'restyle', 'edit_one', 'catalog', 'wishlist', 'save_restyle',
           'top50', 'wardrobe')
CODES = dict(zip('ABCDEFGH', ACTIONS))
if re.findall(r'^- \*\*([A-H])\. ', MENU, re.M) != list(CODES):
    raise ValueError('A–H 菜单缺项或顺序错误')


def catalog():
    data = json.loads((REF / 'style_master_table.json').read_text(encoding='utf-8'))
    rows = sorted(data['styles'], key=lambda item: item['no'])
    colors = data['colorDimensions']
    if [row['no'] for row in rows] != list(range(1, 64)) or len(set(colors)) != 3:
        raise ValueError('请检查风格母表的编号和色彩维度')
    return rows, dict(zip('ABC', colors))


def directory():
    rows, colors = catalog()
    body = ['## 风格目录', '']
    for start in range(0, 63, 7):
        body.extend(['｜'.join(f"{r['no']} {r['name_cn']}" for r in rows[start:start+7]), ''])
    body.extend(['## 色彩维度', '', '｜'.join(f'+{k} {v}' for k, v in colors.items()),
                 '', '可直接选风格编号，也可附加配色，例如 11+C。'])
    return '\n'.join(body)


def resolve(reply):
    """Recognize only explicit shortcuts. Never save, generate or change a look here."""
    s = unicodedata.normalize('NFKC', reply).strip().upper()
    if s in CODES:
        return {'action': CODES[s]}
    m = re.fullmatch(r'(0?[1-9]|[1-5][0-9]|6[0-3]|G)?(?:\s*(?:\+|➕)\s*([ABC]))?', s)
    if not m or not any(m.groups()):
        return None
    code, color = m.groups()
    styles, colors = catalog()
    if code is None:
        result = {'action': 'color'}
    elif code == 'G':
        result = {'action': CODES['G']}
    else:
        result = {'action': 'style', 'no': int(code), 'style': styles[int(code)-1]['name_cn']}
    if color:
        result['color'] = colors[color]
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    opts = parser.add_mutually_exclusive_group()
    opts.add_argument('--directory', action='store_true')
    opts.add_argument('--resolve')
    args = parser.parse_args()
    if args.directory:
        print(directory())
    elif args.resolve is not None:
        print(json.dumps(resolve(args.resolve), ensure_ascii=False))
    else:
        print(MENU)
