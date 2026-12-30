"""Dependencies that cross must never leave words governing each other."""
import random

import spacy
from spacy.pipeline._parser_internals import nonproj
from spacy.tokens import Doc

from concordance.parser import new_head

LABELS = ["conj", "cc", "nsubj", "obj"]


def tree(lo, hi, head, heads):
    """Heads for a random tree with no crossing lines."""
    while lo < hi:
        cut = random.randint(lo + 1, hi)
        top = random.randrange(lo, cut)
        heads[top] = top if head is None else head
        tree(lo, top, top, heads)
        tree(top + 1, cut, top, heads)
        if head is None:
            tree(cut, hi, top, heads)
            return
        lo = cut


def test_reattachment_never_makes_a_circle(monkeypatch):
    monkeypatch.setattr(nonproj, "_find_new_head", new_head)
    random.seed(1)
    vocab, moved = spacy.blank("la").vocab, 0
    for _ in range(3000):
        n = random.randint(4, 14)
        heads = [0] * n
        tree(0, n, None, heads)
        deps = ["ROOT" if heads[i] == i else random.choice(LABELS) +
                (f"||{random.choice(LABELS)}" if random.random() < 0.4 else "") for i in range(n)]
        doc = nonproj.deprojectivize(Doc(vocab, words=["a"] * n, heads=heads, deps=deps))
        moved += [t.head.i for t in doc] != heads
        for t in doc:
            steps = 0
            while t.head.i != t.i:
                t, steps = t.head, steps + 1
                assert steps <= n
    assert moved > 1000
