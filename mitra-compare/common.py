import re

CJK_RE = re.compile('[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003134f]')
TIB_MARK_RE = re.compile(r'@\S+|[#*]|\[[^\]]*\]')
TIB_TOK_RE = re.compile(r"[^\s/|;:!_]+")


def cjk_count(s):
    return len(CJK_RE.findall(s or ''))


def tib_syllables(s):
    s = TIB_MARK_RE.sub(' ', s)
    return sum(1 for t in TIB_TOK_RE.findall(s) if re.search(r'[a-zA-Z]', t))


def canon_d(num, suffix=''):
    return 'D%d%s' % (int(num), suffix.upper())


def canon_d_from_corpus(s):
    """'D0001-4' -> 'D1', 'D0007A-2' -> 'D7A' (volume-split files are one text)."""
    m = re.match(r'^D(\d+)([A-Za-z]?)(?:-\d+)?$', s)
    return canon_d(m.group(1), m.group(2)) if m else None


def canon_d_from_mitra(filename):
    m = re.match(r'^BO_[KT]\d+_D(\d+)([A-Za-z]?)(?:-\d+)?$', filename)
    return canon_d(m.group(1), m.group(2)) if m else None


def canon_t(num, suffix=''):
    return 'T%d%s' % (int(num), suffix.lower())


def canon_t_from_zh_filename(fn):
    """'ZH_T07_0220c_479' -> 'T220c', 'ZH_T34_1723_05a' -> 'T1723'.

    CBETA's 0220a/0220b are the first assembly split over Taisho vols 5 and 6:
    both become T220a.
    """
    m = re.match(r'^ZH_T\d+_(\d+)([A-Za-z]?)_\w+$', fn)
    if not m:
        return None
    if int(m.group(1)) == 220 and m.group(2) == 'b':
        return 'T220a'
    return canon_t(m.group(1), m.group(2))


# CBETA letters of T220 per assembly (會): 2+3 share c, 4+5 share d.
T220_ASSEMBLY = {1: ('T220a', None), 2: ('T220c', '2'), 3: ('T220c', '3'), 4: ('T220d', '4'),
                 5: ('T220d', '5')}
T220_ASSEMBLY.update({n: ('T220' + chr(ord('e') + n - 6), None) for n in range(6, 17)})


def zh_segnr_file(segnr):
    return segnr.split(':')[0]


def parse_taisho_ref(ref):
    """Parse one Taisho reference as written in the BDRC CSVs.

    Returns a list of (work, part, uncertain): work is a canonical Taisho id,
    part is a chapter/sub-part string when the reference is to a portion of a
    larger Taisho work that is not split in CBETA (e.g. 99(583)), else None.
    220(n) is mapped to CBETA's T220a..T220p assemblies.
    """
    ref = ref.strip().replace(' ', '')
    if not ref:
        return []
    uncertain = '?' in ref or 'cf' in ref
    ref = re.sub(r'cf[.:]?', '', ref).replace('?', '')
    if '(' not in ref and re.match(r'^T?\d+[A-Za-z]?-\d', ref):
        ref = re.sub(r'-(.*)$', r'(\1)', ref)
    m = re.match(r'^T?0*(\d+)([A-Za-z]?)(?:\(([^)]*)\))?$', ref)
    if not m:
        return [(None, ref, True)]
    num, suf, part = m.group(1), m.group(2), m.group(3)
    if num == '220' and part:
        rm = re.match(r'^(\d+)(?:-(\d+))?$', part)
        if rm:
            a = int(rm.group(1))
            b = int(rm.group(2) or a)
            return [T220_ASSEMBLY[i] + (uncertain,) for i in range(a, b + 1) if i in T220_ASSEMBLY]
    return [(canon_t(num, suf), part or None, uncertain)]


def parse_derge_ref(ref):
    """'1-4' -> ('D1', '4'), '7a' -> ('D7A', None)."""
    ref = ref.strip().upper().lstrip('D')
    m = re.match(r'^0*(\d+)([A-Z]?)(?:-(.+))?$', ref)
    if not m:
        return None, None
    return canon_d(m.group(1), m.group(2)), m.group(3)
