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

import numpy as np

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


def clear_heads(doc):
    """Forget any governing words assigned before the parser runs. LatinCy
    splits off -que and provisionally makes it depend on its host (debellator
    < que). If the parser then finds -que to be the main word of the sentence,
    spaCy leaves that link standing, so that each word governs the other."""
    from spacy.attrs import HEAD, SENT_START

    if doc.to_array([HEAD]).any():
        starts = doc.to_array([SENT_START])
        doc.from_array([HEAD], np.zeros((len(doc), 1), dtype="uint64"))
        doc.from_array([SENT_START], starts.reshape(-1, 1))  # clearing heads clears these too
    return doc


def free_enclitics(doc):
    """Make way for LatinCy's rule that -que depends on the word it was split
    from. If the parser had it the other way round, with that word somewhere
    below -que, the rule alone would leave them governing each other. So the
    word (or whatever stands between it and -que) first takes over the place
    of -que in the sentence, along with anything else that depended on it."""
    from spacy.attrs import DEP, HEAD

    heads = [i + int(h) for i, h in enumerate(doc.to_array([HEAD]).astype("int64").ravel())]
    deps = doc.to_array([DEP]).ravel().copy()
    changed = False
    for que in range(1, len(doc)):
        if not doc[que]._.is_enclitic:
            continue
        top = que - 1
        while heads[top] != que and heads[top] != top:
            top = heads[top]
        if heads[top] != que:
            continue
        above = heads[que]
        heads = [top if h == que else h for h in heads]
        heads[top] = top if above == que else above
        heads[que], deps[top] = que - 1, deps[que]
        changed = True
    if changed:
        offsets = np.array([h - i for i, h in enumerate(heads)], dtype="int64").astype("uint64")
        doc.from_array([HEAD, DEP], np.column_stack([offsets, deps]))
    return doc


def circular(heads):
    """Whether any word, by its numbered head (0 for none), governs itself."""
    sound = {0}
    for i in range(1, len(heads) + 1):
        path = []
        while i not in sound:
            if i in path:
                return True
            path.append(i)
            i = heads[i - 1]
        sound.update(path)
    return False


@cache
def pipeline(choice="standard"):
    import warnings

    import spacy
    from spacy.language import Language

    Language.component("clear_heads", func=clear_heads)
    Language.component("free_enclitics", func=free_enclitics)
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
    nlp.add_pipe("clear_heads", before="parser")
    if nlp.pipe_names.index("harmonizer") > nlp.pipe_names.index("parser"):
        nlp.add_pipe("free_enclitics", before="harmonizer")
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
        if circular([r.head for r in rows]):
            raise Problem("The parser returned a sentence whose words govern each other in a circle:\n  "
                          + " ".join(r.form for r in rows))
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
