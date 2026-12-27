"""Print the evidence on one Derge/Taisho pair, for manual review.

usage (on synthbench, in /scratch/mitra/code):
    python3 inspect_pair.py D3958 T727 [--samples 8]

Shows titles, sizes, the opening and closing lines (colophons, translators) of
both texts, MITRA-parallel v3 coverage, and sample aligned sentence pairs spread
over the alignment. Taisho ids are canonical: T220a (assembly 1), T220c
(assemblies 2-3), T220d (4-5), T220e..o (6..16), T1022a, T893b, etc.
"""
import argparse, glob, gzip, json, os, re, sys
from common import canon_d_from_mitra, canon_t_from_zh_filename, tib_syllables, cjk_count

BASE = '/scratch/mitra'
ap = argparse.ArgumentParser()
ap.add_argument('D')
ap.add_argument('T')
ap.add_argument('--samples', type=int, default=8)
a = ap.parse_args()
D, T = a.D.upper(), 'T' + a.T.upper().lstrip('T').lower()
if not D.startswith('D'):
    D = 'D' + D


TIB_FILE_RE = re.compile(r'^(?:K|T)\d+(T?)(D\d.*?)(?:_H.*)?\.json$')
TIB_PART_RE = re.compile(r'^D?(\d+)([A-Za-z]?)(?:[-.][\dA-Za-z]+)*E?$')


def file_ds(name):
    m = TIB_FILE_RE.match(name)
    if not m:
        return [], False
    ds = []
    for part in re.split(r'[=_]', m.group(2)):
        pm = TIB_PART_RE.match(part)
        if pm:
            ds.append('D%d%s' % (int(pm.group(1)), pm.group(2).upper()))
    return ds, bool(m.group(1))


def tib_files(D):
    """Files of D (volume parts merged); alternate-edition TD..E files only as a fallback."""
    main, alt = [], []
    candidates = {D} | ({D[:-1]} if D[-1].isalpha() else set())
    for p in sorted(glob.glob(os.path.join(BASE, 'segmented-tibetan/files/*.json'))):
        ds, is_alt = file_ds(os.path.basename(p))
        if candidates & set(ds) or any(re.fullmatch(re.escape(D) + '[A-Z]', d) for d in ds):
            (alt if is_alt else main).append(p)
    return main or alt


def zh_files(T):
    m = re.match(r'T(\d+)([a-z]?)', T)
    num, suf = int(m.group(1)), m.group(2)
    out = []
    for p in sorted(glob.glob(os.path.join(BASE, 'dharmanexus-chinese/segments/ZH_T*_%04d*.json' % num))):
        if canon_t_from_zh_filename(os.path.basename(p)[:-5]) == T:
            out.append(p)
    return out


tf = tib_files(D)
print('== Tibetan', D, [os.path.basename(p) for p in tf])
names = {os.path.basename(p)[:-5] for p in tf}
for e in json.load(open(os.path.join(BASE, 'segmented-tibetan/data/tib-files.json'))):
    if e['filename'] in names:
        print('  title:', e['displayName'], e.get('link', ''))
        break
tib = {}
for p in tf:
    tib.update(json.load(open(p)))
vals = list(tib.values())
print('  segments %d, syllables %d' % (len(vals), sum(tib_syllables(v) for v in vals)))
print('  OPENING:', ' '.join(vals[:5])[:600])
print('  CLOSING:', ' '.join(vals[-6:])[-900:])

zf = zh_files(T)
print('\n== Chinese', T, '%d juan files' % len(zf))
zsegs = []
for p in zf:
    zsegs.extend(json.load(open(p)))
print('  segments %d, chars %d' % (len(zsegs), sum(cjk_count(s.get('original')) for s in zsegs)))
print('  OPENING:', ''.join((s.get('original') or '') for s in zsegs[:6])[:300])
print('  CLOSING:', ''.join((s.get('original') or '') for s in zsegs[-4:])[-300:])

recs = []
for line in gzip.open(os.path.join(BASE, 'v3_bo-zh.ndjson.gz'), 'rt'):
    if D[1:] not in line[:120]:
        continue
    r = json.loads(line)
    if canon_d_from_mitra(r['filename']) == D and canon_t_from_zh_filename(r['par_segnr'][0].split(':')[0]) == T:
        recs.append(r)
print('\n== MITRA-parallel v3: %d aligned beads' % len(recs))
if recs:
    bo = {s: tib_syllables(t) for r in recs for s, t in zip(r['root_segnr'], r['root_segtext'])}
    zh = {s: cjk_count(t) for r in recs for s, t in zip(r['par_segnr'], r['par_segtext'])}
    tb = sum(tib_syllables(v) for v in vals) or 1
    zt = sum(cjk_count(s.get('original')) for s in zsegs) or 1
    print('  coverage: Tibetan %.0f%%, Chinese %.0f%%; mean score %.3f' % (
        100 * min(1, sum(bo.values()) / tb), 100 * min(1, sum(zh.values()) / zt),
        sum(r['score'] for r in recs) / len(recs)))
    recs.sort(key=lambda r: r['root_segnr'][0])
    print('  Tibetan span %s .. %s; Chinese juans %s' % (recs[0]['root_segnr'][0], recs[-1]['root_segnr'][-1],
          sorted({r['par_segnr'][0].split(':')[0].rsplit('_', 1)[1] for r in recs})))
    step = max(1, len(recs) // a.samples)
    for r in recs[::step][:a.samples]:
        print('  BO', r['root_segnr'][0], '|', r['root_string'][:220])
        print('  ZH', r['par_segnr'][0], '|', r['par_string'][:110])
else:
    others = {}
    for line in gzip.open(os.path.join(BASE, 'v3_bo-zh.ndjson.gz'), 'rt'):
        r = json.loads(line)
        d2 = canon_d_from_mitra(r['filename'])
        t2 = canon_t_from_zh_filename(r['par_segnr'][0].split(':')[0])
        if d2 == D or t2 == T:
            k = (d2, t2)
            others[k] = others.get(k, 0) + 1
    print('  other alignments of these texts (pair: beads):',
          sorted(others.items(), key=lambda x: -x[1])[:12])
