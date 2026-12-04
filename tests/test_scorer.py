"""The scorer decides every number in the report, so its edge cases are pinned here."""
import pytest

from acuity.scorer import is_correct, parse, score
from acuity.schema import TaskSpec


def spec(answer, kind="number", tol=0.5):
    return TaskSpec("t", 0, {}, {}, "q", kind, answer, tol)


@pytest.mark.parametrize("raw,expected", [
    ('{"answer": 42}', 42.0),
    ('{"answer": "42"}', 42.0),
    ('```json\n{"answer": 42.5}\n```', 42.5),
    ('Sure! {"answer": 17} is my reading.', 17.0),
    ("about 42", 42.0),
    ("42 psi", 42.0),
    ("1,250", 1250.0),
    ("The answer is -3.5.", -3.5),
    ("B, then C", None),           # no number, letters only
    ("40 or 45", None),            # hedge: two different numbers never earn credit
    ("between 40 and 45", None),
    ('{"answer": null}', None),
    ("", None),
    ("I cannot tell.", None),
])
def test_parse(raw, expected):
    assert parse(raw) == expected


def test_tolerance_boundaries():
    s = spec(10.0, tol=0.5)
    assert is_correct(s, 10.5)
    assert is_correct(s, 9.5)
    assert not is_correct(s, 10.51)


def test_integer_requires_exact():
    s = spec(12, kind="integer", tol=0)
    assert score(s, '{"answer": 12}')[1]
    assert score(s, '{"answer": 12.0}')[1]
    assert not score(s, '{"answer": 12.4}')[1]
    assert not score(s, '{"answer": 11}')[1]


def test_bool_is_not_a_number():
    assert not is_correct(spec(1, kind="integer", tol=0), True)
