"""Compare BDRC Derge<->Taisho work-level correspondences with MITRA-parallel v3 bo-zh.

usage: analyze.py MITRA_BO_ZH.ndjson.gz DENOMS.json TIB_FILES_JSON INPUT_DIR OUT_DIR
"""
import csv, gzip, json, os, re, sys
from collections import defaultdict
from common import (tib_syllables, cjk_count, canon_d_from_mitra, canon_t_from_zh_filename,
                    zh_segnr_file, parse_taisho_ref, parse_derge_ref, canon_d)

MITRA, DENOMS, TIB_FILES, INPUT, OUT = sys.argv[1:6]
os.makedirs(OUT, exist_ok=True)

FULL = 0.6      # a side counts as covered when >= 60% of it is aligned
PARTIAL = 0.25  # below this the link is only shared passages / quotations
SENSITIVITY = (0.4, 0.5, 0.6, 0.7, 0.8)

den = json.load(open(DENOMS))
BO_TOTAL, ZH_TOTAL = den['bo'], den['zh']
BO_DUP = defaultdict(set)   # Derge numbers sharing one corpus file (e.g. D17=D489)
for grp in den.get('bo_dups', []):
    for d in grp:
        BO_DUP[d].update(grp)
_bo_raw = dict(BO_TOTAL)


def _bo_fallback(D):
    """mitra D359A vs corpus D359, mitra D2663 vs corpus D2663A+D2663B."""
    if D in _bo_raw:
        return _bo_raw[D]
    if D[-1].isalpha() and D[:-1] in _bo_raw:
        return _bo_raw[D[:-1]]
    variants = [v for k, v in _bo_raw.items() if re.fullmatch(re.escape(D) + '[A-Z]', k)]
    return sum(variants) if variants else None

# ---------------------------------------------------------------- mitra pairs
pairs = defaultdict(lambda: {'bo': {}, 'zh': {}, 'beads': 0, 'score': 0.0, 'juans': set(), 'coll': ''})
bo_union, zh_union = defaultdict(dict), defaultdict(dict)
skipped = defaultdict(int)
nrec = 0
for line in gzip.open(MITRA, 'rt'):
    r = json.loads(line)
    nrec += 1
    D = canon_d_from_mitra(r['filename'])
    pf = zh_segnr_file(r['par_segnr'][0])
    T = canon_t_from_zh_filename(pf)
    if not D or not T:
        skipped[r['filename'] if not D else pf] += 1
        continue
    p = pairs[(D, T)]
    p['coll'] = r['filename'].split('_')[1][0]
    p['beads'] += 1
    p['score'] += r['score']
    for s, t in zip(r['root_segnr'], r['root_segtext']):
        n = tib_syllables(t)
        p['bo'][s] = n
        bo_union[D][s] = n
    for s, t in zip(r['par_segnr'], r['par_segtext']):
        n = cjk_count(t)
        p['zh'][s] = n
        zh_union[T][s] = n
        p['juans'].add(zh_segnr_file(s).rsplit('_', 1)[1])


def ratio(num, den_):
    return min(1.0, num / den_) if den_ else None


NEAR = 0.3     # the less-covered side of a near-equivalent pair


def relation(cb, cz):
    if cb is None or cz is None:
        return 'unknown'
    hi, lo = max(cb, cz), min(cb, cz)
    if lo >= FULL:
        return 'equivalent'
    if hi >= FULL and lo >= NEAR:
        return 'near_equivalent'
    if hi >= FULL:
        return 'containment'
    if hi >= PARTIAL:
        return 'partial_overlap'
    return 'shared_passages'


def classify(cb, cz):
    if cb is None or cz is None:
        return 'no_denominator'
    if cb >= FULL and cz >= FULL:
        return 'same'
    if cb >= FULL:
        return 'bo_in_zh'
    if cz >= FULL:
        return 'zh_in_bo'
    if max(cb, cz) >= PARTIAL:
        return 'partial'
    return 'weak'


for D in list(pairs_D := {d for d, _ in pairs}):
    v = _bo_fallback(D)
    if v is not None:
        BO_TOTAL[D] = v

PAIR = {}
for (D, T), p in pairs.items():
    bo_n, zh_n = sum(p['bo'].values()), sum(p['zh'].values())
    cb, cz = ratio(bo_n, BO_TOTAL.get(D)), ratio(zh_n, ZH_TOTAL.get(T))
    PAIR[(D, T)] = {
        'D': D, 'T': T, 'coll': p['coll'], 'beads': p['beads'],
        'mean_score': round(p['score'] / p['beads'], 3),
        'bo_syl': bo_n, 'bo_total': BO_TOTAL.get(D), 'cov_bo': cb,
        'zh_chars': zh_n, 'zh_total': ZH_TOTAL.get(T), 'cov_zh': cz,
        'juans': ','.join(sorted(p['juans'])),
        'class': classify(cb, cz),
        'relation': relation(cb, cz),
    }
D_PAIRS, T_PAIRS = defaultdict(list), defaultdict(list)
for (D, T), st in PAIR.items():
    D_PAIRS[D].append(st)
    T_PAIRS[T].append(st)
STRONG = ('same', 'bo_in_zh', 'zh_in_bo')
D_COV = {D: ratio(sum(v.values()), BO_TOTAL.get(D)) for D, v in bo_union.items()}
T_COV = {T: ratio(sum(v.values()), ZH_TOTAL.get(T)) for T, v in zh_union.items()}

# ---------------------------------------------------------------- titles
BO_TITLE = {}
for e in json.load(open(TIB_FILES)):
    m = re.match(r'^(?:K|T)\d+D(\d+)([A-Za-z]?)', e['filename'])
    if m:
        BO_TITLE.setdefault(canon_d(m.group(1), m.group(2)), e['displayName'])
ZH_TITLE = {}
for row in csv.reader(open(os.path.join(INPUT, 'index-chtitles.csv'))):
    for w, _, _ in parse_taisho_ref(row[0]):
        if w:
            ZH_TITLE[w] = row[1]

# ---------------------------------------------------------------- BDRC claims
GROUP = {}
for i, row in enumerate(csv.reader(open(os.path.join(INPUT, 'Taisho-groups.csv')))):
    if i == 0 or not row or not row[0]:
        continue
    for ref in row[0].split(','):
        for w, part, _ in parse_taisho_ref(ref):
            if w and not part:
                GROUP.setdefault(w, i)
COMMENTARY = {}
for i, row in enumerate(csv.reader(open(os.path.join(INPUT, 'Taisho-commentaries.csv')))):
    if i and row and row[0]:
        for w, _, _ in parse_taisho_ref(row[0]):
            if w:
                COMMENTARY[w] = row[1]

claims = []  # dict(D, dpart, T, tpart, uncertain, source, row)
NOTE_REF_RE = re.compile(r'(?<![A-Za-z\d])(?<!D)(\d{1,4}[a-zA-Z]?(?:\(\d+(?:-\d+)?\))?)(?![\w(])')
for i, row in enumerate(csv.reader(open(os.path.join(INPUT, 'Derge-Taisho.csv')))):
    if i == 0 or not row or not row[0]:
        continue
    D, dpart = parse_derge_ref(row[0])
    note = row[2].strip() if len(row) > 2 else ''
    source = 'csv_noted' if note else 'csv_imported'
    for ref in row[1].split(','):
        for w, part, unc in parse_taisho_ref(ref):
            claims.append(dict(D=D, dpart=dpart, T=w, tpart=part, uncertain=unc, source=source,
                               csv_row=row[0], note=note))
    for other in re.findall(r'same as D(\d+[a-zA-Z]?)', note):
        od, _ = parse_derge_ref(other)
        BO_DUP[D].update({D, od})
        BO_DUP[od].update({D, od})
    if note:
        listed = {c['T'] for c in claims if c['csv_row'] == row[0]}
        for ref in NOTE_REF_RE.findall(note):
            for w, part, unc in parse_taisho_ref(ref):
                if w and w not in listed and w in ZH_TOTAL:
                    claims.append(dict(D=D, dpart=dpart, T=w, tpart=part, uncertain=True,
                                       source='csv_note_candidate', csv_row=row[0], note=note))

K_TO_D = defaultdict(list)
for row in csv.reader(open(os.path.join(INPUT, 'derge-rkts.csv'))):
    K_TO_D[row[0]].append(row[1])
for row in csv.reader(open(os.path.join(INPUT, 'Taisho-K-translations.csv'))):
    if len(row) < 2:
        continue
    for dref in K_TO_D.get(row[1], []):
        D, dpart = parse_derge_ref(dref)
        for w, part, unc in parse_taisho_ref(row[0]):
            claims.append(dict(D=D, dpart=dpart, T=w, tpart=part, uncertain=unc,
                               source='taisho_k_translations', csv_row=row[1], note=''))

expanded = []
for c in claims:
    T = c['T']
    variants = [] if not T or T in ZH_TOTAL else sorted(
        k for k in ZH_TOTAL if re.fullmatch(re.escape(T) + '[a-z]', k))
    if variants:
        for v in variants:
            expanded.append(dict(c, T=v, note=(c['note'] + ' ' if c['note'] else '') + '[CBETA variant of %s]' % T))
    else:
        expanded.append(c)
claims = expanded

for c in claims:
    if c['D'] and c['D'] not in BO_TOTAL:
        v = _bo_fallback(c['D'])
        if v is not None:
            BO_TOTAL[c['D']] = v

CLAIMED_DT = defaultdict(set)   # D -> {T} from Derge-Taisho.csv (any source)
CLAIMED_TD = defaultdict(set)
for c in claims:
    if c['T'] and c['D']:
        CLAIMED_DT[c['D']].add(c['T'])
        CLAIMED_TD[c['T']].add(c['D'])


def evaluate(c):
    D, T = c['D'], c['T']
    st = PAIR.get((D, T))
    chapter = bool(c['dpart'] or c['tpart'])
    out = dict(c)
    out.update(bo_title=BO_TITLE.get(D, ''), zh_title=ZH_TITLE.get(T, ''),
               D_in_corpus=D in BO_TOTAL, T_in_corpus=T in ZH_TOTAL,
               D_aligned_any=round(D_COV.get(D) or 0, 3), T_aligned_any=round(T_COV.get(T) or 0, 3),
               D_best_other='', T_best_other='')
    others_D = sorted((s for s in D_PAIRS.get(D, []) if s['T'] != T), key=lambda s: -(s['cov_bo'] or 0))
    others_T = sorted((s for s in T_PAIRS.get(T, []) if s['D'] != D), key=lambda s: -(s['cov_zh'] or 0))
    if others_D:
        s = others_D[0]
        out['D_best_other'] = '%s(bo%.0f%%/zh%.0f%%)' % (s['T'], 100 * (s['cov_bo'] or 0), 100 * (s['cov_zh'] or 0))
    if others_T:
        s = others_T[0]
        out['T_best_other'] = '%s(bo%.0f%%/zh%.0f%%)' % (s['D'], 100 * (s['cov_bo'] or 0), 100 * (s['cov_zh'] or 0))
    if st:
        out.update({k: st[k] for k in ('beads', 'mean_score', 'cov_bo', 'cov_zh', 'juans', 'class', 'relation')})
    else:
        out.update(beads=0, mean_score='', cov_bo=0.0, cov_zh=0.0, juans='', relation='none', **{'class': 'none'})
    cb, cz = out['cov_bo'] or 0, out['cov_zh'] or 0
    if c['dpart'] and not c['tpart']:
        metric = cz          # whole Chinese text should sit inside the big Tibetan text
    elif c['tpart'] and not c['dpart']:
        metric = cb          # whole Tibetan text should sit inside the big Chinese text
    else:
        metric = None
    out['chapter_claim'] = chapter
    # mutual best: T is D's partner with most aligned Tibetan, and D is T's partner with most aligned Chinese
    out['mutual_best'] = bool(st) and \
        max(D_PAIRS[D], key=lambda s: s['bo_syl'])['T'] == T and \
        max(T_PAIRS[T], key=lambda s: s['zh_chars'])['D'] == D
    # the Chinese text is >=60% accounted for by a Derge text that is neither this one, a duplicate,
    # nor linked to T in the CSV
    dups = BO_DUP.get(D, set()) | {D}
    elsewhere = [s for s in others_T if (s['cov_zh'] or 0) >= FULL and s['D'] not in dups
                 and s['D'] not in CLAIMED_TD.get(T, ())]
    out['T_matched_elsewhere'] = ','.join(s['D'] for s in elsewhere)
    if not T or not D:
        status = 'unparsed'
    elif st and chapter and metric is not None:
        status = 'confirmed' if metric >= FULL else 'partial' if metric >= PARTIAL else 'weak'
    elif st:
        cls = st['class']
        status = {'same': 'confirmed_same', 'bo_in_zh': 'confirmed_contained',
                  'zh_in_bo': 'confirmed_contained', 'partial': 'partial', 'weak': 'weak'}.get(cls, cls)
    elif not out['D_in_corpus'] or not out['T_in_corpus']:
        status = 'absent_not_in_corpus'
    elif not D_PAIRS.get(D) or not T_PAIRS.get(T):
        status = 'absent_unmined'   # one side has no bo-zh alignment at all: inconclusive
    elif elsewhere:
        status = 'absent_T_matched_elsewhere'
    else:
        status = 'absent'
    if status in ('weak', 'partial') and out['mutual_best']:
        status += '_mutual_best'
    if status == 'weak' and elsewhere:
        status = 'weak_T_matched_elsewhere'
    out['metric'] = metric
    out['status'] = status
    return out


evals = [evaluate(c) for c in claims]

# ---------------------------------------------------------------- missing
missing = []
for (D, T), st in PAIR.items():
    if st['class'] not in STRONG:
        continue
    if T in CLAIMED_DT.get(D, ()):
        continue
    row = dict(st)
    row['bo_title'], row['zh_title'] = BO_TITLE.get(D, ''), ZH_TITLE.get(T, '')
    row['D_in_csv'] = D in CLAIMED_DT
    row['csv_T_for_D'] = ','.join(sorted(CLAIMED_DT.get(D, ())))
    row['csv_D_for_T'] = ','.join(sorted(CLAIMED_TD.get(T, ())))
    g = GROUP.get(T)
    row['group_sibling_in_csv'] = bool(g and any(GROUP.get(t) == g for t in CLAIMED_DT.get(D, ())))
    row['commentary_of'] = COMMENTARY.get(T, '')
    if any(T in CLAIMED_DT.get(d, ()) for d in BO_DUP.get(D, ())):
        kind = 'duplicate_D_claimed'
    elif row['csv_D_for_T'] and not row['D_in_csv']:
        kind = 'T_claimed_for_other_D'
    elif row['group_sibling_in_csv']:
        kind = 'other_translation_of_claimed_group'
    elif row['D_in_csv']:
        kind = 'D_in_csv_new_T'
    else:
        kind = 'new_D'
    row['kind'] = kind
    missing.append(row)

# ---------------------------------------------------------------- write
def dump(path, rows, cols):
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, cols, extrasaction='ignore', delimiter='\t')
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()})


pair_cols = ['D', 'T', 'coll', 'relation', 'class', 'cov_bo', 'cov_zh', 'beads', 'mean_score', 'bo_syl', 'bo_total',
             'zh_chars', 'zh_total', 'juans']
dump(os.path.join(OUT, 'mitra_pairs.tsv'),
     sorted((dict(s, bo_title=BO_TITLE.get(s['D'], ''), zh_title=ZH_TITLE.get(s['T'], '')) for s in PAIR.values()),
            key=lambda s: (s['D'], s['T'])), pair_cols + ['bo_title', 'zh_title'])
dump(os.path.join(OUT, 'claims_eval.tsv'), evals,
     ['source', 'csv_row', 'D', 'dpart', 'T', 'tpart', 'uncertain', 'status', 'relation', 'class', 'chapter_claim', 'metric',
      'cov_bo', 'cov_zh', 'beads', 'mean_score', 'mutual_best', 'T_matched_elsewhere', 'juans', 'D_in_corpus', 'T_in_corpus', 'D_aligned_any',
      'T_aligned_any', 'D_best_other', 'T_best_other', 'bo_title', 'zh_title', 'note'])
dump(os.path.join(OUT, 'missing.tsv'), sorted(missing, key=lambda r: (r['kind'], r['D'], r['T'])),
     ['kind', 'D', 'T', 'coll', 'relation', 'class', 'cov_bo', 'cov_zh', 'beads', 'mean_score', 'juans', 'csv_T_for_D',
      'csv_D_for_T', 'group_sibling_in_csv', 'commentary_of', 'bo_title', 'zh_title'])

# ---------------------------------------------------------------- summary
from collections import Counter
summ = {'records': nrec, 'skipped_non_derge_or_non_taisho': dict(skipped), 'pairs': len(PAIR),
        'pair_class': Counter(s['class'] for s in PAIR.values()),
        'pair_class_by_coll': {k: Counter(s['class'] for s in PAIR.values() if s['coll'] == k) for k in 'KT'},
        'claims_by_source_status': {src: Counter(e['status'] for e in evals if e['source'] == src)
                                    for src in sorted({e['source'] for e in evals})},
        'missing_by_kind': Counter(m['kind'] for m in missing),
        'missing_by_kind_coll': Counter('%s/%s' % (m['kind'], m['coll']) for m in missing),
        'missing_by_class': Counter(m['class'] for m in missing),
        'bo_ratio_gt1': sum(1 for (D, T), p in pairs.items() if BO_TOTAL.get(D) and sum(p['bo'].values()) > BO_TOTAL[D]),
        'D_with_mitra_no_denominator': sorted({s['D'] for s in PAIR.values() if s['bo_total'] is None})[:50],
        'T_with_mitra_no_denominator': sorted({s['T'] for s in PAIR.values() if s['zh_total'] is None})[:50]}
sens = {}
for th in SENSITIVITY:
    imp = [e for e in evals if e['source'] == 'csv_imported' and e['beads']]
    sens[th] = {
        'imported_claims_maxcov_ge': sum(1 for e in imp if max(e['cov_bo'] or 0, e['cov_zh'] or 0) >= th),
        'imported_claims_mincov_ge': sum(1 for e in imp if min(e['cov_bo'] or 0, e['cov_zh'] or 0) >= th),
        'mitra_pairs_maxcov_ge': sum(1 for s in PAIR.values() if max(s['cov_bo'] or 0, s['cov_zh'] or 0) >= th),
        'mitra_pairs_mincov_ge': sum(1 for s in PAIR.values() if min(s['cov_bo'] or 0, s['cov_zh'] or 0) >= th),
    }
summ['sensitivity'] = sens
json.dump(summ, open(os.path.join(OUT, 'summary.json'), 'w'), indent=1, default=list, ensure_ascii=False)
print(json.dumps(summ, indent=1, default=list, ensure_ascii=False))
