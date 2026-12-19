"""C0 fast checker: prefix/tail split (c0_split.py), synthetic Lean text only (review 1, finding 2)."""
import importlib.util
from pathlib import Path

_p = Path(__file__).resolve().parents[1] / 'c0' / 'c0_split.py'
_spec = importlib.util.spec_from_file_location('c0_split', _p)
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)

STMT = 'theorem foo (n : Nat) : n = n'


def _check(content, prefix_end, how):
    prefix, tail, ok, h = S.split_file(content, STMT)
    assert ok and prefix + tail == content
    assert prefix.rstrip().endswith(prefix_end), prefix
    assert h == how


def test_plain():
    _check('import A\n\ntheorem bar : True := trivial\n\n' + STMT + ' := rfl\n', 'trivial', [])


def test_attribute_and_doc_comment():
    c = 'import A\ndef x := 1\n\n/-- doc\n  more -/\n@[simp]\n' + STMT + ' := rfl\n'
    _check(c, 'def x := 1', ['peel'])


def test_omit_in_then_comment():
    c = 'import A\nlemma b : True := by\n  trivial\n\nomit [Fintype S] in\n/- a comment\n   two lines -/\n' + STMT + ' := rfl\n'
    _check(c, 'trivial', ['peel'])


def test_open_mutual_block():
    c = ('import A\nmutual\ntheorem p : True := trivial\nend\n\nnamespace N\n\nmutual\n'
         'theorem a : True :=\n  match 0 with\n  | _ => trivial\n' + STMT + ' := rfl\nend\nend N\n')
    _check(c, 'namespace N', ['mutual'])


def test_closed_mutual_before_untouched():
    c = 'import A\nmutual\ntheorem a : True := trivial\nend\n\n' + STMT + ' := rfl\n'
    _check(c, 'end', [])


def test_nested_block_comment():
    c = ('import A\ndef x := 1\n\n/- outer text\n * item\n/- **FILL IN HERE** -/\n-/\n\n/-\nexercise\n-/\n'
         + STMT + ' := rfl\n')
    _check(c, 'def x := 1', ['peel'])


def test_comment_after_code_kept():
    c = 'import A\ndef x := 1 /- trailing -/\n' + STMT + ' := rfl\n'
    _check(c, '/- trailing -/', [])


def test_statement_missing():
    assert S.split_file('import A\n', STMT) == ('', 'import A\n', False, [])
