import unittest

from ranges import inclusive_sum


class InclusiveSumTest(unittest.TestCase):
    def test_includes_both_ends(self):
        self.assertEqual(inclusive_sum(1, 5), 15)

    def test_single_value(self):
        self.assertEqual(inclusive_sum(3, 3), 3)

    def test_empty_when_start_after_end(self):
        self.assertEqual(inclusive_sum(5, 1), 0)


if __name__ == "__main__":
    unittest.main()
