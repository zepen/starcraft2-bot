"""SmartV4：在 v3 基础上补折跃、探路、建筑间距，并交还镜头控制权。

改动：
1. 视角：不再自动移动镜头（CAMERA_FOLLOW = False），由观战者自己控制
2. 折跃：控制核研究"折跃门"，之后用折跃门在水晶塔附近直接折跃出兵
3. 探路：派一个探机去敌方基地侦察，用来判断对方兵种
4. 建筑间距：建造前检查周围 3.5 格内没有其他建筑，避免堵住出兵口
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
CAMERA_FOLLOW = False          # 镜头交给观战者


class SmartV4(BotAI):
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
        self.scout_tag = None

    # ---------------- 工具 ----------------

    async def _build_once(self, building, near, gap=6, max_distance=10, placement_step=2):
        now = self.time
        if now - self._build_times.get(building, -999) < gap:
            return False
        if not self.can_afford(building):
            return False
        self._build_times[building] = now
        return await self.build(building, near=near, max_distance=max_distance, placement_step=placement_step)

    async def _build_spaced(self, building, near, gap=6, max_distance=10):
        """建筑间距：周围 3.5 格内已有建筑就换个方向，避免堵住出兵口。"""
        now = self.time
        if now - self._build_times.get(building, -999) < gap:
            return False
        if not self.can_afford(building):
            return False
        hq = self.townhalls.first
        candidates = [
            near,
            self._build_spot(hq, 4),
            self._build_spot(hq, 6),
            self._build_spot(hq, 7),
            hq.position.towards(self.game_info.map_center, 4),
        ]
        for point in candidates:
            pos = await self.find_placement(building, point, max_distance=max_distance, placement_step=1)
            if pos is None:
                continue
            too_close_structure = self.structures.filter(lambda s: s.distance_to(pos) < 3.2).amount > 0
            too_close_unit = self.units.filter(lambda u: u.distance_to(pos) < 2).amount > 0
            if not too_close_structure and not too_close_unit:
                self._build_times[building] = now
                return await self.build(building, near=pos, max_distance=0)
        # 都挤，退回默认行为
        return await self._build_once(building, near, gap=gap, max_distance=max_distance)

    def _mineral_side(self, base):
        mins = self.mineral_field.closest_to(base)
        dx = base.position.x - mins.position.x
        dy = base.position.y - mins.position.y
        length = (dx * dx + dy * dy) ** 0.5
        if length < 0.1:
            return Point2((1, 0))
        return Point2((dx / length, dy / length))

    def _build_spot(self, base, distance=5.0):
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
        for worker in self.workers.idle:
            gas = self.gas_buildings.ready.filter(lambda g: g.assigned_harvesters < 3)
            if gas:
                worker.gather(gas.closest_to(worker))
            else:
                worker.gather(self.mineral_field.closest_to(worker))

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
                worker.gather(self.mineral_field.closest_to(dest))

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

    # ---------------- 探路 ----------------

    def _scout(self, iteration):
        if iteration % 25 != 0:
            return
        target = self.enemy_start_locations[0]
        if self.scout_tag:
            probe = self.units.find_by_tag(self.scout_tag)
            if probe:
                if probe.distance_to(target) > 8:
                    probe.move(target)
                return
            self.scout_tag = None
        if self.workers.amount > 14 and self.workers:
            probe = self.workers.random
            self.scout_tag = probe.tag
            probe.move(target)

    # ---------------- 防守 ----------------

    def _update_defense(self, iteration):
        threat = None
        for th in self.townhalls:
            if self.enemy_units.filter(lambda e: e.distance_to(th) < 12):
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
            self.compo = "stalker"
        elif armored >= 4:
            self.compo = "immortal"
        elif light_melee >= 8:
            self.compo = "zealot"

    # ---------------- 折跃 ----------------

    def _has_warp_gate(self):
        return self.structures(U.WARPGATE).amount > 0

    def _warp_point(self):
        """折跃点：优先选离敌方最近的水晶塔（前置水晶塔），否则用主基地水晶塔。"""
        pylons = self.structures(U.PYLON).ready
        if not pylons:
            return None
        enemy = self.enemy_start_locations[0]
        pylon = min(pylons, key=lambda p: p.distance_to(enemy))
        return pylon.position.towards(self.game_info.map_center, 1)

    async def _train_army(self):
        has_core = self.structures(U.CYBERNETICSCORE).ready.exists
        sentries = self.units(U.SENTRY).amount
        zealots = self.units(U.ZEALOT).amount

        # 机器人：不朽
        for robo in self.structures(U.ROBOTICSFACILITY).ready.idle:
            if self.can_afford(U.IMMORTAL) and self.compo == "immortal":
                robo.train(U.IMMORTAL)

        # 普通兵营
        unit_choice = U.STALKER if self.compo in ("stalker", "immortal") else U.ZEALOT
        if has_core and sentries < 2 and self.can_afford(U.SENTRY) and self.vespene > 80:
            unit_choice = U.SENTRY
        elif self.compo == "zealot" or zealots < 8:
            unit_choice = U.ZEALOT

        for gw in self.structures(U.GATEWAY).ready.idle:
            if not has_core:
                if self.can_afford(U.ZEALOT):
                    gw.train(U.ZEALOT)
            elif self.can_afford(unit_choice):
                gw.train(unit_choice)

        # 折跃门：直接在野外水晶塔处折跃，不用走回来
        if self._has_warp_gate():
            point = self._warp_point()
            if point is not None:
                for wg in self.structures(U.WARPGATE).ready.idle:
                    if self.can_afford(unit_choice):
                        cmd = wg.warp_in(unit_choice, point)
                        if cmd:
                            self.do(cmd)
                        break

    # ---------------- 宏操作 ----------------

    async def _macro(self, iteration):
        hq = self.townhalls.first
        bases = self.townhalls.amount

        target_workers = min(70, bases * 22)
        if self.workers.amount < target_workers:
            for th in self.townhalls.ready.idle:
                if self.can_afford(U.PROBE):
                    th.train(U.PROBE)

        if self.supply_left < 4 and self.can_afford(U.PYLON):
            await self._build_spaced(U.PYLON, self._build_spot(hq, 5), gap=1, max_distance=7)

        if self.gas_buildings.amount < 2 * bases and self.workers.amount >= 14 * bases + 4:
            if self.can_afford(U.ASSIMILATOR):
                for geyser in self.vespene_geyser:
                    if self.gas_buildings.filter(lambda b: b.distance_to(geyser) < 3).amount == 0:
                        if geyser.distance_to(hq) < 20:
                            await self._build_once(U.ASSIMILATOR, geyser, gap=8)
                            break
        self._manage_gas()
        self._balance_workers()
        self._scout(iteration)

        gates = self.structures(U.GATEWAY).amount + self.structures(U.WARPGATE).amount
        want_gates = 3 if bases <= 1 else 6
        if gates < want_gates and self.minerals > 220 and self.can_afford(U.GATEWAY):
            await self._build_spaced(U.GATEWAY, self._build_spot(hq, 7), gap=5)

        if self.structures(U.GATEWAY).ready and self.structures(U.CYBERNETICSCORE).amount < 1:
            await self._build_spaced(U.CYBERNETICSCORE, self._power_point(), gap=6)
        if self.structures(U.CYBERNETICSCORE).ready:
            if self.structures(U.TWILIGHTCOUNCIL).amount < 1 and self.minerals > 180:
                await self._build_spaced(U.TWILIGHTCOUNCIL, self._power_point(), gap=8)
            if self.structures(U.FORGE).amount < 1 and self.time > 170 and self.minerals > 180:
                await self._build_spaced(U.FORGE, self._build_spot(hq, 7), gap=8)
            if self.structures(U.ROBOTICSFACILITY).amount < 1 and bases >= 2 and self.minerals > 250:
                await self._build_spaced(U.ROBOTICSFACILITY, self._power_point(), gap=10)

        # 折跃门研究（神族核心科技）
        if self.structures(U.CYBERNETICSCORE).ready and not self.already_pending_upgrade(UP.WARPGATERESEARCH):
            self.research(UP.WARPGATERESEARCH)
        if self.structures(U.TWILIGHTCOUNCIL).ready and not self.already_pending_upgrade(UP.CHARGE):
            self.research(UP.CHARGE)
        if self.structures(U.FORGE).ready:
            for upgrade in (UP.PROTOSSGROUNDWEAPONSLEVEL1, UP.PROTOSSGROUNDARMORSLEVEL1):
                if not self.already_pending_upgrade(upgrade):
                    self.research(upgrade)
                    break

        if bases == 1 and self.time > 240 and self.supply_used > 30 and self.can_afford(U.NEXUS):
            await self.expand_now()
        elif bases == 2 and self.time > 480 and self.supply_used > 60 and self.can_afford(U.NEXUS):
            await self.expand_now()

        reserve = 0
        if bases < 2 and self.time > 240:
            reserve = 400
        elif (self.structures(U.CYBERNETICSCORE).ready.exists
              and not self.already_pending_upgrade(UP.WARPGATERESEARCH)):
            reserve = 150
        if self.minerals - reserve >= 100:
            await self._train_army()

    # ---------------- 微操 ----------------

    async def _micro(self, iteration):
        army = self.units.of_type(ARMY_TYPES)
        if not army:
            return
        if self.rally is None:
            self.rally = self.townhalls.first.position.towards(self.game_info.map_center, 6)

        if self.phase == self.PHASE_DEFEND and self.threat_base is not None:
            spot = self.threat_base.position
            for unit in army:
                nearby = self.enemy_units.filter(lambda e: e.distance_to(unit) < 10)
                if nearby:
                    unit.attack(nearby.closest_to(unit))
                elif unit.distance_to(spot) > 8:
                    unit.move(spot)
            return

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

    async def on_start(self):
        await self.chat_send("SmartV4：折跃 + 探路，镜头还给你。")

    async def on_step(self, iteration):
        if not self.townhalls:
            return
        self._update_defense(iteration)
        self._update_composition()
        await self._macro(iteration)
        await self._micro(iteration)
        if CAMERA_FOLLOW and iteration % 3 == 0:
            army = self.units.of_type(ARMY_TYPES)
            if army:
                await self.client.move_camera(army.center)
        if iteration % 200 == 0:
            print(
                f"[V4] t={int(self.time // 60)}:{int(self.time % 60):02d} "
                f"矿={self.minerals} 气={self.vespene} 人口={self.supply_used}/{self.supply_cap} "
                f"农民={self.workers.amount} 基地={self.townhalls.amount} "
                f"兵营={self.structures(U.GATEWAY).amount}+折跃门{self.structures(U.WARPGATE).amount} "
                f"气矿={self.gas_buildings.amount} 兵={self.army_count} 阶段={self.phase} "
                f"组合={self.compo} 升级={self.state.upgrades}",
                flush=True,
            )


def main():
    map_name = sys.argv[1] if len(sys.argv) > 1 else "AcropolisLE"
    difficulty = getattr(Difficulty, sys.argv[2]) if len(sys.argv) > 2 else Difficulty.Medium
    replay = sys.argv[3] if len(sys.argv) > 3 else "v4.SC2Replay"
    realtime = len(sys.argv) > 4 and sys.argv[4].lower() in ("true", "1", "yes")
    print(f"[main] {map_name} vs {difficulty} 实时={realtime} 镜头跟随={CAMERA_FOLLOW}", flush=True)
    try:
        result = run_game(
            maps.get(map_name),
            [Bot(Race.Protoss, SmartV4(), name="LeadBot"), Computer(Race.Zerg, difficulty)],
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
