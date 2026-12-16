"""writer.py birim testleri: `python -m unittest tests.test_writer`"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.output.writer import format_srt_timestamp, write_srt, write_txt
from src.transcribe.whisper_engine import Segment, TranscriptResult


def _sample_result() -> TranscriptResult:
    return TranscriptResult(
        segments=[
            Segment(start=0.0, end=2.5, text=" Merhaba dünya."),
            Segment(start=2.5, end=5.0, text=" İkinci cümle burada."),
        ],
        language="tr",
        language_probability=0.99,
    )


class FormatSrtTimestampTests(unittest.TestCase):
    def test_zero(self):
        self.assertEqual(format_srt_timestamp(0.0), "00:00:00,000")

    def test_milliseconds_rounding(self):
        self.assertEqual(format_srt_timestamp(1.2345), "00:00:01,234")
        self.assertEqual(format_srt_timestamp(1.2346), "00:00:01,235")

    def test_hours_minutes(self):
        self.assertEqual(format_srt_timestamp(3661.5), "01:01:01,500")

    def test_negative_clamped(self):
        self.assertEqual(format_srt_timestamp(-1.0), "00:00:00,000")


class WriterTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_write_txt(self):
        path = write_txt(_sample_result(), self.dir / "out.txt")
        content = path.read_text(encoding="utf-8")
        self.assertEqual(content, "Merhaba dünya.\nİkinci cümle burada.\n")

    def test_write_srt(self):
        path = write_srt(_sample_result(), self.dir / "out.srt")
        content = path.read_text(encoding="utf-8")
        expected = (
            "1\n"
            "00:00:00,000 --> 00:00:02,500\n"
            "Merhaba dünya.\n"
            "\n"
            "2\n"
            "00:00:02,500 --> 00:00:05,000\n"
            "İkinci cümle burada.\n"
        )
        self.assertEqual(content, expected)

    def test_write_srt_empty(self):
        result = TranscriptResult(segments=[], language="tr", language_probability=0.0)
        path = write_srt(result, self.dir / "empty.srt")
        self.assertEqual(path.read_text(encoding="utf-8"), "")

    def test_creates_missing_directories(self):
        path = write_txt(_sample_result(), self.dir / "a" / "b" / "out.txt")
        self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()


# --- toplantı adlandırma ve okunur metin ---

from datetime import datetime  # noqa: E402

from src.output.writer import (  # noqa: E402
    clean_title,
    meeting_basename,
    paragraphs,
    unique_path,
    write_meeting_txt,
)


def test_clean_title_removes_forbidden_chars_and_keeps_turkish():
    assert clean_title('Ürün: "yol haritası" / Q1?') == "Ürün yol haritası Q1"
    assert clean_title("   ") == "Toplantı"
    assert clean_title("Satış...") == "Satış"
    assert clean_title("CON") == "CON toplantısı"
    assert len(clean_title("a" * 200)) == 80


def test_meeting_basename():
    assert meeting_basename(datetime(2026, 12, 16, 9, 5), "Haftalık sync") == "2026-12-16 09.05 - Haftalık sync"


def test_unique_path(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "a (2).txt").write_text("x")
    assert unique_path(tmp_path, "a", ".txt").name == "a (3).txt"
    assert unique_path(tmp_path, "b", ".txt").name == "b.txt"


def _result(*segs):
    return TranscriptResult(segments=[Segment(*s) for s in segs], language="tr", language_probability=0.9)


def test_paragraphs_split_on_pause_and_length():
    r = _result((0, 2, " Merhaba."), (2.2, 4, " Başlayalım."), (10, 12, " Yeni konu."),
                (12, 50, " Uzun."), (50, 75, " Daha uzun."), (75, 76, " "))
    assert paragraphs(r) == [(0, "Merhaba. Başlayalım."), (10, "Yeni konu. Uzun."), (50, "Daha uzun.")]


def test_write_meeting_txt(tmp_path):
    r = _result((0, 2, " Merhaba."), (3725, 3727, " Kapanış."))
    path = write_meeting_txt(r, tmp_path / "x.txt", title="Plan", started=datetime(2026, 1, 2, 3, 4),
                             duration=3727.4)
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # Not Defteri Türkçe karakterleri doğru göstersin
    assert raw.decode("utf-8-sig").replace("\r\n", "\n") == (
        "Plan\nTarih: 02.01.2026 03:04   Süre: 1:02:07\n\n"
        "[0:00] Merhaba.\n\n[1:02:05] Kapanış.\n"
    )
