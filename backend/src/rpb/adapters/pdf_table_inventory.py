"""Source-bound caption inventory and boundary rejection evidence, never approval.

Explicit captions differ from body mentions. Rulings and proximity only propose
associations; linked notes and text outside a last rule remain unresolved.
"""
import io
import math
import re
from statistics import median
from typing import Any

_EXPLICIT_CAPTION = re.compile(r'^[ \t]*(?:Table[ \t]*(\d+)|表[ \t]*(\d+))[:：][^\r\n]*', re.M | re.I)


def internal_note_links(raw: bytes) -> list[dict[str, Any]]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw), strict=True)
    destinations = reader.named_destinations
    links = []
    for number, page in enumerate(reader.pages, 1):
        height = float(page.mediabox.height)
        for reference in page.get('/Annots', []):
            annotation = reference.get_object()
            action = annotation.get('/A', {})
            if action.get('/S') != '/GoTo':
                continue
            name = action.get('/D')
            if not isinstance(name, str) or 'footnote' not in name.lower():
                continue
            rect = annotation.get('/Rect')
            target = destinations.get(name)
            record = dict(page=number, destination=name, status='unresolved_note_link')
            if (rect is not None and len(rect) == 4 and all(math.isfinite(float(v)) for v in rect)
                    and page.get('/Rotate', 0) == 0):
                record['anchor_bbox'] = [float(rect[0]), height-float(rect[3]), float(rect[2]), height-float(rect[1])]
            if target is not None:
                index = reader.get_destination_page_number(target)
                if index is not None and 0 <= index < len(reader.pages):
                    record['target_page'] = index+1
                    left, top = target.get('/Left'), target.get('/Top')
                    if (isinstance(left, (int,float)) and isinstance(top, (int,float))
                            and math.isfinite(float(left)) and math.isfinite(float(top))
                            and reader.pages[index].get('/Rotate', 0) == 0):
                        record['target_point'] = [float(left), float(reader.pages[index].mediabox.height)-float(top)]
            links.append(record)
            if len(links) > 2000:
                raise ValueError('table note link limit exceeded')
    return links


def _caption_match(page: Any, value: str, previous: dict | None = None) -> dict[str, Any] | None:
    compact = ''.join(value.split())
    if not compact or len(compact) > 2000:
        return None
    pattern = r'\s*'.join(re.escape(c) for c in compact)
    found = page.search(pattern, regex=True, return_chars=True)
    matches = []
    for match in found:
        # TextMap emits the same native char object for each Unicode character
        # of a multi-character glyph. Count that object once, without merging
        # distinct overlapping glyphs or rewriting its Unicode text.
        chars = list({id(c): c for c in match.get('chars', [])}.values())
        if not chars or ''.join(c['text'] for c in chars if not c['text'].isspace()) != compact:
            continue
        item = dict(bbox=[float(match[k]) for k in ('x0','top','x1','bottom')],
                    font_size=median(float(c['size']) for c in chars))
        if previous is not None:
            box, old = item['bbox'], previous['bbox']
            if (abs(item['font_size']-previous['font_size']) > 0.3
                    or not old[1] < box[1] <= old[3]+previous['font_size']*0.8
                    or box[0] < old[0]-5):
                continue
        matches.append(item)
    return matches[0] if len(matches) == 1 else None


def ruling_tail_warnings(page: Any, regions: list) -> list[dict[str, Any]]:
    result = []
    for a,b,c,d in regions:
        if d >= page.bbox[3]:
            continue
        nearby = page.crop((max(a,page.bbox[0]), d, min(c,page.bbox[2]), min(d+24,page.bbox[3])))
        lines = nearby.extract_text_lines(x_tolerance=1)
        if lines:
            result.append(dict(bbox=[a,b,c,d], text_after_last_rule=[line['text'] for line in lines],
                               status='unclassified', publication_allowed=False))
    return result


def caption_inventory(page: Any, text: str, source: dict, regions: list,
                      note_links: list[dict[str, Any]]) -> list[dict[str, Any]]:
    entries = []
    value = text[source['start']:source['end']]
    matches = list(_EXPLICIT_CAPTION.finditer(value))
    if len(matches) > 2000:
        raise ValueError('explicit caption limit exceeded')
    for match in matches:
        start, end = source['start']+match.start(), source['start']+match.end()
        record = dict(number=int(match[1] or match[2]), page=source['page'], start=start,
                      end=end, status='pending', publication_allowed=False,
                      caption_status='unmapped', caption_extent_verified=False, body_associations=[], note_links=[])
        first = _caption_match(page, match[0])
        if first is None:
            entries.append(record)
            continue
        parts = [first]
        # Extend only exact source lines with matching typography and close baselines.
        cursor = end
        for _ in range(30):
            if cursor >= source['end'] or text[cursor] != '\n':
                break
            line_start = cursor+1
            line_end = text.find('\n', line_start, source['end'])
            if line_end < 0:
                line_end = source['end']
            line = text[line_start:line_end]
            if not line.strip() or _EXPLICIT_CAPTION.match(line):
                break
            found = _caption_match(page, line, parts[-1])
            if found is None:
                break
            previous = parts[-1]['bbox']
            bbox = found['bbox']
            if (abs(found['font_size']-first['font_size']) > 0.3
                    or not previous[1] < bbox[1] <= previous[3]+first['font_size']*0.8
                    or bbox[0] < first['bbox'][0]-5):
                break
            parts.append(found)
            cursor = line_end
        else:
            raise ValueError('caption line limit exceeded')
        record['end'] = cursor
        cap = [min(p['bbox'][0] for p in parts), first['bbox'][1],
               max(p['bbox'][2] for p in parts), parts[-1]['bbox'][3]]
        record.update(caption_status='exact_lines_proposed', caption_bbox=cap)
        associations = []
        for region in regions:
            left, top, right, bottom = region
            overlap = max(0, min(right,cap[2])-max(left,cap[0]))
            if overlap < 0.5*min(right-left,cap[2]-cap[0]):
                continue
            if bottom <= cap[1]:
                gap, side = cap[1]-bottom, 'caption_after_body'
            elif top >= cap[3]:
                gap, side = top-cap[3], 'caption_before_body'
            else:
                continue
            if gap > 40:
                continue
            associations.append(dict(bbox=list(region), gap=gap, side=side))
        if associations:
            distance = min(a['gap'] for a in associations)
            associations = [a for a in associations if a['gap'] <= distance+0.5]
        for association in associations:
            a,b,c,d = association['bbox']
            tail = []
            if d < page.bbox[3]:
                nearby = page.crop((max(a,page.bbox[0]), d, min(c,page.bbox[2]), min(d+24,page.bbox[3])))
                tail = [line for line in nearby.extract_text_lines(x_tolerance=1)
                        if not cap[1]-1 <= line['top'] <= cap[3]+1]
            association['unclassified_text_after_last_rule'] = [line['text'] for line in tail]
            for link in note_links:
                box = link.get('anchor_bbox')
                if link['page'] == source['page'] and box and a <= (box[0]+box[2])/2 <= c and b <= (box[1]+box[3])/2 <= d:
                    linked = dict(link)
                    point = link.get('target_point')
                    target_page = link.get('target_page')
                    linked['target_relation'] = ('nonadjacent' if target_page is not None and
                        (target_page != source['page']
                        or (point and (point[1] < min(b,cap[1])-24 or point[1] > max(d,cap[3])+24)))
                        else 'nearby_or_unknown')
                    record['note_links'].append(linked)
        record['body_associations'] = associations
        record['boundary_reason'] = ('nonadjacent_linked_note_requires_verification' if any(l['target_relation']=='nonadjacent' for l in record['note_links'])
            else 'linked_note_requires_verification' if record['note_links']
            else 'unclassified_text_after_last_rule' if any(a['unclassified_text_after_last_rule'] for a in associations)
            else 'association_is_not_completeness_proof')
        entries.append(record)
    return entries
