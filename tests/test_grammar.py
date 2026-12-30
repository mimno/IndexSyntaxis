"""Grammar tests use small hand-made parses, so they check the rules
themselves and not the parser."""
import pytest

from concordance import grammar
from concordance.conllu import Token
from concordance.problems import Problem
from concordance.words import Sentence, shorten

V = "VerbForm=Fin|Mood={}|Tense={}|Aspect={}"
SUBJ_IMPF, SUBJ_PQP, SUBJ_PRES = V.format("Sub", "Past", "Imp"), V.format("Sub", "Pqp", "Perf"), V.format("Sub", "Pres", "Imp")
IND_PRES, IND_PERF = V.format("Ind", "Pres", "Imp"), V.format("Ind", "Past", "Perf")
PPP = "VerbForm=Part|Aspect=Perf|Voice=Pass"


def sentence(*rows, g=None):
    """rows: form lemma pos features head relation"""
    tokens = [Token(i, r[0], r[1], r[2], "", r[3], r[4], r[5], r[0], " ", f"1.{i}") for i, r in enumerate(rows, 1)]
    return Sentence(tokens, 1, "t", g.same_word if g else None)


@pytest.fixture(scope="module")
def standard():
    return grammar.load()


def found(g, *rows):
    return {(m.category, m.pattern) for m in g.matches(sentence(*rows, g=g))}


def test_cum(standard):
    assert ("cum_clauses", "cum + pluperfect subjunctive") in found(
        standard, ("Cum", "cum", "SCONJ", "", 2, "mark"), ("dixisset", "dico", "VERB", SUBJ_PQP, 3, "advcl"),
        ("abiit", "abeo", "VERB", IND_PERF, 0, "root"))


def test_compound_passive_takes_its_real_tense(standard):
    # cum dictus esset is pluperfect, although esset is imperfect
    assert ("cum_clauses", "cum + pluperfect subjunctive") in found(
        standard, ("cum", "cum", "SCONJ", "", 2, "mark"), ("dictus", "dico", "VERB", PPP, 4, "advcl"),
        ("esset", "sum", "AUX", SUBJ_IMPF, 2, "aux:pass"), ("abiit", "abeo", "VERB", IND_PERF, 0, "root"))


def test_nominal_predicate(standard):
    assert ("conditionals", "si + present subjunctive, nominal predicate") in found(
        standard, ("si", "si", "SCONJ", "", 2, "mark"), ("bonus", "bonus", "ADJ", "Case=Nom", 4, "advcl"),
        ("sit", "sum", "AUX", SUBJ_PRES, 2, "cop"), ("gaudeo", "gaudeo", "VERB", IND_PRES, 0, "root"))


@pytest.mark.parametrize("governor, relation, extra, kind", [
    ("uenio", "advcl", None, "purpose"), ("impero", "ccomp", None, "indirect command"),
    ("timeo", "ccomp", None, "fear"), ("accido", "csubj", None, "substantive result"),
    ("sum", "advcl", "tam", "result"),
])
def test_ut_clauses(standard, governor, relation, extra, kind):
    rows = [("x", governor, "VERB", IND_PRES, 0, "root"), ("ut", "ut", "SCONJ", "", 3, "mark"),
            ("fugiat", "fugio", "VERB", SUBJ_PRES, 1, relation)]
    if extra:
        rows.append((extra, extra, "ADV", "", 1, "advmod"))
    assert ("purpose_and_result", f"ut + present subjunctive: {kind}") in found(standard, *rows)


def test_ut_with_the_indicative_is_a_comparison(standard):
    hits = found(standard, ("ut", "uti", "SCONJ", "", 2, "mark"), ("dixi", "dico", "VERB", IND_PERF, 3, "advcl"),
                 ("abeo", "abeo", "VERB", IND_PRES, 0, "root"))
    assert hits == {("comparative_clauses", "ut + perfect indicative")}


def test_accusative_and_infinitive(standard):
    dixit = ("dixit", "dico", "VERB", IND_PERF, 0, "root")
    se = ("se", "sui", "PRON", "Case=Acc", 3, "nsubj")
    fut = ("uenturum", "uenio", "VERB", "VerbForm=Part|Aspect=Prosp|Voice=Act|Case=Acc", 1, "ccomp")
    capt = ("captum", "capio", "VERB", PPP + "|Case=Acc", 1, "ccomp")
    esse = ("esse", "sum", "AUX", "VerbForm=Inf|Aspect=Imp", 3, "aux:pass")
    end = "infinitive with se as subject, after a verb of saying"
    assert ("accusative_and_infinitive", f"future {end}") in found(standard, dixit, se, fut)
    assert ("accusative_and_infinitive", f"perfect {end}") in found(standard, dixit, se, capt, esse)


def test_relative_and_nearest_pronoun(standard):
    hits = found(standard, ("uir", "uir", "NOUN", "Case=Nom", 5, "nsubj"), ("quem", "qui", "PRON", "Case=Acc", 3, "obj"),
                 ("uidi", "uideo", "VERB", IND_PERF, 1, "acl:relcl"), (",", ",", "PUNCT", "", 3, "punct"),
                 ("uenit", "uenio", "VERB", IND_PRES, 0, "root"))
    assert hits == {("relative_clauses", "qui accusative as object + indicative")}


def test_relative_without_antecedent(standard):
    qui = ("qui", "qui", "PRON", "Case=Nom", 2, "nsubj")
    rest = ("fecere", "facio", "VERB", IND_PERF, 3, "csubj"), ("laudantur", "laudo", "VERB", IND_PRES, 0, "root")
    assert found(standard, qui, *rest) == {
        ("relative_clauses", "qui nominative as subject + indicative, no antecedent")}
    # quae sit after a verb of asking may be a question, so it is not claimed
    assert not found(standard, ("rogo", "rogo", "VERB", IND_PRES, 0, "root"), ("quae", "qui", "PRON", "Case=Nom", 3, "nsubj"),
                     ("sit", "sum", "VERB", SUBJ_PRES, 1, "ccomp"))


def test_connecting_relative(standard):
    hits = found(standard, ("Quod", "qui", "PRON", "Case=Acc", 3, "obj"), ("ubi", "ubi", "SCONJ", "", 3, "mark"),
                 ("audiuit", "audio", "VERB", IND_PERF, 4, "advcl"), ("abiit", "abeo", "VERB", IND_PERF, 0, "root"))
    assert ("connecting_relative", "quod + ubi") in hits


def test_ablative_absolute_and_gerundive(standard):
    assert ("ablative_absolute", "perfect participle, opening the sentence") in found(
        standard, ("Urbe", "urbs", "NOUN", "Case=Abl", 2, "nsubj:pass"), ("capta", "capio", "VERB", PPP + "|Case=Abl", 3, "advcl:abs"),
        ("rediit", "redeo", "VERB", IND_PERF, 0, "root"))
    # the preposition belongs to the noun, not to the gerundive
    assert ("gerund_and_gerundive", "ad + accusative: purpose") in found(
        standard, ("ad", "ad", "ADP", "", 2, "case"), ("urbem", "urbs", "NOUN", "Case=Acc", 4, "obl"),
        ("capiendam", "capio", "VERB", "VerbForm=Gdv|Case=Acc", 2, "amod"), ("uenit", "uenio", "VERB", IND_PERF, 0, "root"))


def test_every_standard_category_has_a_reference(standard):
    assert all(c.reference.startswith("A&G") for c in standard.categories.values())


def write(tmp_path, text):
    p = tmp_path / "mine.yaml"
    p.write_text(text, encoding="utf-8")
    return grammar.load(str(p), tmp_path)


def test_extending(tmp_path, standard):
    g = write(tmp_path, """
extends: standard
keep only: [cum clauses, indirect questions]
categories:
  cum clauses: {pattern: "cum + {clause mood}"}
  esse: {title: Esse, find: {lemma: sum}, pattern: "{form}[ with {governor.lemma}]"}
""")
    assert list(g.categories) == ["cum_clauses", "indirect_questions", "esse"]
    assert g.categories["cum_clauses"].title == "Cum-clauses"
    assert found(g, ("cum", "cum", "SCONJ", "", 2, "mark"), ("esset", "sum", "VERB", SUBJ_IMPF, 0, "root")) == {
        ("cum_clauses", "cum + subjunctive"), ("esse", "esset")}


def test_word_groups_from_a_file(tmp_path):
    (tmp_path / "fields.json").write_text('{"nouns": {"vulnus": "war", "nox": "time"}}')
    g = write(tmp_path, """
word groups:
  field: {file: fields.json, part: nouns}
categories:
  war: {title: War, find: {field: war}, pattern: "{field}: {lemma}"}
""")
    assert found(g, ("vulnus", "vulnus", "NOUN", "", 0, "root"), ("nox", "nox", "NOUN", "", 1, "obj")) == {("war", "war: uulnus")}


@pytest.mark.parametrize("find, message", [
    ("{caes: ablative}", "Did you mean 'case'"), ("{case: ablativ}", "Did you mean 'ablative'"),
    ("{relation: nsub}", "Did you mean 'nsubj'"), ("ablative", "expected a description"),
    ("{lemma: et, call: case}", "cannot be used as a name"),
])
def test_mistakes_are_explained(tmp_path, find, message):
    with pytest.raises(Problem, match=message):
        write(tmp_path, f'categories: {{a: {{title: A, find: {find}, pattern: "{{lemma}}"}}}}')


def test_more_mistakes(tmp_path):
    with pytest.raises(Problem, match="call: marker"):
        write(tmp_path, 'categories: {a: {title: A, find: {lemma: et}, pattern: "{marker.lemma}"}}')
    with pytest.raises(Problem, match="line 2"):
        write(tmp_path, "categories:\n  a: b: c\n")
    with pytest.raises(Problem, match="listed under both"):
        write(tmp_path, "word groups: {g: {x: [amo], y: [amo]}}\ncategories: {}")


def test_shorten():
    assert shorten(["1.1.3", "1.1.4"]) == "1.1.3–4"
    assert shorten(["1.2", "2.1"]) == "1.2–2.1"
    assert shorten(["7"]) == "7"
