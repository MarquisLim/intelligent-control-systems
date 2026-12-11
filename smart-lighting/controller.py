from dataclasses import dataclass


@dataclass(frozen=True)
class Sensors:
    people: int
    daylight: int
    total_lux: int


@dataclass(frozen=True)
class Settings:
    classroom_target: int = 350
    corridor_target: int = 150
    hysteresis: int = 35
    hold_minutes: int = 10


def decide_light(
    sensors: Sensors, *, is_on: bool, minutes_since_switch: int,
    target: int, hysteresis: int, hold_minutes: int,
) -> tuple[bool, str]:
    if not sensors.people:
        return False, "Помещение освободилось"
    if minutes_since_switch < hold_minutes:
        return is_on, "Пауза между переключениями"
    if is_on and sensors.daylight >= target + hysteresis:
        return False, "Достаточно дневного света"
    if not is_on and sensors.total_lux < target - hysteresis:
        return True, "Есть люди, освещённость низкая"
    return is_on, "Текущее состояние сохранено"
