# python-sc2 7.3.0 兼容补丁

项目测试环境是星际争霸 II 5.0.15.98370 + PyPI `burnysc2==7.3.0`（即 [Burnysc2/python-sc2](https://github.com/Burnysc2/python-sc2)）。在这个组合下遇到两个会中断对局（或丢失录像）的问题，本仓库的 `patches/burnysc2-7.3.0-compat.patch` 包含对应修复。

## 1. 对局结束时 `game_loop` 溢出（`sc2/main.py`）

realtime 模式下游戏结束，observation 的 `game_loop` 会变成 `0xFFFFFFFF`；代码 `game_loop + 1` 超出 uint32，抛出 `ValueError`，导致异常跳过后面的结算 / 保存录像流程。补丁在自增前判断 `game_loop >= 2**32 - 1` 并跳过这次额外 observation。

## 2. 未知技能 ID 导致 `KeyError`（`sc2/unit.py`）

客户端 5.0.15.98370 比库内置技能表新。读取单位订单时会遇到未知 ability id（例如 4135），`game_data.abilities[ability_id]` 抛 `KeyError`，整局崩溃。补丁新增 `_lookup_ability()`：遇到未知 ID 时返回带 `id` / `exact_id` 的最小占位对象。

## 应用方法

补丁针对 7.3.0 源码（可用 `pip download burnysc2==7.3.0 --no-deps --no-binary :all:` 获取，或使用对应版本的 git 源码）。补丁路径为 `a/sc2/...`、`b/sc2/...`，在 python-sc2 源码根目录应用：

```bash
# 在 python-sc2 源码根目录
git apply /path/to/starcraft2-bot/patches/burnysc2-7.3.0-compat.patch
pip install .
```

也可以手动修改已安装的 `site-packages/sc2/main.py` 和 `site-packages/sc2/unit.py`（改动很小，直接看补丁即可；修改前请备份）。其他版本的库请先确认代码位置一致；如果上游已经修复，则不需要应用补丁。
