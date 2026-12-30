"""Words as a grammarian would describe them.

The parser reports Universal Dependencies codes (Aspect=Perf|Tense=Past...).
This module restates them in the traditional vocabulary that grammar files
use: mood, tense, voice, case, and so on. Every property a grammar file can
mention is listed in PROPERTIES below, with its meaning.
"""
import re

from .conllu import pairs

PROPERTIES = {
    "form": "the word as spelled, in lower case with u for v",
    "lemma": "its dictionary form, in lower case with u for v",
    "pos": "part of speech",
    "case": "case", "number": "singular or plural", "gender": "gender", "person": "1, 2, or 3",
    "degree": "comparative or superlative, if the parser reports it (LatinCy does not)",
    "mood": "indicative, subjunctive, or imperative",
    "verb_form": "finite, infinitive, participle, gerund, gerundive, or supine",
    "tense": "tense of this one word (so `present` for the est of dictus est)",
    "voice": "active or passive in form, or deponent",
    "clause_mood": "mood of the clause this word heads, counting forms of sum: "
                   "indicative, subjunctive, imperative, or infinitive",
    "clause_tense": "tense of the clause this word heads (dictus est is perfect)",
    "predicate": "`nominal predicate` when the clause is a noun or adjective with sum",
    "relation": "syntactic relation to the governing word, as a Universal Dependencies code",
    "role": "the same relation in plain words (subject, object, ...)",
    "position": "place in the sentence, counting words only: 1 is the first",
    "phrase_position": "place in the sentence of the first word of this word's phrase",
}

CLOSED = {  # properties with a fixed set of possible values
    "pos": {"noun", "proper noun", "pronoun", "determiner", "adjective", "verb", "auxiliary",
            "adverb", "preposition", "conjunction", "subordinator", "particle", "numeral",
            "interjection", "punctuation", "other"},
    "case": {"nominative", "genitive", "dative", "accusative", "ablative", "vocative", "locative"},
    "number": {"singular", "plural"},
    "gender": {"masculine", "feminine", "neuter"},
    "person": {"1", "2", "3"},
    "degree": {"positive", "comparative", "superlative"},
    "mood": {"indicative", "subjunctive", "imperative"},
    "verb_form": {"finite", "infinitive", "participle", "gerund", "gerundive", "supine"},
    "tense": {"present", "imperfect", "future", "perfect", "pluperfect", "future perfect"},
    "voice": {"active", "passive", "deponent"},
    "clause_mood": {"indicative", "subjunctive", "imperative", "infinitive"},
    "clause_tense": {"present", "imperfect", "future", "perfect", "pluperfect", "future perfect"},
    "predicate": {"nominal predicate"},
}

RELATIONS = {
    "root": "main word", "nsubj": "subject", "csubj": "clause as subject", "obj": "object",
    "iobj": "indirect object", "obl": "adverbial", "ccomp": "clause as object",
    "xcomp": "complement", "advcl": "adverbial clause", "acl": "clause modifying a noun",
    "advmod": "adverb", "amod": "adjective modifier", "nmod": "noun modifier",
    "det": "determiner", "case": "preposition", "mark": "subordinator", "cop": "linking verb",
    "aux": "auxiliary", "conj": "joined by conjunction", "cc": "conjunction",
    "appos": "apposition", "vocative": "address", "nummod": "number", "discourse": "particle",
    "parataxis": "loosely attached", "orphan": "ellipsis", "dislocated": "dislocated",
    "flat": "part of a name", "fixed": "fixed phrase", "compound": "compound", "list": "list",
    "expl": "expletive", "goeswith": "split word", "reparandum": "correction",
    "clf": "classifier", "dep": "unclear", "punct": "punctuation",
}
SPECIAL_ROLES = {"acl:relcl": "relative clause", "advcl:abs": "ablative absolute",
                 "advcl:pred": "predicative clause", "advcl:cmp": "comparative clause",
                 "advmod:neg": "negative"}

POS = {"NOUN": "noun", "PROPN": "proper noun", "PRON": "pronoun", "DET": "determiner",
       "ADJ": "adjective", "VERB": "verb", "AUX": "auxiliary", "ADV": "adverb",
       "ADP": "preposition", "CCONJ": "conjunction", "SCONJ": "subordinator", "PART": "particle",
       "NUM": "numeral", "INTJ": "interjection", "PUNCT": "punctuation"}
FEATURES = {
    "case": ("Case", {"Nom": "nominative", "Gen": "genitive", "Dat": "dative", "Acc": "accusative",
                      "Abl": "ablative", "Voc": "vocative", "Loc": "locative"}),
    "number": ("Number", {"Sing": "singular", "Plur": "plural"}),
    "gender": ("Gender", {"Masc": "masculine", "Fem": "feminine", "Neut": "neuter"}),
    "person": ("Person", {"1": "1", "2": "2", "3": "3"}),
    "degree": ("Degree", {"Pos": "positive", "Cmp": "comparative", "Sup": "superlative",
                          "Abs": "superlative"}),
    "mood": ("Mood", {"Ind": "indicative", "Sub": "subjunctive", "Imp": "imperative"}),
}
FUTURE_PARTICIPLE = re.compile(r"[ts]ur(us|a|um|i|ae|o|am|os|as|is|orum|arum)$")
# dictus est is perfect although est is present, and so on.
COMPOUND = {"present": "perfect", "imperfect": "pluperfect", "future": "future perfect"}


def normal(s):
    return s.lower().replace("v", "u").replace("j", "i")


def verb_form_of(form, upos, f):
    vf, aspect, voice = f.get("VerbForm"), f.get("Aspect"), f.get("Voice")
    if vf == "Part" and aspect == "Prosp" and voice != "Act" and not FUTURE_PARTICIPLE.search(form):
        return "gerundive"
    return {"Fin": "finite", "Inf": "infinitive", "Part": "participle", "Ger": "gerund",
            "Gdv": "gerundive", "Sup": "supine"}.get(vf) or ("finite" if f.get("Mood") in ("Ind", "Sub", "Imp") else None)


def tense_of(form, upos, verb_form, f):
    tense, aspect, voice = f.get("Tense"), f.get("Aspect"), f.get("Voice")
    if verb_form in (None, "gerund", "gerundive", "supine"):
        return None
    if verb_form == "participle":
        if aspect == "Prosp" or tense == "Fut" or (upos == "VERB" and FUTURE_PARTICIPLE.search(form)):
            return "future"
        if aspect == "Perf" or tense == "Past":
            return "perfect"
        # the present is the only other active participle Latin has
        return "present" if aspect == "Imp" or tense == "Pres" or voice == "Act" else None
    if verb_form == "infinitive":
        if aspect == "Perf" or tense == "Past":
            return "perfect"
        return "future" if aspect == "Prosp" or tense == "Fut" else "present"
    if tense == "Past":
        return "perfect" if aspect == "Perf" else "imperfect"
    if tense == "Fut":
        return "future perfect" if aspect == "Perf" else "future"
    return {"Pres": "present", "Imp": "imperfect", "Perf": "perfect", "Pqp": "pluperfect",
            "FutPerf": "future perfect"}.get(tense)


class Word:
    """One word, its properties as attributes, and its place in the tree."""
    __slots__ = ("token", "parent", "children", "sentence", *PROPERTIES)

    def __init__(self, token, sentence, same_word):
        f = pairs(token.feats)
        self.token, self.sentence, self.parent, self.children = token, sentence, None, []
        self.form = normal(token.form)
        lemma = normal(token.lemma)
        self.lemma = same_word.get(lemma, lemma)
        self.pos = POS.get(token.upos, "other")
        for name, (feature, values) in FEATURES.items():
            setattr(self, name, values.get(f.get(feature)))
        self.verb_form = verb_form_of(self.form, token.upos, f)
        self.tense = tense_of(self.form, token.upos, self.verb_form, f)
        deponent = "deponent" in token.xpos
        self.voice = "deponent" if deponent else {"Act": "active", "Pass": "passive"}.get(f.get("Voice"))
        self.relation = token.deprel
        base = token.deprel.partition(":")[0]
        self.role = SPECIAL_ROLES.get(token.deprel) or RELATIONS.get(base, token.deprel)
        self.clause_mood = self.clause_tense = self.predicate = self.position = self.phrase_position = None

    @property
    def id(self):
        return self.token.id

    def descendants(self):
        """The word itself, then everything depending on it, nearest first."""
        found, seen = [self], {self.id}
        for w in found:
            for c in w.children:
                if c.id not in seen:
                    seen.add(c.id)
                    found.append(c)
        return found

    def ancestors(self):
        w, seen = self.parent, {self.id}
        while w is not None and w.id not in seen:
            seen.add(w.id)
            yield w
            w = w.parent

    def phrase(self):
        return sorted(self.descendants(), key=lambda w: w.id)

    def _describe_clause(self):
        if self.verb_form == "finite" and self.mood:
            self.clause_mood, self.clause_tense = self.mood, self.tense
            return
        for c in self.children:
            if c.relation.partition(":")[0] not in ("cop", "aux") or c.verb_form not in ("finite", "infinitive"):
                continue
            self.clause_mood = c.mood if c.verb_form == "finite" else "infinitive"
            self.clause_tense = c.tense
            if self.verb_form == "participle" and self.tense == "perfect" and self.pos == "verb":
                self.clause_tense = COMPOUND.get(c.tense, c.tense)
            elif self.verb_form == "participle" and self.tense == "future" and c.verb_form == "infinitive":
                self.clause_tense = "future"
            elif self.verb_form is None:
                self.predicate = "nominal predicate"
            return
        if self.verb_form == "infinitive":
            self.clause_mood, self.clause_tense = "infinitive", self.tense


class Sentence:
    def __init__(self, tokens, number, text_id, same_word=None):
        self.number, self.text_id = number, text_id
        self.words = [Word(t, self, same_word or {}) for t in tokens]
        by_id = {w.id: w for w in self.words}
        for w in self.words:
            parent = by_id.get(w.token.head)
            if parent is not None and parent is not w:
                w.parent = parent
                parent.children.append(w)
        self.spoken = [w for w in self.words if w.pos != "punctuation"]
        for n, w in enumerate(self.spoken, 1):
            w.position = n
        for w in self.words:
            w._describe_clause()
            w.phrase_position = min((d.position for d in w.descendants() if d.position), default=None)

    @property
    def refs(self):
        return list(dict.fromkeys(w.token.ref for w in self.words if w.token.ref))

    def citation(self):
        return shorten(self.refs)


def shorten(refs):
    """['1.1.3', '1.1.4'] -> '1.1.3-4'"""
    if not refs:
        return ""
    first, last = refs[0].split("."), refs[-1].split(".")
    if first == last:
        return refs[0]
    same = 0
    while same < min(len(first), len(last)) - 1 and first[same] == last[same]:
        same += 1
    return f"{refs[0]}–{'.'.join(last[same:])}"
