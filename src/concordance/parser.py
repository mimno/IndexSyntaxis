"""Morphological and syntactic analysis with LatinCy.

LatinCy (Burns 2023) is a conventional statistical tagger and dependency
parser trained on the Latin Universal Dependencies treebanks. It runs on this
computer and always gives the same analysis for the same text. It is not a
language model that can be prompted, and nothing is sent over the network.

There are two versions. `standard` is quick; `accurate` uses a transformer (Latin
BERT), scores better on LatinCy's own tests, and is slower and larger.

To use a different analysis altogether -- a hand-corrected treebank, say --
list a .conllu file in the corpus file and this module is never called.
"""
import difflib
from functools import cache

from .conllu import Sentence, Token
from .problems import Problem
from .tei import for_parser

MODELS = {  # the choices for `parser:` in a corpus file
    "standard": ("la_core_web_lg", "3.9.8"),
    "accurate": ("la_core_web_trf", "3.9.10"),
}


def recipe(choice="standard"):
    model, version = MODELS[choice]
    return f"LatinCy {model} {version}, recipe 2"


def new_head(token, label):
    """Stands in for spaCy's own function when it reattaches a word whose
    dependency crosses others. Both take the nearest word with the right label
    below the present head. spaCy's version may choose a word that already
    depends on this one, which leaves the two governing each other, and can
    then search such a circle for ever. This one passes over those words."""
    def depends_on_token(word):
        while word.head.i != word.i:
            word = word.head
            if word.i == token.i:
                return True
        return False

    level = [token.head]
    while level:
        below = [c for w in level for c in w.children if not c.is_space and c.i != token.i]
        for c in below:
            if c.dep_ == label and not depends_on_token(c):
                return c
        level = below
    return token.head


@cache
def pipeline(choice="standard"):
    import warnings

    import spacy
    from spacy.pipeline._parser_internals import nonproj

    nonproj._find_new_head = new_head
    # The transformer remarks on the lack of an NVIDIA card; it does not need one.
    warnings.filterwarnings("ignore", message="CUDA is not available")
    model, version = MODELS[choice]
    try:
        nlp = spacy.load(model, exclude=["ner"])
    except OSError as e:
        raise Problem("The accurate parser is not installed. It needs about 2.5 GB of space:\n"
                      "  uv sync --extra accurate") from e
    if nlp.meta["version"] != version:
        raise Problem(f"This program expects {model} {version} but found {nlp.meta['version']}.\n  Run `uv sync"
                      f"{' --extra accurate' if choice == 'accurate' else ''}` to put that right.")
    return nlp


def passages(blocks):
    """Group blocks into passages that no sentence crosses."""
    bucket = []
    for b in blocks:
        if b.fresh and bucket:
            yield bucket
            bucket = []
        bucket.append(b)
    if bucket:
        yield bucket


def join(bucket):
    """(printed text, [(start offset, ref)])."""
    pieces, starts, offset = [], [], 0
    for i, b in enumerate(bucket):
        gap = "" if i == 0 else "\n" if b.verse or bucket[i - 1].verse else " "
        starts.append((offset + len(gap), ".".join(b.ref)))
        pieces.append(gap + b.text)
        offset += len(gap) + len(b.text)
    return "".join(pieces), starts


def offsets(doc, plain):
    """Where each parser token starts and ends in the text we gave it. The
    parser respells v as u and may tidy spaces, but keeps lengths; if it ever
    does not, line the two texts up instead."""
    if len(doc.text) == len(plain):
        return [(t.idx, t.idx + len(t.text)) for t in doc]
    where = {}
    for a, b, n in difflib.SequenceMatcher(None, doc.text, plain, autojunk=False).get_matching_blocks():
        where.update((a + k, b + k) for k in range(n))
    out, last = [], 0
    for t in doc:
        hits = [where[i] for i in range(t.idx, t.idx + len(t.text)) if i in where]
        lo, hi = (hits[0], hits[-1] + 1) if hits else (last, last)
        out.append((max(lo, last), max(hi, last)))
        last = out[-1][1]
    return out


def sentences(doc, printed, places, starts):
    spans = offsets(doc, "x" * len(places) if len(doc.text) == len(places) else for_parser(printed)[0])
    tokens = [t for t in doc if not t.is_space and spans[t.i][1] > spans[t.i][0]]
    begin = {t.i: places[spans[t.i][0]] for t in tokens}
    end = {t.i: places[spans[t.i][1] - 1] + 1 for t in tokens}
    for sent in doc.sents:  # an opening bracket belongs to the sentence it opens
        first = next((t.i for t in sent if t.i in begin), None)
        while first is not None and begin[first] and printed[begin[first] - 1] in "[<⟨{†":
            begin[first] -= 1
    following = {a.i: begin[b.i] for a, b in zip(tokens, tokens[1:])}
    kept = set(begin)
    cursor = 0
    for sent in doc.sents:
        words = [t for t in sent if t.i in kept]
        if not words:
            continue
        number = {t.i: k for k, t in enumerate(words, 1)}
        rows = []
        for t in words:
            while cursor + 1 < len(starts) and starts[cursor + 1][0] <= begin[t.i]:
                cursor += 1
            head = number.get(t.head.i, 0) if t.dep_ != "ROOT" else 0
            rows.append(Token(
                id=number[t.i], form=t.text, lemma=t.lemma_ or t.text, upos=t.pos_, xpos=t.tag_,
                feats=str(t.morph), head=head,
                deprel="root" if t.dep_ == "ROOT" else (t.dep_ or "dep").lower(),
                text=printed[begin[t.i]:end[t.i]],
                after=printed[end[t.i]:following.get(t.i, len(printed))], ref=starts[cursor][1]))
        yield Sentence(rows)


def parse(blocks, choice="standard"):
    """Yield Sentences for a list of Blocks."""
    def jobs():
        for bucket in passages(blocks):
            printed, starts = join(bucket)
            plain, places = for_parser(printed)
            if plain.strip():
                yield plain, (printed, places, starts)

    for doc, (printed, places, starts) in pipeline(choice).pipe(jobs(), as_tuples=True, batch_size=32):
        yield from sentences(doc, printed, places, starts)
