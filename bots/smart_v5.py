"""SmartV5：修折跃生产、侦察不送死、科技不停、使徒骚扰。

对应上一轮的批评：
1. 侦察不再送人头：探机发现敌人立即撤回，回到安全位置待机；死了要等冷却才补派
2. 折跃生产修复：折跃门与普通兵营两条产线并行，任何一条失败都不至于停产
3. 科技不停：兵器/护甲/护盾按 1→2→3 级连续研究，中期补第二座熔炉
4. 骚扰：出使徒，成对派去对方矿区点农民，掉血就撤
5. 战术切换：以敌人组成 + 我方兵力动态决定 harassment / push / defend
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

ARMY_TYPES = {U.ZEALOT, U.STALKER, U.SENTRY, U.IMMORTAL, U.ADEPT}
WORKER_TYPES = {U.DRONE, U.SCV, U.PROBE}
CAMERA_FOLLOW = False

GROUND_UPGRADES = (
    UP.PROTOSSGROUNDWEAPONSLEVEL1,
    UP.PROTOSSGROUNDARMORSLEVEL1,
    UP.PROTOSSGROUNDWEAPONSLEVEL2,
    UP.PROTOSSGROUNDARMORSLEVEL2,
    UP.PROTOSSGROUNDWEAPONSLEVEL3,
    UP.PROTOSSGROUNDARMORSLEVEL3,
)
SHIELD_UPGRADES = (
    UP.PROTOSSSHIELDSLEVEL1,
    UP.PROTOSSSHIELDSLEVEL2,
    UP.PROTOSSSHIELDSLEVEL3,
)


class SmartV5(BotAI):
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
        self.scout_death_time = -999.0

    # ---------------- 建造 ----------------

    async def _build_once(self, building, near, gap=6, max_distance=10, placement_step=2):
        now = self.time
        if now - self._build_times.get(building, -999) < gap:
            return False
        if not self.can_afford(building):
            return False
        self._build_times[building] = now
        return await self.build(building, near=near, max_distance=max_distance, placement_step=placement_step)

    async def _build_spaced(self, building, near, gap=6, max_distance=10):
        now = self.time
        if now - self._build_times.get(building, -999) < gap:
            return False
        if not self.can_afford(building):
            return False
        hq = self.townhalls.first
        candidates = [near, self._build_spot(hq, 4), self._build_spot(hq, 6),
                      self._build_spot(hq, 7), hq.position.towards(self.game_info.map_center, 4)]
        for point in candidates:
            pos = await self.find_placement(building, point, max_distance=max_distance, placement_step=1)
            if pos is None:
                continue
            if self.structures.filter(lambda s: s.distance_to(pos) < 3.2).amount > 0:
                continue
            if self.units.filter(lambda u: u.distance_to(pos) < 2).amount > 0:
                continue
            self._build_times[building] = now
            return await self.build(building, near=pos, max_distance=0)
        return await self._build_once(building, near, gap=gap, max_distance=max_distance)

    def _mineral_side(self, base):
        mins = self.mineral_field.closest_to(base)
        dx = base.position.x - mins.position.x
        dy = base.position.y - mins.position.y
        length = (dx * dx + dy * dy) ** 0.5
        return Point2((dx / length, dy / length)) if length > 0.1 else Point2((1, 0))

    def _build_spot(self, base, distance=5.0):
        v = self._mineral_side(base)
        return Point2((base.position.x + v.x * distance, base.position.y + v.y * distance))

    def _power_point(self):
        hq = self.townhalls.first
        pylons = self.structures(U.PYLON).ready
        return pylons.first.position if pylons else self._build_spot(hq, 6)

    # ---------------- 农民 ----------------

    def _balance_workers(self):
        for worker in self.workers.idle:
            gas = self.gas_buildings.ready.filter(lambda g: g.assigned_harvesters < 3)
            worker.gather(gas.closest_to(worker) if gas else self.mineral_field.closest_to(worker))
        for th in self.townhalls.ready:
            if th.assigned_harvesters <= th.ideal_harvesters:
                continue
            others = self.townhalls.ready.filter(
                lambda t: t.tag != th.tag and t.assigned_harvesters < t.ideal_harvesters)
            if not others:
                continue
            dest = others.closest_to(th)
            surplus = th.assigned_harvesters - th.ideal_harvesters
            for worker in self.workers.closest_n_units(th.position, min(surplus, 8)):
                worker.gather(self.mineral_field.closest_to(dest))

    def _manage_gas(self, per_geyser=3):
        for gas in self.gas_buildings.ready:
            need = per_geyser - gas.assigned_harvesters
            for worker in self.workers.filter(lambda w: w.is_gathering):
                if need <= 0:
                    break
                worker.gather(gas)
                need -= 1

    # ---------------- 侦察（不送死） ----------------

    def _scout(self, iteration):
        if iteration % 25 != 0:
            return
        enemy_start = self.enemy_start_locations[0]
        watch_point = enemy_start.towards(self.game_info.map_center, 14)

        probe = self.units.find_by_tag(self.scout_tag) if self.scout_tag else None
        if probe is None:
            if self.scout_tag is not None:          # 上一个探机没了
                self.scout_death_time = self.time
                self.scout_tag = None
            if self.time - self.scout_death_time > 45 and self.workers.amount > 14 and self.workers:
                probe = self.workers.random
                self.scout_tag = probe.tag
                probe.move(watch_point)
            return

        # 危险就撤，不硬碰
        danger = self.enemy_units.filter(lambda e: e.distance_to(probe) < 9)
        if danger:
            home = self.townhalls.first.position
            probe.move(home)
            if probe.distance_to(home) < 6:
                self.scout_tag = None                # 安全回家，下次再派
            return

        if probe.distance_to(watch_point) > 5:
            probe.move(watch_point)

    # ---------------- 防守与战术 ----------------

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
        else:
            self.compo = "adept"

    # ---------------- 生产（兵营 + 折跃门并行） ----------------

    def _pick_unit(self):
        has_core = self.structures(U.CYBERNETICSCORE).ready.exists
        if not has_core:
            return U.ZEALOT
        if self.units(U.SENTRY).amount < 2 and self.vespene > 80:
            return U.SENTRY
        if self.compo == "immortal" and self.units(U.ZEALOT).amount < 10:
            return U.ZEALOT
        if self.compo == "stalker":
            return U.STALKER
        if self.compo == "zealot":
            return U.ZEALOT
        return U.ADEPT if self.can_afford(U.ADEPT) else U.ZEALOT

    async def _produce(self):
        unit = self._pick_unit()

        # 常规兵营产线
        for gw in self.structures(U.GATEWAY).ready.idle:
            if self.can_afford(unit):
                gw.train(unit)

        # 机器人
        for robo in self.structures(U.ROBOTICSFACILITY).ready.idle:
            if self.compo == "immortal" and self.can_afford(U.IMMORTAL):
                robo.train(U.IMMORTAL)
            elif self.can_afford(U.OBSERVER):
                robo.train(U.OBSERVER)

        # 折跃门产线：折跃点必须在水晶塔能量场内的空地，取塔外侧 2 格
        wgs = self.structures(U.WARPGATE).ready.idle
        if wgs:
            pylons = self.structures(U.PYLON).ready
            if pylons:
                enemy = self.enemy_start_locations[0]
                pylon = min(pylons, key=lambda p: p.distance_to(enemy))
                pos = pylon.position.towards(enemy, 2)
                for wg in wgs:
                    if self.can_afford(unit):
                        cmd = wg.warp_in(unit, pos)
                        if cmd:
                            self.do(cmd)
                        break

    # ---------------- 升级（不停） ----------------

    def _keep_upgrading(self):
        if self.structures(U.TWILIGHTCOUNCIL).ready:
            for upgrade in (UP.CHARGE, UP.PROTOSSGROUNDWEAPONSLEVEL1):
                if not self.already_pending_upgrade(upgrade):
                    if self.research(upgrade):
                        return
        forges = self.structures(U.FORGE).ready
        if forges:
            for upgrade in GROUND_UPGRADES + SHIELD_UPGRADES:
                if not self.already_pending_upgrade(upgrade):
                    if self.research(upgrade):
                        return
        # 折跃门科技
        if self.structures(U.CYBERNETICSCORE).ready and not self.already_pending_upgrade(UP.WARPGATERESEARCH):
            self.research(UP.WARPGATERESEARCH)

    # ---------------- 骚扰 ----------------

    async def _harass(self, iteration):
        adepts = self.units(U.ADEPT)
        if adepts.amount < 2:
            return
        enemy = self.enemy_start_locations[0]
        target_area = enemy.towards(self.game_info.map_center, 14)

        for adept in adepts:
            # 受伤过半就撤
            if adept.health_percentage < 0.5:
                adept.move(self.townhalls.first.position)
                continue
            workers = self.enemy_units.of_type(WORKER_TYPES)
            if workers:
                near = workers.filter(lambda w: w.distance_to(adept) < 12)
                if near:
                    adept.attack(near.closest_to(adept))
                    continue
            if adept.distance_to(target_area) > 10:
                adept.move(target_area)

    # ---------------- 宏操作 ----------------

    async def _macro(self, iteration):
        hq = self.townhalls.first
        bases = self.townhalls.amount

        if self.workers.amount < min(70, bases * 22):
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

        # 兵营：研究完折跃门后旧兵营会全部转化，必须补建普通兵营保底产能
        gates = self.structures(U.GATEWAY).amount
        wgs = self.structures(U.WARPGATE).amount
        want_gates = 2 if wgs > 0 else (3 if bases <= 1 else 6)
        if self.minerals > 900:          # 存款太多说明产能不足，继续补兵营
            want_gates += 2
        if gates < want_gates and self.minerals > 220 and self.can_afford(U.GATEWAY):
            await self._build_spaced(U.GATEWAY, self._build_spot(hq, 7), gap=5)

        if self.structures(U.GATEWAY).ready and self.structures(U.CYBERNETICSCORE).amount < 1:
            await self._build_spaced(U.CYBERNETICSCORE, self._power_point(), gap=6)
        if self.structures(U.CYBERNETICSCORE).ready:
            if self.structures(U.TWILIGHTCOUNCIL).amount < 1 and self.minerals > 180:
                await self._build_spaced(U.TWILIGHTCOUNCIL, self._power_point(), gap=8)
            if self.structures(U.FORGE).amount < 1 and self.time > 150 and self.minerals > 150:
                await self._build_spaced(U.FORGE, self._build_spot(hq, 7), gap=8)
            if self.structures(U.FORGE).amount < 2 and bases >= 3 and self.minerals > 300:
                await self._build_spaced(U.FORGE, self._build_spot(hq, 8), gap=10)
            if self.structures(U.ROBOTICSFACILITY).amount < 1 and bases >= 2 and self.minerals > 250:
                await self._build_spaced(U.ROBOTICSFACILITY, self._power_point(), gap=10)

        self._keep_upgrading()

        if bases == 1 and self.time > 240 and self.supply_used > 30 and self.can_afford(U.NEXUS):
            await self.expand_now()
        elif bases == 2 and self.time > 480 and self.supply_used > 60 and self.can_afford(U.NEXUS):
            await self.expand_now()

        reserve = 400 if (bases < 2 and self.time > 240) else 0
        if self.minerals - reserve >= 100:
            await self._produce()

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

        await self._harass(iteration)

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
        await self.chat_send("SmartV5：折跃双产线 + 侦察不送死 + 使徒骚扰。")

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
                f"[V5] t={int(self.time // 60)}:{int(self.time % 60):02d} "
                f"矿={self.minerals} 气={self.vespene} 人口={self.supply_used}/{self.supply_cap} "
                f"农民={self.workers.amount} 基地={self.townhalls.amount} "
                f"兵营={self.structures(U.GATEWAY).amount}+折跃{self.structures(U.WARPGATE).amount} "
                f"兵={self.army_count} 阶段={self.phase}组合={self.compo} "
                f"升级数={len(self.state.upgrades)}",
                flush=True,
            )


def main():
    map_name = sys.argv[1] if len(sys.argv) > 1 else "AcropolisLE"
    difficulty = getattr(Difficulty, sys.argv[2]) if len(sys.argv) > 2 else Difficulty.Medium
    replay = sys.argv[3] if len(sys.argv) > 3 else "v5.SC2Replay"
    realtime = len(sys.argv) > 4 and sys.argv[4].lower() in ("true", "1", "yes")
    print(f"[main] {map_name} vs {difficulty} 实时={realtime} 镜头跟随={CAMERA_FOLLOW}", flush=True)
    try:
        result = run_game(
            maps.get(map_name),
            [Bot(Race.Protoss, SmartV5(), name="LeadBot"), Computer(Race.Zerg, difficulty)],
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
