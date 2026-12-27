"""Updates the works git repository after a change of the CBC data.

to-git.py writes CBC.ttl to git once, this applies the difference between the
CBC.ttl that was imported (OLD) and a new one (NEW): triples are added and
removed on the existing works, new works get a file, works created by to-git.py
that are no longer in the data are withdrawn.

A triple is only removed if the CBC import added it (it is not in the file
before IMPORT_COMMIT). The works getting a parallel proposed by Dharmamitra
(source dharmamitra_new in input/Derge-Taisho-final.csv) get a note.

usage: python3 update-git.py /path/to/bdrc-git-repos OLD.ttl NEW.ttl [--dry-run [PREVIEW_DIR]]

With --dry-run nothing is written in the repository, the files are written in
PREVIEW_DIR if it is given.
"""

import csv
import re
import importlib.util
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

import rdflib
from rdflib import Literal

spec = importlib.util.spec_from_file_location("to_git", Path(__file__).with_name("to-git.py"))
tg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tg)
tg.LOG_AGENT = "CBC-data/update-git.py"
BDR, BDO, BDA, ADM, RDF, TMP = tg.BDR, tg.BDO, tg.BDA, tg.ADM, tg.RDF, tg.TMP

IMPORT_COMMIT = "0321bb531f"
LOG_AGENT = tg.LOG_AGENT
LOG_MESSAGE = "updated the Chinese and Tibetan parallels, reviewed against the mitra-parallel data of the Dharmamitra project"
NOTE_ID = "_DM0"
NOTE_TEXT = ("Some of the parallels between the Chinese and Tibetan versions of this text were identified "
             "by the Dharmamitra project (mitra-parallel); with our thanks.")


def normalize_taisho_id(id):
    id = id.strip().replace(" ", "").replace("(", "-").replace(")", "").lstrip("T")
    dashidx = id.find("-")
    numpart, suffix = (id[:dashidx], id[dashidx:]) if dashidx != -1 else (id, "")
    if numpart[-1].isalpha():
        suffix = numpart[-1].upper() + suffix
        numpart = numpart[:-1]
    return "T%04d%s" % (int(numpart), suffix)


def normalizerkts(id):
    dashidx = id.find("-")
    numpart, suffix = (id[:dashidx], id[dashidx:]) if dashidx != -1 else (id, "")
    if numpart[-1].isalpha():
        suffix = numpart[-1].upper() + suffix
        numpart = numpart[:-1]
    return "%04d%s" % (int(numpart), suffix)


def dharmamitra_pairs():
    """(Chinese work, Tibetan work) of the approved dharmamitra_new pairs, as in derive.py."""
    same = {r[1]: r[0] for r in csv.reader(open("input/rkts-sameabstract.csv"))}
    d_to_w = defaultdict(set)
    for row in csv.reader(open("input/derge-rkts.csv")):
        d = "D" + row[1].lstrip(" 0D").strip().upper()
        for rkts in {row[0], same.get(row[0], row[0])}:
            d_to_w[d].add("WA0R%s%s" % (rkts[0], normalizerkts(rkts[1:])))
    pairs = set()
    for row in csv.DictReader(open("input/Derge-Taisho-final.csv")):
        if row["type"] != "approved" or row["source"] != "dharmamitra_new":
            continue
        for t in row["T"].split(","):
            for d in row["D"].split(","):
                for w in d_to_w["D" + d.strip().upper()]:
                    pairs.add(("WA0TTE" + normalize_taisho_id(t), w))
    return pairs


class Resolver:
    """The BDRC work of an rKTs id of derive.py: Kangyur texts that are also in the Tengyur are
    WA0RT works (owl:sameAs both rKTs ids), the Indic work is the one the Tibetan work points to."""

    RKTS_RE = re.compile(r"^WA0R([KT])(I?)(\d{4}.*)$")
    SAMEAS_RE = re.compile(r"purl\.rkts\.eu/resource/(W[KT]T\d{4}\S*?)>")

    def __init__(self, repo):
        self.repo = repo
        self.sameas = {}
        out = subprocess.run(["rg", "-o", "--no-heading", r"purl\.rkts\.eu/resource/W[KT]T\d{4}[^>]*>", "-g", "WA0R*.trig"],
                             cwd=repo, capture_output=True, text=True).stdout
        for line in out.splitlines():
            path, match = line.split(":", 1)
            rkts = self.SAMEAS_RE.search(match).group(1)
            self.sameas.setdefault(rkts, set()).add(Path(path).stem)
        self.cache = {}
        self.unresolved = set()

    def text(self, name):
        path = self.repo / tg.git_path(name)
        return path.read_text() if path.exists() else None

    def live(self, name):
        text = self.text(name)
        return text is not None and tg.LOG_MESSAGE_NEW not in text and "StatusWithdrawn" not in text

    def __call__(self, name):
        if name in self.cache:
            return self.cache[name]
        res = name
        m = self.RKTS_RE.match(name)
        if m and not self.live(name):
            kind, indic, num = m.groups()
            if indic:
                main = self(f"WA0R{kind}{num}")
                text = self.text(main) or ""
                m2 = re.search(r"workHasParallelsIn\s+((?:bdr:[\w-]+\s*,\s*)*bdr:[\w-]+)", text)
                abstracts = re.findall(r"bdr:([\w-]+)", m2.group(1)) if m2 else []
                abstracts = [a for a in abstracts if not re.match(r"WA0TTE|WA0R[KT]\d", a)]
                res = abstracts[0] if abstracts else name
            else:
                live = sorted(n for n in self.sameas.get(f"W{kind}T{num}", ()) if self.live(n))
                res = live[0] if live else name
        if res == name and m and not self.live(name):
            self.unresolved.add(name)
        self.cache[name] = res
        return res

    def node(self, n):
        name = tg.lname(n)
        return BDR[self(name)] if name else n


def by_resource(g, resolve=None):
    res = defaultdict(set)
    for t in g:
        s, p, o = (tg.fix_node(n) for n in t)
        if resolve:
            s, o = resolve.node(s), resolve.node(o)
            if s == o:
                continue
        if p in tg.DROPPED_PREDICATES or str(s).startswith(str(BDA)):
            continue
        key = tg.lname(o) if str(s).startswith(tg.MBBT) else tg.lname(s)
        if key and key.startswith("WA"):
            res[key].add((s, p, o))
    return res


def before_import(repo, path):
    rel = str(path.relative_to(repo))
    r = subprocess.run(["git", "show", f"{IMPORT_COMMIT}^:{rel}"], cwd=repo, capture_output=True, text=True)
    g = rdflib.Dataset()
    if r.returncode == 0:
        g.parse(data=r.stdout, format="trig")
    return {(s, p, o) for s, p, o, _ in g.quads()}


def add_log(g, name):
    log = BDA[tg.stable_id("LG", name, LOG_AGENT)]
    g.add((BDA[name], ADM.logEntry, log))
    g.add((log, RDF.type, ADM.UpdateData))
    g.add((log, ADM.logDate, Literal(f"{tg.LOG_DATE}T00:00:00Z", datatype=tg.XSD.dateTime, normalize=False)))
    g.add((log, ADM.logMessage, Literal(LOG_MESSAGE, lang="en")))
    g.add((log, ADM.logAgent, Literal(LOG_AGENT)))
    g.add((log, ADM.logMethod, BDA.BatchMethod))


def add_note(g, name):
    note = BDR["NT" + name + NOTE_ID]
    g.add((BDR[name], BDO.note, note))
    g.add((note, RDF.type, BDO.Note))
    g.add((note, BDO.noteText, Literal(NOTE_TEXT, lang="en")))


def main(repos, old_ttl, new_ttl, dry_run, preview=None):
    w = tg.Writer(repos, dry_run)

    def write(path, content):
        # rdflib writes the Z dates of the files as +00:00
        content = re.sub(r'(T\d\d:\d\d:\d\d(?:\.\d+)?)\+00:00"\^\^xsd:dateTime', r'\1Z"^^xsd:dateTime', content)
        if preview:
            path = Path(preview) / path.relative_to(repo)
        elif dry_run:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    repo = w.repos / tg.REPOS["works"][0]
    resolve = Resolver(repo)
    old = by_resource(rdflib.Graph().parse(old_ttl, format="turtle"))
    new = by_resource(rdflib.Graph().parse(new_ttl, format="turtle"), resolve)
    # parts of Taisho texts that are not in the catalog (99(980), 1579(1-20), etc.) are left out
    untyped = {name for name, triples in new.items() if name.startswith("WA0TTE")
               and not w.path("works", name).exists() and not any(p == RDF.type for s, p, o in triples)}
    for name in untyped:
        del new[name]
    for name in new:
        new[name] = {t for t in new[name] if tg.lname(t[2]) not in untyped}
    print("parts of Taisho texts left out:", " ".join(sorted(untyped)))
    t_to_abstract = {}
    for t, abstract in __import__("json").load(open("derived/t_to_abstract.json")).items():
        t_to_abstract["WA0TTE" + t] = abstract

    noted = set()
    added_links = {(tg.lname(s), tg.lname(o)) for name in new for s, p, o in new[name] - old.get(name, set())
                   if p == BDO.workHasParallelsIn}
    for zh, bo in dharmamitra_pairs():
        bo = resolve(bo)
        if (zh, bo) in added_links or (bo, zh) in added_links:
            noted.update((zh, bo))

    stats = Counter()
    report = defaultdict(list)
    for name in sorted(set(old) | set(new)):
        added = new.get(name, set()) - old.get(name, set())
        removed = old.get(name, set()) - new.get(name, set())
        if not added and not removed and name not in noted:
            continue
        path = w.path("works", name)
        if not path.exists():
            if name not in new:
                continue
            ds, g = tg.new_dataset(name)
            for t in new[name]:
                g.add(t)
            if name in noted:
                add_note(g, name)
            tg.add_admin(g, name, "works")
            stats["new files"] += 1
            report["new"].append(name)
            write(path, tg.serialize(ds))
            continue
        text = path.read_text()
        ds = rdflib.Dataset()
        ds.parse(data=text, format="trig")
        graphs = [c for c in ds.graphs() if len(c)]
        if len(graphs) != 1:
            report["skipped"].append(name)
            continue
        g = graphs[0]
        kept = before_import(repo, path) if removed else set()
        removed = {t for t in removed if t in g and t not in kept}
        res = BDR[name]
        has_language = (res, BDO.language, None) in g
        added = {t for t in added if t not in g and not (t[0] == res and t[1] == BDO.language and has_language)}
        if not added and not removed and name not in noted:
            continue
        for t in removed:
            g.remove(t)
        for t in added:
            g.add(t)
        stats["triples removed"] += len(removed)
        stats["triples added"] += len(added)
        if name in noted:
            add_note(g, name)
            stats["notes"] += 1
        created = tg.LOG_MESSAGE_NEW in text
        if name not in new and created:
            replace = None
            members = [tg.lname(o) for s, p, o in old[name] if p == BDO.workHasParallelsIn]
            if resolve(name) != name:
                replace = resolve(name)
            elif name.startswith("WA0TTE"):
                replace = name[:-1] if name[-1].isalpha() else None
            else:
                replace = next((resolve(t_to_abstract[m]) for m in members if m in t_to_abstract), None)
            g.set((BDA[name], ADM.status, BDA.StatusWithdrawn))
            if replace:
                g.set((BDA[name], ADM.replaceWith, BDR[replace]))
            stats["withdrawn"] += 1
            report["withdrawn"].append(f"{name} -> {replace}")
        else:
            stats["updated files"] += 1
            report["updated (created by to-git.py)" if created else "updated (existing works)"].append(name)
        add_log(g, name)
        prefixes = tg.file_prefixes(text)
        for prefix, namespace in prefixes.items():
            ds.bind(prefix, namespace, override=True, replace=True)
        write(path, tg.serialize(ds, prefixes))

    print(dict(stats))
    for k, v in report.items():
        print(f"{k}: {len(v)}", " ".join(v[:12]) + (" ..." if len(v) > 12 else ""))
    print("works with the Dharmamitra note:", len(noted))
    print("rKTs ids resolved to another BDRC work:", {k: v for k, v in resolve.cache.items() if k != v})
    print("rKTs ids without a BDRC work:", sorted(resolve.unresolved))


if __name__ == "__main__":
    args = sys.argv[4:]
    dry = "--dry-run" in args
    preview = args[args.index("--dry-run") + 1] if dry and len(args) > args.index("--dry-run") + 1 else None
    main(sys.argv[1], sys.argv[2], sys.argv[3], dry, preview)
