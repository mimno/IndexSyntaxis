from pathlib import Path

import pytest

from concordance import catalog, corpus, tei
from concordance.problems import Problem

HERE = Path(__file__).parent


def body(xml):
    return tei.read_tei(f'<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div type="edition" n="urn:x">{xml}'
                        '</div></body></text></TEI>'.encode())


def div(n, inner, subtype="section"):
    return f'<div type="textpart" n="{n}" subtype="{subtype}">{inner}</div>'


def test_citations_come_from_nesting_and_sentences_cross_sections():
    blocks = body(div(1, div(1, div(1, "<p>Gallia est divisa in partes,</p>") + div(2, "<p>quarum unam incolunt.</p>")
                             + div(3, "<p>Hi differunt.</p>"), "chapter"), "book"))
    assert [b.ref for b in blocks] == [("1", "1", "1"), ("1", "1", "2"), ("1", "1", "3")]
    assert [b.fresh for b in blocks] == [True, False, True]


def test_editorial_matter_is_left_out():
    blocks = body(div(1, "<head>LIBER</head><p>Arma<note>a note <foreign>x</foreign></note> "
                         "<choice><sic>uirom</sic><corr>uirum</corr></choice> cano <sic>sic</sic>.</p>"))
    assert blocks[0].text == "Arma uirum cano sic."


def test_verse_lines_shared_lines_and_missing_numbers():
    blocks = body(div(1, '<l n="1">unus</l><l>duo</l><l n="3" part="I">tres,</l><l n="3" part="F">quattuor</l>', "poem")
                  + div(2, '<l n="1">novum</l>', "poem"))
    assert [(b.ref[-1], b.text) for b in blocks] == [("1", "unus"), ("2", "duo"), ("3", "tres, quattuor"), ("1", "novum")]
    assert blocks[3].fresh and all(b.verse for b in blocks)


def test_a_new_speaker_starts_a_new_sentence():
    blocks = body('<sp><speaker>A</speaker><l n="5" part="I">Quid ais</l></sp><sp><speaker>B</speaker><l n="5" part="F">Nihil</l></sp>')
    assert [(b.ref, b.text, b.fresh) for b in blocks] == [(("5",), "Quid ais", True), (("5",), "Nihil", True)]


def test_section_milestones_refine_the_citation_but_not_the_link():
    blocks = body(div(4, '<p><milestone unit="section" n="1"/>Unum. <milestone unit="section" n="2"/>Duo.</p>', "chapter"))
    assert [(b.ref, b.citable) for b in blocks] == [(("4", "1"), 1), (("4", "2"), 1)]


def test_old_files_with_undefined_entities():
    blocks = tei.read_tei(b'<!DOCTYPE TEI.2 PUBLIC "x" "tei.dtd" [<!ENTITY % P "INCLUDE">%P;%Q;]><TEI.2><text><body>'
                          b'<div1 type="book" n="2"><p>Hoc &mdash; illud &amp; id.</p></div1></body></text></TEI.2>')
    assert (blocks[0].ref, blocks[0].text) == (("2",), "Hoc — illud & id.")


def test_plain_text():
    prose = tei.read_plain("# 1\nPrimum hoc.\n\nDeinde\nillud.\n\n# 2\nTertium.")
    assert [(".".join(b.ref), b.text) for b in prose] == [("1.1", "Primum hoc."), ("1.2", "Deinde illud."), ("2.1", "Tertium.")]
    verse = tei.read_plain("arma uirumque\ncano\n\n# 2\nmusa", verse=True)
    assert [".".join(b.ref) for b in verse] == ["1", "2", "2.1"]


def test_parser_copy_keeps_its_place_in_the_printed_text():
    printed = "[Mūsæ] †quid\nest"
    plain, places = tei.for_parser(printed)
    assert plain == "Musae quid est"
    assert "".join(printed[i] for i in places) == "Mūsææ quid\nest"


def test_selection():
    blocks = [tei.Block((n, "1"), n) for n in ("1", "1s", "2", "3", "10")]
    assert [b.text for b in tei.select(blocks, only="1-2, 10")] == ["1", "2", "10"]
    assert [b.text for b in tei.select(blocks, omit="1s,3")] == ["1", "2", "10"]


@pytest.mark.parametrize("entry, urns", [
    ("Vergil, Aeneid", ["phi0690.phi003"]), ("virgil, eclogues", ["phi0690.phi001"]),
    ("Persius", ["phi0969.phi001"]), ("phi0448.phi001", ["phi0448.phi001"]),
    ("urn:cts:latinLit:phi0631.phi001.perseus-lat4", ["phi0631.phi001.perseus-lat4"]),
    ({"author": "Horace", "works": ["Odes", "Epodes"]}, ["phi0893.phi001", "phi0893.phi003"]),
    ("Seneca, Medea", ["phi1017.phi004"]), ("Sallust, Catiline", ["phi0631.phi001.perseus-lat3"]),
])
def test_finding_texts(entry, urns):
    found = corpus.resolve(entry, HERE)
    assert len(found) == len(urns) and all(u in t.urn for u, t in zip(urns, found))


def test_livy_defaults_to_the_surviving_books_unless_told_otherwise():
    assert corpus.resolve("Livy", HERE)[0].only == "1-10, 21-45"
    part = corpus.resolve({"author": "Livy", "work": "Ab Urbe Condita", "only": "1-5"}, HERE)[0]
    assert part.only == "1-5"


def test_every_author_is_found_by_the_name_we_print():
    for a in catalog.load()["authors"]:
        assert catalog.the_author(catalog.author_name(a)) == a


def test_names_file_mentions_only_real_works():
    authors = catalog.load()["authors"]
    for k, v in catalog.names()["works"].items():
        a, w = k.split(".")
        assert w in authors[a]["works"], k
        assert v.get("edition", None) in (None, *authors[a]["works"][w]["editions"]), k


@pytest.mark.parametrize("settings, message", [
    ({"texts": ["Salust"]}, "Did you mean 'Sallust'"), ({"text": ["Sallust"]}, "Did you mean 'texts'"),
    ({"texts": ["Vergil, Odyssey"]}, "Georgics"), ({"texts": ["missing.txt"]}, "no file"), ({}, "No texts"),
    ({"texts": ["Pliny"]}, "several authors"), ({"texts": [{"author": "Ovid", "only": 1}]}, "single work"),
])
def test_helpful_messages(settings, message):
    with pytest.raises(Problem, match=message):
        corpus.make(settings, HERE)
