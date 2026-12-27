"""Merge Derge-Taisho.csv, the MITRA-parallel coverage analysis and Dharmamitra's
toh_taisho_dharmamitra.csv into one reviewed Derge<->Taisho list.

usage: build_final.py OUT_DIR INPUT_DIR DHARMAMITRA_CSV FINAL_CSV [REVIEW_TSV [CORRECTIONS_TSV]]

REVIEW_TSV (optional) holds verdicts on the pairs written to unclear_for_review.tsv
(columns D_ref, T_ref, verdict, reason) and overrides the rule-based type.
CORRECTIONS_TSV (optional) adds or overrides pairs (D_ref, T_ref, verdict, reason, source);
verdict 'drop' removes a pair.
"""
import csv, os, re, sys
from collections import defaultdict
from common import parse_taisho_ref, parse_derge_ref, T220_ASSEMBLY

OUT, INPUT, DM, FINAL = sys.argv[1:5]
REVIEW = sys.argv[5] if len(sys.argv) > 5 else None
# pairs decided by hand (D_ref, T_ref, verdict, reason, source), added if absent from the evidence
CORRECTIONS = sys.argv[6] if len(sys.argv) > 6 else None


def tsv(name):
    return list(csv.DictReader(open(os.path.join(OUT, name)), delimiter='\t'))


pairs = {(r['D'], r['T']): r for r in tsv('mitra_pairs.tsv')}
claims = tsv('claims_eval.tsv')
dm_rows = tsv('dharmamitra_crosscheck.tsv')

INDEX_T = set()
for row in csv.reader(open(os.path.join(INPUT, 'index-chtitles.csv'))):
    INDEX_T.add(row[0].upper())
COMMENTARY = set()
for i, row in enumerate(csv.reader(open(os.path.join(INPUT, 'Taisho-commentaries.csv')))):
    if i and row and row[0]:
        COMMENTARY.update(w for w, _, _ in parse_taisho_ref(row[0]) if w)

ASSEMBLY_OF = {v: k for k, v in T220_ASSEMBLY.items()}


def t_ref(T, tpart=None):
    """Canonical Taisho id back to Derge-Taisho.csv notation (as resolved by derive.py)."""
    if (T, tpart) in ASSEMBLY_OF:
        return '220(%d)' % ASSEMBLY_OF[(T, tpart)]
    if T in ('T220c', 'T220d') and not tpart:
        return None     # two assemblies share this CBETA file: caller must know which
    m = re.match(r'^T(\d+)([a-z]?)$', T)
    num, suf = m.group(1), m.group(2)
    base = num + (('(%s)' % tpart) if tpart else '')
    if not suf:
        return base
    if ('T%04d%s' % (int(num), suf.upper())) in INDEX_T:
        return num + suf
    if ('T%04d' % int(num)) in INDEX_T:
        return num      # CBETA splits it, BDRC has one work
    return num + suf


def d_ref(D, dpart=None):
    return D[1:].lower() if not dpart else '%s-%s' % (D[1:].lower(), dpart)


# ---------------------------------------------------------------- collect evidence per pair
ev = {}   # (D_ref, T_ref) -> dict


BY_CANON = defaultdict(list)   # (D, T) -> keys of CSV entries, whatever their chapter parts


def entry(D, dpart, T, tpart, merge=False):
    """merge: attach to an existing CSV entry on the same works (e.g. CSV 1-17/1450 for 1/1450)."""
    if merge and BY_CANON.get((D, T)):
        return ev[BY_CANON[(D, T)][0]]
    tr = t_ref(T, tpart)
    if tr is None:
        return None
    key = (d_ref(D, dpart), tr)
    e = ev.get(key)
    if not e:
        e = ev[key] = dict(D_ref=key[0], T_ref=key[1], D=D, T=T, dpart=dpart or '', tpart=tpart or '',
                           csv='', csv_note='', mitra_status='', relation='', cov_bo='', cov_zh='', beads='',
                           dm_status='', dm_sources='', dm_note='', T_matched_elsewhere='')
        if not merge:
            BY_CANON[(D, T)].append(key)
    return e


CSV_RANK = {'csv_imported': 3, 'taisho_k_translations': 2, 'csv_noted': 2, 'csv_note_candidate': 1}
for c in claims:
    if not c['D'] or not c['T']:
        continue
    T = c['T']
    if '[CBETA variant of ' in c['note']:
        T = re.search(r'\[CBETA variant of (T\w+)\]', c['note']).group(1)
    tr = t_ref(T, c['tpart'] or None)
    if tr is None and c['tpart']:
        tr = t_ref(T, c['tpart'])
    e = entry(c['D'], c['dpart'] or None, T, c['tpart'] or None)
    if e is None:
        continue
    if CSV_RANK.get(c['source'], 0) >= CSV_RANK.get(e['csv'], 0):
        e['csv'] = c['source']
        e['csv_note'] = re.sub(r'\s*\[CBETA variant of \w+\]', '', c['note'])
    # keep the best mitra evidence over CBETA variants
    order = ['confirmed_same', 'confirmed_contained', 'confirmed', 'partial_mutual_best', 'weak_mutual_best',
             'partial', 'weak', 'weak_T_matched_elsewhere', 'absent_T_matched_elsewhere', 'absent',
             'absent_unmined', 'absent_not_in_corpus', 'no_denominator', '']
    if order.index(c['status']) < order.index(e['mitra_status'] or ''):
        e.update(mitra_status=c['status'], relation=c['relation'], cov_bo=c['cov_bo'], cov_zh=c['cov_zh'],
                 beads=c['beads'], T_matched_elsewhere=c['T_matched_elsewhere'])

# mitra work-level pairs not in the CSV
for (D, T), p in pairs.items():
    if p['relation'] not in ('equivalent', 'near_equivalent'):
        continue
    e = entry(D, None, T, None, merge=True)
    if e is None or e['mitra_status']:
        continue
    e.update(mitra_status='mitra_' + p['relation'], relation=p['relation'], cov_bo=p['cov_bo'],
             cov_zh=p['cov_zh'], beads=p['beads'])

# Dharmamitra's table
for r in dm_rows:
    if not r['D'] or not r['T'] or r['T'] == 'None':
        continue
    T, tpart = r['T'], None
    if T in ('T220c', 'T220d'):
        # two assemblies share the CBETA file: use the one the CSV already gives for this D
        options = ('220(2)', '220(3)') if T == 'T220c' else ('220(4)', '220(5)')
        known = [k[1] for k in ev if k[0] == d_ref(r['D']) and k[1] in options]
        if not known:
            continue
        tpart = T220_ASSEMBLY[int(known[0][4:-1])][1]
    e = entry(r['D'], None, T, tpart, merge=True)
    if e is None:
        continue
    if not e['mitra_status']:
        p = pairs.get((r['D'], T))
        if p:
            e.update(mitra_status='mitra_' + p['relation'], relation=p['relation'], cov_bo=p['cov_bo'],
                     cov_zh=p['cov_zh'], beads=p['beads'])
    e.update(dm_status=r['dm_status'], dm_sources=r['dm_sources'], dm_note=r['dm_note'])

# ---------------------------------------------------------------- decide
CONFIRMED = {'confirmed_same', 'confirmed_contained', 'confirmed', 'mitra_equivalent', 'mitra_near_equivalent'}
WEAK = {'partial_mutual_best', 'weak_mutual_best', 'partial', 'weak', 'mitra_partial_overlap',
        'mitra_shared_passages', 'mitra_containment'}
SUSPICIOUS = {'weak_T_matched_elsewhere', 'absent_T_matched_elsewhere'}
COMMENTARY_TITLE = re.compile('[註疏釋記解]')

# decided on inspection (see the conversation of 2026-12-27)
OVERRIDES = {
    ('3958', '727'): ('approved', 'two Tibetan translations (D3958, D4178) of the text of T727, both ~90% aligned'),
    ('4178', '727'): ('approved', 'two Tibetan translations (D3958, D4178) of the text of T727, both ~90% aligned'),
    ('3966', '727'): ('rejected', 'D3966 is the Bodhicittotpadavidhi, no alignment with T727'),
}


def decide(e):
    ms, dm = e['mitra_status'], e['dm_status']
    dm_pos = dm in ('same work', 'partial (one is part of, or contains, the other)')
    dm_neg = dm.startswith('not the same')
    dm_rel = dm.startswith('related version')
    dm_shares = dm.startswith('shares passages')
    dm_checked = any(s in e['dm_sources'] for s in ('text check', 'vetting', 'parallel mining'))
    in_csv = e['csv'] in ('csv_imported', 'csv_noted', 'taisho_k_translations')
    imported = e['csv'] in ('csv_imported', 'taisho_k_translations')
    T = 'T' + re.sub(r'\D.*', '', e['T_ref'])
    commentary = e['relation'] == 'near_equivalent' and not imported and not (e['dpart'] or e['tpart']) and \
        (T in COMMENTARY or COMMENTARY_TITLE.search(e.get('zh_title', '') or ''))
    key = (e['D_ref'], e['T_ref'])
    if key in OVERRIDES:
        return OVERRIDES[key]
    chapter = bool(e['dpart'] or e['tpart'] or '(' in e['T_ref'])
    if chapter and (dm_rel or dm_shares):
        # Dharmamitra judged the whole texts, the claim is about a chapter of one of them
        dm_rel = dm_shares = False
    if ms in CONFIRMED:
        if dm_neg:
            return 'unclear', 'mitra aligns them but Dharmamitra rejected the pair'
        if dm_rel:
            return 'unclear', 'mitra aligns them but Dharmamitra keeps them as separate related versions'
        if dm_shares and in_csv and e['relation'] == 'containment':
            return 'approved', 'part-of relation: mitra containment + Dharmamitra shared passages + BDRC list'
        if dm_shares:
            return 'unclear', 'mitra aligns them but Dharmamitra only lists shared passages'
        if commentary and not dm_pos:
            return 'unclear', 'possibly a commentary embedding the root text'
        if ms == 'mitra_near_equivalent' and not imported and not dm_pos:
            return 'unclear', 'near-equivalent alignment only, not in either list'
        return 'approved', 'mitra alignment' + (' + Dharmamitra' if dm_pos else '') + (' + BDRC list' if in_csv else '')
    if ms in SUSPICIOUS:
        if dm_neg:
            return 'rejected', 'the Taisho text aligns with another Derge text, Dharmamitra rejected the pair'
        return 'unclear', 'the Taisho text aligns with another Derge text (%s)' % e['T_matched_elsewhere']
    if dm_pos:
        if imported:
            return 'approved', 'BDRC list + Dharmamitra'
        if dm_checked:
            return 'approved', 'Dharmamitra (checked)' + (' + BDRC notes' if in_csv else '')
        return 'unclear', 'Dharmamitra catalogue match only'
    if dm_neg:
        return 'rejected', 'Dharmamitra rejected the pair, no alignment support'
    if dm_rel:
        return ('unclear', 'Dharmamitra keeps them as separate related versions') if imported else \
            ('rejected', 'Dharmamitra keeps them as separate related versions')
    if ms in WEAK:
        if imported and ms.endswith('mutual_best'):
            return 'approved', 'BDRC list + low-coverage mutual-best alignment'
        if imported or e['csv'] == 'csv_noted':
            return 'unclear', 'only partial alignment'
        return None
    # no alignment, Dharmamitra silent
    if imported:
        return 'approved', 'BDRC list only (not testable with mitra)'
    if e['csv'] == 'csv_noted':
        if re.search(r'remov|ignor|not record', e['csv_note'], re.I):
            return 'rejected', 'excluded in the BDRC notes, nothing confirms it'
        return 'unclear', 'noted in the BDRC list, nothing confirms it'
    return None       # note candidates without any support are dropped


zh_title = {}
for row in csv.reader(open(os.path.join(INPUT, 'index-chtitles.csv'))):
    zh_title[row[0].upper()] = row[1]
for e in ev.values():
    num = re.sub(r'\D.*', '', e['T_ref'])
    e['zh_title'] = zh_title.get('T%04d' % int(num), '') if num else ''

review = {}
if REVIEW:
    for r in csv.DictReader(open(REVIEW), delimiter='\t'):
        review[(r['D_ref'], r['T_ref'])] = (r['verdict'], r['reason'])

decided = []
for e in ev.values():
    d = decide(e)
    if d is None:
        continue
    typ, why = d
    if (e['D_ref'], e['T_ref']) in review:
        rv, rr = review[(e['D_ref'], e['T_ref'])]
        if rv in ('approved', 'rejected', 'unclear'):
            typ, why = rv, 'reviewed: ' + rr
    e['type'], e['why'] = typ, why
    e['source'] = 'other' if e['csv'] in ('csv_imported', 'csv_noted', 'csv_note_candidate', 'taisho_k_translations') \
        else 'dharmamitra_new'
    decided.append(e)

if CORRECTIONS:
    by_key = {(e['D_ref'], e['T_ref']): e for e in decided}
    for r in csv.DictReader(open(CORRECTIONS), delimiter='\t'):
        e = by_key.get((r['D_ref'], r['T_ref']))
        if r['verdict'] == 'drop':
            if e is not None:
                decided.remove(e)
            continue
        if e is None:
            e = dict(D_ref=r['D_ref'], T_ref=r['T_ref'], source=r['source'])
            decided.append(e)
        e['type'], e['why'] = r['verdict'], 'reviewed: ' + r['reason']

cols = ['D_ref', 'T_ref', 'D', 'T', 'dpart', 'tpart', 'type', 'source', 'why', 'csv', 'csv_note', 'mitra_status', 'relation', 'cov_bo', 'cov_zh',
        'beads', 'T_matched_elsewhere', 'dm_status', 'dm_sources', 'dm_note', 'zh_title']
with open(os.path.join(OUT, 'final_pairs.tsv'), 'w', newline='') as fh:
    w = csv.DictWriter(fh, cols, extrasaction='ignore', delimiter='\t')
    w.writeheader()
    w.writerows(sorted(decided, key=lambda e: (e['type'], e['D_ref'], e['T_ref'])))
with open(os.path.join(OUT, 'unclear_for_review.tsv'), 'w', newline='') as fh:
    w = csv.DictWriter(fh, cols, extrasaction='ignore', delimiter='\t')
    w.writeheader()
    w.writerows(sorted((e for e in decided if e['type'] == 'unclear'), key=lambda e: (e['D_ref'], e['T_ref'])))


# ---------------------------------------------------------------- group into rows
def dkey(x):
    m = re.match(r'(\d+)(.*)', x)
    return (int(m.group(1)), m.group(2)) if m else (10 ** 6, x)


groups = defaultdict(lambda: defaultdict(list))   # (type, source) -> D -> [(T, why)]
for e in decided:
    groups[(e['type'], e['source'])][e['D_ref']].append((e['T_ref'], e['why']))
rows = []
for (typ, src), by_d in groups.items():
    by_tset = defaultdict(list)
    for D, ts in by_d.items():
        tset = tuple(sorted({t for t, _ in ts}, key=dkey))
        whys = sorted({w for _, w in ts})
        by_tset[(tset, tuple(whys))].append(D)
    for (tset, whys), ds in by_tset.items():
        rows.append((sorted(ds, key=dkey), list(tset), typ, src, '; '.join(whys)))
rows.sort(key=lambda r: (dkey(r[0][0]), r[2], r[3]))
with open(FINAL, 'w', newline='') as fh:
    w = csv.writer(fh)
    w.writerow(['D', 'T', 'type', 'source', 'evidence'])
    for ds, ts, typ, src, why in rows:
        w.writerow([','.join(ds), ','.join(ts), typ, src, why])

from collections import Counter
print('pairs', Counter((e['type'], e['source']) for e in decided))
print('rows', Counter((r[2], r[3]) for r in rows))
print('unclear reasons', Counter(e['why'] for e in decided if e['type'] == 'unclear').most_common())
