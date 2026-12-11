from dataclasses import dataclass


@dataclass(frozen=True)
class Sensors:
    occupied: tuple[bool, ...]
    at_entry: bool
    at_exit: bool


@dataclass(frozen=True)
class Commands:
    entry_slot: int | None
    allow_exit: bool


def decide_gates(sensors: Sensors, *, entry_allowed: bool = True, exit_allowed: bool = True) -> Commands:
    slot = next((index for index, occupied in enumerate(sensors.occupied) if not occupied), None)
    return Commands(slot if sensors.at_entry and entry_allowed else None, sensors.at_exit and exit_allowed)
