"""Uploaded bytes become a table, or a plain message about why not. No message repeats the file's contents."""

import unittest

from logitlab_engine import config
from logitlab_engine.ingest import UploadError, read_csv_bytes


def csv(rows: int, columns: int = 3, sep: str = ",") -> bytes:
    header = sep.join(f"c{i}" for i in range(columns))
    body = "\n".join(sep.join(str((r + c) % 7) for c in range(columns)) for r in range(rows))
    return f"{header}\n{body}\n".encode()


class Reading(unittest.TestCase):
    def test_a_plain_csv(self):
        df = read_csv_bytes(csv(10))
        self.assertEqual(df.shape, (10, 3))

    def test_a_byte_order_mark_does_not_end_up_in_the_first_column_name(self):
        df = read_csv_bytes(b"\xef\xbb\xbfage,smoker\n30,1\n40,0\n")
        self.assertEqual(list(df.columns), ["age", "smoker"])

    def test_semicolons_and_tabs_are_found(self):
        self.assertEqual(read_csv_bytes(csv(5, 4, ";")).shape, (5, 4))
        self.assertEqual(read_csv_bytes(csv(5, 4, "\t")).shape, (5, 4))

    def test_a_spreadsheet_saved_as_windows_text_is_still_read(self):
        df = read_csv_bytes("name,score\nZoë,3\nRené,4\n".encode("cp1252"))
        self.assertEqual(list(df["name"]), ["Zoë", "René"])

    def test_decimal_commas_in_a_semicolon_file_stay_one_column(self):
        df = read_csv_bytes(b"a;b\n1,5;2\n3,5;4\n")
        self.assertEqual(df.shape, (2, 2))


class Limits(unittest.TestCase):
    def test_the_agreed_limits(self):
        self.assertEqual(
            (config.UPLOAD_MAX_BYTES, config.UPLOAD_MAX_ROWS, config.UPLOAD_MAX_COLUMNS), (5_000_000, 50_000, 60)
        )

    def test_too_big_a_file_is_413_and_gives_the_numbers(self):
        with self.assertRaises(UploadError) as caught:
            read_csv_bytes(b"a,b\n" + b"1,2\n" * 1_300_000)
        self.assertEqual(caught.exception.status, 413)
        self.assertIn("5 MB", str(caught.exception))

    def test_too_many_rows(self):
        with self.assertRaises(UploadError) as caught:
            read_csv_bytes(csv(config.UPLOAD_MAX_ROWS + 1, 2))
        self.assertIn("50,000", str(caught.exception))
        self.assertIn("sample", str(caught.exception))

    def test_the_row_limit_itself_is_allowed(self):
        self.assertEqual(len(read_csv_bytes(csv(config.UPLOAD_MAX_ROWS, 2))), config.UPLOAD_MAX_ROWS)

    def test_too_many_columns(self):
        with self.assertRaises(UploadError) as caught:
            read_csv_bytes(csv(5, config.UPLOAD_MAX_COLUMNS + 1))
        self.assertIn("61 columns", str(caught.exception))


class NotAUsableFile(unittest.TestCase):
    def refused(self, raw: bytes) -> str:
        with self.assertRaises(UploadError) as caught:
            read_csv_bytes(raw)
        self.assertEqual(caught.exception.status, 422)
        return str(caught.exception)

    def test_empty(self):
        self.assertIn("empty", self.refused(b""))
        self.assertIn("empty", self.refused(b"  \n\n"))

    def test_a_header_with_no_rows(self):
        self.assertIn("header row", self.refused(b"a,b,c\n"))

    def test_one_column(self):
        self.assertIn("two columns", self.refused(b"a\n1\n2\n"))

    def test_ragged_rows(self):
        self.assertIn("same number of columns", self.refused(b"a,b\n1,2\n3,4,5,6\n7\n"))

    def test_an_excel_file_is_not_mistaken_for_a_csv(self):
        self.refused(b"PK\x03\x04" + bytes(range(256)) * 20)

    def test_messages_never_repeat_the_data(self):
        secret = "patient-4471-zebra"
        for raw in (f"a,b\n{secret},2\n3,4,5\n".encode(), f"{secret}\n".encode()):
            self.assertNotIn(secret, self.refused(raw))


if __name__ == "__main__":
    unittest.main()
