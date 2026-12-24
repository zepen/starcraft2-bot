"""只测各 bot 入口的参数解析与 run_game 调用，不真正启动游戏。"""
import io
import sys
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from sc2.data import Difficulty, Race


class BotCliTests(unittest.TestCase):
    def test_marine_push_cli(self):
        import bots.marine_push as module

        with patch.object(module, "run_game", return_value="Victory") as run_game, patch.object(
            module.maps, "get", return_value=object()
        ) as map_get, patch.object(
            sys, "argv", ["bot", "AcropolisLE", "Medium", "cam.SC2Replay", "true"]
        ):
            with redirect_stdout(io.StringIO()):
                module.main()

        map_get.assert_called_once_with("AcropolisLE")
        args, kwargs = run_game.call_args
        players = args[1]
        self.assertIsInstance(players[0].ai, module.MarinePushBot)
        self.assertEqual(players[0].race, Race.Terran)
        self.assertEqual(players[1].race, Race.Zerg)
        self.assertEqual(players[1].difficulty, Difficulty.Medium)
        self.assertEqual(kwargs["save_replay_as"], "cam.SC2Replay")
        self.assertTrue(kwargs["realtime"])

    def test_smart_v5_cli_defaults(self):
        import bots.smart_v5 as module

        with patch.object(module, "run_game", return_value="Victory") as run_game, patch.object(
            module.maps, "get", return_value=object()
        ), patch.object(sys, "argv", ["bot"]):
            with redirect_stdout(io.StringIO()):
                module.main()

        args, kwargs = run_game.call_args
        players = args[1]
        self.assertIsInstance(players[0].ai, module.SmartV5)
        self.assertEqual(players[0].race, Race.Protoss)
        self.assertEqual(players[1].race, Race.Zerg)
        self.assertEqual(players[1].difficulty, Difficulty.Medium)
        self.assertEqual(kwargs["save_replay_as"], "v5.SC2Replay")
        self.assertFalse(kwargs["realtime"])

    def test_smoke_cli_defaults(self):
        import bots.smoke as module

        with patch.object(module, "run_game", return_value="Victory") as run_game, patch.object(
            module.maps, "get", return_value=SimpleNamespace(path="AcropolisLE.SC2Map")
        ), patch.object(sys, "argv", ["smoke"]):
            with redirect_stdout(io.StringIO()):
                module.main()

        args, kwargs = run_game.call_args
        self.assertEqual(args[1][1].difficulty, Difficulty.Easy)
        self.assertEqual(kwargs["game_time_limit"], 180)
        self.assertEqual(kwargs["save_replay_as"], "smoke.SC2Replay")

    def test_play_one_cli(self):
        import tools.play_one as module

        with patch.object(module, "run_game", return_value="Victory") as run_game, patch.object(
            module.maps, "get", return_value=object()
        ), patch.object(
            sys,
            "argv",
            ["play_one.py", "bio", "zerg", "Hard", "AcropolisLE", "bio.SC2Replay", "1"],
        ):
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = module.main()

        self.assertEqual(code, 0)
        players = run_game.call_args.args[1]
        self.assertIsInstance(players[0].ai, module.STRATEGIES["bio"][0])
        self.assertEqual(players[0].race, Race.Terran)
        self.assertEqual(players[1].race, Race.Zerg)
        self.assertEqual(players[1].difficulty, Difficulty.Hard)
        self.assertIn("RESULT", buf.getvalue())

    def test_play_one_usage(self):
        import tools.play_one as module

        with patch.object(sys, "argv", ["play_one.py"]):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(module.main(), 2)


if __name__ == "__main__":
    unittest.main()
