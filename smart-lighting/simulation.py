from dataclasses import dataclass
from math import pi, sin
from random import Random

from controller import Sensors, Settings, decide_light

STEP_MINUTES = 5
SEED = 22


@dataclass(frozen=True)
class RoomSpec:
    name: str
    windows: float
    power_w: int
    lamp_lux: int
    capacity: int
    corridor: bool = False


ROOMS = (
    RoomSpec("Аудитория 101", .87, 320, 360, 26),
    RoomSpec("Аудитория 102", .73, 360, 380, 32),
    RoomSpec("Аудитория 103", .64, 280, 350, 24),
    RoomSpec("Аудитория 201", .96, 420, 410, 38),
    RoomSpec("Аудитория 202", .80, 360, 380, 30),
    RoomSpec("Аудитория 203", .70, 300, 350, 24),
    RoomSpec("Коридор 1-го этажа", .24, 180, 180, 14, True),
    RoomSpec("Коридор 2-го этажа", .20, 160, 175, 12, True),
)


@dataclass(frozen=True)
class Scenario:
    title: str
    weather: str
    start_minute: int
    transmission: float
    occupancy: str = "classes"


SCENARIOS = {
    "sunny": Scenario("Солнечный учебный день", "Ясно", 8 * 60, .96),
    "cloudy": Scenario("Пасмурная погода", "Пасмурно", 8 * 60, .38),
    "empty": Scenario("Пустой университет", "Пасмурно", 8 * 60, .38, "empty"),
    "evening": Scenario("Вечерние занятия", "Ясно", 17 * 60, .90),
    "changing": Scenario("Изменение количества людей", "Переменная облачность", 9 * 60, .53, "waves"),
    "comparison": Scenario("Сравнение автоматического и ручного управления", "Ясно", 8 * 60, .96),
}


@dataclass
class Room:
    spec: RoomSpec
    on: bool = False
    energy_kwh: float = 0.0
    last_switch: int = -1440
    people: int = 0
    daylight: int = 0

    def read_sensors(self) -> Sensors:
        return Sensors(self.people, self.daylight, self.daylight + self.spec.lamp_lux * self.on)


def clock_text(minute: int) -> str:
    day, within_day = divmod(minute, 1440)
    hour, minute = divmod(within_day, 60)
    return f"{hour:02d}:{minute:02d}" + (f" (+{day} дн.)" if day else "")


class LightingSimulation:
    def __init__(self, scenario_key: str = "sunny", seed: int = SEED):
        self.scenario = SCENARIOS[scenario_key]
        self.random = Random(seed)
        self.rooms = [Room(spec) for spec in ROOMS]
        self.elapsed = 0
        self.switches = 0
        self.history = []
        self.events = []
        self._sample_environment()
        self._record()

    @property
    def clock(self) -> str:
        return clock_text(self.scenario.start_minute + self.elapsed)

    def _sample_environment(self):
        minute = (self.scenario.start_minute + self.elapsed) % 1440
        sun = sin(pi * (minute - 6 * 60) / (13 * 60)) if 360 < minute < 1140 else 0
        transmission = self.scenario.transmission
        if self.scenario.occupancy == "waves":
            transmission += .18 * sin(self.elapsed / 16)
        for index, room in enumerate(self.rooms):
            room.daylight = max(0, round(860 * sun * transmission * room.spec.windows
                                         * self.random.uniform(.96, 1.04)))
            variation = self.random.uniform(.58, .98)
            phase = (self.elapsed + (index % 3) * 15) % 90
            if self.scenario.occupancy == "empty" or not 7 * 60 <= minute < 21 * 60:
                fraction = 0
            elif self.scenario.occupancy == "waves":
                fraction = 0 if phase < 20 else variation * (1 if phase < 55 else .42)
            elif room.spec.corridor:
                fraction = variation * (1 if self.elapsed % 90 < 15 else .28)
            else:
                fraction = variation if phase < 70 else 0
            room.people = round(room.spec.capacity * fraction)

    def _set_lamp(self, room: Room, on: bool, reason: str):
        if room.on == on:
            return
        room.on = on
        room.last_switch = self.elapsed
        self.switches += 1
        self.events.append({"Время": self.clock, "Помещение": room.spec.name,
                            "Действие": "Включено" if on else "Выключено", "Причина": reason})

    def set_manual(self, room_index: int, on: bool):
        self._set_lamp(self.rooms[room_index], on, "Ручная команда")
        self._record(replace=True)

    def step(self, *, automatic: bool = True, settings: Settings = Settings()):
        if automatic:
            for room in self.rooms:
                target = settings.corridor_target if room.spec.corridor else settings.classroom_target
                on, reason = decide_light(
                    room.read_sensors(), is_on=room.on, minutes_since_switch=self.elapsed - room.last_switch,
                    target=target, hysteresis=settings.hysteresis, hold_minutes=settings.hold_minutes,
                )
                self._set_lamp(room, on, reason)
        for room in self.rooms:
            if room.on:
                room.energy_kwh += room.spec.power_w / 1000 * STEP_MINUTES / 60
        self.elapsed += STEP_MINUTES
        self._sample_environment()
        self._record()

    def snapshot(self) -> dict:
        sensors = [room.read_sensors() for room in self.rooms]
        energy = sum(room.energy_kwh for room in self.rooms)
        reference = sum(room.spec.power_w for room in self.rooms) / 1000 * self.elapsed / 60
        return {
            "Минута": self.elapsed, "Время": self.clock,
            "Людей": sum(reading.people for reading in sensors),
            "Светильников включено": sum(room.on for room in self.rooms),
            "Дневной свет, лк": round(sum(s.daylight for s in sensors) / len(sensors), 2),
            "Общий свет, лк": round(sum(s.total_lux for s in sensors) / len(sensors), 2),
            "Мощность, кВт": sum(room.spec.power_w for room in self.rooms if room.on) / 1000,
            "Энергия, кВт·ч": round(energy, 9), "Базовая энергия, кВт·ч": round(reference, 9),
            "Экономия, кВт·ч": round(reference - energy, 9),
            "Экономия, %": round((reference - energy) / reference * 100, 2) if reference else 0.0,
            "Переключений": self.switches,
        }

    def _record(self, *, replace: bool = False):
        row = self.snapshot()
        if replace:
            self.history[-1] = row
        else:
            self.history.append(row)
