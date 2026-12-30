"""Reading and writing parses in CoNLL-U, the standard treebank format.

Our own files carry three extra notes in the last column: Text, the word as
printed; After, what is printed between it and the next word; Ref, its
citation. Treebanks from elsewhere lack these and are read all the same.
"""
from dataclasses import dataclass
from urllib.parse import quote, unquote


@dataclass
class Token:
    id: int
    form: str
    lemma: str
    upos: str
    xpos: str
    feats: str
    head: int
    deprel: str
    text: str
    after: str
    ref: str


@dataclass
class Sentence:
    tokens: list


def write(path, sentences, header):
    with open(path, "w", encoding="utf-8") as f:
        for k, v in header.items():
            f.write(f"# {k} = {v}\n")
        for n, s in enumerate(sentences, 1):
            f.write(f"# sent_id = {n}\n# text = {' '.join(t.form for t in s.tokens)}\n")
            for t in s.tokens:
                misc = [f"Ref={quote(t.ref, safe='.,:')}"]
                if t.text != t.form:
                    misc.append(f"Text={quote(t.text, safe='')}" if not t.text.isalpha() else f"Text={t.text}")
                if t.after == "":
                    misc.append("SpaceAfter=No")
                elif t.after != " ":
                    misc.append(f"After={quote(t.after, safe='')}")
                f.write("\t".join([str(t.id), t.form, t.lemma, t.upos or "_", t.xpos or "_",
                                   t.feats or "_", str(t.head), t.deprel, "_", "|".join(misc)]) + "\n")
            f.write("\n")


def pairs(s):
    return dict(kv.split("=", 1) for kv in s.split("|") if "=" in kv) if s and s != "_" else {}


def _finish(rows, meta):
    # Fallbacks for treebanks that cite by sentence rather than by word.
    place = [meta[k] for k in ("book", "poem", "chapter") if meta.get(k)]
    general = meta.get("ref") or meta.get("citation") or meta.get("line")
    ids = {r[0]: i for i, r in enumerate(rows, 1)}
    tokens = []
    for c in rows:
        misc = pairs(c[9]) if len(c) > 9 else {}
        ref = unquote(misc["Ref"]) if "Ref" in misc else \
            ".".join(place + [misc["Line"]]) if "Line" in misc else \
            ".".join(place + ([general] if general else []))
        after = unquote(misc["After"]) if "After" in misc else "" if misc.get("SpaceAfter") == "No" else " "
        tokens.append(Token(ids[c[0]], c[1], c[2], c[3], c[4], "" if c[5] == "_" else c[5],
                            ids.get(c[6], 0), c[7], unquote(misc.get("Text", c[1])), after, ref))
    if not any("After" in c[-1] or "SpaceAfter" in c[-1] for c in rows):
        tidy(tokens)
    return Sentence(tokens)


def tidy(tokens):
    """Conventional spacing and verse line breaks where a file records none."""
    for a, b in zip(tokens, tokens[1:]):
        if b.upos == "PUNCT" and b.form in ",.;:!?)]”’":
            a.after = ""
        elif a.form in "([“‘":
            a.after = ""
        elif b.form.lower() in ("que", "ne", "ue") and b.upos in ("CCONJ", "PART"):
            a.after = ""
        elif a.ref != b.ref:
            a.after = "\n"


def header(path):
    """The `# key = value` lines that open a file."""
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.startswith("#") or line.startswith("# sent_id"):
                break
            k, _, v = line[1:].partition("=")
            out[k.strip()] = v.strip()
    return out


def read(path):
    """Yield Sentences. Multiword and empty nodes (1-2, 3.1) are skipped; the
    syntactic words they contain are kept."""
    rows, meta = [], {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line.strip():
                if rows:
                    yield _finish(rows, meta)
                rows, meta = [], {}
            elif line.startswith("#"):
                k, eq, v = line[1:].partition("=")
                if eq:
                    meta[k.strip()] = v.strip()
            else:
                c = line.split("\t")
                if c[0].isdigit():
                    rows.append(c)
    if rows:
        yield _finish(rows, meta)
