"""Grammar files: the user's definition of what counts as what.

A grammar file is YAML. This module reads it, checks it carefully (with
messages a non-programmer can act on), and turns each category into a
function that tests words. docs/writing-categories.md explains the format.
"""
import re
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

import yaml

from .corpus import key, read_yaml
from .problems import Problem, suggest
from .words import CLOSED, PROPERTIES, RELATIONS, normal

STANDARD = Path(__file__).parent / "data" / "standard.yaml"

FILE_KEYS = {"extends", "keep_only", "leave_out", "same_word", "word_groups", "categories"}
CATEGORY_KEYS = {"title", "about", "reference", "read_more", "find", "distinguish", "pattern",
                 "under", "notes", "tally", "skeleton", "highlight", "not_already"}
# relationship -> which words to look at
AROUND = {
    "has": lambda w: w.children,
    "depends_on": lambda w: [w.parent] if w.parent else [],
    "contains": lambda w: w.descendants()[1:],
    "inside": lambda w: w.ancestors(),
    "followed_by": lambda w: _neighbour(w, 1),
    "preceded_by": lambda w: _neighbour(w, -1),
}
LACKING = {"lacks": "has", "does_not_depend_on": "depends_on", "does_not_contain": "contains",
           "not_inside": "inside", "not_followed_by": "followed_by", "not_preceded_by": "preceded_by"}
LOGIC = {"any_of", "all_of", "not", "call"}


def _neighbour(w, step):
    if not w.position:
        return []
    i = w.position - 1 + step
    return [w.sentence.spoken[i]] if 0 <= i < len(w.sentence.spoken) else []


def as_list(x):
    return x if isinstance(x, list) else [x]


def as_text(v):
    return {True: "yes", False: "no", None: "none"}.get(v, str(v)) if isinstance(v, (bool, type(None))) else str(v)


# ----------------------------------------------------------- word tests


class Compiler:
    def __init__(self, groups):
        self.groups = groups          # {property: {lemma: group name}}
        self.group_names = {g: set(m.values()) for g, m in groups.items()}

    def test(self, spec, where, names):
        """spec -> function(word, found) -> bool. `found` collects the words
        that `call` gives a name to; `names` collects those names."""
        if not isinstance(spec, dict) or not spec:
            raise Problem(f"{where}: expected a description of a word, such as {{case: ablative}}, "
                          f"but found {spec!r}.")
        cheap, costly, call = [], [], None
        for k, v in spec.items():
            k = key(k)
            here = f"{where} > {k.replace('_', ' ')}"
            if k == "call":
                call = key(v)
                if call in PROPERTIES or call == "governor" or not re.fullmatch(r"[a-z_]+", call):
                    raise Problem(f"{here}: {v!r} cannot be used as a name; pick another single word.")
                names.add(call)
            elif k in PROPERTIES or k in self.groups:
                cheap.append(self.property(k, v, here))
            elif k in AROUND:
                costly += [self.around(AROUND[k], s, here, names) for s in as_list(v)]
            elif k in LACKING:
                for s in as_list(v):
                    inner = self.around(AROUND[LACKING[k]], s, here, set())
                    costly.append(lambda w, found, inner=inner: not inner(w, {}))
            elif k in ("any_of", "all_of"):
                tests = [self.test(s, here, names) for s in as_list(v)]
                costly.append(_any(tests) if k == "any_of" else _all(tests))
            elif k == "not":
                tests = [self.test(s, here, set()) for s in as_list(v)]
                costly.append(lambda w, found, tests=tests: not any(t(w, {}) for t in tests))
            else:
                known = [*PROPERTIES, *self.groups, *AROUND, *LACKING, *LOGIC]
                raise Problem(f"{where}: {k.replace('_', ' ')!r} is not something that can be tested."
                              f"{suggest(k, known)}\n  `concordance vocabulary` lists what can.")
        run = _all(cheap + costly)
        if call is None:
            return run

        def named(w, found):
            if not run(w, found):
                return False
            found[call] = w
            return True
        return named

    def around(self, look, spec, where, names):
        test = self.test(spec, where, names)

        def check(w, found):
            for other in look(w):
                trial = {}
                if test(other, trial):
                    found.update(trial)
                    return True
            return False
        return check

    def property(self, name, values, where):
        exact, wild = set(), []
        for v in as_list(values):
            v = as_text(v).strip()
            v = v if name in self.groups or name == "relation" else v.lower()
            if v in ("any", "none"):
                exact.add(v)
                continue
            if "*" in v or "?" in v:
                wild.append(normal(v) if name in ("form", "lemma") else v)
                continue
            self.check_value(name, v, where)
            exact.add(normal(v) if name in ("form", "lemma") else v)
        want_any, want_none = "any" in exact, "none" in exact
        lookup = self.groups.get(name)

        def check(w, found):
            value = lookup.get(w.lemma) if lookup is not None else getattr(w, name)
            if value is None:
                return want_none
            value = str(value)
            return want_any or value in exact or any(fnmatchcase(value, p) for p in wild)
        return check

    def check_value(self, name, v, where):
        allowed = CLOSED.get(name) or self.group_names.get(name)
        if allowed and v not in allowed:
            raise Problem(f"{where}: {v!r} is not a possible value.{suggest(v, allowed)}\n"
                          f"  Possible: {', '.join(sorted(allowed))}.")
        if name == "relation" and v.partition(":")[0] not in RELATIONS:
            raise Problem(f"{where}: {v!r} is not a dependency relation.{suggest(v, RELATIONS)}\n"
                          "  `concordance vocabulary` lists them.")
        if name == "role" and v not in set(RELATIONS.values()):
            from .words import SPECIAL_ROLES
            if v not in SPECIAL_ROLES.values():
                raise Problem(f"{where}: {v!r} is not a role.{suggest(v, RELATIONS.values())}")


def _all(tests):
    if len(tests) == 1:
        return tests[0]

    def check(w, found):
        for t in tests:
            if not t(w, found):
                return False
        return True
    return check


def _any(tests):
    def check(w, found):
        for t in tests:
            trial = {}
            if t(w, trial):
                found.update(trial)
                return True
        return False
    return check


# ------------------------------------------------------------ templates


class Template:
    """'{marker.lemma} + {clause tense} {clause mood}[, {predicate}]'
    A part in [brackets] disappears when anything inside it is missing;
    elsewhere a missing value is shown as (unclear)."""

    def __init__(self, text, where, names, distinctions, groups):
        self.text, self.parts = str(text), []
        if re.sub(r"\{[^{}]*\}", "", self.text).count("{") or self.text.count("[") != self.text.count("]"):
            raise Problem(f"{where}: unbalanced brackets in {self.text!r}.")
        for piece in re.split(r"(\[[^\[\]]*\])", self.text):
            optional = piece.startswith("[")
            piece = piece[1:-1] if optional else piece
            bits = []
            for i, bit in enumerate(re.split(r"\{([^{}]*)\}", piece)):
                bits.append(self.slot(bit, where, names, distinctions, groups) if i % 2 else bit)
            self.parts.append((optional, bits))

    @staticmethod
    def slot(text, where, names, distinctions, groups):
        owner, dot, prop = key(text).rpartition(".")
        if not dot and prop in distinctions:
            return lambda w, found, kinds: kinds.get(prop)
        if owner and owner != "governor" and owner not in names:
            raise Problem(f"{where}: nothing in `find` is given the name {owner!r}."
                          f"{suggest(owner, [*names, 'governor'])}\n  Add `call: {owner}` to the word you mean.")
        if prop not in PROPERTIES and prop not in groups:
            known = [*PROPERTIES, *groups, *distinctions]
            raise Problem(f"{where}: {{{text}}} does not refer to anything.{suggest(prop, known)}")
        table = groups.get(prop)

        def value(w, found, kinds):
            word = w if not owner else w.parent if owner == "governor" else found.get(owner)
            if word is None:
                return None
            return table.get(word.lemma) if table is not None else getattr(word, prop)
        return value

    def fill(self, w, found, kinds):
        out = []
        for optional, bits in self.parts:
            values = [b if isinstance(b, str) else b(w, found, kinds) for b in bits]
            if optional and any(v is None for v in values):
                continue
            out += ["(unclear)" if v is None else str(v) for v in values]
        return " ".join("".join(out).split())


# ----------------------------------------------------------- categories


@dataclass
class Match:
    category: str
    pattern: str
    under: str
    word: object
    found: dict
    tallies: dict


class Category:
    def __init__(self, cid, spec, compiler, earlier):
        where = f"Category {cid!r}"
        if not isinstance(spec, dict):
            raise Problem(f"{where} is empty.")
        spec = {key(k): v for k, v in spec.items()}
        for k in spec:
            if k not in CATEGORY_KEYS:
                raise Problem(f"{where}: unknown setting {k!r}.{suggest(k, CATEGORY_KEYS)}")
        for k in ("title", "find", "pattern"):
            if not spec.get(k):
                raise Problem(f"{where} needs a `{k}:`.")
        self.id, self.spec, names = cid, spec, set()
        self.title = str(spec["title"])
        self.about = " ".join(str(spec.get("about") or "").split())
        self.reference, self.read_more = str(spec.get("reference") or ""), str(spec.get("read_more") or "")
        self.find = compiler.test(spec["find"], f"{where} > find", names)
        self.distinctions = {}
        for name, options in (spec.get("distinguish") or {}).items():
            self.distinctions[key(name)] = self.options(options, f"{where} > distinguish > {name}",
                                                        compiler, names)
        for name in self.distinctions:
            if name in PROPERTIES or name in compiler.groups or name in names:
                raise Problem(f"{where} > distinguish: {name!r} already means something else; rename it.")

        def template(text, k):
            return Template(text, f"{where} > {k}", names, set(self.distinctions), compiler.groups)
        for name, options in self.distinctions.items():
            for i, (label, test) in enumerate(options):
                t = Template(label, f"{where} > distinguish > {name}", names, set(), compiler.groups)
                options[i] = (t, test)
        self.pattern = template(spec["pattern"], "pattern")
        self.under = template(spec["under"], "under") if spec.get("under") else None
        self.skeleton = template(spec["skeleton"], "skeleton") if spec.get("skeleton") else None
        self.tally = {str(k): template(v, f"tally > {k}") for k, v in (spec.get("tally") or {}).items()}
        self.notes = {str(k): " ".join(str(v).split()) for k, v in (spec.get("notes") or {}).items()}
        self.highlight = key(spec.get("highlight") or "phrase")
        if self.highlight not in ("phrase", "word"):
            raise Problem(f"{where}: `highlight` must be `phrase` or `word`.")
        self.not_already = [key(c) for c in as_list(spec.get("not_already") or [])]
        for c in self.not_already:
            if c not in earlier:
                raise Problem(f"{where} > not already: {c!r} must be a category defined above this one."
                              f"{suggest(c, earlier)}")

    @staticmethod
    def options(options, where, compiler, names):
        out = []
        if not isinstance(options, list):
            raise Problem(f"{where}: expected a list, each line starting with a dash.")
        for option in options:
            if not isinstance(option, dict) or len(option) != 1:
                raise Problem(f"{where}: each line should be `- name: {{description of the word}}`, "
                              f"but one is {option!r}.")
            (label, test), = option.items()
            if key(label) == "otherwise":
                out.append((str(test), lambda w, found: True))
            else:
                out.append((str(label), compiler.test(test, f"{where} > {label}", names)))
        return out

    def note_for(self, pattern):
        for k, v in self.notes.items():
            if k == pattern or ("*" in k and fnmatchcase(pattern, k)):
                return v
        return ""

    def match(self, w):
        found = {}
        if not self.find(w, found):
            return None
        kinds = {}
        for name, options in self.distinctions.items():
            for label, test in options:
                trial = {}
                if test(w, trial):
                    found.update({k: v for k, v in trial.items() if k not in found})
                    kinds[name] = label.fill(w, found, {})
                    break
        return Match(self.id, self.pattern.fill(w, found, kinds),
                     self.under.fill(w, found, kinds) if self.under else "", w, found,
                     {k: t.fill(w, found, kinds) for k, t in self.tally.items()}
                     | ({"\0skeleton": self.skeleton.fill(w, found, kinds)} if self.skeleton else {}))


class Grammar:
    def __init__(self, spec, source):
        self.spec, self.source = spec, source
        self.same_word = {normal(str(v)): normal(str(k))
                          for k, vs in (spec.get("same_word") or {}).items() for v in as_list(vs)}
        groups = {key(g): self.group(g, members) for g, members in (spec.get("word_groups") or {}).items()}
        for g in groups:
            if g in PROPERTIES or g in AROUND or g in LACKING or g in LOGIC:
                raise Problem(f"Word group {g!r}: that name is already in use; rename it.")
        compiler, self.categories = Compiler(groups), {}
        self.groups = groups
        for cid, cat in (spec.get("categories") or {}).items():
            self.categories[key(cid)] = Category(key(cid), cat, compiler, self.categories)
        if not self.categories:
            raise Problem(f"{source} defines no categories.")

    def group(self, name, members):
        """{group: [lemmas]} -> {lemma: group}"""
        table = {}
        if not isinstance(members, dict):
            raise Problem(f"Word group {name!r}: expected names, each followed by a list of words.")
        for label, lemmas in members.items():
            for lemma in as_list(lemmas):
                lemma = normal(as_text(lemma).strip())
                lemma = self.same_word.get(lemma, lemma)
                if table.get(lemma, str(label)) != str(label):
                    raise Problem(f"Word group {name!r}: {lemma!r} is listed under both "
                                  f"{table[lemma]!r} and {str(label)!r}. Remove one.")
                table[lemma] = str(label)
        return table

    def matches(self, sentence):
        """Every match in a sentence, in the order of the grammar file."""
        out, already = [], {}
        for cid, category in self.categories.items():
            for w in sentence.words:
                if any(c in already.get(w.id, ()) for c in category.not_already):
                    continue
                m = category.match(w)
                if m:
                    out.append(m)
                    already.setdefault(w.id, set()).add(cid)
        return out


# -------------------------------------------------------------- reading


def _tidy_keys(spec, source):
    if not isinstance(spec, dict):
        raise Problem(f"{source} is not a grammar file.")
    spec = {key(k): v for k, v in spec.items()}
    for k in spec:
        if k not in FILE_KEYS:
            raise Problem(f"{source}: unknown section {k!r}.{suggest(k, FILE_KEYS)}")
    spec["categories"] = {key(c): {key(k): v for k, v in (body or {}).items()} if isinstance(body, (dict, type(None))) else body
                          for c, body in (spec.get("categories") or {}).items()}
    spec["word_groups"] = {key(g): v for g, v in (spec.get("word_groups") or {}).items()}
    return spec


def _outside_lists(groups, base):
    """`file:` in place of a word group's contents loads it from elsewhere:
    either {group: [lemmas]} or {lemma: group}, optionally under a `part`."""
    for name, members in list(groups.items()):
        if isinstance(members, dict) and "file" in members:
            table = read_yaml(base / members["file"])  # JSON is valid YAML
            if "part" in members:
                if not isinstance(table, dict) or members["part"] not in table:
                    raise Problem(f"Word group {name!r}: {members['file']} has no part {members['part']!r}.")
                table = table[members["part"]]
            if table and all(isinstance(v, str) for v in table.values()):
                flipped = {}
                for lemma, label in table.items():
                    flipped.setdefault(label, []).append(lemma)
                table = flipped
            groups[name] = table


def load_spec(name, base, seen=()):
    path = STANDARD if name == "standard" else Path(name).expanduser()
    path = path if path.is_absolute() else base / path
    if path in seen:
        raise Problem(f"{path.name} extends itself.")
    spec = _tidy_keys(read_yaml(path), path.name)
    _outside_lists(spec["word_groups"], path.parent)
    if spec.get("extends"):
        parent = load_spec(str(spec["extends"]), path.parent, (*seen, path))
        chosen = {k: [key(c) for c in as_list(spec[k])] for k in ("keep_only", "leave_out") if spec.get(k)}
        for k, cs in chosen.items():
            for c in cs:
                if c not in parent["categories"]:
                    raise Problem(f"{path.name} > {k.replace('_', ' ')}: no category {c!r}."
                                  f"{suggest(c, parent['categories'])}")
        cats = {c: v for c, v in parent["categories"].items()
                if c in chosen.get("keep_only", [c]) and c not in chosen.get("leave_out", [])}
        for c, body in spec["categories"].items():  # change some settings, keep the rest
            cats[c] = {**cats[c], **body} if c in cats and isinstance(body, dict) else body
        for body in cats.values():  # a category left out no longer gets in the way
            if isinstance(body, dict) and body.get("not_already"):
                body["not_already"] = [c for c in as_list(body["not_already"])
                                       if key(c) in cats or key(c) not in parent["categories"]]
        spec = {"same_word": {**(parent.get("same_word") or {}), **(spec.get("same_word") or {})},
                "word_groups": {**parent["word_groups"], **spec["word_groups"]}, "categories": cats}
    elif spec.get("keep_only") or spec.get("leave_out"):
        raise Problem(f"{path.name}: `keep only` and `leave out` need `extends: standard`.")
    return spec


def load(name="standard", base=Path(".")):
    source = "the standard grammar" if name == "standard" else Path(name).name
    return Grammar(load_spec(name, Path(base)), source)


def as_yaml(spec):
    """A category as readable YAML, for display."""
    class Dumper(yaml.SafeDumper):
        def ignore_aliases(self, data):
            return True
    return yaml.dump({k.replace("_", " ") if isinstance(k, str) else k: v for k, v in spec.items()},
                     Dumper=Dumper, sort_keys=False, allow_unicode=True, width=88, default_flow_style=None)
