"""SmartProtoss：带分矿、科技、走位的改进型神族 bot。

相比之前的脚本，多了四件事：
1. 分矿（矿物充足就开二、三基地）
2. 科技（控制核 → 暮光议会 → 冲锋；熔炉 +1 攻/防）
3. 产能随经济扩张（兵营 3 → 6，农民不停产，矿不溢出）
4. 微观操作（集结、进攻、撤退、点杀、追猎者后拉）
"""
import sys

from sc2 import maps
from sc2.bot_ai import BotAI
from sc2.data import Difficulty, Race
from sc2.ids.unit_typeid import UnitTypeId as U
from sc2.ids.upgrade_id import UpgradeId as UP
from sc2.main import run_game
from sc2.player import Bot, Computer

ARMY_TYPES = {U.ZEALOT, U.STALKER}


class SmartProtoss(BotAI):
    """神族：分矿 + 冲锋 + 双升级，带集结/撤退/点杀。"""

    PHASE_GATHER, PHASE_ATTACK, PHASE_RETREAT = "gather", "attack", "retreat"

    def __init__(self):
        super().__init__()
        self.phase = self.PHASE_GATHER
        self.rally = None
        self.retreat_until = 0.0
        self._build_times = {}

    # ---------- 建造冷却 ----------
    async def _build_once(self, building, near, gap=6, max_distance=10, placement_step=1):
        now = self.time
        if now - self._build_times.get(building, -999) < gap:
            return False
        if not self.can_afford(building):
            return False
        self._build_times[building] = now
        return await self.build(building, near=near, max_distance=max_distance, placement_step=placement_step)

    # ---------- 探机采气 ----------
    def _manage_gas(self, per_geyser=3):
        for gas in self.gas_buildings.ready:
            need = per_geyser - gas.assigned_harvesters
            if need <= 0:
                continue
            try:
                pool = self.workers.filter(lambda w: w.is_gathering)
            except Exception:
                pool = self.workers
            for worker in pool:
                if need <= 0:
                    break
                worker.gather(gas)
                need -= 1

    def _power_point(self):
        hq = self.townhalls.first
        pylons = self.structures(U.PYLON).ready
        if pylons:
            return pylons.first.position.towards(self.game_info.map_center, 2)
        return hq.position.towards(self.game_info.map_center, 3)

    # ---------- 宏操作 ----------
    async def _macro(self, iteration):
        hq = self.townhalls.first
        bases = self.townhalls.amount

        # 1) 农民不停产（每基地 16 + 若干采气工）
        target_workers = min(64, bases * 16 + 6)
        if self.workers.amount < target_workers:
            for th in self.townhalls.ready.idle:
                if self.can_afford(U.PROBE):
                    th.train(U.PROBE)

        # 2) 水晶塔
        if self.supply_left < 4 and self.can_afford(U.PYLON):
            await self._build_once(U.PYLON, hq, gap=1, max_distance=8)

        # 3) 气矿：每基地一个，采满 3 农
        if self.gas_buildings.amount < min(2, bases * 2) and self.can_afford(U.ASSIMILATOR):
            await self._build_once(U.ASSIMILATOR, self.vespene_geyser.closest_to(hq), gap=10)
        self._manage_gas()

        # 4) 兵营数量随经济扩张
        gates = self.structures(U.GATEWAY).amount
        want_gates = 3 if bases <= 1 else 6
        if gates < want_gates and self.minerals > 200 and self.can_afford(U.GATEWAY):
            await self._build_once(U.GATEWAY, self._power_point(), gap=5)

        # 5) 科技建筑：控制核 → 暮光议会 + 熔炉
        if self.structures(U.GATEWAY).ready and self.structures(U.CYBERNETICSCORE).amount < 1:
            await self._build_once(U.CYBERNETICSCORE, self._power_point(), gap=6)
        if self.structures(U.CYBERNETICSCORE).ready:
            if self.structures(U.TWILIGHTCOUNCIL).amount < 1 and self.minerals > 200:
                await self._build_once(U.TWILIGHTCOUNCIL, self._power_point(), gap=8)
            if self.structures(U.FORGE).amount < 1 and self.minerals > 200 and self.time > 180:
                await self._build_once(U.FORGE, self._power_point(), gap=8)

        # 6) 升级：冲锋 + 地面攻防
        if self.structures(U.TWILIGHTCOUNCIL).ready and not self.already_pending_upgrade(UP.CHARGE):
            self.research(UP.CHARGE)
        if self.structures(U.FORGE).ready:
            for upgrade in (UP.PROTOSSGROUNDWEAPONSLEVEL1, UP.PROTOSSGROUNDARMORSLEVEL1):
                if not self.already_pending_upgrade(upgrade):
                    self.research(upgrade)
                    break

        # 7) 分矿：按时间/人口开，不只依赖矿量（矿被花掉就永远开不出来）
        if bases < 3 and self.can_afford(U.NEXUS) and (
            (iteration > 120 and self.minerals > 300)
            or self.supply_used > 42
            or self.time > 330
        ):
            await self.expand_now()

        # 8) 出兵：为分矿和科技留钱，否则永远攒不够
        #    神族二矿要 400 矿、暮光议会要 150，兵营全开时这两个都攒不出来
        saving_for_expand = bases < 2 and self.time > 165 and self.minerals < 400
        saving_for_tech = (
            self.structures(U.CYBERNETICSCORE).ready
            and self.structures(U.TWILIGHTCOUNCIL).amount < 1
            and self.minerals < 400
        )
        if not (saving_for_expand or saving_for_tech):
            has_core = self.structures(U.CYBERNETICSCORE).ready.exists
            for gw in self.structures(U.GATEWAY).ready.idle:
                if has_core and self.can_afford(U.STALKER):
                    gw.train(U.STALKER)
                elif self.can_afford(U.ZEALOT):
                    gw.train(U.ZEALOT)

    # ---------- 微操作 ----------
    async def _micro(self, iteration):
        army = self.units.of_type(ARMY_TYPES)
        if not army:
            return
        if self.rally is None:
            self.rally = self.townhalls.first.position.towards(self.game_info.map_center, 6)

        # 阶段切换：够兵就推，兵打光就撤
        if self.phase == self.PHASE_GATHER and army.amount >= 14:
            self.phase = self.PHASE_ATTACK
        elif self.phase == self.PHASE_ATTACK and army.amount <= 5:
            self.phase = self.PHASE_RETREAT
            self.retreat_until = self.time + 25
        elif self.phase == self.PHASE_RETREAT and self.time > self.retreat_until:
            self.phase = self.PHASE_GATHER

        enemies = self.enemy_units
        if self.phase == self.PHASE_ATTACK:
            if enemies:
                # 点杀：优先打血最少的目标
                for unit in army.idle:
                    in_range = enemies.filter(lambda e: e.distance_to(unit) < 9)
                    target = min(in_range, key=lambda e: e.health + e.shield) if in_range else enemies.closest_to(unit)
                    unit.attack(target)
                # 追猎者拉扯：近战贴脸就后撤
                for stalker in army.of_type({U.STALKER}).idle:
                    melee_near = enemies.filter(
                        lambda e: e.distance_to(stalker) < 4 and not e.is_flying
                    )
                    if melee_near:
                        stalker.move(stalker.position.towards(self.rally, 5))
            else:
                target = self.enemy_start_locations[0]
                for unit in army.idle:
                    unit.attack(target)
        elif self.phase == self.PHASE_RETREAT:
            for unit in army:
                unit.move(self.rally)
        else:  # 集结
            for unit in army.idle:
                if unit.distance_to(self.rally) > 6:
                    unit.move(self.rally)

    # ---------- 镜头 ----------
    async def _camera(self):
        army = self.units.of_type(ARMY_TYPES)
        if army:
            center = army.center
            await self.client.move_camera(center)
        elif self.townhalls:
            await self.client.move_camera(self.townhalls.first)

    async def on_start(self):
        await self.chat_send("SmartProtoss：分矿 + 冲锋 + 走位，试一局。")

    async def on_step(self, iteration):
        if not self.townhalls:
            return
        await self._macro(iteration)
        await self._micro(iteration)
        if iteration % 3 == 0:
            await self._camera()
        if iteration % 200 == 0:
            print(
                f"[Smart] t={int(self.time // 60)}:{int(self.time % 60):02d} "
                f"矿={self.minerals} 气={self.vespene} 人口={self.supply_used}/{self.supply_cap} "
                f"农民={self.workers.amount} 基地={self.townhalls.amount} 兵={self.army_count} "
                f"阶段={self.phase} 升级={self.state.upgrades}",
                flush=True,
            )


def main():
    map_name = sys.argv[1] if len(sys.argv) > 1 else "AcropolisLE"
    difficulty = getattr(Difficulty, sys.argv[2]) if len(sys.argv) > 2 else Difficulty.Medium
    replay = sys.argv[3] if len(sys.argv) > 3 else "smart_protoss.SC2Replay"
    realtime = len(sys.argv) > 4 and sys.argv[4].lower() in ("true", "1", "yes")

    print(f"[main] {map_name} vs {difficulty} 实时={realtime}", flush=True)
    try:
        result = run_game(
            maps.get(map_name),
            [Bot(Race.Protoss, SmartProtoss(), name="LeadBot"), Computer(Race.Zerg, difficulty)],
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
