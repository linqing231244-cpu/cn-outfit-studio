"""Optional close-call ranking. No file writes, images, or global user defaults."""
from collections import Counter
from design import require, meaningful, key


def tag_id(t):
    return '='.join(key(part) for part in t.split('='))


def profile(events, person):
    """Deduplicate by original look, even for a repeated presentation."""
    require(meaningful(person), '缺本人代号')
    latest, removed = {}, set()
    for e in events:
        if e.get('person') != person or e.get('defect'):
            continue
        action = e.get('action')
        if action not in ('rating', 'revoke'):
            continue
        look = e.get('look')
        require(meaningful(look), '缺原造型编号')
        if action == 'revoke':
            removed.add(look)
            continue
        value = e.get('value')
        require(value in ('love','like','neutral','dislike','strong_dislike'), '仅接受明确绝对评价')
        tags = e.get('tags', [])
        require(isinstance(tags,list) and all(meaningful(t) and t.count('=')==1
                and all(key(v) for v in t.split('=')) for t in tags), '缺可见特征')
        latest[look] = (value, {tag_id(t) for t in tags})
    counts = Counter()
    for look,(v,tags) in latest.items():
        if look not in removed and v in ('love','like'):
            counts.update(tags)
    return sorted(t for t,n in counts.items() if n>=2)


def choose(ratings, outcomes, rows, learned, signals):
    """Preserve all eligibility decisions and prior tie-breaking, cap bonus at 4."""
    best = max(ratings)[0][0]
    require(isinstance(learned,list) and all(meaningful(t) for t in learned),'融合偏好格式')
    eligible = set(learned) - {tag_id(t) for t in signals}
    def rank(entry):
        base, i, _, _ = entry
        out, row = outcomes[i],rows[i]
        if best - base[0] > 16:
            return (base[0],base)
        hit = sorted(eligible & {tag_id(t) for t in row['tags']})
        tonal = row.get('tonal',False)
        require(type(tonal) is bool and (not tonal or meaningful(row.get('tonal_reason'))),
                '同色渐变须有实物色阶依据')
        fresh = out['axes'][-1] == 4
        bonus = 2*bool(hit) + int(tonal) + int(fresh)
        out.update(fusion_hits=hit, tonal=tonal, fresh=fresh, fused=base[0]/4+bonus)
        return (base[0]+4*bonus,base)
    return max(ratings,key=rank)
