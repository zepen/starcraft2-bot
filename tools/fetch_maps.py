"""下载并解压星际争霸 II 天梯地图包。

用法:
    python -m tools.fetch_maps [--dest 目录]

未指定 --dest 时：设置了 SC2PATH 就装到 <SC2PATH>/Maps/Ladder2019Season3，
否则解压到项目里的 maps/Ladder2019Season3。
"""
import argparse
import os
import sys
import urllib.request
import zipfile
from pathlib import Path

URL = "https://blzdistsc2-a.akamaihd.net/MapPacks/Ladder2019Season3.zip"
PACK = "Ladder2019Season3"
PASSWORD = b"iagreetotheeula"
ROOT = Path(__file__).resolve().parent.parent


def default_dest() -> Path:
    sc2path = os.environ.get("SC2PATH")
    if sc2path and Path(sc2path).is_dir():
        return Path(sc2path) / "Maps" / PACK
    return ROOT / "maps" / PACK


def main() -> int:
    parser = argparse.ArgumentParser(description="下载并解压 SC2 天梯地图包")
    parser.add_argument("--dest", type=Path, default=None, help="地图输出目录")
    args = parser.parse_args()

    out = args.dest or default_dest()
    out.mkdir(parents=True, exist_ok=True)
    zip_path = ROOT / "maps" / f"{PACK}.zip"
    zip_path.parent.mkdir(parents=True, exist_ok=True)

    if not zip_path.exists() or zip_path.stat().st_size == 0:
        print(f"下载中 ... {URL}", flush=True)
        urllib.request.urlretrieve(URL, zip_path)
    print(f"压缩包: {zip_path}  {zip_path.stat().st_size / 1024 / 1024:.1f} MB")

    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        maps = [n for n in names if n.lower().endswith(".sc2map")]
        print(f"包内文件 {len(names)} 个，其中地图 {len(maps)} 张")
        for n in names:
            if not n.lower().endswith((".sc2map", ".sc2mod", ".sc2data", ".sc2assets")):
                continue
            target = out / Path(n).name
            if target.exists():
                continue
            try:
                target.write_bytes(zf.read(n, pwd=PASSWORD))
            except Exception as exc:
                print(f"  跳过 {n}: {exc}")

    files = sorted(p for p in out.iterdir() if p.suffix.lower() == ".sc2map")
    print(f"可用地图 {len(files)} 张 ({out}):")
    for f in files:
        print(f"  - {f.stem}  ({f.stat().st_size / 1024:.0f} KB)")
    return 0 if files else 1


if __name__ == "__main__":
    sys.exit(main())
