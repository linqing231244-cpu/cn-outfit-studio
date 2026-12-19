#!/usr/bin/env python3
"""Prepare freshly read source comparisons and check an independent review record.

This checks evidence bookkeeping, NOT anatomy, visual quality, or honest viewing.
"""
import argparse
import delivery
from design import design_proof, meaningful, key as normalize, require, read
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from uuid import uuid4

HAND = ('fingertips', 'finger_width', 'finger_length_axis', 'joint_bends',
        'finger_gaps', 'folded_contour', 'hand_surface',
        'wrist_cuff', 'edge_transition', 'detail_quality', 'global_gesture')
CORE = ('source_visual', 'face', 'proportions_background', 'garments',
        'hair', 'pose', 'junctions', 'hand_restoration')


def rejected_hand_hashes():
    registry = Path(__file__).resolve().parents[1] / 'references/rejected_hand_assets.json'
    return {item['sha256'] for item in json.loads(registry.read_text())['assets']}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def review_keys(stage, wardrobe, schema=8):
    core = CORE + (('skin_realism',) if schema >= 8 else ())
    if stage == 'outfit':
        return core
    return core + (('delivery_complete',) if wardrobe else ('white_images', 'delivery_complete'))


def load_design(files, author, items, *, archived):
    return design_proof(files['plan']['path'], files['design_review']['path'], author,
                        files['original']['sha256'], {k: files[k]['sha256'] for k in items},
                        archived=archived)


def binding(package):
    fields = ('schema_version', 'stage', 'package_id', 'author_id', 'source_read_at',
              'source_lookup', 'dimensions', 'files', 'open_issues', 'hand_restoration', 'items', 'prior')
    return hashlib.sha256(json.dumps({k:package[k] for k in fields}, sort_keys=True).encode()).hexdigest()


def verify_prior(pack):
    prior = pack.get('prior')
    require(prior and set(prior)=={'package','review'}, 'final requires outfit package and review')
    for f in prior.values():
        require(digest(f['path'])==f['sha256'], 'prior review changed')
    old = read(prior['package']['path'])
    if pack['schema_version'] >= 6:
        require(old['schema_version'] == pack['schema_version'], '请先完成当前版本的上身审核')
    require(old.get('stage') == 'outfit' and old['package_id'] != pack['package_id'], 'wrong prior stage')
    result = check(old, read(prior['review']['path']))
    require(result['release']=='ALLOWED_RECORDS_ONLY','invalid outfit review '+str(result['reasons']))
    require(set(old['items']) == set(pack['items']) and old['author_id']==pack['author_id']
            and old['hand_restoration']==pack['hand_restoration'], 'changed author, items or hand restoration')
    for k,v in old['files'].items():
        require(k in pack['files'] and pack['files'][k]['sha256']==v['sha256'], 'changed outfit material: '+k)
    require(set(old['open_issues']) <= set(pack['open_issues']), 'prior issues dropped')


def material(path):
    absolute = str(Path(path).resolve())
    return {'path': absolute, 'sha256': digest(absolute)}


def prepare(args):
    from PIL import Image
    root = Path(args.source_dir).resolve()
    if Path(args.source_name).name != args.source_name:
        raise ValueError('source-name must be an original filename, not a path')
    found = sorted(p for p in root.rglob(args.source_name) if p.is_file())
    if len(found) != 1:
        raise ValueError(f'Original lookup ambiguous or missing: {len(found)} matches')
    original = found[0]
    if digest(original) != args.expected_source_sha.lower():
        raise ValueError('Original differs from the registered upload')
    candidate = Path(args.candidate).resolve()
    out = Path(args.out).resolve()
    if out.exists():
        raise ValueError('Use a new output directory for every review round')
    regions = json.loads(Path(args.regions).read_text())
    if not isinstance(regions, dict) or not {'face', 'hand', 'torso_thigh', 'feet'} <= regions.keys():
        raise ValueError('Current face, complete hand, torso_thigh and feet regions required')
    # Decode the original itself for EVERY new invocation; do not open an old crop.
    with Image.open(original) as im:
        source = im.convert('RGB').copy()
    with Image.open(candidate) as im:
        current = im.convert('RGB').copy()
    if source.size != current.size:
        raise ValueError('Canvas mismatch; do not resize the whole person to pass review')
    w, h = source.size
    for name, box in regions.items():
        if not name.replace('_', '').isalnum() or not isinstance(box, list) or len(box) != 4:
            raise ValueError('Invalid region')
        if any(type(x) is not int for x in box):
            raise ValueError('Region coordinates must be integers')
        a, b, c, d = box
        if not (0 <= a < c <= w and 0 <= b < d <= h):
            raise ValueError(f'Region outside source: {name}')
    require(not {'full','hand_4x','actual','face_final'} & set(regions), 'reserved comparison name')
    paths = {'original': original, 'candidate': candidate, 'plan': Path(args.plan).resolve(),
             'design_review': Path(args.design_review).resolve()}
    for value in args.reference or []:
        key, path = value.split('=', 1)
        if not key or key in paths or key.startswith(('compare_', 'white_')) or key in ('white_board', 'delivery'):
            raise ValueError('Duplicate or empty reference name')
        paths[key] = Path(path).resolve()
    for value in args.evidence or []:
        key, path = value.split('=', 1)
        if not key or key in paths or (key not in ('delivery', 'white_board') and
                (not key.startswith('compare_') or key[8:] in set(regions)|{'full','hand_4x'})):
            raise ValueError('Use compare_ prefix for supplemental evidence without overwriting crops')
        paths[key] = Path(path).resolve()
    reference_keys = [value.split('=', 1)[0] for value in args.reference or []]
    require(reference_keys, 'empty item list')
    plan = design_proof(paths['plan'], paths['design_review'], args.author_id, digest(original),
                        {k:digest(paths[k]) for k in reference_keys})
    wardrobe = plan['mode']=='wardrobe'
    for k in reference_keys:
        if not wardrobe or plan['items'][k].get('text_only') is not True:
            with Image.open(paths[k]) as reference:
                reference.verify()
        else:
            require(paths[k].read_text(encoding='utf-8').strip(), 'empty wardrobe description')
    prior = {}
    if args.stage == 'final':
        require(args.outfit_package and args.outfit_review, 'need prior outfit evidence')
        prior = {'package': material(args.outfit_package), 'review': material(args.outfit_review)}
        require('delivery' in paths and paths['delivery'].read_text(encoding='utf-8').strip(), 'empty delivery')
    else:
        require(not {'delivery','white_board'} & set(paths), 'outfit must precede white images')
    whites = {}
    for value in args.white_reference or []:
        key, path = value.split('=', 1)
        if key in whites or key not in reference_keys or 'white_' + key in paths:
            raise ValueError('Each white image must name exactly one real reference item')
        whites[key] = Path(path).resolve()
        paths['white_' + key] = whites[key]
    if wardrobe or args.stage != 'final':
        require(not whites and 'white_board' not in paths, 'no white images for this stage or mode')
    if args.stage == 'final' and not wardrobe and not {'white_board', 'delivery'} <= paths.keys():
        raise ValueError('Final package needs white_board and delivery evidence')
    if args.stage == 'final' and not wardrobe and set(whites) != set(reference_keys):
        raise ValueError('Final package needs an individual white image for every item')
    for white in whites.values():
        with Image.open(white) as picture:
            require(picture.width == picture.height, 'white reference must be square')
            picture.verify()
    files = {key: {'path': str(path), 'sha256': digest(path)} for key, path in paths.items()}
    hand_assets = [{'path': str(Path(path).resolve()), 'sha256': digest(path)}
                   for path in args.hand_asset or []]
    if any(item['sha256'] in rejected_hand_hashes() for item in hand_assets):
        raise ValueError('Rejected hand mask/foreground asset; do not reuse or rename it')
    for name, meta in files.items():
        if name == 'white_board' or name.startswith('compare_'):
            with Image.open(meta['path']) as supplemental:
                supplemental.verify()
    out.mkdir(parents=True)
    comparisons = {}
    for name, box in {'full': [0, 0, w, h], **regions}.items():
        a, b, c, d = box
        left, right = source.crop(box), current.crop(box)
        pair = Image.new('RGB', ((c-a)*2+12, d-b), 'white')
        pair.paste(left, (0, 0)); pair.paste(right, (c-a+12, 0))
        path = out / f'{name}-native.png'
        pair.save(path)
        comparisons[name] = str(path)
        files[f'compare_{name}'] = {'path': str(path), 'sha256': digest(path)}
        if name == 'hand':
            path = out / 'hand-4x.png'
            pair.resize((pair.width*4, pair.height*4), Image.Resampling.NEAREST).save(path)
            files['compare_hand_4x'] = {'path': str(path), 'sha256': digest(path)}
    if 'compare_face_final' not in files:
        files['compare_face_final'] = files['compare_face']
    checks = {key: {'status': 'PENDING', 'observed': '', 'evidence': []}
              for key in review_keys(args.stage, wardrobe)}
    issue_ids = args.issue or []
    if len(issue_ids) != len(set(issue_ids)):
        raise ValueError('Duplicate issue ID')
    package = {'schema_version': 8, 'items': reference_keys, 'prior': prior, 'package_id': str(uuid4()), 'stage': args.stage,
               'author_id': args.author_id, 'source_read_at': datetime.now(timezone.utc).isoformat(),
               'source_lookup': {'root': str(root), 'name': args.source_name, 'matches': 1},
               'dimensions': [w, h], 'files': files, 'comparisons': comparisons,
               'open_issues': issue_ids,
               'hand_restoration': {'method': args.hand_method, 'assets': hand_assets},
               'limits': 'Fresh decoding is recorded, but actual visual viewing remains mandatory.'}
    if args.stage == 'final':
        verify_prior(package)
        errors = delivery.check(paths['delivery'].read_text(encoding='utf-8'), plan, files)
        require(not errors, 'delivery: ' + ', '.join(errors))
    write_json(out / 'package.json', package)
    template = {'binding': binding(package), 'package_id': package['package_id'], 'reviewer_role': 'C', 'reviewer_id': '',
                'independent': False, 'overall': 'PENDING', 'checks': checks,
                'hand_checks': {key: {'status': 'PENDING', 'observed': '', 'evidence': []} for key in HAND},
                'item_reviews': {value.split('=', 1)[0]: {'status': 'PENDING', 'observed': '', 'evidence': []}
                                 for value in args.reference or []},
                'white_item_reviews': {key: {'status': 'PENDING', 'observed': '', 'evidence': []} for key in whites},
                'issue_resolutions': {key: {'status': 'PENDING', 'observed': '', 'evidence': []} for key in issue_ids},
                'unobservable_limits': []}
    write_json(out / 'c-review.json', template)
    return {'status': 'PREPARED_NOT_REVIEWED', 'package': str(out / 'package.json')}


def check(package, review):
    try:
        return checked(package, review)
    except (KeyError, OSError, ValueError, TypeError, AttributeError, ArithmeticError) as exc:
        return {'release': 'BLOCKED', 'reasons': ['invalid_evidence: '+str(exc)]}


def checked(package, review):
    errors = []
    if not isinstance(package, dict) or not isinstance(review, dict):
        return {'release': 'BLOCKED', 'reasons': ['records_must_be_objects']}
    if package.get('schema_version') not in (3, 4, 5, 6, 7, 8):
        return {'release': 'BLOCKED', 'reasons': ['unsupported_package_schema']}
    require(review.get('binding')==binding(package), 'review package changed')
    if not package.get('package_id') or review.get('package_id') != package['package_id']:
        errors.append('stale_or_wrong_review_round')
    if (not package.get('author_id') or review.get('reviewer_role') != 'C' or review.get('independent') is not True
            or not review.get('reviewer_id') or normalize(review['reviewer_id']) == normalize(package['author_id'])):
        errors.append('independent_reviewer_missing')
    if review.get('overall') != 'PASS':
        errors.append('overall_not_pass')
    files = package.get('files', {})
    restoration = package.get('hand_restoration', {})
    method = restoration.get('method')
    assets = restoration.get('assets', [])
    if method not in ('unmodified_source', 'source_matte'):
        errors.append('hand_restoration_method_unknown_or_generated')
    if method == 'source_matte' and not assets:
        errors.append('hand_matte_provenance_missing')
    if not isinstance(assets, list):
        errors.append('invalid_hand_asset_records')
    else:
        rejected = rejected_hand_hashes()
        for item in assets:
            try:
                actual = digest(item['path'])
                if item['sha256'] != actual:
                    errors.append('hand_asset_changed_after_review')
                if actual in rejected or item['sha256'] in rejected:
                    errors.append('rejected_hand_asset')
            except (OSError, KeyError, TypeError):
                errors.append('missing_or_invalid_hand_asset')
    required_files = {'original', 'candidate', 'compare_full', 'compare_face', 'compare_hand',
                      'compare_hand_4x', 'compare_torso_thigh', 'compare_feet'}
    items = package['items']
    require(isinstance(items, list) and items and len(items)==len(set(items)), 'empty or duplicate items')
    plan = load_design(files, package['author_id'], items, archived=package['schema_version'] < 7)
    wardrobe = plan['mode']=='wardrobe'
    required_files |= {'plan','design_review','compare_face_final'} | set(items)
    if package.get('stage') == 'final':
        verify_prior(package)
        required_files.add('delivery')
        if not wardrobe:
            required_files |= {'white_board', 'compare_actual'}
        errors += delivery.check(Path(files['delivery']['path']).read_text(encoding='utf-8'),
                                 plan, files, archived=package['schema_version'] == 3,
                                 legacy_menu=package['schema_version'] == 4)
    elif package.get('stage') != 'outfit':
        errors.append('invalid_stage')
    if not required_files <= files.keys():
        errors.append('missing_current_comparison_materials')
    if not package.get('source_read_at') or package.get('source_lookup', {}).get('matches') != 1:
        errors.append('fresh_original_lookup_receipt_missing')
    for key, value in files.items():
        try:
            if digest(value['path']) != value['sha256']:
                errors.append('file_changed_after_review:' + key)
        except (OSError, KeyError, TypeError):
            errors.append('missing_or_invalid_file:' + key)
    def review_fields(group, names):
        values = review.get(group, {})
        for name in names:
            value = values.get(name, {}) if isinstance(values, dict) else {}
            if value.get('status') != 'PASS':
                errors.append(f'{group}.{name}:not_pass')
            if not meaningful(value.get('observed')):
                errors.append(f'{group}.{name}:observation_missing')
            if delivery.unresolved(str(value.get('observed',''))):
                errors.append(f'{group}.{name}:unresolved')
            evidence = value.get('evidence', [])
            if not isinstance(evidence, list) or not evidence or any(x not in files for x in evidence):
                errors.append(f'{group}.{name}:evidence_missing_or_unknown')
    keys = review_keys(package['stage'], wardrobe, package['schema_version'])
    review_fields('checks', keys)
    review_fields('hand_checks', HAND)
    restoration_proof = review.get('checks', {}).get('hand_restoration', {}).get('evidence', [])
    if not isinstance(restoration_proof, list) or not {'original', 'compare_hand', 'compare_hand_4x'} <= set(restoration_proof):
        errors.append('hand_restoration:source_and_full_hand_views_required')
    source_proof = review.get('checks', {}).get('source_visual', {}).get('evidence', [])
    if not isinstance(source_proof, list) or not {'original', 'candidate', 'compare_full'} <= set(source_proof):
        errors.append('source_visual:original_and_current_view_evidence_required')
    for key in HAND:
        proof = review.get('hand_checks', {}).get(key, {}).get('evidence', [])
        wanted = {'compare_full'} if key == 'global_gesture' else {'compare_hand', 'compare_hand_4x'}
        if not isinstance(proof, list) or not wanted <= set(proof):
            errors.append('hand_checks.' + key + ':current_views_required')
    def proof(group, name, roles):
        given = review.get(group, {}).get(name, {}).get('evidence', [])
        if not set(roles) <= set(given):
            errors.append(group+'.'+name+':wrong_evidence:'+','.join(sorted(set(roles)-set(given))))
    evidence_map = {
        'face': ['original','compare_face'],
        'proportions_background': ['compare_full','compare_torso_thigh','compare_feet'],
        'hair': ['original','compare_face','compare_full','plan'],
        'garments': ['candidate','compare_torso_thigh','plan'],
        'pose': ['compare_full','compare_hand','compare_feet'],
        'junctions': ['compare_face','compare_hand_4x','compare_torso_thigh','compare_feet']}
    if 'skin_realism' in keys:
        evidence_map['skin_realism'] = ['original','candidate','compare_face','compare_full']
        if package['stage']=='final':
            evidence_map['skin_realism'].append('compare_face_final')
    for name, wanted in evidence_map.items():
        proof('checks', name, wanted)
    review_fields('item_reviews', items)
    for ident in items:
        area = 'compare_'+plan['items'][ident]['area']
        proof('item_reviews', ident, [ident, 'candidate', area])
    for group, allowed in [('checks',keys), ('hand_checks',HAND), ('item_reviews',items),
            ('issue_resolutions', package['open_issues']),
            ('white_item_reviews',items if package['stage']=='final' and not wardrobe else [])]:
        if set(review.get(group,{})) != set(allowed):
            errors.append(group+':missing_or_extraneous_decisions')
    if package['stage']=='final':
        proof('checks','delivery_complete',['delivery','compare_face_final','candidate','plan']+
              ([] if wardrobe else ['white_board','compare_actual']))
        if not wardrobe:
            proof('checks','white_images',['white_board']+['white_'+k for k in items])
    if package.get('stage') == 'final' and not wardrobe:
        review_fields('white_item_reviews', items)
        for key in items:
            white_key = 'white_' + key
            if white_key not in files:
                errors.append('individual_white_file_missing:' + key)
            white_proof = review.get('white_item_reviews', {}).get(key, {}).get('evidence', [])
            if not isinstance(white_proof, list) or not {key, white_key} <= set(white_proof):
                errors.append('white_item_reviews.' + key + ':real_and_white_evidence_required')
    review_fields('issue_resolutions', package.get('open_issues', []))
    for issue in package['open_issues']:
        area, _, detail = issue.partition(':')
        zones = {'hand':'compare_hand_4x','hair':'compare_face','face':'compare_face',
                 'feet':'compare_feet','torso_thigh':'compare_torso_thigh',
                 'full':'compare_full','delivery':'delivery','white':'white_board'}
        if area not in zones or not meaningful(detail):
            errors.append('issue_requires_zone_and_description:'+issue)
        else:
            proof('issue_resolutions', issue, [zones[area], 'candidate'])
    return {'release': 'BLOCKED' if errors else 'ALLOWED_RECORDS_ONLY', 'reasons': errors,
            'limits': 'This validates records and hashes, not visual truth or independence by itself.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    prep = sub.add_parser('prepare')
    for arg in ('source-dir', 'source-name', 'expected-source-sha', 'candidate', 'regions', 'author-id', 'plan', 'design-review', 'out'):
        prep.add_argument('--' + arg, required=True)
    prep.add_argument('--outfit-package')
    prep.add_argument('--outfit-review')
    prep.add_argument('--stage', choices=('outfit', 'final'), default='outfit')
    prep.add_argument('--hand-method', choices=('unknown', 'unmodified_source', 'source_matte', 'generated'), default='unknown')
    prep.add_argument('--hand-asset', action='append')
    for arg in ('reference', 'white-reference', 'evidence', 'issue'):
        prep.add_argument('--' + arg, action='append')
    gate = sub.add_parser('check')
    gate.add_argument('--package', required=True); gate.add_argument('--review', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'prepare':
            result = prepare(args)
        else:
            result = check(json.loads(Path(args.package).read_text()), json.loads(Path(args.review).read_text()))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError) as exc:
        result = {'release': 'BLOCKED', 'reasons': ['invalid_inputs'], 'detail': str(exc)}
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result.get('release') == 'BLOCKED' else 0


if __name__ == '__main__':
    sys.exit(main())
