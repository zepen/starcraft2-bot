"""连打 10 局：不同战术、不同对手种族、不同难度。

每局用独立子进程，带超时和强杀兜底；局间强制冷却 15 秒（避免连续启动 SC2 黑屏）。
用法:
    python -m tools.run_series

日志和结果写到 runs/，录像写到 replays/。
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PYTHON = os.environ.get("PYTHON", sys.executable)
COOLDOWN = 15
GAME_TIMEOUT = 420
REPLAY_DIR = ROOT / "replays"
RUN_DIR = ROOT / "runs"

SERIES = [
    # (战术, 对手种族, 难度, 地图)
    ("bio", "zerg", "Medium", "AcropolisLE"),
    ("ling", "terran", "Medium", "EphemeronLE"),
    ("roach", "protoss", "Medium", "TritonLE"),
    ("zealot", "zerg", "Medium", "WintersGateLE"),
    ("stalker", "terran", "Medium", "ThunderbirdLE"),
    ("voidray", "zerg", "Medium", "WorldofSleepersLE"),
    ("medivac", "zerg", "Medium", "DiscoBloodbathLE"),
    ("proxy", "terran", "Medium", "AcropolisLE"),
    ("bunker", "zerg", "Hard", "EphemeronLE"),
    ("bio", "zerg", "Hard", "TritonLE"),
]


def kill_sc2():
    """结束所有 SC2 进程。用 taskkill，不依赖 psutil（父进程没有 PYTHONPATH）。"""
    try:
        subprocess.run(
            ["taskkill", "/IM", "SC2_x64.exe", "/F"],
            capture_output=True,
            timeout=20,
        )
    except Exception as exc:  # pragma: no cover
        print(f"[series] 清理进程失败: {exc}", flush=True)


def _classify(result_line):
    """把 play_one.py 的 RESULT 行归类成 Victory / Defeat / Tie / ERROR。"""
    if not result_line:
        return "ERROR"
    if "ERROR" in result_line:
        return "ERROR"
    for status in ("Victory", "Defeat", "Tie"):
        if status in result_line:
            return status
    return "UNKNOWN"


def main():
    env = os.environ.copy()
    pythonpath = [str(ROOT)]
    pylibs = ROOT / ".pylibs"
    if pylibs.is_dir():
        pythonpath.append(str(pylibs))
    env["PYTHONPATH"] = os.pathsep.join(pythonpath)
    env["PYTHONIOENCODING"] = "utf-8"

    REPLAY_DIR.mkdir(exist_ok=True)
    RUN_DIR.mkdir(exist_ok=True)

    results = []
    kill_sc2()
    time.sleep(10)

    for idx, (key, race, diff, map_name) in enumerate(SERIES, start=1):
        replay = f"series_{idx:02d}_{key}_{diff.lower()}.SC2Replay"
        log_path = RUN_DIR / f"series_{idx:02d}.log"
        print(f"\n===== 第 {idx}/{len(SERIES)} 局: {key} vs {diff} {race} @ {map_name} =====", flush=True)

        started = time.time()
        try:
            proc = subprocess.run(
                [
                    PYTHON,
                    str(HERE / "play_one.py"),
                    key,
                    race,
                    diff,
                    map_name,
                    str(REPLAY_DIR / replay),
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=GAME_TIMEOUT,
                encoding="utf-8",
                errors="replace",
            )
            out = (proc.stdout or "") + (proc.stderr or "")
            log_path.write_text(out, encoding="utf-8")
            result_line = next((line for line in out.splitlines() if "RESULT" in line), None)
            status = _classify(result_line)
            if result_line:
                print(result_line, flush=True)
            else:
                print(f"[series] 没有结果行，末尾输出: {out.strip()[-400:]}", flush=True)
        except subprocess.TimeoutExpired:
            print(f"[series] 超时 {GAME_TIMEOUT}s，强杀", flush=True)
            kill_sc2()
            status = "TIMEOUT"

        elapsed = round(time.time() - started, 1)
        results.append(
            {
                "n": idx,
                "strategy": key,
                "enemy": race,
                "difficulty": diff,
                "map": map_name,
                "status": status,
                "elapsed_s": elapsed,
                "replay": replay,
            }
        )
        (RUN_DIR / "series_results.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"[series] 第 {idx} 局结束: {status} ({elapsed}s), 冷却 {COOLDOWN}s", flush=True)

        kill_sc2()
        time.sleep(COOLDOWN)

    wins = sum(1 for r in results if r["status"] == "Victory")
    print(f"\n===== 系列赛结束: {wins} 胜 / {len(results) - wins} 局未胜 =====", flush=True)
    for r in results:
        print(
            f"  {r['n']:>2}. {r['strategy']:<8} {r['difficulty']:<7} {r['enemy']:<8} "
            f"{r['status']:<8} {r['elapsed_s']:>6}s  {r['replay']}",
            flush=True,
        )


if __name__ == "__main__":
    sys.exit(main())
