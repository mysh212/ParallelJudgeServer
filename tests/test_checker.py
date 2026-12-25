import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server"))

from checker import BadAnswerError, CHECKERS, check  # noqa: E402

# checker, answer, output, accepted
CASES = [
    ("default", b"1\n2\n", b"1\n2", True),
    ("default", b"1\n2\n", b"1\n\n2\n\n", True),
    ("default", b"1\n\n2\n", b"1\n2\n", True),
    ("default", b"1\n2\n", b"\n1  \r\n2\t\n", True),
    ("default", b"1\n2\n", b"1 2\n", False),
    ("default", b"a b\n", b"a  b\n", False),
    ("default", b"  *\n ***\n", b"*\n***\n", False),
    ("default", b"1\n2\n", b"1\n", False),
    ("default", b"1\n", b"1\n2\n", False),
    ("default", b"1\n", b"", False),
    ("default", b"", b"\n\n", True),
    ("strict", b"1\n2\n", b"1\n2\n\n", True),
    ("strict", b"1\n2\n", b"1\n\n2\n", False),
    ("strict", b"1\n2\n", b"1 \n2\n", False),
    ("wcmp", b"1 2\n3\n", b"1\n2   3", True),
    ("wcmp", b"1 2 3", b"1 2", False),
    ("wcmp", b"1 2", b"1 2 3", False),
    ("wcmp", b"Yes", b"yes", False),
    ("casewcmp", b"Yes No", b"yes\nNO", True),
    ("casewcmp", b"Yes", b"Yep", False),
    ("lcmp", b"1 2\n3\n", b" 1   2 \n3", True),
    ("lcmp", b"1 2\n3\n", b"1\n2 3\n", False),
    ("lcmp", b"1\n2\n", b"1\n\n2\n", False),
    ("lcmp", b"1\n", b"1\n2\n", False),
    ("fcmp", b"a b\nc\n", b"a b\nc\n\n", True),
    ("fcmp", b"a b\nc\n", b"a b \nc\n", False),
    ("ncmp", b"1 -2\n3", b"1\n-2 3\n", True),
    ("ncmp", b"1", b"01", False),
    ("ncmp", b"1", b"1.0", False),
    ("ncmp", b"9223372036854775807", b"9223372036854775807 ", True),
    ("ncmp", b"1", b"9223372036854775808", False),
    ("ncmp", b"1", b"9" * 10000, False),
    ("ncmp", b"1 2", b"1", False),
    ("ncmp", b"1", b"1 2", False),
    ("uncmp", b"1 2 2 3", b"3 2 1 2", True),
    ("uncmp", b"1 2 2 3", b"3 1 1 2", False),
    ("uncmp", b"1 2", b"1 2 2", False),
    ("nyesno", b"YES\nNO", b"yes No", True),
    ("nyesno", b"YES", b"NO", False),
    ("nyesno", b"YES", b"maybe", False),
    ("rcmp4", b"1.0", b"1.00009", True),
    ("rcmp4", b"1.0", b"1.0002", False),
    ("rcmp6", b"3.1415926535", b"3.141593", True),
    ("rcmp6", b"1000000000", b"1000000100", True),
    ("rcmp6", b"0", b"1e-7", True),
    ("rcmp6", b"0", b"1e-5", False),
    ("rcmp9", b"1.0", b"1.0000001", False),
    ("rcmp6", b"1.0", b"nan", False),
    ("rcmp6", b"1.0", b"inf", False),
    ("rcmp6", b"1.0", b"1e999", False),
    ("rcmp6", b"1.0", b"1.0 2.0", False),
    ("rcmp6", b"1.0 2.0", b"1.0", False),
]


class CheckerTest(unittest.TestCase):
    def test_cases(self):
        for name, answer, output, accepted in CASES:
            with self.subTest(checker=name, answer=answer, output=output[:40]):
                self.assertIs(check(name, answer, output), accepted)

    def test_every_checker_is_covered(self):
        self.assertEqual({case[0] for case in CASES}, set(CHECKERS))

    def test_non_utf8_output(self):
        for name in CHECKERS:
            with self.subTest(checker=name):
                self.assertFalse(check(name, b"1" if name != "nyesno" else b"YES", b"\xff\xfe\x00"))

    def test_long_tokens_are_fast(self):
        for name in CHECKERS:
            with self.subTest(checker=name):
                start = time.time()
                check(name, b"YES" if name == "nyesno" else b"1", b"1" * 200000 + b"x")
                self.assertLess(time.time() - start, 1)

    def test_bad_answer(self):
        for name in ("ncmp", "uncmp", "nyesno", "rcmp6"):
            with self.subTest(checker=name):
                self.assertRaises(BadAnswerError, check, name, b"hello", b"1")


if __name__ == "__main__":
    unittest.main()
