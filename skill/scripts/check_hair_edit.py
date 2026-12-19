#!/usr/bin/env python3
"""Check scoped pixels after a local hair edit; never certify visual quality."""
import argparse
import json
from pathlib import Path
from PIL import Image, ImageChops


def binary_mask(path):
    with Image.open(path) as im:
        result = im.convert('L').copy()
    if set(result.getdata()) - {0, 255}:
        raise ValueError(f'Nonbinary mask: {path}; include the full feather band in a binary allowed area')
    if not result.getbbox():
        raise ValueError(f'Empty mask: {path}')
    return result


def changed(a, b):
    bands = ImageChops.difference(a, b).split()
    maximum = ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), bands[2])
    return maximum.point(lambda x: 255 if x else 0)


def pixels(mask):
    return mask.histogram()[255]


def audit(before, after, allowed, face_reference, face):
    sizes = {x.size for x in (before, after, allowed, face_reference, face)}
    if len(sizes) != 1:
        raise ValueError('Canvas geometry differs; do not resize the approved whole image to hide a mismatch')
    overlap = pixels(ImageChops.multiply(allowed, face))
    difference = changed(before, after)
    outside = pixels(ImageChops.multiply(difference, ImageChops.invert(allowed)))
    before_face = pixels(ImageChops.multiply(changed(before, face_reference), face))
    after_face = pixels(ImageChops.multiply(changed(after, face_reference), face))
    failures = []
    if overlap:
        failures.append('hair_allowed_area_overlaps_protected_face')
    if before_face:
        failures.append('approved_base_already_differs_from_original_face')
    if after_face:
        failures.append('edited_image_differs_from_original_face')
    if outside:
        failures.append('pixels_changed_outside_allowed_hair_area')
    return {
        'status': 'FAIL' if failures else 'PIXEL_GATE_PASS_VISUAL_REVIEW_REQUIRED',
        'dimensions': list(before.size),
        'hair_face_overlap_pixels': overlap,
        'before_face_changed_pixels': before_face,
        'after_face_changed_pixels': after_face,
        'outside_allowed_area_changed_pixels': outside,
        'total_changed_pixels': pixels(difference),
        'edit_applied': bool(pixels(difference)),
        'change_bbox': difference.getbbox(),
        'failures': failures,
        'limits': 'Only selected pixels are checked. Mask coverage, hairline, ears, face boundary, realism, fit and full-body visual review are still required.',
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ('before', 'after', 'allowed-mask', 'face-reference', 'face-mask', 'report'):
        p.add_argument('--' + arg, required=True)
    args = p.parse_args()
    try:
        images = []
        for path in (args.before, args.after, args.face_reference):
            with Image.open(path) as im:
                if 'A' in im.getbands() and im.getchannel('A').getextrema()[0] != 255:
                    raise ValueError(f'Photo must be opaque: {path}')
                images.append(im.convert('RGB').copy())
        result = audit(images[0], images[1], binary_mask(args.allowed_mask), images[2], binary_mask(args.face_mask))
    except (ValueError, OSError) as exc:
        result = {'status': 'FAIL', 'failures': ['input_invalid'], 'detail': str(exc)}
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result['status'] == 'FAIL' else 0


if __name__ == '__main__':
    raise SystemExit(main())
