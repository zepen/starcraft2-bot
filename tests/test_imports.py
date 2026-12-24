"""不启动游戏的最小测试：确认各模块能导入、战术注册表完整。"""
import importlib
import unittest

MODULES = [
    "bots.strategies",
    "bots.marine_push",
    "bots.smart_protoss",
    "bots.smart_v3",
    "bots.smart_v4",
    "bots.smart_v5",
    "bots.smoke",
    "tools.play_one",
    "tools.run_series",
    "tools.parse_replay",
    "tools.fetch_maps",
]


class ImportTests(unittest.TestCase):
    def test_modules_import(self):
        for name in MODULES:
            with self.subTest(module=name):
                importlib.import_module(name)

    def test_strategy_registry(self):
        from sc2.bot_ai import BotAI

        from bots.strategies import STRATEGIES

        self.assertGreaterEqual(len(STRATEGIES), 9)
        for key, (bot_cls, label) in STRATEGIES.items():
            with self.subTest(strategy=key):
                self.assertTrue(issubclass(bot_cls, BotAI))
                self.assertTrue(label)


if __name__ == "__main__":
    unittest.main()
