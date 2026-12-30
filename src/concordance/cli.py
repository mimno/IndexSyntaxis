"""The `concordance` command."""
import sys
from pathlib import Path

import click

from . import catalog, corpus as corpora, grammar as grammars
from .problems import Problem


class Plainly(click.Group):
    """Show problems the user can fix as plain messages."""

    def invoke(self, ctx):
        try:
            return super().invoke(ctx)
        except Problem as e:
            click.secho(f"\n{e}\n", fg="red", err=True)
            sys.exit(1)


@click.group(cls=Plainly, context_settings={"help_option_names": ["-h", "--help"]})
def main():
    """Grammatical concordances to Latin texts.

    \b
    Quick start:   concordance build Sallust
    For a project: concordance new sallust.yaml Sallust "Caesar, Gallic War"
                   (edit sallust.yaml)
                   concordance build sallust.yaml
    """


@main.command()
@click.argument("name", required=False)
def authors(name):
    """List authors in the Perseus collection, or those matching NAME."""
    found = catalog.find_authors(name) if name else list(catalog.load()["authors"])
    if not found:
        catalog.the_author(name)
    for a in sorted(found, key=catalog.author_name):
        n = len(catalog.load()["authors"][a]["works"])
        click.echo(f"  {catalog.author_name(a):32} {n:3} {'work ' if n == 1 else 'works'}  {a}")


@main.command()
@click.argument("author")
def works(author):
    """List the works of AUTHOR, with every edition available."""
    a = catalog.the_author(author)
    click.echo(f"{catalog.author_name(a)}")
    for w, work in catalog.load()["authors"][a]["works"].items():
        chosen, _ = catalog.choose_edition(a, w)
        click.echo(f"  {catalog.work_title(a, w):42} {a}.{w}")
        for e, description in work["editions"].items():
            if len(work["editions"]) > 1:
                click.echo(f"      {'*' if e == chosen else ' '} {e:14} {description[:100]}")
    click.echo("  (* = used unless you name another with `edition:`)" if any(
        len(w["editions"]) > 1 for w in catalog.load()["authors"][a]["works"].values()) else "", nl=True)


TEMPLATE = """\
# A corpus for `concordance build`. Lines starting with # are only comments.

title: {title}
# subtitle: A sentence for the front page.

texts:
{texts}
# Other ways to list a text:
#   - Tacitus                          everything by an author
#   - Vergil, Aeneid                   one work
#   - author: Livy                     part of a work
#     work: Ab Urbe Condita
#     only: 1-5, 21
#   - author: Sallust                  a particular edition (see `concordance works Sallust`)
#     work: Catiline
#     edition: perseus-lat4
#   - url: https://github.com/...      any TEI file on GitHub
#     author: Persius
#     title: Saturae
#   - file: my-text.txt                a file of your own (.xml, .txt, or a .conllu treebank)
#     author: Anonymous
#     title: Carmen
#     verse: yes

grammar: standard        # or a file made with `concordance grammar my-grammar.yaml`
compare by: work         # or author
rare below: 5            # patterns with fewer examples go at the foot of the page
examples per page: 200
parser: standard         # or accurate: slower, larger, better (see the README)
"""


def _fresh(path):
    path = Path(path)
    if path.exists():
        raise Problem(f"{path} already exists; choose another name.")
    if path.suffix not in (".yaml", ".yml"):
        raise Problem(f"The name should end in .yaml, for example {path.stem}.yaml")
    return path


@main.command()
@click.argument("file")
@click.argument("texts", nargs=-1, required=True)
def new(file, texts):
    """Start a corpus FILE listing TEXTS, ready to edit."""
    path = _fresh(file)
    made = corpora.make({"texts": list(texts)}, Path.cwd())
    lines = "".join(f"  - {t}\n" for t in texts)
    path.write_text(TEMPLATE.format(title=made.title, texts=lines), encoding="utf-8")
    click.echo(f"Wrote {path} ({len(made.texts)} texts). Next:\n  concordance check {path}\n  concordance build {path}")


GRAMMAR_TEMPLATE = """\
# Your own grammar. It starts from the standard one and lists only what you
# want to be different. See docs/writing-categories.md for the full guide.

extends: standard

# Use only some categories, or all but some:
# keep only: [ablative absolute, participles]
# leave out: [dative of possession]

# Categories in the standard grammar:
{names}
categories:

  # A new category. Try it on a sentence of your own with
  #   concordance try "Dicitur Homerus caecus fuisse." --grammar {file}
  nominative and infinitive:
    title: Nominative and infinitive
    about: A passive verb of saying or thinking with an infinitive (dicitur esse).
    find:
      clause mood: infinitive
      depends on: {{voice: passive, verb class: [saying, thinking and knowing, perceiving], call: main}}
    pattern: "{{main.lemma}} + {{clause tense}} infinitive"
    tally:
      Infinitives: "{{lemma}}"

  # To change a standard category, give its name and only the settings to
  # replace. This one divides cum-clauses by mood alone:
  # cum clauses:
  #   pattern: "cum + {{clause mood}}"
"""


@main.command()
@click.argument("file")
@click.option("--full", is_flag=True, help="Copy the whole standard grammar instead of extending it.")
def grammar(file, full):
    """Start a grammar FILE of your own, ready to edit."""
    path = _fresh(file)
    if full:
        path.write_text(grammars.STANDARD.read_text(encoding="utf-8"), encoding="utf-8")
    else:
        names = "".join(f"#   {c.replace('_', ' ')}\n" for c in grammars.load().categories)
        path.write_text(GRAMMAR_TEMPLATE.format(names=names, file=path), encoding="utf-8")
    click.echo(f"Wrote {path}. Put `grammar: {path.name}` in your corpus file to use it.")


def _corpus(arguments):
    if len(arguments) == 1 and arguments[0].endswith((".yaml", ".yml")):
        return corpora.load(arguments[0])
    made = corpora.make({"texts": list(arguments)}, Path.cwd())
    made.output = Path.cwd() / "sites" / corpora.slug(" ".join(arguments))[:60]
    return made


def _list_texts(corpus):
    for t in corpus.texts:
        click.echo(f"  {t.label}  [{t.abbreviation}]\n      {t.source[:110]}")
        for remark in (t.edition_note and f"edition: {t.edition_note}", t.only and f"only: {t.only}",
                       t.omit and f"omitting: {t.omit}"):
            if remark:
                click.echo(f"      {remark}")


@main.command()
@click.argument("corpus", nargs=-1, required=True)
def check(corpus):
    """Check a CORPUS file and its grammar without building anything."""
    c = _corpus(corpus)
    g = grammars.load(c.grammar, c.base)
    click.echo(f"{c.title}\n\nTexts:")
    _list_texts(c)
    click.echo(f"\nGrammar: {g.source}, {len(g.categories)} categories\n" +
               "".join(f"  {cat.title}\n" for cat in g.categories.values()) + f"\nWill be written to {c.output}")


@main.command()
@click.argument("corpus", nargs=-1, required=True)
@click.option("--open", "show", is_flag=True, help="Open the result in a browser.")
def build(corpus, show):
    """Build the site for a CORPUS file, or directly for named texts."""
    from . import analysis, site

    c = _corpus(corpus)
    g = grammars.load(c.grammar, c.base)
    if c.output.exists() and any(c.output.iterdir()) and not (c.output / site.MARKER).exists():
        site.prepare(c.output)  # says why not, before any long work
    click.echo(c.title)
    _list_texts(c)
    click.echo()
    index = site.Site(c, g, analysis.analyse(c, g, click.echo)).write()
    click.echo(f"\nDone: {index}")
    if show:
        click.launch(str(index))


@main.command("try")
@click.argument("sentence")
@click.option("--grammar", "file", default="standard", help="Grammar file to use.")
@click.option("--parser", "choice", type=click.Choice(["standard", "accurate"]), default="standard")
def try_out(sentence, file, choice):
    """Parse one SENTENCE and show what the grammar finds in it."""
    from . import parser, tei
    from .words import Sentence

    g = grammars.load(file, Path.cwd())
    for n, s in enumerate(parser.parse([tei.Block(("1",), sentence, fresh=True)], choice), 1):
        s = Sentence(s.tokens, n, "try", g.same_word)
        click.echo(f"\n{'':3} {'word':14} {'lemma':14} {'part of speech':14} {'form':40} depends on")
        for w in s.words:
            form = " ".join(filter(None, (w.tense, w.mood or (w.verb_form if w.verb_form != "finite" else None),
                                          w.voice, w.case, w.number, w.gender)))
            on = f"{w.parent.token.text}, " if w.parent else ""
            click.echo(f"{w.id:3} {w.token.text:14} {w.lemma:14} {w.pos:14} {form:40} {on}{w.role} ({w.relation})")
        found = g.matches(s)
        click.echo("\nFound:" if found else "\nNo category matches.")
        for m in found:
            words = " ".join(w.token.text for w in m.word.phrase() if w.pos != "punctuation")
            click.echo(f"  {g.categories[m.category].title}: {m.pattern}\n      {words}")


@main.command()
def vocabulary():
    """List everything a grammar file can test, and the possible values."""
    from .words import CLOSED, PROPERTIES, RELATIONS, SPECIAL_ROLES

    click.echo("Properties of a word:")
    for p, meaning in PROPERTIES.items():
        click.echo(f"  {p.replace('_', ' '):16} {meaning}")
        if p in CLOSED and not p.startswith("clause"):
            click.echo(f"  {'':16}   {', '.join(sorted(CLOSED[p]))}")
    click.echo("\nNeighbouring words:")
    for p in [*grammars.AROUND, *grammars.LACKING]:
        click.echo(f"  {p.replace('_', ' ')}")
    click.echo("\nRelations (code, and role in plain words):")
    for code, role in {**RELATIONS, **SPECIAL_ROLES}.items():
        click.echo(f"  {code:16} {role}")


@main.command("update-catalog")
def update_catalog():
    """Fetch the current list of texts from Perseus's GitHub repository."""
    before = catalog.load()["commit"]
    after = catalog.update()
    click.echo("Already up to date." if after["commit"] == before else
               f"Updated from {before[:7]} to {after['commit'][:7]}. Texts will be fetched again when next used.")
