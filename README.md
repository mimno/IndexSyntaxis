# IndexSyntaxis

Builds a grammatical concordance to any Latin texts you choose: every
*cum*-clause, ablative absolute, indirect question and so on, sorted into
patterns, compared across works, and cited. The result is a website in a
folder, which you can open from disk or put on GitHub Pages.

You decide **which texts** and **which grammatical categories**. Both are short,
plain-text files. No programming is needed.

## Start

Install [uv](https://docs.astral.sh/uv/), then in this folder:

    uv run concordance build Sallust --open

The first run downloads the parser (several hundred MB) and the texts. Later
runs reuse both. Parsing takes roughly 15–30 seconds per 100,000 words.

## Choosing texts

    uv run concordance authors              # everyone in Perseus's Latin collection
    uv run concordance works Cicero         # works and editions
    uv run concordance new satire.yaml Persius "Horace, Satires"
    uv run concordance build satire.yaml

`satire.yaml` is the corpus file. A text can be:

| Write | To get |
|---|---|
| `Tacitus` | everything by an author |
| `Vergil, Aeneid` | one work |
| `phi0690.phi003` | the same, by its Perseus code |
| `author:` / `work:` / `only: 1-5` | part of a work (`omit:` leaves parts out) |
| `url: https://github.com/...` | any TEI file on GitHub |
| `file: my-text.xml` | your own TEI, `.txt`, or already-parsed `.conllu` file |

Perseus sometimes holds several editions of a work. `check` and the finished
site both say which was used and why; `edition:` chooses another. Watch Livy:
Perseus's four editions cover different books.

## Choosing the parser

LatinCy comes in two strengths. Set `parser:` in the corpus file.

| | `standard` | `accurate` |
|---|---|---|
| LatinCy model | `la_core_web_lg` 3.9.8 | `la_core_web_trf` 3.9.10 |
| Right governing word and relation* | 75% | 83% |
| Right inflection* | 91% | 94% |
| Time per 100,000 words | under 30 seconds | one to two minutes |
| Extra disk space | none | about 2.5 GB |
| Memory while parsing | modest | up to about 6 GB |

*LatinCy's published test scores. Install the second with `uv sync --extra accurate`,
and run it with `uv run --extra accurate concordance build ...`. Counts from the two
are not comparable, so use one parser for everything you mean to compare.

## Choosing categories

The standard grammar has eighteen categories, with references to Allen and
Greenough. To add, change, or drop some:

    uv run concordance grammar my-grammar.yaml

and put `grammar: my-grammar.yaml` in the corpus file. A category reads like this:

```yaml
nominative and infinitive:
  title: Nominative and infinitive
  find:
    clause mood: infinitive
    depends on: {voice: passive, verb class: [saying, perceiving], call: main}
  pattern: "{main.lemma} + {clause tense} infinitive"
```

Test it on a sentence of your own before building anything:

    uv run concordance try "Dicitur Homerus caecus fuisse." --grammar my-grammar.yaml

[Writing categories](docs/writing-categories.md) is the full guide.

## What to trust

- **No generative AI is used in building a concordance.** Texts are parsed by
  [LatinCy](https://huggingface.co/latincy), a statistical parser that runs on
  your computer, and sorted by the rules in the grammar file. The same input
  always gives the same output.
- **The parser makes mistakes**, more in verse than prose. Counts are estimates.
  Every example has a *parse* button showing the analysis it rests on.
- **To correct the parser**, copy a file from `library/parses/`, edit it in any
  CoNLL-U editor, and list your copy as `file: corrected.conllu`.
- **The word lists in the standard grammar are short and visible.** They start
  from the verbs Allen and Greenough names. They, and the rules, were drafted
  with Claude's help and deserve a Latinist's review.
- Each site has a *How this was made* page listing editions, versions, what was
  left out, and the entire grammar. `examples.tsv` holds every example, for
  Excel or R.

## For developers

`uv run pytest` runs the tests. The path of a text through `src/concordance/`:
`catalog.py` (find it) → `tei.py` (read it) → `parser.py` (parse it) → `words.py`
(traditional terms) → `grammar.py` (apply rules) → `analysis.py` → `site.py`.

Texts come from the [Perseus Digital Library](https://github.com/PerseusDL/canonical-latinLit),
at a fixed commit; `concordance update-catalog` moves to the latest.
