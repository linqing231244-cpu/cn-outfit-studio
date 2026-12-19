#!/usr/bin/env python3
"""Composite a reviewed hair crop without changing approved pixels elsewhere."""
import argparse
import hashlib
import json
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from check_hair_edit import audit, binary_mask


def opaque_rgb(path):
    with Image.open(path) as im:
        if 'A' in im.getbands() and im.getchannel('A').getextrema()[0] != 255:
            raise ValueError('Photo inputs must be opaque')
        return im.convert('RGB').copy()


def compose(base, patch, box, alpha, face_reference, face_mask, resize_patch=False):
    x0, y0, x1, y1 = box
    if not (0 <= x0 < x1 <= base.width and 0 <= y0 < y1 <= base.height):
        raise ValueError('Crop box is outside the approved canvas')
    if len({base.size, alpha.size, face_reference.size, face_mask.size}) != 1:
        raise ValueError('Base, source and masks must share native canvas geometry')
    if not alpha.getbbox():
        raise ValueError('Empty hair alpha')
    crop_domain = Image.new('L', base.size)
    crop_domain.paste(255, box)
    allowed = alpha.point(lambda value: 255 if value else 0)
    if ImageChops.multiply(allowed, ImageChops.invert(crop_domain)).getbbox():
        raise ValueError('Hair alpha extends outside the supplied crop')
    initial = audit(base, base, allowed, face_reference, face_mask)
    if initial['status'] == 'FAIL':
        raise ValueError('Unsafe base or mask: ' + ', '.join(initial['failures']))
    size = (x1 - x0, y1 - y0)
    if patch.size != size:
        if not resize_patch:
            raise ValueError('Patch size differs; explicitly allow crop-only resampling')
        if abs((patch.width / patch.height) / (size[0] / size[1]) - 1) > .01:
            raise ValueError('Patch aspect differs; inspect and recrop, never stretch it')
        patch = patch.resize(size, Image.Resampling.LANCZOS)
    layer = base.copy()
    layer.paste(patch, (x0, y0))
    result = Image.composite(layer, base, alpha)
    report = audit(base, result, allowed, face_reference, face_mask)
    if not report['edit_applied']:
        report['status'] = 'FAIL'
        report['failures'].append('no_hair_change_applied')
    return result, allowed, report


def comparisons(before, after, allowed, face, output):
    """Prepare review sheets; display resampling never changes the native output."""
    bounds = ImageChops.lighter(allowed, face).getbbox()
    head = (max(0, bounds[0] - 12), max(0, bounds[1] - 12),
            min(before.width, bounds[2] + 12), min(before.height, bounds[3] + 12))
    sheets = [('head', head, 3), ('full', (0, 0, before.width, before.height), min(1, 1280 / before.height))]
    for name, box, scale in sheets:
        size = (max(1, round((box[2] - box[0]) * scale)), max(1, round((box[3] - box[1]) * scale)))
        sheet = Image.new('RGB', (size[0] * 2, size[1] + 28), 'white')
        draw = ImageDraw.Draw(sheet)
        for index, (photo, label) in enumerate(((before, 'Approved base'), (after, 'Hair preview - visual review required'))):
            sheet.paste(photo.crop(box).resize(size, Image.Resampling.LANCZOS), (index * size[0], 28))
            draw.text((index * size[0] + 4, 6), label, fill='black')
        sheet.save(output.with_name(output.stem + '-' + name + '-compare.png'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('before', 'patch', 'alpha-mask', 'face-reference', 'face-mask', 'output', 'report'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--box', nargs=4, type=int, required=True, metavar=('X0', 'Y0', 'X1', 'Y1'))
    parser.add_argument('--resize-patch', action='store_true', help='Resample only the reviewed crop, never the base')
    parser.add_argument('--comparisons', action='store_true', help='Prepare head and full-body comparison sheets for visual review')
    args = parser.parse_args()
    started = time.perf_counter()
    output, report_path = Path(args.output), Path(args.report)
    destinations = [output, report_path, output.with_name(output.stem + '-allowed.png')]
    if args.comparisons:
        destinations += [output.with_name(output.stem + '-' + name + '-compare.png') for name in ('head', 'full')]
    if len({p.resolve() for p in destinations}) != len(destinations):
        parser.error('Output and report destinations must be distinct')
    if any(p.exists() for p in destinations):
        parser.error('Use new versioned output and report paths; existing files are protected')
    try:
        before = opaque_rgb(args.before)
        with Image.open(args.alpha_mask) as mask:
            alpha = mask.convert('L').copy()
        face = binary_mask(args.face_mask)
        result, allowed, report = compose(before, opaque_rgb(args.patch), args.box, alpha,
                                          opaque_rgb(args.face_reference), face, args.resize_patch)
        report['input_sha256'] = {
            name: hashlib.sha256(Path(path).read_bytes()).hexdigest()
            for name, path in {'before': args.before, 'patch': args.patch, 'alpha': args.alpha_mask,
                               'original': args.face_reference, 'face_mask': args.face_mask}.items()
        }
        if report['status'] != 'FAIL':
            output.parent.mkdir(parents=True, exist_ok=True)
            result.save(output, format='PNG')
            allowed.save(output.with_name(output.stem + '-allowed.png'))
            if args.comparisons:
                comparisons(before, result, allowed, face, output)
    except (ValueError, OSError) as exc:
        report = {'status': 'FAIL', 'failures': ['unsafe_input_or_composite'], 'detail': str(exc)}
    report['local_processing_seconds'] = round(time.perf_counter() - started, 3)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False))
    return 1 if report['status'] == 'FAIL' else 0


if __name__ == '__main__':
    raise SystemExit(main())
