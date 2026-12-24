"""解析《星际争霸 II》录像，输出基础对局信息。

用法:
    python -m tools.parse_replay <录像目录> [索引]
    python -m tools.parse_replay <单个录像文件>

索引按修改时间倒序，默认 0（最新一局）。

已知问题：sc2reader 1.9.0 无法完整解析 python-sc2 生成的本地对战录像
（replay.details 的 cache_handles 为空，且缺少 replay.attributes.events），
会抛 IndexError。本工具会回退到读取文件头与 replay.details，
仍能输出地图、时长、玩家和胜负，但事件统计不可用。
"""
import sys
import traceback
from collections import Counter
from datetime import timedelta
from pathlib import Path

import sc2reader

RESULT_NAMES = {1: "Win", 2: "Loss"}


def fmt(seconds):
    return str(timedelta(seconds=int(seconds)))


def _resolve_path(argv):
    if len(argv) < 2:
        print("用法: python -m tools.parse_replay <录像目录|录像文件> [索引]")
        return None, 2

    target = Path(argv[1])
    if target.is_file():
        return target, 0
    if not target.is_dir():
        print(f"找不到目录或文件: {target}")
        return None, 1

    index = int(argv[2]) if len(argv) > 2 else 0
    files = sorted(target.rglob("*.SC2Replay"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        print(f"目录里没有录像: {target}")
        return None, 1
    if index >= len(files):
        print(f"索引超范围，共 {len(files)} 个录像")
        return None, 1
    print(f"共 {len(files)} 个录像，解析第 {index} 个\n")
    return files[index], 0


def _print_header(path, replay):
    print(f"文件      : {path.name}")
    print(f"大小      : {path.stat().st_size / 1024:.0f} KB")
    print(f"构建      : {replay.build}")
    print(f"版本串    : {getattr(replay, 'release_string', 'n/a')}")
    print(f"帧数      : {replay.frames}")


def _print_full(path, replay):
    _print_header(path, replay)
    print(f"地图      : {replay.map_name}")
    print(f"游戏类型  : {replay.real_type}")
    print(f"时长      : {fmt(replay.game_length.total_seconds())}")
    print(f"玩家数    : {len(replay.players)}")
    for p in replay.players:
        print(f"  - {p.name!r}  队伍={p.team}  种族={p.play_race}  结果={p.result}")

    try:
        c = Counter(type(e).__name__ for e in replay.events)
        print(f"事件总数  : {len(replay.events)}")
        for name, n in c.most_common(10):
            print(f"  {name:<28} {n}")
    except Exception:
        print("事件读取失败:", traceback.format_exc(limit=1))


def _print_fallback(path, replay, details, error):
    _print_header(path, replay)
    print(f"地图      : {details.get('map_name')}")
    print(f"时长      : {fmt(replay.game_length.total_seconds())}")
    players = details.get("players", [])
    print(f"玩家数    : {len(players)}")
    for p in players:
        result = RESULT_NAMES.get(p.get("result"), p.get("result"))
        print(f"  - {p.get('name')!r}  队伍={p.get('team')}  种族={p.get('race')}  结果={result}")
    print(f"\n注意      : sc2reader 完整解析失败（{type(error).__name__}: {error}），以上为回退结果。")
    print("            本地 bot 录像的 cache_handles 为空、缺少 attributes，事件统计不可用。")


def main(argv):
    path, code = _resolve_path(argv)
    if path is None:
        return code

    try:
        replay = sc2reader.load_replay(str(path), load_level=2)
        _print_full(path, replay)
        return 0
    except Exception as exc:
        full_error = exc
        try:
            # 回退：只读文件头和 replay.details。
            # python-sc2 的本地对战录像没有 cache_handles / attributes，
            # sc2reader 的 load_details() 会在这里 IndexError。
            replay = sc2reader.load_replay(str(path), load_level=0)
            for name in ("replay.details", "replay.details.backup"):
                replay._read_data(name, replay._get_reader(name))
            details = replay.raw_data.get("replay.details") or replay.raw_data.get(
                "replay.details.backup"
            )
            if not details:
                raise RuntimeError("replay.details 不存在")
        except Exception:
            traceback.print_exc()
            print("完整解析失败原因:", f"{type(full_error).__name__}: {full_error}")
            return 1

    _print_fallback(path, replay, details, full_error)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
