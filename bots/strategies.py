"""LeadBot 战术库：一局一个战术，覆盖人/虫/神三族。

每个类都是一个独立 bot。共同约定：
- 单基地开局
- on_step 里先补人口、补农民，再执行本族战术
- 攒够部队就 A 向敌方出生点
- 相机跟随（加速跑时无感，实时观战时有用）
"""
from sc2.bot_ai import BotAI
from sc2.ids.unit_typeid import UnitTypeId as U


class Base(BotAI):
    """公共逻辑：镜头、进攻、日志。"""

    ARMY_TYPE = None
    ATTACK_AT = 12

    async def _build_once(self, building, near, gap=8, max_distance=20, placement_step=2):
        """带冷却的建造入口。

        build() 下单成功到建筑出现在 structures 里有一段空窗，
        直接判断 structures 数量会导致同一种建筑被重复下单（曾经造出 4 座蟑螂巢、2 座瓦斯厂）。
        """
        times = getattr(self, "_build_times", None)
        if times is None:
            times = {}
            self._build_times = times
        key = str(building)
        now = self.time
        if now - times.get(key, -999) < gap:
            return False
        if not self.can_afford(building):
            return False
        times[key] = now
        return await self.build(building, near=near, max_distance=max_distance, placement_step=placement_step)

    async def _camera(self):
        army = self.units(self.ARMY_TYPE) if self.ARMY_TYPE else self.units()
        if army:
            enemy = self.enemy_start_locations[0]
            lead = min(army, key=lambda u: u.distance_to(enemy))
            await self.client.move_camera(lead)
        elif self.townhalls:
            await self.client.move_camera(self.townhalls.first)

    async def _attack(self):
        if self.ARMY_TYPE is None or not self.enemy_start_locations:
            return
        army = self.units(self.ARMY_TYPE)
        if army.amount >= self.ATTACK_AT:
            target = self.enemy_start_locations[0]
            for unit in army.idle:
                unit.attack(target)

    def _manage_gas(self, per_geyser=2):
        """从采矿的农民里抽人进瓦斯厂。

        注意不能用 self.workers.idle —— 开局农民一直都在采矿，
        idle 永远是空的，这会导致气矿永远没人、依赖气体的兵种造不出来。
        """
        for gas in self.gas_buildings.ready:
            need = per_geyser - gas.assigned_harvesters
            if need <= 0:
                continue
            for worker in self.workers.filter(lambda w: w.is_gathering):
                if need <= 0:
                    break
                worker.gather(gas)
                need -= 1

    def _can_order_gas(self):
        """防止在建筑出现前重复下单，导致造出两个气矿。"""
        now = self.time
        last = getattr(self, "_gas_order_time", -99)
        if now - last < 8:
            return False
        self._gas_order_time = now
        return True

    def _log(self, iteration, tag):
        if iteration % 200 == 0:
            print(
                f"[{tag}] t={int(self.time // 60)}:{int(self.time % 60):02d} "
                f"矿={self.minerals} 气={self.vespene} "
                f"人口={self.supply_used}/{self.supply_cap} "
                f"农民={self.workers.amount} 兵={self.army_count}",
                flush=True,
            )


class TerranBase(Base):
    NEED_GAS = False

    async def _terran_econ(self):
        cc = self.townhalls.first
        if self.supply_left < 3 and self.structures(U.SUPPLYDEPOT).amount < 10:
            if self.can_afford(U.SUPPLYDEPOT):
                await self._build_once(U.SUPPLYDEPOT, near=cc.position.towards(self.game_info.map_center, 6))
        if self.workers.amount < 22 and cc.is_idle and self.can_afford(U.SCV):
            cc.train(U.SCV)
        if self.NEED_GAS and not self.gas_buildings and self.can_afford(U.REFINERY) and self._can_order_gas():
            await self._build_once(U.REFINERY, near=self.vespene_geyser.closest_to(cc))
        self._manage_gas()
        return cc


class BioPush(TerranBase):
    """经典陆战队 3 兵营一波。"""

    ARMY_TYPE = U.MARINE
    ATTACK_AT = 12

    async def on_step(self, iteration):
        if not self.townhalls:
            return
        cc = await self._terran_econ()
        if iteration % 3 == 0:
            await self._camera()
        raxes = self.structures(U.BARRACKS)
        want = 3 if self.minerals > 400 else 2
        if raxes.amount < want and self.can_afford(U.BARRACKS):
            await self._build_once(U.BARRACKS, near=cc.position.towards(self.game_info.map_center, 8))
        for rax in raxes.ready.idle:
            if self.can_afford(U.MARINE):
                rax.train(U.MARINE)
        await self._attack()
        self._log(iteration, "BioPush")


class BunkerTurtle(TerranBase):
    """堵口设防：先补堡壘和兵，兵力足够再反推。"""

    ARMY_TYPE = U.MARINE
    ATTACK_AT = 22

    async def on_step(self, iteration):
        if not self.townhalls:
            return
        cc = await self._terran_econ()
        if iteration % 3 == 0:
            await self._camera()
        # 主基地坡道口堆地堡
        if self.structures(U.BUNKER).amount < 3 and self.minerals > 200 and self.can_afford(U.BUNKER):
            spot = self.main_base_ramp.top_center
            await self._build_once(U.BUNKER, near=spot)
        raxes = self.structures(U.BARRACKS)
        if raxes.amount < 3 and self.can_afford(U.BARRACKS):
            await self._build_once(U.BARRACKS, near=cc.position.towards(self.game_info.map_center, 8))
        for rax in raxes.ready.idle:
            if self.can_afford(U.MARINE):
                rax.train(U.MARINE)
        # 地堡里的兵填满
        try:
            for bunker in self.structures(U.BUNKER).ready:
                if bunker.cargo_used < 4:
                    for m in self.units(U.MARINE).idle:
                        m.smart(bunker)
                        break
        except Exception:
            pass
        await self._attack()
        self._log(iteration, "Bunker")


class ProxyRax(TerranBase):
    """前置兵营：把兵营直接拍在对面半场，枪兵贴脸。"""

    ARMY_TYPE = U.MARINE
    ATTACK_AT = 6

    async def on_step(self, iteration):
        if not self.townhalls:
            return
        cc = await self._terran_econ()
        if iteration % 3 == 0:
            await self._camera()
        raxes = self.structures(U.BARRACKS)
        if raxes.amount < 1 and self.can_afford(U.BARRACKS):
            # 建在对方主基地与地图中心之间
            enemy = self.enemy_start_locations[0]
            spot = enemy.towards(self.game_info.map_center, 12)
            await self._build_once(U.BARRACKS, near=spot)
        elif raxes.amount < 2 and self.can_afford(U.BARRACKS):
            await self._build_once(U.BARRACKS, near=raxes.first)
        for rax in raxes.ready.idle:
            if self.can_afford(U.MARINE):
                rax.train(U.MARINE)
        await self._attack()
        self._log(iteration, "ProxyRax")


class MedivacBio(TerranBase):
    """医疗运输机 + 陆战队：兵营 → 工厂 → 星港，带治疗的一波。"""

    NEED_GAS = True

    ARMY_TYPE = U.MARINE
    ATTACK_AT = 16

    async def on_step(self, iteration):
        if not self.townhalls:
            return
        cc = await self._terran_econ()
        if iteration % 3 == 0:
            await self._camera()
        raxes = self.structures(U.BARRACKS)
        if raxes.amount < 2 and self.can_afford(U.BARRACKS):
            await self._build_once(U.BARRACKS, near=cc.position.towards(self.game_info.map_center, 8))
        if raxes.amount >= 1 and self.structures(U.FACTORY).amount < 1 and self.can_afford(U.FACTORY):
            await self._build_once(U.FACTORY, near=cc.position.towards(self.game_info.map_center, 10))
        if self.structures(U.FACTORY).amount >= 1 and self.structures(U.STARPORT).amount < 1 and self.can_afford(U.STARPORT):
            await self._build_once(U.STARPORT, near=cc.position.towards(self.game_info.map_center, 12))
        for rax in raxes.ready.idle:
            if self.can_afford(U.MARINE):
                rax.train(U.MARINE)
        for sp in self.structures(U.STARPORT).ready.idle:
            if self.can_afford(U.MEDIVAC):
                sp.train(U.MEDIVAC)
        await self._attack()
        self._log(iteration, "Medivac")


class ZergBase(Base):
    """虫族基础：注意建筑必须造在菌毯上，所以要贴近主基地放。"""

    async def _zerg_econ(self, drone_cap=18):
        hq = self.townhalls.first
        # 虫族人口靠王虫
        if self.supply_left < 3 and self.can_afford(U.OVERLORD):
            self.train(U.OVERLORD)
        if self.workers.amount < drone_cap and self.can_afford(U.DRONE):
            self.train(U.DRONE)
        pool = self.structures(U.SPAWNINGPOOL)
        # 关键：near 用主基地本身（菌毯中心），max_distance 压到 7，步长 1
        if pool.amount < 1 and self.can_afford(U.SPAWNINGPOOL):
            await self._build_once(U.SPAWNINGPOOL, near=hq, max_distance=7, placement_step=1)
        return pool


class LingRush(ZergBase):
    """12D 提速狗：最早的小狗压制。"""

    ARMY_TYPE = U.ZERGLING
    ATTACK_AT = 12

    async def on_step(self, iteration):
        if not self.townhalls:
            return
        pool = await self._zerg_econ(drone_cap=14)
        if iteration % 3 == 0:
            await self._camera()
        if pool.ready and self.can_afford(U.ZERGLING):
            self.train(U.ZERGLING)
        await self._attack()
        self._log(iteration, "LingRush")


class RoachRush(ZergBase):
    """蟑螂一波：池子 → 瓦斯 → 蟑螂巢 → 蟑螂，血量厚能硬推。"""

    ARMY_TYPE = U.ROACH
    ATTACK_AT = 6

    async def on_step(self, iteration):
        if not self.townhalls:
            return
        pool = await self._zerg_econ(drone_cap=16)
        if iteration % 3 == 0:
            await self._camera()
        hq = self.townhalls.first
        # 只造一个瓦斯厂，别重复下单
        if not self.gas_buildings and self.can_afford(U.EXTRACTOR) and self._can_order_gas():
            await self._build_once(U.EXTRACTOR, near=self.vespene_geyser.closest_to(hq))
        self._manage_gas()
        if pool.ready and self.structures(U.ROACHWARREN).amount < 1 and self.can_afford(U.ROACHWARREN):
            await self._build_once(U.ROACHWARREN, near=hq, max_distance=7, placement_step=1)
        if self.structures(U.ROACHWARREN).ready and self.can_afford(U.ROACH):
            self.train(U.ROACH)
        await self._attack()
        self._log(iteration, "Roach")


class ProtossBase(Base):
    """神族基础：建筑必须在能量场里，所以统一贴着水晶塔放。"""

    NEED_GAS = False

    async def _protoss_econ(self, probe_cap=20):
        hq = self.townhalls.first
        if self.supply_left < 3 and self.supply_cap < 100 and self.can_afford(U.PYLON):
            await self._build_once(U.PYLON, near=hq, max_distance=8, placement_step=1)
        if self.workers.amount < probe_cap and hq.is_idle and self.can_afford(U.PROBE):
            hq.train(U.PROBE)
        if self.NEED_GAS and not self.gas_buildings and self.can_afford(U.ASSIMILATOR) and self._can_order_gas():
            await self._build_once(U.ASSIMILATOR, near=self.vespene_geyser.closest_to(hq))
        self._manage_gas()

    def _power_point(self):
        """已被水晶塔覆盖的参考点：有塔就贴着塔放，没塔就贴着基地放。"""
        hq = self.townhalls.first
        pylons = self.structures(U.PYLON).ready
        if pylons:
            return pylons.first.position.towards(self.game_info.map_center, 2)
        return hq.position.towards(self.game_info.map_center, 3)

    async def _build_powered(self, building, max_distance=6):
        if self.can_afford(building):
            await self._build_once(building, near=self._power_point(), max_distance=max_distance, placement_step=1)


class ZealotPush(ProtossBase):
    """4BG 叉子一波。"""

    ARMY_TYPE = U.ZEALOT
    ATTACK_AT = 8

    async def on_step(self, iteration):
        if not self.townhalls:
            return
        await self._protoss_econ()
        if iteration % 3 == 0:
            await self._camera()
        if self.structures(U.GATEWAY).amount < 3:
            await self._build_powered(U.GATEWAY)
        for gw in self.structures(U.GATEWAY).ready.idle:
            if self.can_afford(U.ZEALOT):
                gw.train(U.ZEALOT)
        await self._attack()
        self._log(iteration, "Zealot")


class VoidRayRush(ProtossBase):
    """虚空辉光舰速推：兵营 → 控制核 → 星门。"""

    NEED_GAS = True

    ARMY_TYPE = U.VOIDRAY
    ATTACK_AT = 3

    async def on_step(self, iteration):
        if not self.townhalls:
            return
        await self._protoss_econ()
        if iteration % 3 == 0:
            await self._camera()
        hq = self.townhalls.first
        if self.structures(U.GATEWAY).amount < 1:
            await self._build_powered(U.GATEWAY)
        if self.structures(U.GATEWAY).ready and self.structures(U.CYBERNETICSCORE).amount < 1:
            await self._build_powered(U.CYBERNETICSCORE)
        if self.structures(U.CYBERNETICSCORE).ready and self.structures(U.STARGATE).amount < 1:
            await self._build_powered(U.STARGATE)
        for sg in self.structures(U.STARGATE).ready.idle:
            if self.can_afford(U.VOIDRAY):
                sg.train(U.VOIDRAY)
        await self._attack()
        self._log(iteration, "VoidRay")


class StalkerPush(ProtossBase):
    """追猎者一波：控制核 + 双兵营，拉扯力强。"""

    NEED_GAS = True

    ARMY_TYPE = U.STALKER
    ATTACK_AT = 7

    async def on_step(self, iteration):
        if not self.townhalls:
            return
        await self._protoss_econ()
        if iteration % 3 == 0:
            await self._camera()
        hq = self.townhalls.first
        if self.structures(U.GATEWAY).amount < 2:
            await self._build_powered(U.GATEWAY)
        if self.structures(U.GATEWAY).ready and self.structures(U.CYBERNETICSCORE).amount < 1:
            await self._build_powered(U.CYBERNETICSCORE)
        for gw in self.structures(U.GATEWAY).ready.idle:
            if self.can_afford(U.STALKER):
                gw.train(U.STALKER)
        await self._attack()
        self._log(iteration, "Stalker")


# 战术注册表：runner 按名字取
STRATEGIES = {
    "bio": (BioPush, "人类·陆战队三兵营"),
    "bunker": (BunkerTurtle, "人类·地堡堵口反推"),
    "proxy": (ProxyRax, "人类·前置兵营贴脸"),
    "medivac": (MedivacBio, "人类·医疗运输机生化"),
    "ling": (LingRush, "虫族·12D 提速狗"),
    "roach": (RoachRush, "虫族·蟑螂一波"),
    "zealot": (ZealotPush, "神族·4BG 叉子"),
    "voidray": (VoidRayRush, "神族·虚空辉光舰"),
    "stalker": (StalkerPush, "神族·追猎者拉扯"),
}
