"""Built-in output checkers, selected per request with the ``checker`` parameter.

Names follow the standard testlib checkers. A checker takes the raw bytes of the
expected answer and of the user's output and returns True when the output is accepted.
Contents are scanned lazily, because the output is untrusted and may be large.
"""
import math
import re
from itertools import zip_longest

DEFAULT_CHECKER = "default"

_TOKEN = re.compile(rb"\S+")
_INTEGER = re.compile(rb"0|-?[1-9][0-9]{0,18}")
# the two groups of digits must not overlap, or a long token takes quadratic time
_DOUBLE = re.compile(rb"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_YES_NO = (b"YES", b"NO")


class BadAnswerError(Exception):
    """The answer file itself does not have the format the checker requires."""


def _tokens(content):
    return (match.group() for match in _TOKEN.finditer(content))


def _lines(content):
    # trailing blank lines never matter
    content = content.rstrip()
    start = 0
    while start < len(content):
        end = content.find(b"\n", start)
        if end == -1:
            end = len(content)
        yield content[start:end]
        start = end + 1


def _non_blank_lines(content):
    for line in _lines(content):
        line = line.rstrip()
        if line:
            yield line


def _same(answer_items, output_items):
    return all(a == b for a, b in zip_longest(answer_items, output_items))


def _parse_integer(token):
    if not _INTEGER.fullmatch(token):
        return None
    value = int(token)
    return value if -2 ** 63 <= value < 2 ** 63 else None


def _parse_double(token):
    if not _DOUBLE.fullmatch(token):
        return None
    value = float(token)
    return value if math.isfinite(value) else None


def _parse_yes_no(token):
    token = token.upper()
    return token if token in _YES_NO else None


def _answer_values(answer, parse):
    for token in _tokens(answer):
        value = parse(token)
        if value is None:
            raise BadAnswerError("unexpected token in answer file")
        yield value


def _compare_values(answer, output, parse, equal=lambda a, b: a == b):
    output_tokens = _tokens(output)
    for expected in _answer_values(answer, parse):
        token = next(output_tokens, None)
        actual = parse(token) if token is not None else None
        if actual is None or not equal(expected, actual):
            return False
    return next(output_tokens, None) is None


def _strict(answer, output):
    return answer.rstrip() == output.rstrip()


def _default(answer, output):
    return _same(_non_blank_lines(answer), _non_blank_lines(output))


def _wcmp(answer, output):
    return _same(_tokens(answer), _tokens(output))


def _casewcmp(answer, output):
    return _same((t.lower() for t in _tokens(answer)), (t.lower() for t in _tokens(output)))


def _lcmp(answer, output):
    return all(a is not None and b is not None and _wcmp(a, b)
               for a, b in zip_longest(_lines(answer), _lines(output)))


def _fcmp(answer, output):
    return _same(_lines(answer), _lines(output))


def _ncmp(answer, output):
    return _compare_values(answer, output, _parse_integer)


def _uncmp(answer, output):
    expected = sorted(_answer_values(answer, _parse_integer))
    actual = []
    for token in _tokens(output):
        value = _parse_integer(token)
        if value is None or len(actual) == len(expected):
            return False
        actual.append(value)
    return expected == sorted(actual)


def _nyesno(answer, output):
    return _compare_values(answer, output, _parse_yes_no)


def _rcmp(eps):
    def equal(expected, actual):
        # absolute or relative error, same tolerance as testlib's doubleCompare
        return abs(actual - expected) <= eps * max(1.0, abs(expected)) + 1e-15

    return lambda answer, output: _compare_values(answer, output, _parse_double, equal)


CHECKERS = {
    DEFAULT_CHECKER: _default,
    "strict": _strict,
    "wcmp": _wcmp,
    "casewcmp": _casewcmp,
    "lcmp": _lcmp,
    "fcmp": _fcmp,
    "ncmp": _ncmp,
    "uncmp": _uncmp,
    "nyesno": _nyesno,
    "rcmp4": _rcmp(1e-4),
    "rcmp6": _rcmp(1e-6),
    "rcmp9": _rcmp(1e-9),
}


def check(name, answer, output):
    return CHECKERS[name](answer, output)
