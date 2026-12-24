"""最小可用的 SC2 bot 冒烟测试：让一个不操作的 bot 进一局，确认 API 链路通。"""
import sys

from sc2 import maps
from sc2.bot_ai import BotAI
from sc2.data import Difficulty, Race
from sc2.main import run_game
from sc2.player import Bot, Computer


class IdleBot(BotAI):
    async def on_start(self):
        print(
            f"[bot] 开局成功  地图={self.game_info.map_name}  "
            f"种族={self.race}  主基地={self.start_location}",
            flush=True,
        )

    async def on_step(self, iteration):
        if iteration and iteration % 100 == 0:
            print(
                f"[bot] step={iteration}  矿={self.minerals}  气={self.vespene}  "
                f"人口={self.supply_used}/{self.supply_cap}  工人={self.workers.amount}  "
                f"军队={self.army_count}",
                flush=True,
            )
        if iteration >= 400:
            print("[bot] 采样结束，主动退出对局", flush=True)
            await self.client.leave()


def main():
    map_name = sys.argv[1] if len(sys.argv) > 1 else "AcropolisLE"
    print(f"[main] 准备地图 {map_name} ...", flush=True)
    m = maps.get(map_name)
    print(f"[main] 地图路径 {m.path}", flush=True)

    players = [
        Bot(Race.Terran, IdleBot(), name="LeadBot"),
        Computer(Race.Zerg, Difficulty.Easy),
    ]
    print("[main] 启动 SC2 并连接 API ...", flush=True)
    result = run_game(
        m,
        players,
        realtime=False,
        game_time_limit=180,
        save_replay_as="smoke.SC2Replay",
    )
    print(f"[main] 对局结束: {result}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback

        traceback.print_exc()
        sys.exit(1)
