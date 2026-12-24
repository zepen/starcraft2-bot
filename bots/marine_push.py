"""LeadBot：人类单基地开局，双兵营刷陆战队，12 人推一波。

策略（按优先级）：
1. 人口余量 < 3 且补给站 < 8 时补补给站
2. 农民 < 22 且主基地空闲时训练农民
3. 兵营 < 2 时造兵营
4. 兵营空闲就刷陆战队
5. 陆战队 >= 12 时全体 A 向敌方出生点
"""
import sys

from sc2 import maps
from sc2.bot_ai import BotAI
from sc2.data import Difficulty, Race
from sc2.ids.unit_typeid import UnitTypeId
from sc2.main import run_game
from sc2.player import Bot, Computer


class MarinePushBot(BotAI):
    async def on_start(self):
        print(f"[bot] 开局  地图={self.game_info.map_name}  主基地={self.start_location}", flush=True)
        await self.chat_send("LeadBot 出战，目标：推平对面。")

    async def _follow_camera(self):
        """让镜头跟着机器人自己的视线走：有兵跟最前线的兵，没兵看主基地。"""
        marines = self.units(UnitTypeId.MARINE)
        if marines:
            enemy_pos = self.enemy_start_locations[0]
            lead_unit = min(marines, key=lambda u: u.distance_to(enemy_pos))
            await self.client.move_camera(lead_unit)
        elif self.townhalls:
            await self.client.move_camera(self.townhalls.first)
        elif self.workers:
            await self.client.move_camera(self.workers.first)

    async def on_step(self, iteration):
        if not self.townhalls:
            return
        cc = self.townhalls.first

        # 镜头跟随（每 3 步刷新一次，足够跟手又不打断操作）
        if iteration % 3 == 0:
            await self._follow_camera()

        # 1) 人口
        depots = self.structures(UnitTypeId.SUPPLYDEPOT).amount
        if self.supply_left < 3 and depots < 8 and self.can_afford(UnitTypeId.SUPPLYDEPOT):
            spot = cc.position.towards(self.game_info.map_center, 6)
            await self.build(UnitTypeId.SUPPLYDEPOT, near=spot)

        # 2) 农民
        if self.workers.amount < 22 and cc.is_idle and self.can_afford(UnitTypeId.SCV):
            cc.train(UnitTypeId.SCV)

        # 3) 兵营（经济溢出时追加第三座）
        raxes = self.structures(UnitTypeId.BARRACKS)
        want_rax = 3 if self.minerals > 400 else 2
        if raxes.amount < want_rax and self.can_afford(UnitTypeId.BARRACKS):
            spot = cc.position.towards(self.game_info.map_center, 8)
            await self.build(UnitTypeId.BARRACKS, near=spot)

        # 4) 陆战队
        for rax in raxes.ready.idle:
            if self.can_afford(UnitTypeId.MARINE):
                rax.train(UnitTypeId.MARINE)

        # 5) 推
        marines = self.units(UnitTypeId.MARINE)
        if marines.amount >= 12:
            target = self.enemy_start_locations[0]
            for m in marines.idle:
                m.attack(target)

        if iteration % 200 == 0:
            print(
                f"[bot] t={int(self.time // 60)}:{int(self.time % 60):02d}  "
                f"矿={self.minerals} 气={self.vespene} 人口={self.supply_used}/{self.supply_cap}  "
                f"农民={self.workers.amount} 兵营={raxes.amount} 陆战队={marines.amount}",
                flush=True,
            )


def main():
    map_name = sys.argv[1] if len(sys.argv) > 1 else "AcropolisLE"
    difficulty = getattr(Difficulty, sys.argv[2]) if len(sys.argv) > 2 else Difficulty.Easy
    replay_name = sys.argv[3] if len(sys.argv) > 3 else "leadbot_game1.SC2Replay"
    # 第 4 个参数: realtime —— true 表示按正常速度跑（能看能听），false 表示加速
    realtime = len(sys.argv) > 4 and sys.argv[4].lower() in ("true", "1", "yes", "realtime")

    print(
        f"[main] 地图={map_name} 对手难度={difficulty} 录像={replay_name} "
        f"速度={'实时' if realtime else '加速'}",
        flush=True,
    )
    result = run_game(
        maps.get(map_name),
        [Bot(Race.Terran, MarinePushBot(), name="LeadBot"), Computer(Race.Zerg, difficulty)],
        realtime=realtime,
        game_time_limit=1200,
        save_replay_as=replay_name,
    )
    print(f"[main] 结果: {result}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback

        traceback.print_exc()
        sys.exit(1)
