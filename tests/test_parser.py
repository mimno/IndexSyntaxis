import spacy
from spacy.tokens import Doc, Token

from concordance.parser import circular, clear_heads, free_enclitics


def test_provisional_heads_are_cleared_and_sentence_starts_kept():
    doc = Doc(spacy.blank("la").vocab, words=["hic", "Tydeos", "debellatorque", "cruenti"])
    with doc.retokenize() as r:  # as LatinCy's enclitic splitter does
        r.split(doc[2], ["debellator", "que"], heads=[(doc[2], 0), (doc[2], 0)])
    for i, t in enumerate(doc):
        t.is_sent_start = i in (0, 2)
    offsets = lambda: doc.to_array(["HEAD"]).astype("int64").tolist()
    assert offsets() == [0, 0, 0, -1, 0]
    clear_heads(doc)
    assert offsets() == [0] * 5
    assert [t.is_sent_start for t in doc] == [True, False, True, False, False]


def test_circular():
    assert not circular([2, 0, 2])
    assert circular([2, 1, 0])
    assert circular([1])


def test_enclitic_gives_up_its_place():
    if not Token.has_extension("is_enclitic"):
        Token.set_extension("is_enclitic", default=False)
    # Persius 1.48-49, as first parsed: extremum depended on -que
    doc = Doc(spacy.blank("la").vocab, words=["finem", "extremum", "que", "esse", "recuso"],
              heads=[1, 2, 4, 2, 4], deps=["nsubj", "xcomp", "xcomp", "cop", "ROOT"])
    doc[2]._.is_enclitic = True
    free_enclitics(doc)
    assert [t.head.i for t in doc] == [1, 4, 1, 1, 4]
    assert doc[1].dep_ == "xcomp"
    # and when -que had been taken for the main word
    doc = Doc(doc.vocab, words=["ferus", "ultor", "que"], heads=[1, 2, 2], deps=["amod", "nsubj", "ROOT"])
    doc[2]._.is_enclitic = True
    free_enclitics(doc)
    assert [(t.head.i, t.dep_) for t in doc][:2] == [(1, "amod"), (1, "ROOT")]
    assert doc[2].head.i == 1
