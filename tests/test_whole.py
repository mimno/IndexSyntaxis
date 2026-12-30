"""From text to website, with the real parser."""
import csv
import re

import pytest

from concordance import analysis, conllu, corpus, grammar, site
from concordance.problems import Problem

TEXT = """# 1
[Cum] haec dixisset, Volvit saxum virumque vidit, qui

venturus erat. Mūsæ canunt.
"""


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("whole")
    with pytest.MonkeyPatch.context() as m:
        m.setenv("CONCORDANCE_LIBRARY", str(base / "library"))
        (base / "mine.txt").write_text(TEXT, encoding="utf-8")
        (base / "verse.txt").write_text("Arma virumque cano, Troiae qui primus ab oris\nItaliam, fato profugus, Laviniaque venit\nlitora.")
        c = corpus.make({"title": "Test <i>", "texts": [{"file": "mine.txt", "author": "Nemo", "title": "Prosa"},
                         {"file": "verse.txt", "author": "Nemo", "title": "Versus", "verse": True}]}, base, "t")
        g = grammar.load()
        r = analysis.analyse(c, g, lambda s: None)
        site.Site(c, g, r).write()
        first = r.files["nemo-prosa"].stat().st_mtime_ns
        assert corpus.parsed(c.texts[0]).stat().st_mtime_ns == first  # not parsed twice
    return c, g, r


def test_the_printed_text_survives_exactly(built):
    c, _, r = built
    for t in c.texts:
        printed = "".join(w.text + w.after for s in conllu.read(r.files[t.id]) for w in s.tokens)
        original = " ".join(b.text for b in t.blocks())
        assert printed.split() == original.split()


def test_citations_cross_paragraphs(built):
    _, _, r = built
    refs = [w.ref for s in conllu.read(r.files["nemo-prosa"]) for w in s.tokens]
    assert refs[0] == "1.1" and refs[-1] == "1.2"


def test_pages(built):
    c, _, r = built
    index = (c.output / "index.html").read_text()
    assert "Test &lt;i&gt;" in index
    for page in c.output.rglob("*.html"):  # every internal link leads somewhere
        for link in re.findall(r'(?:href|src)="([^"#:]+)[#"]', page.read_text()):
            assert (page.parent / link).exists(), (page.name, link)
    with open(c.output / "examples.tsv", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f, delimiter="\t"))
    assert len(rows) - 1 == sum(p.counts.total() for ps in r.patterns.values() for p in ps.values()) > 0


def test_never_overwrites_someone_elses_folder(built, tmp_path):
    (tmp_path / "thesis.docx").touch()
    with pytest.raises(Problem, match="already has something"):
        site.prepare(tmp_path)


def test_treebanks_from_elsewhere(tmp_path):
    p = tmp_path / "x.conllu"
    p.write_text("# sent_id = a\n# ref = 3.2\n1-2\tuirumque\t_\t_\t_\t_\t_\t_\t_\t_\n1\tuirum\tuir\tNOUN\t_\tCase=Acc\t0\troot\t_\t_\n"
                 "2\tque\tque\tCCONJ\t_\t_\t1\tcc\t_\t_\n3\t.\t.\tPUNCT\t_\t_\t1\tpunct\t_\t_\n\n")
    s, = conllu.read(p)
    assert "".join(t.text + t.after for t in s.tokens).strip() == "uirumque."
    assert s.tokens[0].ref == "3.2"


def test_the_example_in_the_readme(tmp_path, monkeypatch):
    from click.testing import CliRunner

    from concordance.cli import main
    monkeypatch.chdir(tmp_path)
    run = CliRunner().invoke
    assert run(main, ["grammar", "my.yaml"]).exit_code == 0
    result = run(main, ["try", "Dicitur Homerus caecus fuisse.", "--grammar", "my.yaml"])
    assert "Nominative and infinitive: dico + perfect infinitive" in result.output
    assert run(main, ["grammar", "my.yaml"]).exit_code == 1  # never overwrites
