"""Reading editions: turn a text file into Blocks of citable text.

A Block is one verse line, or one stretch of prose under a single citation
(book.chapter.section). Nothing here knows about particular authors: the
citation comes from the nesting of the edition's own <div type="textpart">
elements, and the line number from <l n="...">.
"""
import html
import re
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path

from lxml import etree

from .problems import Problem

# Contents that are the editor's or the stage manager's, not the author's.
# This list is reported on every site's "How this was made" page.
LEFT_OUT = {
    "note": "editorial notes", "bibl": "bibliographic references", "head": "headings",
    "speaker": "speakers' names", "stage": "stage directions", "label": "labels",
    "del": "words the editor deletes", "sic": "readings the editor corrects",
    "orig": "spellings the editor regularises", "abbr": "abbreviations the editor expands",
    "rdg": "variant readings", "figure": "figures", "desc": "descriptions", "gap": "gaps",
    "teiHeader": "file headers", "fw": "running heads",
}
# These are dropped only when the edition also supplies the alternative.
ONLY_IN_CHOICE = {"sic", "orig", "abbr"}
PARAGRAPHS = {"p", "ab", "item", "sp", "lg"}
DIVISION = re.compile(r"div\d*$")
# Divisions a sentence may run across; it never runs from one poem to the next.
CONTINUOUS = {"section", "chapter", "subsection", "paragraph", "card", "fragment", None}
SENTENCE_END = re.compile(r"[.?!][\s\"'”’»)\]†>]*$")


@dataclass
class Block:
    ref: tuple            # ('1', '397')
    text: str             # as printed, whitespace tidied
    verse: bool = False
    fresh: bool = False   # no sentence runs on from the previous block
    citable: int = 0      # how many parts of ref Perseus's own reader accepts


def name_of(e):
    return etree.QName(e).localname if isinstance(e.tag, str) else None


class Reader:
    def __init__(self):
        self.blocks, self.parts = [], []
        self.ref, self.unit, self.section = (), None, None
        self.verse, self.fresh = False, True
        self.line, self.last_line = None, None

    def flush(self, fresh=False):
        text = " ".join("".join(self.parts).split())
        self.parts = []
        if text:
            ref = self.ref + tuple(x for x in (self.section, self.line) if x)
            previous = self.blocks[-1] if self.blocks else None
            if self.verse and previous and previous.ref == ref and previous.verse and not self.fresh:
                previous.text += " " + text  # one line shared out in parts
            else:
                self.blocks.append(Block(ref, text, self.verse, self.fresh or not self.blocks,
                                         len(ref) - bool(self.section)))
            self.fresh = False
        self.fresh = self.fresh or fresh

    def finished(self):
        """Has the text so far reached the end of a sentence?"""
        return not self.blocks or bool(SENTENCE_END.search(self.blocks[-1].text))

    def children(self, e):
        if e.text:
            self.parts.append(e.text)
        for child in e:
            self.element(child)
            if child.tail:
                self.parts.append(child.tail)

    def element(self, e):
        tag = name_of(e)
        if tag is None:
            return
        if tag in LEFT_OUT and (tag not in ONLY_IN_CHOICE or name_of(e.getparent()) == "choice"):
            return
        if tag == "milestone":
            # Finer citations inside a chapter that has no section divisions.
            if e.get("unit") == "section" and e.get("n") and self.unit == "chapter" and not self.line:
                self.flush()
                self.section = e.get("n")
            return
        if tag == "lb" and e.get("break") != "no":
            self.parts.append(" ")
            return
        if DIVISION.match(tag) and self.is_textpart(e):
            self.division(e)
        elif tag == "l":
            self.verse_line(e)
        elif tag in PARAGRAPHS or DIVISION.match(tag):
            self.flush()
            # a new speaker never continues the last speaker's sentence
            self.fresh = self.fresh or self.finished() or tag == "sp"
            self.children(e)
            self.flush()
            if tag == "sp":
                self.fresh = True
        else:
            self.children(e)

    @staticmethod
    def is_textpart(e):
        if not e.get("n") or e.get("n").startswith("urn:"):
            return False
        return e.get("type") not in ("edition", "translation", "commentary") or bool(e.get("subtype"))

    def division(self, e):
        saved = self.ref, self.unit, self.section
        self.flush()
        self.ref += (e.get("n").strip(),)
        self.unit = e.get("subtype") or e.get("type")
        self.section, self.last_line = None, None
        if self.finished() or self.unit not in CONTINUOUS:
            self.fresh = True
        self.children(e)
        self.flush()
        self.ref, self.unit, self.section = saved

    def verse_line(self, e):
        self.flush()
        # Verse quoted inside a prose paragraph keeps the paragraph's citation.
        quoted = any(name_of(a) == "p" for a in e.iterancestors())
        n = e.get("n")
        if not quoted:
            if not n and self.last_line and self.last_line.isdigit():
                n = self.last_line if e.get("part") in ("M", "F") else str(int(self.last_line) + 1)
            self.line = self.last_line = n
        self.verse = True
        self.children(e)
        self.flush()
        self.verse, self.line = False, None


def without_doctype(data):
    """Older Perseus files name characters (&mdash;) through a definition file
    that is no longer supplied. Drop the reference and spell them out."""
    data = re.sub(rb"<!DOCTYPE[^\[>]*(\[.*?\]\s*)?>", b"", data, count=1, flags=re.S)

    def spell(m):
        if m[1] in (b"amp", b"lt", b"gt", b"quot", b"apos"):
            return m[0]
        character = html.unescape(m[0].decode("ascii"))
        return b" " if character.startswith("&") else "".join(f"&#{ord(c)};" for c in character).encode()
    return re.sub(rb"&([A-Za-z][\w.]*);", spell, data)


def read_tei(data, source="this file"):
    parser = etree.XMLParser(no_network=True, huge_tree=True, resolve_entities="internal")
    try:
        try:
            root = etree.fromstring(data, parser)
        except etree.XMLSyntaxError:
            root = etree.fromstring(without_doctype(data), parser)
    except etree.XMLSyntaxError as e:
        raise Problem(f"{source} is not well-formed XML: {e}") from e
    body = next((e for e in root.iter() if name_of(e) == "body"), None)
    if body is None:
        raise Problem(f"{source} has no <body>, so it does not look like a TEI edition.")
    reader = Reader()
    reader.children(body)
    reader.flush()
    return reader.blocks


def read_plain(text, verse=False):
    """Plain text. A line such as `# 2` starts book (poem, chapter ...) 2.
    Verse: one line per line. Prose: paragraphs separated by blank lines."""
    blocks, division, number = [], (), 0
    for piece in text.splitlines() if verse else re.split(r"\n\s*\n|\n(?=#)|(?<=\n)(?=#)", text):
        piece = piece.strip()
        heading = re.match(r"#\s*([^\n]+)\n?", piece)
        if heading:
            division, number = tuple(heading[1].strip().split(".")), 0
            piece = piece[heading.end():]
        text_here = " ".join(piece.split())
        if not text_here:
            continue
        number += 1
        fresh = number == 1 or (not verse and bool(SENTENCE_END.search(blocks[-1].text)))
        blocks.append(Block(division + (str(number),), text_here, verse, fresh))
    return blocks


# ------------------------------------------- choosing part of a text


def in_selection(first, selection):
    """Is division `first` ('4') in a selection such as '1-3, 7, 11'?"""
    for item in str(selection).replace("–", "-").split(","):
        lo, dash, hi = item.strip().partition("-")
        if dash and lo.isdigit() and hi.isdigit():
            if first.isdigit() and int(lo) <= int(first) <= int(hi):
                return True
        elif first == item.strip():
            return True
    return False


def select(blocks, only=None, omit=None):
    kept, gap = [], False
    for b in blocks:
        first = b.ref[0] if b.ref else ""
        if (only and not in_selection(first, only)) or (omit and in_selection(first, omit)):
            gap = True
            continue
        kept.append(replace(b, fresh=b.fresh or gap))
        gap = False
    return kept


# --------------------------------------------- preparing for the parser

LIGATURES = {"æ": "ae", "œ": "oe", "Æ": "Ae", "Œ": "Oe"}
EDITORIAL = set("[]<>⟨⟩{}†‡*|_")


def for_parser(display):
    """(plain, places): the text as the parser should see it -- without
    macrons, ligatures, or editorial brackets, which confuse it -- and, for
    each character of it, where that character stands in the printed text.
    The site always shows the printed text."""
    plain, places = [], []
    for i, ch in enumerate(display):
        if ch in EDITORIAL:
            continue
        for c in unicodedata.normalize("NFD", LIGATURES.get(ch, ch)):
            if unicodedata.combining(c):
                continue
            c = " " if c.isspace() else c
            if c == " " and (not plain or plain[-1] == " "):
                continue
            plain.append(c)
            places.append(i)
    return "".join(plain), places


def read_file(path, verse=False):
    path = Path(path)
    if path.suffix.lower() == ".xml":
        return read_tei(path.read_bytes(), path.name)
    return read_plain(path.read_text(encoding="utf-8-sig"), verse)
