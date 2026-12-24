"""用仓库自带的 bot 录像验证 parse_replay 的回退解析路径。"""
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from tools import parse_replay

REPLAY = Path(__file__).resolve().parents[1] / "replays" / "leadbot_game1.SC2Replay"


class ParseReplayTests(unittest.TestCase):
    def test_bundled_bot_replay(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = parse_replay.main(["parse_replay.py", str(REPLAY)])
        output = buf.getvalue()
        self.assertEqual(code, 0, output)
        self.assertIn("LeadBot", output)
        self.assertIn("地图", output)
        self.assertIn("Win", output)

    def test_usage_without_args(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = parse_replay.main(["parse_replay.py"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
