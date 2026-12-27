"""Summaries over analyze.py outputs, plus a cross-check against toh_taisho_dharmamitra.csv.

usage: report.py OUT_DIR DHARMAMITRA_CSV
"""
import csv, os, sys
from collections import Counter, defaultdict
from common import parse_taisho_ref, parse_derge_ref

OUT, DM = sys.argv[1], sys.argv[2]


def load(name):
    return list(csv.DictReader(open(os.path.join(OUT, name)), delimiter='\t'))


def f(x):
    return float(x) if x not in ('', None) else 0.0


pairs = {(r['D'], r['T']): r for r in load('mitra_pairs.tsv')}
claims = load('claims_eval.tsv')
missing = load('missing.tsv')

VERDICT = {
    'confirmed_same': 'confirmed', 'confirmed_contained': 'confirmed', 'confirmed': 'confirmed',
    'partial_mutual_best': 'weak', 'weak_mutual_best': 'weak', 'partial': 'weak', 'weak': 'weak',
    'weak_T_matched_elsewhere': 'suspicious', 'absent_T_matched_elsewhere': 'suspicious',
    'absent': 'unconfirmed', 'absent_unmined': 'untestable', 'absent_not_in_corpus': 'untestable',
    'no_denominator': 'untestable', 'unparsed': 'untestable',
}
RANK = ['confirmed', 'weak', 'suspicious', 'unconfirmed', 'untestable']
lines = []
p = lines.append

for src in ('csv_imported', 'csv_noted', 'csv_note_candidate', 'taisho_k_translations'):
    cs = [c for c in claims if c['source'] == src]
    by_v = Counter(VERDICT[c['status']] for c in cs)
    rows = defaultdict(list)
    for c in cs:
        rows[c['csv_row']].append(VERDICT[c['status']])
    row_v = Counter(min(v, key=RANK.index) for v in rows.values())
    p('## %s: %d claims in %d rows' % (src, len(cs), len(rows)))
    p('claims: ' + ', '.join('%s %d' % (k, by_v[k]) for k in RANK))
    p('rows (best claim): ' + ', '.join('%s %d' % (k, row_v[k]) for k in RANK))
    p('claim relation: ' + str(Counter(c['relation'] for c in cs if c['beads'] != '0').most_common()))
    p('')

# noted rows that mitra confirms (BDRC skipped them on import)
noted_conf = [c for c in claims if c['source'] in ('csv_noted', 'csv_note_candidate')
              and VERDICT[c['status']] == 'confirmed']
with open(os.path.join(OUT, 'noted_confirmed.tsv'), 'w', newline='') as fh:
    w = csv.writer(fh, delimiter='\t')
    w.writerow(['source', 'csv_row', 'D', 'dpart', 'T', 'tpart', 'relation', 'cov_bo', 'cov_zh', 'beads', 'juans', 'note'])
    for c in noted_conf:
        w.writerow([c[k] for k in ('source', 'csv_row', 'D', 'dpart', 'T', 'tpart', 'relation', 'cov_bo', 'cov_zh',
                                    'beads', 'juans', 'note')])
p('noted/candidate claims confirmed by mitra: %d (noted_confirmed.tsv)' % len(noted_conf))

# work-level missing
work_missing = [m for m in missing if m['relation'] in ('equivalent', 'near_equivalent')]
p('missing strong pairs: %d total; by relation %s' % (len(missing), Counter(m['relation'] for m in missing).most_common()))
p('work-level missing (equivalent/near): %d; by kind %s; by collection %s' % (
    len(work_missing), Counter(m['kind'] for m in work_missing).most_common(),
    Counter(m['coll'] for m in work_missing).most_common()))
p('')

# ------------------------------------------------- cross-check with Dharmamitra's table
dm = list(csv.DictReader(open(DM)))
bdrc_any = {(c['D'], c['T']) for c in claims if c['source'] != 'csv_note_candidate'}
imported = {(c['D'], c['T']): c for c in claims if c['source'] == 'csv_imported'}
cross = Counter()
rows_out = []
for r in dm:
    D, _ = parse_derge_ref(r['Toh'])
    for T, part, _ in parse_taisho_ref(r['Taisho']) or [(None, None, None)]:
        pr = pairs.get((D, T))
        rel = pr['relation'] if pr else 'none'
        cross[(r['status'], rel)] += 1
        rows_out.append(dict(Toh=r['Toh'], Taisho=r['Taisho'], D=D, T=T, dm_status=r['status'],
                             dm_sources=r['sources'], dm_bdrc_agrees=r['BDRC agrees'],
                             our_relation=rel, cov_bo=pr['cov_bo'] if pr else '', cov_zh=pr['cov_zh'] if pr else '',
                             in_bdrc_csv=(D, T) in bdrc_any,
                             bdrc_verdict=VERDICT[imported[(D, T)]['status']] if (D, T) in imported else '',
                             dm_note=r['note']))
with open(os.path.join(OUT, 'dharmamitra_crosscheck.tsv'), 'w', newline='') as fh:
    w = csv.DictWriter(fh, list(rows_out[0]), delimiter='\t')
    w.writeheader()
    w.writerows(rows_out)
p('## cross-check: dharmamitra status x our mitra relation')
rels = ['equivalent', 'near_equivalent', 'containment', 'partial_overlap', 'shared_passages', 'none']
p('status\t' + '\t'.join(rels))
for st in sorted({k[0] for k in cross}):
    p(st[:45] + '\t' + '\t'.join(str(cross[(st, r)]) for r in rels))
dm_keys = {(x['D'], x['T']) for x in rows_out}
ours_strong = {k for k, v in pairs.items() if v['relation'] in ('equivalent', 'near_equivalent')}
p('our work-level pairs not in dharmamitra table: %d' % len(ours_strong - dm_keys))
p('dharmamitra "not the same work" that are imported BDRC claims: %d' % sum(
    1 for x in rows_out if x['dm_status'].startswith('not the same') and (x['D'], x['T']) in imported))
p('  of which our verdict: %s' % Counter(x['bdrc_verdict'] for x in rows_out
                                         if x['dm_status'].startswith('not the same') and (x['D'], x['T']) in imported))
dm_same_missing = [x for x in rows_out if x['dm_status'] == 'same work' and not x['in_bdrc_csv']]
p('dharmamitra "same work" absent from BDRC csv: %d; our relation %s' % (
    len(dm_same_missing), Counter(x['our_relation'] for x in dm_same_missing).most_common()))
missing_keys = {(m['D'], m['T']) for m in work_missing}
p('our work-level missing also in dharmamitra as same/partial/related: %d of %d' % (
    sum(1 for x in rows_out if (x['D'], x['T']) in missing_keys and not x['dm_status'].startswith(('not', 'shares'))),
    len(missing_keys)))
open(os.path.join(OUT, 'report.txt'), 'w').write('\n'.join(lines) + '\n')
print('\n'.join(lines))
