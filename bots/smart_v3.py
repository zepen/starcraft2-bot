"""SmartV3：按 SC2 建筑学 / 运营 / 克制关系重写的神族 bot。

相比 v2 的改动：
1. 建筑学：所有建筑放在"背对矿区"的一侧，不再堵住农民去矿的路；兵营贴着坡道口
2. 分矿防守：任何基地 12 格内出现敌人，立即切防守，全军回援
3. 双气矿：每个基地两个气矿都开，气矿采满 3 个农民
4. 农民调度：空闲探机自动分配；过饱和的农民调去新基地（16 矿/3 气上限）
5. 混编：叉子 + 追猎 + 哨兵 + 不朽，按敌人组成动态调整
"""
import sys

from sc2 import maps
from sc2.bot_ai import BotAI
from sc2.data import Difficulty, Race
from sc2.ids.unit_typeid import UnitTypeId as U
from sc2.ids.upgrade_id import UpgradeId as UP
from sc2.main import run_game
from sc2.player import Bot, Computer
from sc2.position import Point2

ARMY_TYPES = {U.ZEALOT, U.STALKER, U.SENTRY, U.IMMORTAL}


class SmartV3(BotAI):
    PHASE_GATHER, PHASE_ATTACK, PHASE_RETREAT, PHASE_DEFEND = (
        "gather", "attack", "retreat", "defend",
    )

    def __init__(self):
        super().__init__()
        self.phase = self.PHASE_GATHER
        self.rally = None
        self.retreat_until = 0.0
        self._build_times = {}
        self.compo = "stalker"
        self.threat_base = None

    # ---------------- 工具 ----------------

    async def _build_once(self, building, near, gap=6, max_distance=10, placement_step=1):
        now = self.time
        if now - self._build_times.get(building, -999) < gap:
            return False
        if not self.can_afford(building):
            return False
        self._build_times[building] = now
        return await self.build(building, near=near, max_distance=max_distance, placement_step=placement_step)

    def _mineral_side(self, base):
        """返回从矿区指向基地的单位向量——建筑要放在这个方向的延长线上（背对矿区）。"""
        mins = self.mineral_field.closest_to(base)
        dx = base.position.x - mins.position.x
        dy = base.position.y - mins.position.y
        length = (dx * dx + dy * dy) ** 0.5
        if length < 0.1:
            return Point2((base.position.x + 1, base.position.y))
        return Point2((dx / length, dy / length))

    def _build_spot(self, base, distance=5.0):
        """建筑学：沿"背对矿区"方向放，避免挡住农民往返路线。"""
        v = self._mineral_side(base)
        return Point2((base.position.x + v.x * distance, base.position.y + v.y * distance))

    def _power_point(self):
        hq = self.townhalls.first
        pylons = self.structures(U.PYLON).ready
        if pylons:
            return pylons.first.position
        return self._build_spot(hq, 6)

    # ---------------- 农民调度 ----------------

    def _balance_workers(self):
        # 1) 空闲探机：先进气矿（上限 3），再去最近的矿
        for worker in self.workers.idle:
            gas = self.gas_buildings.ready.filter(lambda g: g.assigned_harvesters < 3)
            if gas:
                worker.gather(gas.closest_to(worker))
            else:
                worker.gather(self.mineral_field.closest_to(worker))

        # 2) 过饱和的基地：把多余农民调去人少的基地（16 矿 + 3 气/基地）
        for th in self.townhalls.ready:
            ideal = th.ideal_harvesters
            if th.assigned_harvesters <= ideal:
                continue
            others = self.townhalls.ready.filter(
                lambda t: t.tag != th.tag and t.assigned_harvesters < t.ideal_harvesters
            )
            if not others:
                continue
            dest = others.closest_to(th)
            surplus = th.assigned_harvesters - ideal
            for worker in self.workers.closest_n_units(th.position, min(surplus, 8)):
                target_field = self.mineral_field.closest_to(dest)
                worker.gather(target_field)

    def _manage_gas(self, per_geyser=3):
        for gas in self.gas_buildings.ready:
            need = per_geyser - gas.assigned_harvesters
            if need <= 0:
                continue
            for worker in self.workers.filter(lambda w: w.is_gathering):
                if need <= 0:
                    break
                worker.gather(gas)
                need -= 1

    # ---------------- 防守 ----------------

    def _update_defense(self, iteration):
        """任何基地 12 格内出现敌人 → 转入防守。"""
        threat = None
        for th in self.townhalls:
            enemies = self.enemy_units.filter(lambda e: e.distance_to(th) < 12)
            if enemies:
                threat = th
                break
        if threat is not None:
            self.threat_base = threat
            self.phase = self.PHASE_DEFEND
        elif self.phase == self.PHASE_DEFEND:
            self.phase = self.PHASE_GATHER
            self.threat_base = None

    # ---------------- 兵种组合 ----------------

    def _update_composition(self):
        enemies = self.enemy_units
        if not enemies:
            return
        air = enemies.filter(lambda e: e.is_flying).amount
        armored = enemies.of_type({U.ROACH, U.STALKER, U.MARAUDER, U.SIEGETANK, U.IMMORTAL}).amount
        light_melee = enemies.of_type({U.ZERGLING, U.ZEALOT}).amount
        if air >= 3:
            self.compo = "stalker"       # 对空靠追猎
        elif armored >= 4:
            self.compo = "immortal"      # 重甲靠不朽
        elif light_melee >= 8:
            self.compo = "zealot"        # 轻甲近战靠叉子 + 哨兵
        # 否则保持默认的追猎

    # ---------------- 宏操作 ----------------

    async def _macro(self, iteration):
        hq = self.townhalls.first
        bases = self.townhalls.amount

        # 1) 农民：每基地目标 16 矿 + 6 气
        target_workers = min(70, bases * 16 + 6 * bases)
        if self.workers.amount < target_workers:
            for th in self.townhalls.ready.idle:
                if self.can_afford(U.PROBE):
                    th.train(U.PROBE)

        # 2) 水晶塔：放在背对矿区的位置
        if self.supply_left < 4 and self.can_afford(U.PYLON):
            await self._build_once(U.PYLON, self._build_spot(hq, 5), gap=1, max_distance=7)

        # 3) 双气矿：每个基地两个，但必须有足够农民才开（避免摊薄）
        if self.gas_buildings.amount < 2 * bases and self.workers.amount >= 14 * bases + 4:
            if self.can_afford(U.ASSIMILATOR):
                for geyser in self.vespene_geyser:
                    if self.gas_buildings.filter(lambda b: b.distance_to(geyser) < 3).amount == 0:
                        if geyser.distance_to(hq) < 20:
                            await self._build_once(U.ASSIMILATOR, geyser, gap=8)
                            break
        self._manage_gas()
        self._balance_workers()

        # 4) 兵营：贴着水晶塔（坡道口常是无效地块，放过一次直接导致没兵营）
        gates = self.structures(U.GATEWAY).amount
        want_gates = 3 if bases <= 1 else 6
        if gates < want_gates and self.minerals > 220 and self.can_afford(U.GATEWAY):
            await self._build_once(U.GATEWAY, self._power_point(), gap=5, max_distance=8)

        # 5) 科技
        if self.structures(U.GATEWAY).ready and self.structures(U.CYBERNETICSCORE).amount < 1:
            await self._build_once(U.CYBERNETICSCORE, self._power_point(), gap=6)
        if self.structures(U.CYBERNETICSCORE).ready:
            if self.structures(U.TWILIGHTCOUNCIL).amount < 1 and self.minerals > 180:
                await self._build_once(U.TWILIGHTCOUNCIL, self._power_point(), gap=8)
            if self.structures(U.FORGE).amount < 1 and self.time > 170 and self.minerals > 180:
                await self._build_once(U.FORGE, self._build_spot(hq, 7), gap=8)
            if self.structures(U.ROBOTICSFACILITY).amount < 1 and bases >= 2 and self.minerals > 250:
                await self._build_once(U.ROBOTICSFACILITY, self._power_point(), gap=10)
        if self.structures(U.STARGATE).amount < 1 and self.time > 420 and self.minerals > 400:
            await self._build_once(U.STARGATE, self._power_point(), gap=10)

        # 6) 升级：冲锋 + 攻防
        if self.structures(U.TWILIGHTCOUNCIL).ready and not self.already_pending_upgrade(UP.CHARGE):
            self.research(UP.CHARGE)
        if self.structures(U.FORGE).ready:
            for upgrade in (UP.PROTOSSGROUNDWEAPONSLEVEL1, UP.PROTOSSGROUNDARMORSLEVEL1, UP.PROTOSSGROUNDWEAPONSLEVEL2):
                if not self.already_pending_upgrade(upgrade):
                    self.research(upgrade)
                    break

        # 7) 分矿：严格按时间 + 人口，别一口气铺三个基地把自己饿死
        if bases == 1 and self.time > 240 and self.supply_used > 30 and self.can_afford(U.NEXUS):
            await self.expand_now()
        elif bases == 2 and self.time > 480 and self.supply_used > 60 and self.can_afford(U.NEXUS):
            await self.expand_now()

        # 8) 出兵：攒钱时保留最低出兵预算，不能把兵力饿死
        reserve = 0
        if bases < 2 and self.time > 240:
            reserve = 400              # 给二矿攒钱
        elif (self.structures(U.CYBERNETICSCORE).ready.exists
              and self.structures(U.TWILIGHTCOUNCIL).amount < 1):
            reserve = 200              # 给暮光议会攒钱
        if self.minerals - reserve >= 100:
            await self._train_army()

    async def _train_army(self):
        has_core = self.structures(U.CYBERNETICSCORE).ready.exists
        sentries = self.units(U.SENTRY).amount
        zealots = self.units(U.ZEALOT).amount

        # 机器人：重甲局优先不朽
        for robo in self.structures(U.ROBOTICSFACILITY).ready.idle:
            if self.can_afford(U.IMMORTAL) and self.compo == "immortal":
                robo.train(U.IMMORTAL)

        for gw in self.structures(U.GATEWAY).ready.idle:
            if not has_core:
                if self.can_afford(U.ZEALOT):
                    gw.train(U.ZEALOT)
                continue
            if sentries < 2 and self.can_afford(U.SENTRY) and self.vespene > 80:
                gw.train(U.SENTRY)
            elif self.compo == "zealot" and self.can_afford(U.ZEALOT):
                gw.train(U.ZEALOT)
            elif self.compo == "immortal" and self.can_afford(U.ZEALOT) and zealots < 12:
                gw.train(U.ZEALOT)   # 不朽做肉盾，叉子当前排
            elif self.can_afford(U.STALKER):
                gw.train(U.STALKER)
            elif self.can_afford(U.ZEALOT):
                gw.train(U.ZEALOT)

    # ---------------- 微操 ----------------

    async def _micro(self, iteration):
        army = self.units.of_type(ARMY_TYPES)
        if not army:
            return
        if self.rally is None:
            self.rally = self.townhalls.first.position.towards(self.game_info.map_center, 6)

        # 防守优先
        if self.phase == self.PHASE_DEFEND and self.threat_base is not None:
            spot = self.threat_base.position
            for unit in army:
                nearby = self.enemy_units.filter(lambda e: e.distance_to(unit) < 10)
                if nearby:
                    unit.attack(nearby.closest_to(unit))
                elif unit.distance_to(spot) > 8:
                    unit.move(spot)
            return

        # 进攻/撤退/集结
        if self.phase == self.PHASE_GATHER and army.amount >= 16:
            self.phase = self.PHASE_ATTACK
        elif self.phase == self.PHASE_ATTACK and army.amount <= 5:
            self.phase = self.PHASE_RETREAT
            self.retreat_until = self.time + 25
        elif self.phase == self.PHASE_RETREAT and self.time > self.retreat_until:
            self.phase = self.PHASE_GATHER

        enemies = self.enemy_units
        if self.phase == self.PHASE_ATTACK:
            if enemies:
                for unit in army.idle:
                    in_range = enemies.filter(lambda e: e.distance_to(unit) < 9)
                    target = (min(in_range, key=lambda e: e.health + e.shield)
                              if in_range else enemies.closest_to(unit))
                    unit.attack(target)
                for stalker in army.of_type({U.STALKER}).idle:
                    melee_near = enemies.filter(lambda e: e.distance_to(stalker) < 4 and not e.is_flying)
                    if melee_near:
                        stalker.move(stalker.position.towards(self.rally, 5))
            else:
                target = self.enemy_start_locations[0]
                for unit in army.idle:
                    unit.attack(target)
        elif self.phase == self.PHASE_RETREAT:
            for unit in army:
                unit.move(self.rally)
        else:
            for unit in army.idle:
                if unit.distance_to(self.rally) > 6:
                    unit.move(self.rally)

    async def _camera(self):
        army = self.units.of_type(ARMY_TYPES)
        if army:
            await self.client.move_camera(army.center)
        elif self.townhalls:
            await self.client.move_camera(self.townhalls.first)

    # ---------------- 入口 ----------------

    async def on_start(self):
        await self.chat_send("SmartV3：建筑学 + 分矿防守 + 双气 + 混编。")

    async def on_step(self, iteration):
        if not self.townhalls:
            return
        self._update_defense(iteration)
        self._update_composition()
        if self.phase != self.PHASE_DEFEND:
            await self._macro(iteration)
        else:
            # 防守时也要继续造兵和运营，只是不推进
            await self._macro(iteration)
        await self._micro(iteration)
        if iteration % 3 == 0:
            await self._camera()
        if iteration % 200 == 0:
            print(
                f"[V3] t={int(self.time // 60)}:{int(self.time % 60):02d} "
                f"矿={self.minerals} 气={self.vespene} 人口={self.supply_used}/{self.supply_cap} "
                f"农民={self.workers.amount} 基地={self.townhalls.amount} 气矿={self.gas_buildings.amount} "
                f"兵={self.army_count} 阶段={self.phase} 组合={self.compo} 升级={self.state.upgrades}",
                flush=True,
            )


def main():
    map_name = sys.argv[1] if len(sys.argv) > 1 else "AcropolisLE"
    difficulty = getattr(Difficulty, sys.argv[2]) if len(sys.argv) > 2 else Difficulty.Medium
    replay = sys.argv[3] if len(sys.argv) > 3 else "v3.SC2Replay"
    realtime = len(sys.argv) > 4 and sys.argv[4].lower() in ("true", "1", "yes")
    print(f"[main] {map_name} vs {difficulty} 实时={realtime}", flush=True)
    try:
        result = run_game(
            maps.get(map_name),
            [Bot(Race.Protoss, SmartV3(), name="LeadBot"), Computer(Race.Zerg, difficulty)],
            realtime=realtime,
            game_time_limit=1200,
            save_replay_as=replay,
        )
        print(f"[main] 结果: {result}", flush=True)
    except Exception:
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()
