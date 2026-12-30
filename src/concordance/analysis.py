"""Apply a grammar to a corpus and collect the results."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from . import conllu, corpus as corpora
from .words import Sentence


@dataclass
class Pattern:
    under: str = ""
    counts: Counter = field(default_factory=Counter)              # text id -> n
    tallies: dict = field(default_factory=lambda: defaultdict(lambda: defaultdict(Counter)))
    hits: list = field(default_factory=list)


@dataclass
class Hit:
    text_id: str
    sentence: int
    citation: str
    words: int
    html: str
    head: str
    lemma: str
    phrase: str
    plain: str


@dataclass
class Results:
    sentences: Counter = field(default_factory=Counter)
    words: Counter = field(default_factory=Counter)
    patterns: dict = field(default_factory=dict)                  # category -> {pattern: Pattern}
    skeletons: dict = field(default_factory=dict)
    skeleton_examples: dict = field(default_factory=dict)
    parses: dict = field(default_factory=dict)                    # text id -> compact parses
    files: dict = field(default_factory=dict)


def escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def print_sentence(sentence, marked=(), head=None):
    """The sentence as printed in the edition, with the words of the
    construction marked. Words that hyperbaton places inside the phrase but
    that do not belong to it are left unmarked."""
    out, words, opened = [], sentence.words, False
    for i, w in enumerate(words):
        inside = w.id in marked
        if inside and not opened:
            out.append("<mark>")
        opened = inside
        text = escape(w.token.text)
        out.append(f"<b>{text}</b>" if w.id == head else text)
        after = escape(w.token.after if i + 1 < len(words) else w.token.after.rstrip())
        going_on = i + 1 < len(words) and words[i + 1].id in marked
        if inside and not going_on:
            out.append("</mark>")
            opened = False
        out.append(after.replace("\n", "<br>"))
    return "".join(out)


def plain_text(words):
    return " ".join("".join(w.token.text + w.token.after for w in words).split())


def skeleton(sentence, matches):
    """The order of subordinate constructions around the main verb."""
    root = next((w for w in sentence.words if w.relation == "root"), None)
    if root is None:
        return None
    marks = sorted([(m.word.phrase()[0].id, m.tallies["\0skeleton"]) for m in matches
                    if "\0skeleton" in m.tallies] + [(root.id, "MAIN")])
    if len(marks) > 9:
        return None
    last = sentence.spoken and sentence.spoken[-1] is root
    return " · ".join(label for _, label in marks) + (" ‖" if last else "")


def compact(sentence):
    """What the site needs to show the parse of a sentence."""
    return [[w.token.text, w.lemma, w.pos,
             " ".join(filter(None, (w.person and w.person + ".", w.tense, w.mood or
                                    (w.verb_form if w.verb_form != "finite" else None), w.voice,
                                    w.case, w.number, w.gender))),
             w.token.head, w.relation, w.role] for w in sentence.words]


def analyse(corpus, grammar, log=print):
    r = Results(patterns={c: {} for c in grammar.categories})
    for text in corpus.texts:
        path = r.files[text.id] = corpora.parsed(text, log, corpus.parser)
        parses = r.parses[text.id] = []
        found = 0
        for number, parsed in enumerate(conllu.read(path), 1):
            s = Sentence(parsed.tokens, number, text.id, grammar.same_word)
            parses.append(compact(s))
            length = len(s.spoken)
            r.sentences[text.id] += 1
            r.words[text.id] += length
            matches = grammar.matches(s)
            found += len(matches)
            for m in matches:
                p = r.patterns[m.category].setdefault(m.pattern, Pattern(m.under))
                p.counts[text.id] += 1
                for label, value in m.tallies.items():
                    if label[0] != "\0" and value != "(unclear)":
                        p.tallies[label][text.id][value] += 1
                phrase = m.word.phrase() if grammar.categories[m.category].highlight == "phrase" else [m.word]
                ids = {w.id for w in phrase}
                # do not mark a comma or quotation mark at either edge
                spoken = [w for w in phrase if w.pos != "punctuation"] or phrase
                ids = {i for i in ids if spoken[0].id <= i <= spoken[-1].id}
                p.hits.append(Hit(text.id, number, s.citation(), length,
                                  print_sentence(s, ids, m.word.id), m.word.token.text, m.word.lemma,
                                  plain_text(spoken), plain_text(s.words)))
            sk = skeleton(s, matches)
            if sk:
                r.skeletons.setdefault(sk, Counter())[text.id] += 1
                best = r.skeleton_examples.get(sk)
                if best is None and length <= 40:
                    r.skeleton_examples[sk] = (text.id, number, s.citation(), print_sentence(s))
        log(f"  {text.label}: {r.words[text.id]:,} words, {r.sentences[text.id]:,} sentences, "
            f"{found:,} constructions")
    for patterns in r.patterns.values():
        ordered = sorted(patterns.items(), key=lambda kv: (-kv[1].counts.total(), kv[0]))
        patterns.clear()
        patterns.update(ordered)
    return r


def pooled(counter, group):
    return sum(counter[t] for t in group)
