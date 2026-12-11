from collections import deque
from dataclasses import dataclass
from random import Random

from controller import Sensors, decide_gates

CAPACITY = 20
SEED = 22


@dataclass(frozen=True)
class Scenario:
    title: str
    initial: int
    flow: float
    stay: tuple[int, int]
    initial_exit: int
    change_at: int = 0
    later_flow: float = 0


SCENARIOS = {
    "normal": Scenario("Нормальная загрузка парковки", 8, .35, (16, 30), 4),
    "rush": Scenario("Час пик", 16, .90, (28, 48), 22),
    "full": Scenario("Полностью заполненная парковка", 20, .80, (25, 40), 45),
    "release": Scenario("Освобождение парковочных мест", 20, 0, (12, 20), 1),
    "queue": Scenario("Формирование и обработка очереди", 20, .88, (12, 22), 12, 22, .06),
    "manual": Scenario("Ручное управление", 5, 0, (100, 100), 100),
}


@dataclass(frozen=True)
class WaitingCar:
    number: int
    arrival: int
    stay: int


@dataclass(frozen=True)
class ParkedCar:
    number: int
    due: int


class ParkingSimulation:
    def __init__(self, scenario_key: str = "normal", seed: int = SEED):
        self.scenario = SCENARIOS[scenario_key]
        self.random = Random(seed)
        self.minute = 0
        self.slots: list[ParkedCar | None] = [None] * CAPACITY
        self.queue: deque[WaitingCar] = deque()
        self.exit_requests: set[int] = set()
        self.entry_open = self.exit_open = False
        self.next_number = self.scenario.initial + 1
        self.waits: list[int] = []
        self.served = 0
        self.peak_queue = 0
        self.history = []
        self.events = []
        for index in range(self.scenario.initial):
            self.slots[index] = ParkedCar(index + 1, self.scenario.initial_exit + index)
        self._record()

    def read_sensors(self) -> Sensors:
        return Sensors(tuple(car is not None for car in self.slots), bool(self.queue), bool(self.exit_requests))

    def _log(self, event: str, detail: str):
        self.events.append({"Минута": self.minute, "Событие": event, "Подробности": detail})

    def arrive(self, stay: int = 20):
        if stay < 1:
            raise ValueError("Стоянка должна занимать хотя бы одну минуту")
        self._enqueue(stay)
        self._record(replace=True)

    def _enqueue(self, stay: int):
        car = WaitingCar(self.next_number, self.minute, stay)
        self.next_number += 1
        self.queue.append(car)
        self._log("К въезду", f"Автомобиль №{car.number}")

    def request_exit(self, index: int):
        if 0 <= index < CAPACITY and (car := self.slots[index]) and index not in self.exit_requests:
            self.exit_requests.add(index)
            self._log("К выезду", f"Автомобиль №{car.number}, место {index + 1:02d}")

    def set_barriers(self, entry: bool, exit_: bool):
        if self.entry_open != entry:
            self._log("Въездной шлагбаум", "Открыт" if entry else "Закрыт")
        if self.exit_open != exit_:
            self._log("Выездной шлагбаум", "Открыт" if exit_ else "Закрыт")
        self.entry_open, self.exit_open = entry, exit_

    def step(self, *, automatic: bool = True, flow: float = 1.0):
        self.minute += 1
        if automatic:
            self.set_barriers(False, False)
        for index, car in enumerate(self.slots):
            if car and car.due <= self.minute:
                self.request_exit(index)
        arrival_rate = self.scenario.flow
        if self.scenario.change_at and self.minute >= self.scenario.change_at:
            arrival_rate = self.scenario.later_flow
        chance = self.random.random()
        stay = self.random.randint(*self.scenario.stay)
        if chance < min(1, arrival_rate * flow):
            self._enqueue(stay)

        commands = decide_gates(self.read_sensors(), exit_allowed=automatic or self.exit_open)
        if commands.allow_exit:
            if automatic:
                self.set_barriers(False, True)
            index = min(self.exit_requests, key=lambda i: (self.slots[i].due, i))
            car = self.slots[index]
            self.slots[index] = None
            self.exit_requests.remove(index)
            self.served += 1
            self._log("Выезд", f"Автомобиль №{car.number}, освобождено место {index + 1:02d}")

        commands = decide_gates(self.read_sensors(), entry_allowed=automatic or self.entry_open)
        index = commands.entry_slot
        if index is not None:
            if automatic:
                self.set_barriers(True, self.exit_open)
            car = self.queue.popleft()
            self.slots[index] = ParkedCar(car.number, self.minute + car.stay)
            self.waits.append(self.minute - car.arrival)
            self._log("Въезд", f"Автомобиль №{car.number}, назначено место {index + 1:02d}")
        elif self.queue and all(self.read_sensors().occupied):
            self._log("Ожидание", "Свободных мест нет")

        self._record()

    def snapshot(self) -> dict:
        occupied = sum(self.read_sensors().occupied)
        return {
            "Минута": self.minute, "Свободно": CAPACITY - occupied, "Занято": occupied,
            "Загрузка, %": 100 * occupied / CAPACITY, "В очереди": len(self.queue),
            "Среднее ожидание, мин": round(sum(self.waits) / len(self.waits), 2) if self.waits else 0.0,
            "Въехало": len(self.waits), "Обслужено": self.served, "Пик очереди": self.peak_queue,
        }

    def _record(self, *, replace: bool = False):
        self.peak_queue = max(self.peak_queue, len(self.queue))
        row = self.snapshot()
        if replace:
            self.history[-1] = row
        else:
            self.history.append(row)
