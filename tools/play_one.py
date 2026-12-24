"""跑单局：python -m tools.play_one <战术> <对手种族> <难度> <地图> <录像名> [realtime]

供 run_series.py 用子进程调用，这样某一局卡死可以被超时杀掉，不会拖垮整个系列。
"""
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sc2 import maps
from sc2.data import Difficulty, Race
from sc2.main import run_game
from sc2.player import Bot, Computer

from bots.strategies import STRATEGIES

RACES = {
    "terran": Race.Terran,
    "zerg": Race.Zerg,
    "protoss": Race.Protoss,
    "random": Race.Random,
}


def main():
    if len(sys.argv) < 6:
        print(
            "用法: python -m tools.play_one <战术> <对手种族> <难度> <地图> <录像名> [realtime]",
            flush=True,
        )
        return 2

    key, enemy_race, difficulty, map_name, replay = sys.argv[1:6]
    # 第 6 个参数 realtime：true 表示 1 倍速（可观战、有声音），默认 False 加速
    realtime = len(sys.argv) > 6 and sys.argv[6].lower() in ("true", "1", "yes", "realtime")
    bot_cls, label = STRATEGIES[key]
    race = RACES[enemy_race.lower()]
    diff = getattr(Difficulty, difficulty)
    bot_race = label.split("·")[0]
    race_map = {"人类": Race.Terran, "虫族": Race.Zerg, "神族": Race.Protoss}
    my_race = race_map.get(bot_race, Race.Terran)

    print(f"[series] {label} vs {difficulty} {enemy_race} @ {map_name} 实时={realtime}", flush=True)
    try:
        result = run_game(
            maps.get(map_name),
            [Bot(my_race, bot_cls(), name="LeadBot"), Computer(race, diff)],
            realtime=realtime,
            game_time_limit=1200,
            save_replay_as=replay,
        )
    except Exception as exc:
        # burnysc2 在游戏结束时偶发 game_loop 溢出异常，这里兜住，别整局白跑
        traceback.print_exc()
        print(
            f"[series] RESULT {label} | {difficulty} {enemy_race} | {map_name} | ERROR({type(exc).__name__})",
            flush=True,
        )
        return 0
    print(f"[series] RESULT {label} | {difficulty} {enemy_race} | {map_name} | {result}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
