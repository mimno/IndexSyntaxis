"""The corpus file: which texts to read, and how to present the result."""
import hashlib
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import catalog, conllu, tei
from .problems import Problem, suggest

SETTINGS = {"title", "subtitle", "texts", "grammar", "compare_by", "output",
            "rare_below", "examples_per_page", "parser"}
TEXT_KEYS = {"author", "work", "works", "edition", "urn", "file", "url", "title",
             "abbreviation", "only", "omit", "verse"}


def library():
    """Where downloaded texts and finished parses are kept, shared by every
    corpus. Set CONCORDANCE_LIBRARY to keep it somewhere else."""
    here = os.environ.get("CONCORDANCE_LIBRARY")
    if here:
        return Path(here)
    project = Path(__file__).resolve().parents[2]
    installed = not (project / "pyproject.toml").exists()
    return (Path.home() / ".concordance" if installed else project) / "library"


def key(k):
    return re.sub(r"[\s\-]+", "_", str(k).strip().lower())


def slug(s):
    plain = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-") or "text"


@dataclass
class Text:
    id: str
    author: str
    title: str
    abbreviation: str
    source: str                      # what the reader is told
    link: str = ""                   # where a person can look at the source
    url: str = ""                    # what to download, if anything
    path: Path | None = None
    urn: str = ""                    # enables links to the Scaife reader
    edition_note: str = ""
    only: str | None = None
    omit: str | None = None
    verse: bool = False
    facts: dict = field(default_factory=dict)

    @property
    def label(self):
        return f"{self.author}, {self.title}"

    def local(self):
        """The file on this computer, downloading it the first time."""
        if self.path:
            return self.path
        digest = hashlib.sha256(self.url.encode()).hexdigest()[:10]
        path = library() / "texts" / f"{digest}-{self.url.rsplit('/', 1)[-1]}"
        if not path.exists():
            data = catalog.download(self.url)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return path

    @property
    def is_parsed(self):
        return bool(self.path) and self.path.suffix.lower() == ".conllu"

    def blocks(self):
        blocks = tei.select(tei.read_file(self.local(), self.verse), self.only, self.omit)
        if not blocks:
            raise Problem(f"{self.label}: no text found in {self.local()}"
                          + (" with this `only`/`omit` selection." if self.only or self.omit else "."))
        return blocks


def from_perseus(author_id, work_id, edition=None, options=None):
    options = options or {}
    known = catalog.names()["works"].get(f"{author_id}.{work_id}", {})
    editions = catalog.load()["authors"][author_id]["works"][work_id]["editions"]
    if edition:
        edition = edition.removesuffix(".xml")
        if edition not in editions:
            raise Problem(f"No edition {edition!r} of {catalog.work_title(author_id, work_id)}. "
                          f"Available: {', '.join(editions)}")
        note = "chosen in the corpus file"
    else:
        edition, note = catalog.choose_edition(author_id, work_id)
    # A standing selection belongs to the preferred edition only.
    only = options.get("only")
    if not only and not options.get("omit") and edition == known.get("edition"):
        only = known.get("only")
    return Text(
        id=slug(f"{catalog.author_name(author_id)} {catalog.work_title(author_id, work_id)}"),
        author=options.get("author_label") or catalog.author_name(author_id),
        title=options.get("title") or catalog.work_title(author_id, work_id),
        abbreviation=options.get("abbreviation") or catalog.work_abbreviation(author_id, work_id),
        source=editions[edition] or f"Perseus edition {edition}",
        link=catalog.edition_url(author_id, work_id, edition, raw=False),
        url=catalog.edition_url(author_id, work_id, edition),
        urn=f"urn:cts:latinLit:{author_id}.{work_id}.{edition}",
        edition_note=note, only=only, omit=options.get("omit"))


def from_url(url, options):
    raw = re.sub(r"^https://github\.com/([^/]+/[^/]+)/(?:blob|raw)/", r"https://raw.githubusercontent.com/\1/", url)
    name = raw.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    title = options.get("title") or name
    author = options.get("author") or "Unknown"
    m = re.fullmatch(r"([a-z]+\w+\.[a-z]+\w+\.[\w-]+-lat\d+)", name)
    return Text(id=slug(f"{author} {title}"), author=author, title=title,
                abbreviation=options.get("abbreviation") or title, source=url, link=url, url=raw,
                urn=f"urn:cts:latinLit:{m[1]}" if m else "",
                only=options.get("only"), omit=options.get("omit"), verse=bool(options.get("verse")))


def from_file(path, options, base):
    path = Path(path).expanduser()
    path = path if path.is_absolute() else base / path
    if not path.exists():
        raise Problem(f"There is no file {path}")
    if path.suffix.lower() not in (".xml", ".txt", ".conllu"):
        raise Problem(f"{path.name}: files must be .xml (TEI), .txt, or .conllu (already parsed).")
    title = options.get("title") or path.stem
    author = options.get("author") or path.stem
    return Text(id=slug(f"{author} {title}" if author != title else title), author=author, title=title,
                abbreviation=options.get("abbreviation") or title, source=path.name, path=path,
                only=options.get("only"), omit=options.get("omit"), verse=bool(options.get("verse")))


CODE = re.compile(r"(?:urn:cts:latinLit:)?((?:phi|stoa)\d+)(?:\.([a-z]+\d+\w*))?(?:\.([\w-]+?))?(?:\.xml)?$")


def resolve(spec, base):
    """One entry under `texts:` -> a list of Texts."""
    if isinstance(spec, str):
        spec = spec.strip()
        if spec.startswith(("http://", "https://")):
            return [from_url(spec, {})]
        if re.search(r"\.(xml|txt|conllu)$", spec) and not CODE.match(spec):
            return [from_file(spec, {}, base)]
        m = CODE.match(spec)
        if m:
            aid = catalog.the_author(m[1])
            if m[2]:
                return [from_perseus(aid, catalog.the_work(aid, m[2]), m[3])]
            spec = m[1]
        author, _, work = spec.partition(",")
        spec = {"author": author.strip(), **({"work": work.strip()} if work.strip() else {})}
    if not isinstance(spec, dict):
        raise Problem(f"Could not understand this entry under `texts:` -- {spec!r}")
    o = {key(k): v for k, v in spec.items()}
    for k in o:
        if k not in TEXT_KEYS:
            raise Problem(f"Unknown setting {k!r} in a text entry.{suggest(k, TEXT_KEYS)}")
    if "file" in o:
        return [from_file(o["file"], o, base)]
    if "url" in o:
        return [from_url(o["url"], o)]
    if "urn" in o:
        m = CODE.match(str(o["urn"]))
        if not m or not m[2]:
            raise Problem(f"{o['urn']!r} should look like phi0690.phi003 or a full CTS URN.")
        aid = catalog.the_author(m[1])
        return [from_perseus(aid, catalog.the_work(aid, m[2]), m[3] or o.get("edition"),
                             {**o, "author_label": o.get("author")})]
    if "author" not in o:
        raise Problem(f"Each text needs an author, urn, url, or file: {spec!r}")
    aid = catalog.the_author(str(o["author"]))
    works = o.get("works", o.get("work"))
    if works is None:
        wids = list(catalog.load()["authors"][aid]["works"])
    else:
        wids = [catalog.the_work(aid, str(w)) for w in (works if isinstance(works, list) else [works])]
    for k in ("edition", "title", "abbreviation", "only", "omit"):
        if k in o and len(wids) != 1:
            raise Problem(f"`{k}` applies to a single work, but {o['author']!r} here means {len(wids)} works.")
    return [from_perseus(aid, w, o.get("edition"), o) for w in wids]


@dataclass
class Corpus:
    title: str
    subtitle: str
    texts: list
    grammar: str
    compare_by: str
    output: Path
    rare_below: int
    examples_per_page: int
    base: Path
    parser: str = "standard"

    def groups(self):
        """The columns of every comparison: {label: [text ids]}."""
        out = {}
        for t in self.texts:
            out.setdefault(t.author if self.compare_by == "author" else self.short_label(t), []).append(t.id)
        return out

    def short_label(self, text):
        one_author = len({t.author for t in self.texts}) == 1
        if one_author:
            return text.title
        alone = sum(t.author == text.author for t in self.texts) == 1
        return text.author if alone else f"{text.author}, {text.title}"


def make(settings, base, name="concordance"):
    if not isinstance(settings, dict):
        raise Problem("The corpus file should be a list of settings such as `title:` and `texts:`.")
    s = {key(k): v for k, v in settings.items()}
    for k in s:
        if k not in SETTINGS:
            raise Problem(f"Unknown setting {k!r} in the corpus file.{suggest(k, SETTINGS)}")
    entries = s.get("texts") or []
    if isinstance(entries, (str, dict)):
        entries = [entries]
    texts = [t for entry in entries for t in resolve(entry, base)]
    if not texts:
        raise Problem("No texts listed. Add some under `texts:` in the corpus file.")
    seen = {}
    for t in texts:  # the same work twice, e.g. two editions side by side
        n = seen[t.id] = seen.get(t.id, 0) + 1
        if n > 1:
            t.id += f"-{n}"
            t.title += f" ({t.urn.rsplit('.', 1)[-1] or n})"
    compare = key(s.get("compare_by") or "work")
    if compare not in ("work", "author"):
        raise Problem("`compare by` must be `work` or `author`.")
    for number in ("rare_below", "examples_per_page"):
        if number in s and (not isinstance(s[number], int) or s[number] < 1):
            raise Problem(f"`{number.replace('_', ' ')}` must be a whole number, 1 or more.")
    choice = key(s.get("parser") or "standard")
    if choice not in ("standard", "accurate"):
        raise Problem("`parser` must be `standard` or `accurate`.")
    authors = list(dict.fromkeys(t.author for t in texts))
    listing = authors[0] if len(authors) == 1 else ", ".join(authors[:-1]) + " and " + authors[-1]
    output = Path(s.get("output") or f"sites/{name}").expanduser()
    return Corpus(
        title=s.get("title") or f"A Grammatical Concordance to {listing}",
        subtitle=s.get("subtitle") or "", texts=texts, grammar=str(s.get("grammar") or "standard"),
        compare_by=compare, output=output if output.is_absolute() else base / output,
        rare_below=s.get("rare_below", 5), examples_per_page=s.get("examples_per_page", 200), base=base,
        parser=choice)


def read_yaml(path):
    try:
        return yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise Problem(f"There is no file {path}") from e
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f", line {mark.line + 1}" if mark else ""
        raise Problem(f"{path}{where}: the punctuation or indentation is not valid YAML.\n"
                      f"  {getattr(e, 'problem', e)}. Text containing a colon or starting with "
                      "a symbol needs quotation marks.") from e


def load(path):
    path = Path(path)
    return make(read_yaml(path), path.resolve().parent, path.stem)


# ---------------------------------------------------------------- parses


def parsed(text, log=print, choice="standard"):
    """Path of the text's parse in CoNLL-U form, making it if necessary. A
    parse is reused as long as the text, the selection, and the parser are
    unchanged."""
    if text.is_parsed:
        return text.path
    from . import parser

    blocks = text.blocks()
    recipe = json.dumps([parser.recipe(choice), [[b.ref, b.text, b.verse, b.fresh] for b in blocks]])
    digest = hashlib.sha256(recipe.encode()).hexdigest()[:12]
    path = library() / "parses" / f"{text.id}-{digest}.conllu"
    if not path.exists():
        log(f"  parsing {text.label} (first time only) ...")
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".partial")
        header = {"text": text.label, "source": text.link or text.source, "parser": parser.recipe(choice),
                  "citable": max(b.citable for b in blocks)}
        conllu.write(partial, parser.parse(blocks, choice), header)
        partial.rename(path)
    return path
