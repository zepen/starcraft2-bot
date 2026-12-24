# StarCraft 2 Bot · 星际bot

用 Python 编写的《星际争霸 II》AI 战术机器人集合，基于 [python-sc2](https://github.com/Burnysc2/python-sc2) 的 `BotAI` 接口，与游戏内置 AI 对战。项目从人类陆战队速推开始，一路迭代到带分矿、建筑学、折跃门、侦察和骚扰的神族 bot。

> **English**: A collection of StarCraft II bots built on python-sc2 — scripted Terran/Zerg/Protoss strategies, iterative Protoss macro/micro bots, a real-time spectator camera, replay parsing, and batch match tooling. Documentation is in Chinese.

> 开发过程、每轮战绩与踩坑记录见 [docs/BATTLE_LOG.md](docs/BATTLE_LOG.md)。

## 特性

- 人/虫/神三族共 9 个战术类，可直接批量对战（`bots/strategies.py`）
- 4 个逐轮迭代的智能 bot：`smart_protoss` → `smart_v3` → `smart_v4` → `smart_v5`
- 实时观战：镜头跟随前线部队
- 批量对局工具：独立子进程、超时强杀、局间冷却、JSON 结果
- 录像解析与天梯地图下载工具
- 附带 python-sc2 7.3.0 兼容补丁与说明

## 环境要求

| 依赖 | 说明 |
|---|---|
| StarCraft II | 测试版本 5.0.15.98370（Windows）；其他版本可能需要补丁 |
| Python | 3.9+，开发时用 3.12.10 |
| 依赖包 | `burnysc2==7.3.0`、`sc2reader==1.9.0` |

实时观战需要正常的图形环境；批量加速对局也仍会启动游戏客户端。

## 安装

```powershell
git clone https://github.com/zepen/starcraft2-bot.git
cd starcraft2-bot
python -m pip install -r requirements.txt
```

设置游戏路径（可选；python-sc2 通常会从 `Documents\StarCraft II\ExecuteInfo.txt` 自动找到）：

```powershell
$env:SC2PATH = "D:\StarCraft II"
```

安装地图（`AcropolisLE` 等天梯图需要先安装）：

```powershell
python -m tools.fetch_maps
```

如果使用 python-sc2 7.3.0 并在对局结束时遇到 `ValueError` / `KeyError`，按 [docs/LIBRARY_PATCHES.md](docs/LIBRARY_PATCHES.md) 应用补丁。

## 快速开始

```powershell
# 冒烟测试：进一局、跑 400 步后退出
python -m bots.smoke AcropolisLE

# 陆战队速推：地图、难度、录像名、是否实时
python -m bots.marine_push AcropolisLE Easy my_game.SC2Replay true

# 智能神族 v3
python -m bots.smart_v3 AcropolisLE Medium v3_realtime.SC2Replay true

# 智能神族 v5（最新）
python -m bots.smart_v5 AcropolisLE Medium v5_realtime.SC2Replay true

# 实时观战脚本（镜头跟随陆战队）
.\scripts\run_realtime.ps1 AcropolisLE Medium leadbot_cam_medium.SC2Replay

# 批量 10 局（结果在 runs/，录像在 replays/）
python -m tools.run_series

# 解析录像
python -m tools.parse_replay "D:\StarCraft II\Replays" 0
```

难度取值：`VeryEasy / Easy / Medium / Hard / VeryHard / CheatVision / CheatMoney / CheatInsane`。

> 批量脚本和观战脚本会自动把项目根目录及可选的本地 `.pylibs/` 目录加入 `PYTHONPATH`。直接以 `python -m ...` 运行时，请确认根目录在当前路径中，或自行设置 `PYTHONPATH`。

## 战术一览

### 独立 bot

| 模块 | 种族 | 战术 |
|---|---|---|
| `bots/marine_push.py` | 人类 | 单基地 2→3 兵营陆战队，12 人一波；镜头跟随最前单位 |
| `bots/smart_protoss.py` | 神族 | 分矿 + 冲锋 + 攻防升级 + 集结/撤退/点杀（v2） |
| `bots/smart_v3.py` | 神族 | 建筑学、分矿防守、双气、农民调度、混编（v3） |
| `bots/smart_v4.py` | 神族 | 折跃门、探路、建筑间距（v4） |
| `bots/smart_v5.py` | 神族 | 折跃双产线、侦察止损、使徒骚扰、连续科技（v5） |
| `bots/smoke.py` | — | 最小冒烟测试 |

### 战术库（`bots/strategies.py`）

| 战术名 | 种族 | 说明 |
|---|---|---|
| `bio` | 人类 | 陆战队三兵营 |
| `bunker` | 人类 | 地堡堵口反推 |
| `proxy` | 人类 | 前置兵营贴脸 |
| `medivac` | 人类 | 医疗运输机生化 |
| `ling` | 虫族 | 12D 提速狗 |
| `roach` | 虫族 | 蟑螂一波 |
| `zealot` | 神族 | 4BG 叉子 |
| `voidray` | 神族 | 虚空辉光舰 |
| `stalker` | 神族 | 追猎者拉扯 |

单局入口：

```powershell
python -m tools.play_one bio zerg Medium AcropolisLE g1_bio.SC2Replay
```

## 项目结构

```
starcraft2-bot/
├─ bots/             # 各类 bot 与战术库
├─ tools/            # 单局/批量运行、录像解析、地图下载
├─ scripts/          # PowerShell 观战脚本
├─ replays/          # 战绩录像
├─ docs/             # 对战日志、补丁说明
├─ patches/          # python-sc2 7.3.0 兼容补丁
├─ tests/            # 导入测试
└─ .github/workflows # CI
```

## 历史战绩

| Bot | 对手 | 地图 | 结果 | 时长 | 录像 |
|---|---|---|---|---|---|
| MarinePush | Easy Zerg | AcropolisLE | 胜 | 8:50 | [leadbot_game1.SC2Replay](replays/leadbot_game1.SC2Replay) |
| MarinePush | Medium Zerg | AcropolisLE | 胜 | 11:18 | [leadbot_game2_medium.SC2Replay](replays/leadbot_game2_medium.SC2Replay) |
| MarinePush | Hard Zerg | AcropolisLE | 负 | 10:07 | [leadbot_game3_hard.SC2Replay](replays/leadbot_game3_hard.SC2Replay) |
| SmartProtoss v2 | Medium Zerg | AcropolisLE | 胜 | 12:20 | [smart_v2.SC2Replay](replays/smart_v2.SC2Replay) |
| SmartV3 | Medium Zerg | AcropolisLE | 胜 | 8:34 | [v3_realtime.SC2Replay](replays/v3_realtime.SC2Replay) |
| SmartV5 | Medium Zerg | AcropolisLE | 胜 | 12:30 | [v5_realtime.SC2Replay](replays/v5_realtime.SC2Replay) |

完整记录（含 6 套战术连打的胜负分析）见 [docs/BATTLE_LOG.md](docs/BATTLE_LOG.md)。

## 已知限制

- 战术由固定阈值和时间点驱动，面对更高难度或真人玩家会显得粗糙
- 微操能力有限：没有阵型与包围，防守多为全军回援
- 对游戏客户端版本敏感：技能表变化可能触发库 bug（见补丁说明）
- `tools/parse_replay.py` 对 python-sc2 生成的本地 bot 录像只能回退解析基础信息（sc2reader 1.9.0 的已知限制，事件统计不可用）
- 批量脚本目前只针对内置 AI 1v1

## 贡献

欢迎 Issue / PR。提交前请运行：

```powershell
python -m unittest discover -s tests -v
```

不要提交个人路径、账号信息或游戏安装文件（见 `.gitignore`）。

## 许可证

[MIT](LICENSE)。

## 致谢

- [Burnysc2/python-sc2](https://github.com/Burnysc2/python-sc2)（PyPI 包名 `burnysc2`）
- [sc2reader](https://github.com/ggtracker/sc2reader)
- 暴雪《星际争霸 II》API 与天梯地图包
