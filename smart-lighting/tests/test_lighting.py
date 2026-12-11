from csv import DictReader
from io import StringIO
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from controller import Sensors, Settings, decide_light
from experiments import DURATION, csv_bytes, run_experiments
from simulation import ROOMS, STEP_MINUTES, LightingSimulation

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("people, daylight, on, since, expected", [
    (3, 314, False, 10, True), (3, 315, False, 10, False),
    (3, 384, True, 10, True), (3, 385, True, 10, False),
    (3, 385, True, 5, True), (3, 50, False, 5, False),
    (0, 20, True, 0, False), (0, 20, False, 20, False),
])
def test_controller_thresholds_and_time_guard(people, daylight, on, since, expected):
    state, _ = decide_light(Sensors(people, daylight, daylight + 360 * on), is_on=on,
                            minutes_since_switch=since, target=350, hysteresis=35, hold_minutes=10)
    assert state is expected


def test_total_sensor_is_used_to_switch_on():
    on, _ = decide_light(Sensors(3, 250, 340), is_on=False, minutes_since_switch=10,
                         target=350, hysteresis=35, hold_minutes=10)
    assert not on


def test_actuator_updates_total_sensor_and_avoids_self_switching():
    model = LightingSimulation("cloudy")
    room = model.rooms[0]
    assert room.read_sensors().total_lux == room.daylight
    for _ in range(5):
        model.step()
        sensors = room.read_sensors()
        assert room.on and sensors.total_lux >= 385
        assert sensors.total_lux == sensors.daylight + room.spec.lamp_lux
    assert [event["Действие"] for event in model.events if event["Помещение"] == room.spec.name] == ["Включено"]


def test_manual_room_energy_and_reference():
    model = LightingSimulation("empty")
    model.set_manual(0, True)
    for _ in range(12):
        model.step(automatic=False)
    assert not model.rooms[0].people and model.rooms[0].on
    assert model.rooms[0].energy_kwh == pytest.approx(.32)
    assert model.snapshot()["Энергия, кВт·ч"] == pytest.approx(.32)
    assert model.snapshot()["Базовая энергия, кВт·ч"] == pytest.approx(sum(r.power_w for r in ROOMS) / 1000)
    model.step()
    assert not model.rooms[0].on and model.snapshot()["Энергия, кВт·ч"] == pytest.approx(.32)


def test_settings_can_change_controller_decision():
    low, high = LightingSimulation(), LightingSimulation()
    low.step(settings=Settings(150, 60, 5, 0))
    high.step(settings=Settings(600, 350, 5, 0))
    assert low.snapshot()["Светильников включено"] < high.snapshot()["Светильников включено"]


def test_empty_campus_and_reset_baseline():
    model = LightingSimulation("empty")
    for _ in range(96):
        model.step()
    assert model.snapshot()["Энергия, кВт·ч"] == 0
    assert model.snapshot()["Экономия, %"] == 100
    assert not model.events
    assert LightingSimulation("empty").snapshot() == model.history[0]


def test_reproducible_comparison_uses_same_environment_and_duration():
    summary, history = run_experiments()
    assert (summary, history) == run_experiments()
    automatic, manual = summary[-2:]
    assert automatic["Длительность, мин"] == manual["Длительность, мин"] == DURATION
    assert automatic["Энергия, кВт·ч"] < manual["Энергия, кВт·ч"]
    rows = [row for row in history if row["Сценарий"] == automatic["Сценарий"]]
    count = DURATION // STEP_MINUTES + 1
    assert len(rows) == count * 2
    for first, second in zip(rows[:count], rows[count:], strict=True):
        assert all(first[field] == second[field] for field in ("Минута", "Людей", "Дневной свет, лк"))


def test_csv_has_russian_headers_and_matches_saved_results():
    summary, timeline = run_experiments()
    content = csv_bytes(summary)
    rows = list(DictReader(StringIO(content.decode("utf-8-sig")), delimiter=";"))
    assert content.startswith(b"\xef\xbb\xbf") and len(rows) == 7
    assert float(rows[-1]["Энергия, кВт·ч"]) == summary[-1]["Энергия, кВт·ч"]
    assert content == (ROOT / "results/summary.csv").read_bytes()
    assert csv_bytes(timeline) == (ROOT / "results/timeline.csv").read_bytes()


def test_streamlit_reruns_keep_model_until_reset():
    app = AppTest.from_file(ROOT / "app.py").run()
    assert not app.exception
    app.button(key="step").click().run()
    model = app.session_state.model
    assert model.elapsed == STEP_MINUTES
    app.radio(key="mode").set_value("Ручной").run()
    index = app.selectbox(key="room").value
    old_status = model.rooms[index].on
    app.button(key="lamp_command").click().run()
    assert model.rooms[index].on is not old_status
    app.radio(key="view").set_value("Графики и журнал").run()
    assert not app.exception and app.session_state.model is model
    assert app.get("download_button")
    app.button(key="reset").click().run()
    assert not app.exception and app.session_state.model.elapsed == 0
    assert not app.session_state.model.events
