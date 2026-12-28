import unittest

from argreed import OptionError, Parser


def build_parser():
    parser = Parser("tar")
    parser.add_option("extract", "x")
    parser.add_option("verbose", "v")
    parser.add_option("gzip", "z")
    parser.add_option("file", "f", value=True)
    parser.add_option("dir", "C", value=True, default=".")
    return parser


class ShortClusterEdgeCases(unittest.TestCase):
    def test_classic_tar_cluster_attached_and_separate(self):
        values, rest = build_parser().parse(["-xvzf", "archive.tar.gz", "member.txt"])
        self.assertEqual(
            (values["extract"], values["verbose"], values["gzip"], values["file"]),
            (True, True, True, "archive.tar.gz"),
        )
        self.assertEqual(rest, ["member.txt"])

        values2, rest2 = build_parser().parse(["-xvzfarchive.tar.gz"])
        self.assertEqual(
            (values2["extract"], values2["verbose"], values2["gzip"], values2["file"]),
            (True, True, True, "archive.tar.gz"),
        )
        self.assertEqual(rest2, [])

    def test_attached_value_starting_with_equals_or_dashes_is_taken_verbatim(self):
        values, _ = build_parser().parse(["-f=out.tar", "-C--weird-dir"])
        self.assertEqual(values["file"], "=out.tar")
        self.assertEqual(values["dir"], "--weird-dir")

    def test_next_arg_starting_with_dash_is_consumed_as_value(self):
        values, _ = build_parser().parse(["-xf", "-vz"])
        self.assertIs(values["extract"], True)
        self.assertEqual(values["file"], "-vz")
        self.assertIs(values["verbose"], False)
        self.assertIs(values["gzip"], False)

    def test_unknown_letter_after_value_option_is_part_of_value_not_error(self):
        values, _ = build_parser().parse(["-funknown.tar"])
        self.assertEqual(values["file"], "unknown.tar")

    def test_unknown_letter_before_value_option_raises_that_letter(self):
        with self.assertRaises(OptionError) as ctx:
            build_parser().parse(["-xqf", "a.tar"])
        self.assertEqual(str(ctx.exception), "unknown option: -q")

    def test_repeated_same_flag_in_cluster(self):
        values, _ = build_parser().parse(["-vvv"])
        self.assertIs(values["verbose"], True)


if __name__ == "__main__":
    unittest.main()
