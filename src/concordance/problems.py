"""One exception type for anything the user can fix. The command line prints
its message plainly, without a Python traceback."""


class Problem(Exception):
    pass


def suggest(word, options, n=3):
    """' Did you mean ...?' for a misspelled name, or an empty string."""
    import difflib

    close = difflib.get_close_matches(str(word), [str(o) for o in options], n=n, cutoff=0.6)
    return f" Did you mean {' or '.join(repr(c) for c in close)}?" if close else ""
