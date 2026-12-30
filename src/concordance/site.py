"""Write the results as a plain website: a folder of HTML files that opens
from disk, and can equally be put on GitHub Pages or any server."""
import csv
import hashlib
import json
import shutil
from collections import Counter
from datetime import date
from html import escape
from pathlib import Path

from . import conllu, tei
from .analysis import pooled
from .corpus import slug
from .grammar import as_yaml
from .problems import Problem

DATA = Path(__file__).parent / "data"
MARKER = ".made-by-concordance"
PARSES_PER_FILE = 200
SAMPLE = 6


def file_name(category, pattern, page=1):
    # A digest keeps names distinct when punctuation is all that differs.
    digest = hashlib.md5(f"{category}|{pattern}".encode()).hexdigest()[:6]
    return f"{slug(category)}-{slug(pattern)[:60]}-{digest}{f'-{page}' if page > 1 else ''}.html"


def prepare(folder):
    if folder.exists() and any(folder.iterdir()):
        if not (folder / MARKER).exists():
            raise Problem(f"{folder} already has something in it that this program did not make.\n"
                          "  Choose another folder with `output:` in the corpus file.")
        for part in ("categories", "patterns", "parses"):
            shutil.rmtree(folder / part, ignore_errors=True)
    for part in ("categories", "patterns", "parses"):
        (folder / part).mkdir(parents=True, exist_ok=True)
    (folder / MARKER).write_text("Rebuilding replaces the contents of this folder.\n")
    (folder / ".nojekyll").touch()


class Site:
    def __init__(self, corpus, grammar, results):
        self.corpus, self.grammar, self.r = corpus, grammar, results
        self.folder, self.texts = corpus.output, {t.id: t for t in corpus.texts}
        self.groups = corpus.groups()
        self.citable = {}
        for tid, path in results.files.items():
            depth = conllu.header(path).get("citable", "")
            self.citable[tid] = int(depth) if depth.isdigit() else 0
        self.totals = {c: sum(p.counts.total() for p in ps.values()) for c, ps in results.patterns.items()}

    # ------------------------------------------------------------ pieces

    def page(self, path, title, body, here="", root="../"):
        links = [f'<a class="home" href="{root}index.html">{escape(self.corpus.title)}</a>']
        for cid, c in self.grammar.categories.items():
            mark = ' class="here" aria-current="page"' if cid == here else ""
            links.append(f'<a{mark} href="{root}categories/{slug(cid)}.html">{escape(c.title)}'
                         f'<span class="n">{self.totals[cid]:,}</span></a>')
        links.append("<hr>")
        for name, label in (("architecture", "Sentence architecture"), ("method", "How this was made")):
            mark = ' class="here" aria-current="page"' if name == here else ""
            links.append(f'<a{mark} href="{root}{name}.html">{label}</a>')
        full = title if title == self.corpus.title else f"{title} · {self.corpus.title}"
        (self.folder / path).write_text(f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{escape(full)}</title><link rel="stylesheet" href="{root}style.css"></head>
<body data-root="{root}"><div class="wrap"><nav aria-label="Categories">{"".join(links)}</nav><main>
{body}
<p class="foot">Found by rule in an automatic parse, which makes mistakes, particularly in verse.
Check the parse of any example before relying on it. <a href="{root}method.html">How this was made</a></p>
</main></div><script src="{root}site.js"></script></body></html>""", encoding="utf-8")

    def cite(self, text_id, citation):
        t = self.texts[text_id]
        label = escape(f"{t.abbreviation} {citation}".strip())
        first = citation.split("–")[0]
        if t.urn and first and self.citable[text_id]:
            passage = ".".join(first.split(".")[:self.citable[text_id]])
            return (f'<a class="cite" title="Open in the Perseus Scaife reader" '
                    f'href="https://scaife.perseus.org/reader/{t.urn}:{escape(passage)}/">{label}</a>')
        return f'<span class="cite">{label}</span>'

    def example(self, text_id, number, citation, html):
        verse = "<br>" in html
        body = f'<span class="verse" lang="la">{html}</span>' if verse else f'<span lang="la">{html}</span>'
        return (f'{self.cite(text_id, citation)}'
                f'<button data-s="{text_id}:{number}" aria-expanded="false">parse</button> {body}')

    def rate(self, counts, group, total, per=1000):
        base = pooled(total, group)
        return per * pooled(counts, group) / base if base else 0

    def bars(self, pattern):
        if len(self.groups) == 1:
            ids = next(iter(self.groups.values()))
            return (f'<p class="tally ui">{self.rate(pattern.counts, ids, self.r.words):.2f} per 1,000 words, '
                    f'{self.rate(pattern.counts, ids, self.r.sentences):.1f} per 1,000 sentences</p>')
        rates = {g: self.rate(pattern.counts, ids, self.r.words) for g, ids in self.groups.items()}
        top, rows = max(rates.values()) or 1, []
        first = next(iter(pattern.tallies.values()), {})
        for g, ids in self.groups.items():
            words = Counter()
            for t in ids:
                words.update(first.get(t, {}))
            common = ", ".join(f"{escape(w)} {n}" for w, n in words.most_common(4))
            rows.append(f'<span>{escape(g)}</span><i><b style="width:{100 * rates[g] / top:.0f}%"></b></i>'
                        f'<span class="v">{rates[g]:.2f} <span class="n">/1k words</span> · '
                        f'{self.rate(pattern.counts, ids, self.r.sentences):.1f} <span class="n">/1k sentences</span> · '
                        f'{pooled(pattern.counts, ids):,}</span><span class="w">{common}</span>')
        return f'<div class="bars">{"".join(rows)}</div>'

    def tallies(self, pattern):
        out = []
        for label, by_text in pattern.tallies.items():
            words = Counter()
            for c in by_text.values():
                words.update(c)
            listing = ", ".join(f"<i>{escape(w)}</i>&nbsp;{n:,}" for w, n in words.most_common(15))
            out.append(f'<p class="tally"><b>{escape(label)}:</b> {listing}</p>')
        return "".join(out)

    def sample(self, pattern):
        """Short examples, taking the texts in turn."""
        by_text = {}
        for h in sorted(pattern.hits, key=lambda h: (abs(h.words - 14), h.sentence)):
            by_text.setdefault(h.text_id, []).append(h)
        order, chosen = [t for t in self.texts if t in by_text], []
        while len(chosen) < SAMPLE and any(by_text[t] for t in order):
            for t in order:
                if by_text[t] and len(chosen) < SAMPLE:
                    chosen.append(by_text[t].pop(0))
        return chosen

    def examples(self, hits):
        return '<ul class="ex">' + "".join(
            f"<li>{self.example(h.text_id, h.sentence, h.citation, h.html)}</li>" for h in hits) + "</ul>"

    # ------------------------------------------------------------- pages

    def category(self, cid):
        c, patterns = self.grammar.categories[cid], self.r.patterns[cid]
        reference = escape(c.reference)
        if c.read_more:
            reference = f'<a href="{escape(c.read_more)}">{reference or "Read more"}</a>'
        parts = [f'<h1>{escape(c.title)}</h1><p class="sub">{escape(c.about)} {reference}</p>'
                 f'<p class="ui n">{self.totals[cid]:,} instances in {len(patterns)} patterns</p>'
                 f'<details class="rule"><summary class="ui">The rule that finds these</summary>'
                 f'<pre>{escape(as_yaml({k: v for k, v in c.spec.items() if k not in ("title", "about", "reference", "read_more", "notes")}))}</pre></details>']
        if len(patterns) > 8:
            parts.append('<p><input type="search" id="filter" placeholder="Filter patterns" aria-label="Filter patterns"></p>')

        def block(name, p):
            total, note = p.counts.total(), c.note_for(name)
            return (f'<details class="pat"><summary><b>{escape(name)}</b><span class="n">{total:,}</span></summary><div>'
                    + (f'<p class="note">{escape(note)}</p>' if note else "") + self.bars(p) + self.tallies(p)
                    + self.examples(self.sample(p))
                    + f'<p class="ui"><a href="../patterns/{file_name(cid, name)}">'
                      f'{"The only example" if total == 1 else f"All {total:,} examples"}</a></p></div></details>')
        common = {n: p for n, p in patterns.items() if p.counts.total() >= self.corpus.rare_below}
        rare = {n: p for n, p in patterns.items() if n not in common}
        if not common:
            common, rare = rare, {}
        headings = {}
        for name, p in common.items():
            headings.setdefault(p.under, []).append((name, p))
        for under, members in sorted(headings.items(), key=lambda kv: -sum(p.counts.total() for _, p in kv[1])):
            if under and len(headings) > 1:
                n = sum(p.counts.total() for _, p in members)
                parts.append(f'<h2>{escape(under[0].upper() + under[1:])} <span class="n ui">{n:,}</span></h2>')
            parts += [block(n, p) for n, p in members]
        if rare:
            parts.append(f'<h2>Rare patterns <span class="n ui">fewer than {self.corpus.rare_below} instances each</span></h2>')
            parts += [block(n, p) for n, p in rare.items()]
        if not patterns:
            parts.append("<p>None were found in this corpus.</p>")
        self.page(f"categories/{slug(cid)}.html", c.title, "".join(parts), here=cid)

    def pattern(self, cid, name, p):
        c, size = self.grammar.categories[cid], self.corpus.examples_per_page
        pages = [p.hits[i:i + size] for i in range(0, len(p.hits), size)]
        starts = {}  # text -> page on which its examples begin
        for n, hits in enumerate(pages, 1):
            for h in hits:
                starts.setdefault(h.text_id, n)
        note = c.note_for(name)
        for n, hits in enumerate(pages, 1):
            parts = [f'<p class="ui"><a href="../categories/{slug(cid)}.html">{escape(c.title)}</a></p>'
                     f"<h1>{escape(name)}</h1>" + (f'<p class="note">{escape(note)}</p>' if note else "")
                     + f'<p class="ui n">{len(p.hits):,} examples, in the order of the texts</p>']
            if len(self.texts) > 1:
                jump = " · ".join(
                    f'<a href="{file_name(cid, name, at)}#{t}">{escape(self.texts[t].label)}</a> {p.counts[t]:,}'
                    for t, at in starts.items())
                parts.append(f'<p class="ui">{jump}</p>')
            steps = []
            if len(pages) > 1:
                if n > 1:
                    steps.append(f'<a href="{file_name(cid, name, n - 1)}">Previous</a>')
                steps.append(f"Page {n} of {len(pages)}")
                if n < len(pages):
                    steps.append(f'<a href="{file_name(cid, name, n + 1)}">Next</a>')
            steps = f'<p class="ui">{" · ".join(steps)}</p>' if steps else ""
            parts.append(steps)
            by_text = {}
            for h in hits:
                by_text.setdefault(h.text_id, []).append(h)
            for t, hs in by_text.items():
                parts.append(f'<h2 id="{t}">{escape(self.texts[t].label)}</h2>' + self.examples(hs))
            self.page(f"patterns/{file_name(cid, name, n)}", name, "".join(parts) + steps, here=cid)

    def index(self):
        c = self.corpus
        words, sentences = self.r.words.total(), self.r.sentences.total()
        parts = [f'<h1>{escape(c.title)}</h1>' + (f'<p class="sub">{escape(c.subtitle)}</p>' if c.subtitle else ""),
                 f'<p class="sub">{sum(self.totals.values()):,} constructions of {len(self.totals)} kinds in '
                 f'{words:,} words ({sentences:,} sentences). Each kind is divided into patterns; each pattern lists '
                 'every example with its citation, and each example can show the parse it rests on.</p>',
                 '<h2>Categories</h2><div class="scroll"><table><tr><th>Instances per 1,000 words</th><th>All</th>'
                 + ("".join(f"<th>{escape(g)}</th>" for g in self.groups) if len(self.groups) > 1 else "") + "</tr>"]
        for cid, cat in self.grammar.categories.items():
            counts = Counter()
            for p in self.r.patterns[cid].values():
                counts.update(p.counts)
            row = [f'<td><a href="categories/{slug(cid)}.html">{escape(cat.title)}</a></td>'
                   f"<td>{self.rate(counts, self.texts, self.r.words):.1f}</td>"]
            if len(self.groups) > 1:
                rates = [self.rate(counts, ids, self.r.words) for ids in self.groups.values()]
                top = max(rates) or 1
                row += [f'<td style="background:rgba(176,141,62,{0.45 * x / top:.2f})">{x:.1f}</td>' for x in rates]
            parts.append(f"<tr>{''.join(row)}</tr>")
        parts.append("</table></div>")
        if len(self.groups) > 1:
            parts.append('<p class="ui n">Shading compares the texts within each row.</p>')
        parts.append('<h2>Texts</h2><div class="scroll"><table><tr><th>Text</th><th class="t">Edition</th>'
                     "<th>Words</th><th>Sentences</th></tr>")
        for t in c.texts:
            source = f'<a href="{escape(t.link)}">{escape(t.source)}</a>' if t.link else escape(t.source)
            part = f" ({escape(selection(t))})" if t.only or t.omit else ""
            parts.append(f'<tr><td>{escape(t.label)}{part}</td><td class="t">{source}</td>'
                         f"<td>{self.r.words[t.id]:,}</td><td>{self.r.sentences[t.id]:,}</td></tr>")
        parts.append('</table></div><p class="ui">Everything listed here is also in <a href="examples.tsv">examples.tsv</a>, '
                     "which opens in Excel or R.</p>")
        self.page("index.html", c.title, "".join(parts), root="")

    def architecture(self):
        many = len(self.groups) > 1
        parts = ["<h1>Sentence architecture</h1><p class=\"sub\">The order of subordinate constructions around the main "
                 "verb (MAIN) in whole sentences. ‖ marks a sentence that ends with its main verb. Figures by text are "
                 "sentences per 1,000. The eighty commonest are shown.</p>"
                 '<div class="scroll"><table><tr><th>Order</th><th>Sentences</th>'
                 + ("".join(f"<th>{escape(g)}</th>" for g in self.groups) if many else "") + "</tr>"]
        ranked = sorted(self.r.skeletons.items(), key=lambda kv: (-kv[1].total(), kv[0]))[:80]
        for sk, counts in ranked:
            cells = "".join(f"<td>{self.rate(counts, ids, self.r.sentences):.1f}</td>"
                            for ids in self.groups.values()) if many else ""
            parts.append(f"<tr><td>{escape(sk)}</td><td>{counts.total():,}</td>{cells}</tr>")
            if sk in self.r.skeleton_examples:
                span = 2 + (len(self.groups) if many else 0)
                parts.append(f'<tr><td class="t" colspan="{span}">{self.example(*self.r.skeleton_examples[sk])}</td></tr>')
        self.page("architecture.html", "Sentence architecture", "".join(parts) + "</table></div>",
                  here="architecture", root="")

    def method(self):
        left_out = sorted(set(tei.LEFT_OUT.values()))
        parsers = dict.fromkeys(conllu.header(p).get("parser", "supplied by the user") for p in self.r.files.values())
        rows = "".join(
            f'<tr><td>{escape(t.label)}</td><td class="t">{escape(t.urn or str(t.path or t.url))}</td>'
            f'<td class="t">{escape("; ".join(x for x in (selection(t), t.edition_note) if x))}</td>'
            f'<td class="t">{f"<a href={chr(34)}{escape(t.link)}{chr(34)}>source</a>" if t.link else ""}</td></tr>'
            for t in self.corpus.texts)
        credit = """
<p>Texts from the <a href="https://github.com/PerseusDL/canonical-latinLit">Perseus Digital Library</a>, used under
<a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>. They have been divided into sentences and
marked up here; the quotations on this site are shared under the same license.</p>""" if any(
            t.urn.startswith("urn:cts:latinLit") for t in self.corpus.texts) else ""
        spec = as_yaml(self.grammar.spec)
        (self.folder / "grammar.yaml").write_text(spec, encoding="utf-8")
        body = f"""<h1>How this was made</h1>
<p class="sub">Built on {date.today():%d %B %Y}. The same texts, parser, and grammar always give the same result.
No generative AI took part in the analysis.</p>
<h2>1. The texts</h2>
<div class="scroll"><table><tr><th>Text</th><th class="t">Identifier</th><th class="t">Notes</th><th class="t">Look</th></tr>{rows}</table></div>
<p>Left out of the analysis: {escape(", ".join(left_out))}. Where an edition gives both, the corrected, regularised,
or expanded reading is used. Brackets and daggers are shown but ignored in parsing.</p>{credit}
<h2>2. The parse</h2>
<p>Every word was assigned a dictionary form, a part of speech, its inflection, and a governing word by:
{escape("; ".join(parsers))}. <a href="https://huggingface.co/latincy">LatinCy</a> (Patrick J. Burns, 2023) is a
statistical tagger and parser trained on Latin treebanks. It is wrong often enough to matter, more so in verse, and
a wrong parse produces a wrong example or hides a right one. The button beside each example shows its parse.</p>
<h2>3. The grammar</h2>
<p>The categories are rules written out in {escape(self.grammar.source)}, given in full below and as
<a href="grammar.yaml">grammar.yaml</a>. Each category page also shows its own rule. A word can belong to more than
one category unless the rule says otherwise.</p>
<h2>4. The figures</h2>
<p>Rates are instances per 1,000 words, not counting punctuation; an enclitic such as -que counts as a word.
Rates per 1,000 sentences are given beside them, but depend on how each editor punctuates. The examples shown first
under each pattern are those nearest fourteen words long, taking the texts in turn.</p>
<details class="rule"><summary class="ui">The whole grammar</summary><pre>{escape(spec)}</pre></details>"""
        self.page("method.html", "How this was made", body, here="method", root="")

    def table(self):
        with open(self.folder / "examples.tsv", "w", encoding="utf-8-sig", newline="") as f:
            out = csv.writer(f, delimiter="\t")
            out.writerow(["author", "work", "citation", "sentence", "category", "pattern", "head word",
                          "dictionary form", "phrase", "full sentence"])
            for cid, patterns in self.r.patterns.items():
                for name, p in patterns.items():
                    for h in p.hits:
                        t = self.texts[h.text_id]
                        out.writerow([t.author, t.title, h.citation, h.sentence, self.grammar.categories[cid].title,
                                      name, h.head, h.lemma, h.phrase, h.plain])

    def write(self):
        prepare(self.folder)
        for name in ("style.css", "site.js"):
            shutil.copy(DATA / name, self.folder / name)
        for t, parses in self.r.parses.items():
            for i in range(0, len(parses), PARSES_PER_FILE):
                name = f"{t}-{i // PARSES_PER_FILE}"
                data = json.dumps(parses[i:i + PARSES_PER_FILE], ensure_ascii=False, separators=(",", ":"))
                (self.folder / "parses" / f"{name}.js").write_text(f'parsesLoaded("{name}",{data})', encoding="utf-8")
        self.index()
        self.architecture()
        self.method()
        for cid, patterns in self.r.patterns.items():
            self.category(cid)
            for name, p in patterns.items():
                self.pattern(cid, name, p)
        self.table()
        return self.folder / "index.html"


def selection(t):
    return "; ".join(x for x in (f"only {t.only}" if t.only else "", f"without {t.omit}" if t.omit else "") if x)
