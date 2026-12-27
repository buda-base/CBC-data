"""Per-text size denominators for the coverage computation.

Tibetan: syllables per Derge text (volume-split files D0008-2.. merged into D8),
from BuddhaNexus/segmented-tibetan. Chinese: CJK characters per Taisho work and
per segment from dharmanexus-chinese (same segment IDs as mitra-parallel).
"""
import json, os, re, sys, glob
from multiprocessing import Pool
from common import tib_syllables, cjk_count, canon_d_from_corpus, canon_t_from_zh_filename

TIB_DIR, ZH_DIR, OUT = sys.argv[1], sys.argv[2], sys.argv[3]

TIB_FILE_RE = re.compile(r'^(?:K|T)\d+(T?)(D\d.*?)(?:_H.*)?\.json$')
TIB_PART_RE = re.compile(r'^D?(\d+)([A-Za-z]?)(?:[-.][\dA-Za-z]+)*E?$')


def tib_one(path):
    """Derge numbers of a corpus file and its syllable count.

    Names seen: K01D0001-4_H0001-4 (volume part), K03D0017=D0489_H.. and
    K12D0653=1062_H.. (one text, two numbers), K12D0663_D0664_H.. , T02D2663a,
    and T08TD4104.1E (alternate edition, only used when no D file exists).
    """
    m = TIB_FILE_RE.match(os.path.basename(path))
    if not m:
        return None
    ds = []
    for part in re.split(r'[=_]', m.group(2)):
        pm = TIB_PART_RE.match(part)
        if pm:
            ds.append('D%d%s' % (int(pm.group(1)), pm.group(2).upper()))
    if not ds:
        return None
    d = json.load(open(path))
    syl = sum(tib_syllables(v) for v in d.values())
    return ds, syl, bool(m.group(1))


def zh_one(path):
    fn = os.path.basename(path)[:-5]
    work = canon_t_from_zh_filename(fn)
    if not work:
        return None
    segs = json.load(open(path))
    total = 0
    for s in segs:
        total += cjk_count(s.get('original', ''))
    return work, fn, total, len(segs)


if __name__ == '__main__':
    tib_files = sorted(glob.glob(os.path.join(TIB_DIR, '*.json')))
    zh_files = sorted(glob.glob(os.path.join(ZH_DIR, 'ZH_T*.json')))
    res = {'bo': {}, 'bo_files': {}, 'zh': {}, 'zh_juans': {}}
    alt = {}
    with Pool(16) as p:
        for r in p.imap_unordered(tib_one, tib_files, chunksize=32):
            if r:
                ds, syl, is_alt = r
                if len(set(ds)) > 1:
                    res.setdefault('bo_dups', []).append(sorted(set(ds)))
                target = alt if is_alt else res['bo']
                for d in ds:
                    target[d] = target.get(d, 0) + syl
                    if not is_alt:
                        res['bo_files'][d] = res['bo_files'].get(d, 0) + 1
        for d, syl in alt.items():
            res['bo'].setdefault(d, syl)
        for r in p.imap_unordered(zh_one, zh_files, chunksize=32):
            if r:
                w, fn, tot, n = r
                res['zh'][w] = res['zh'].get(w, 0) + tot
                res['zh_juans'].setdefault(w, []).append(fn)
    print(len(res['bo']), 'tibetan texts;', len(res['zh']), 'taisho works', file=sys.stderr)
    json.dump(res, open(OUT, 'w'))
