"""The catalogue of Latin texts in Perseus's GitHub repository.

`data/perseus.json` is a snapshot of the repository's own CTS metadata
(authors, titles, editions), tied to one commit so that a corpus built today
can be rebuilt from identical texts later. `concordance update-catalog`
replaces it with the current state of the repository.

`data/names.yaml` is a hand-editable table of familiar names, alternative
spellings, standard abbreviations, and preferred editions.
"""
import io
import json
import re
import tarfile
import unicodedata
import urllib.request
from functools import cache
from pathlib import Path

import yaml
from lxml import etree

from .problems import Problem, suggest

REPO = "PerseusDL/canonical-latinLit"
DATA = Path(__file__).parent / "data"
CATALOG = DATA / "perseus.json"
LATIN_FILE = re.compile(r"data/([^/]+)/([^/]+)/\1\.\2\.([a-z]+-lat\d+)\.xml$")
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


def download(url):
    request = urllib.request.Request(url, headers={"User-Agent": "grammatical-concordance"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read()
    except OSError as e:
        raise Problem(f"Could not download {url}\n  ({e})") from e


@cache
def names():
    return yaml.safe_load((DATA / "names.yaml").read_text(encoding="utf-8"))


@cache
def load():
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def fold(s):
    """Spelling-insensitive form for searching: no accents, u=v, i=j."""
    s = unicodedata.normalize("NFD", str(s).lower())
    s = "".join(c for c in s if c.isalnum() or c == " ")
    return " ".join(s.replace("v", "u").replace("j", "i").split())


# ------------------------------------------------------------- looking up


def author_name(author_id):
    known = names()["authors"].get(author_id, {})
    return known.get("name") or load()["authors"][author_id]["name"]


def author_abbreviation(author_id):
    return names()["authors"].get(author_id, {}).get("abbreviation") or author_name(author_id)


def work_title(author_id, work_id):
    known = names()["works"].get(f"{author_id}.{work_id}", {})
    return known.get("title") or load()["authors"][author_id]["works"][work_id]["titles"][0]


def work_abbreviation(author_id, work_id):
    """'Verg. Aen.', or 'Cic. Pro P. Quinctio' where no short form is listed.
    An empty short form in names.yaml means the author's name is enough."""
    known = names()["works"].get(f"{author_id}.{work_id}", {})
    short = known.get("abbreviation", work_title(author_id, work_id))
    return f"{author_abbreviation(author_id)} {short}".strip()


def _match(query, candidates):
    """ids whose names match the query: exactly if possible, else as whole
    words, else as part of a word. candidates: {id: [names]}."""
    q = fold(query)
    folded = {i: [fold(n) for n in ns if n] for i, ns in candidates.items()}
    for test in (lambda n: n == q,
                 lambda n: f" {q} " in f" {n} ",
                 lambda n: len(q) >= 3 and q in n):
        found = [i for i, ns in folded.items() if any(test(n) for n in ns)]
        if found:
            return found
    return []


def find_authors(query):
    if query in load()["authors"]:
        return [query]
    candidates = {}
    for aid, author in load()["authors"].items():
        known = names()["authors"].get(aid, {})
        candidates[aid] = [author["name"], known.get("name"), known.get("abbreviation"),
                           *known.get("also", [])]
    return _match(query, candidates)


def the_author(query):
    found = find_authors(query)
    if not found:
        every = [author_name(a) for a in load()["authors"]]
        raise Problem(f"No author called {query!r} in the Perseus Latin collection."
                      f"{suggest(query, every)}\n  `concordance authors` lists everyone available.")
    if len(found) > 1:
        options = "\n".join(f"    {a}  {author_name(a)}" for a in found)
        raise Problem(f"{query!r} could be several authors:\n{options}\n"
                      "  Use the full name or the code on the left.")
    return found[0]


def find_works(author_id, query):
    works = load()["authors"][author_id]["works"]
    if query in works:
        return [query]
    candidates = {}
    for wid, work in works.items():
        known = names()["works"].get(f"{author_id}.{wid}", {})
        candidates[wid] = [*work["titles"], known.get("title"), known.get("abbreviation"),
                           *known.get("also", [])]
    return _match(query, candidates)


def the_work(author_id, query):
    found = find_works(author_id, query)
    if len(found) == 1:
        return found[0]
    works = found or load()["authors"][author_id]["works"]
    listing = "\n".join(f"    {author_id}.{w}  {work_title(author_id, w)}" for w in works)
    verb = "could be several works" if found else "is not a work"
    raise Problem(f"{query!r} {verb} of {author_name(author_id)}. Available:\n{listing}")


def choose_edition(author_id, work_id):
    """(edition, reason). The preference listed in names.yaml, else the only
    Perseus edition, else the most recently numbered one."""
    editions = load()["authors"][author_id]["works"][work_id]["editions"]
    preferred = names()["works"].get(f"{author_id}.{work_id}", {}).get("edition")
    if preferred in editions:
        return preferred, names()["works"][f"{author_id}.{work_id}"].get("edition_note", "preferred in names.yaml")
    ranked = sorted(editions, key=lambda e: (e.startswith("perseus"), int(re.search(r"\d+$", e)[0])))
    if len(ranked) == 1:
        return ranked[0], ""
    return ranked[-1], f"latest of {len(ranked)}; others: {', '.join(ranked[:-1])}"


def edition_url(author_id, work_id, edition, raw=True):
    path = f"data/{author_id}/{work_id}/{author_id}.{work_id}.{edition}.xml"
    commit = load()["commit"]
    if raw:
        return f"https://raw.githubusercontent.com/{REPO}/{commit}/{path}"
    return f"https://github.com/{REPO}/blob/{commit}/{path}"


# --------------------------------------------------------------- updating


def _clean(s):
    return " ".join((s or "").split())


def _all(root, name):
    return [e for e in root.iter() if isinstance(e.tag, str) and etree.QName(e).localname == name]


def build(files, commit):
    """files: {path: bytes} for every __cts__.xml, plus a None entry for each
    Latin text file. Returns the catalogue dictionary."""
    authors, parser = {}, etree.XMLParser(recover=True, no_network=True)
    for path in sorted(files):
        m = LATIN_FILE.search(path)
        if not m:
            continue
        aid, wid, edition = m.groups()
        group, work = files.get(f"data/{aid}/__cts__.xml"), files.get(f"data/{aid}/{wid}/__cts__.xml")
        if not group or not work:
            continue  # stray files with no metadata; still usable by URL
        if aid not in authors:
            name = _all(etree.fromstring(group, parser), "groupname")
            authors[aid] = {"name": _clean(name[0].text) if name else aid, "works": {}}
        root = etree.fromstring(work, parser)
        if wid not in authors[aid]["works"]:
            titles = sorted(_all(root, "title"), key=lambda t: t.get(XML_LANG) != "lat")
            authors[aid]["works"][wid] = {
                "titles": [_clean(t.text) for t in titles if _clean(t.text)] or [wid], "editions": {}}
        description = ""
        for e in _all(root, "edition"):
            if (e.get("urn") or "").endswith("." + edition):
                description = _clean(" ".join(d.text or "" for d in _all(e, "description")))
        authors[aid]["works"][wid]["editions"][edition] = description
    return {"repository": REPO, "commit": commit, "authors": authors}


def update():
    commit = json.loads(download(f"https://api.github.com/repos/{REPO}/commits/master"))["sha"]
    archive = download(f"https://codeload.github.com/{REPO}/tar.gz/{commit}")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar:
            path = member.name.partition("/")[2]
            if path.endswith("__cts__.xml"):
                files[path] = tar.extractfile(member).read()
            elif LATIN_FILE.search(path):
                files[path] = None
    catalog = build(files, commit)
    CATALOG.write_text(json.dumps(catalog, ensure_ascii=False, indent=1), encoding="utf-8")
    load.cache_clear()
    return catalog
