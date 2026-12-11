from csv import DictReader
from io import StringIO
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from controller import Sensors, decide_gates
from experiments import DURATION, csv_bytes, run_experiments
from simulation import CAPACITY, SCENARIOS, ParkingSimulation

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("occupied, arrival, exit_sensor, entry, exit_, slot, allow_exit", [
    ((True, False, False), True, False, True, True, 1, False),
    ((True, True, True), True, True, True, True, None, True),
    ((False,), False, True, True, False, None, False),
    ((False,), True, False, False, True, None, False),
])
def test_controller_assigns_one_free_slot(occupied, arrival, exit_sensor, entry, exit_, slot, allow_exit):
    commands = decide_gates(Sensors(occupied, arrival, exit_sensor), entry_allowed=entry, exit_allowed=exit_)
    assert (commands.entry_slot, commands.allow_exit) == (slot, allow_exit)


def test_automatic_exit_updates_feedback_before_fifo_entry():
    model = ParkingSimulation("full")
    model.arrive()
    model.arrive()
    assert model.read_sensors().at_entry
    model.step(flow=0)
    assert not model.entry_open and len(model.queue) == 2
    model.request_exit(3)
    assert model.read_sensors().at_exit
    model.step(flow=0)
    assert model.entry_open and model.exit_open
    assert model.slots[3].number == CAPACITY + 1
    assert model.queue[0].number == CAPACITY + 2
    assert model.snapshot()["Занято"] == CAPACITY
    assert model.snapshot()["Среднее ожидание, мин"] == 2
    assert model.snapshot()["Обслужено"] == 1
    assert not model.read_sensors().at_exit
    model.step(flow=0)
    assert not model.entry_open and not model.exit_open


def test_manual_gate_commands_preserve_capacity_and_release_slot():
    model = ParkingSimulation("full")
    model.arrive()
    model.request_exit(0)
    model.request_exit(0)
    model.set_barriers(True, False)
    model.step(automatic=False, flow=0)
    assert model.snapshot()["Занято"] == CAPACITY and len(model.queue) == 1
    assert model.snapshot()["Обслужено"] == 0
    model.set_barriers(False, True)
    model.step(automatic=False, flow=0)
    assert model.slots[0] is None and model.snapshot()["Обслужено"] == 1
    model.set_barriers(True, False)
    model.step(automatic=False, flow=0)
    assert model.slots[0].number == CAPACITY + 1 and not model.queue
    assert model.snapshot()["Занято"] == CAPACITY


def test_empty_parking_rejects_spurious_departures():
    model = ParkingSimulation("release")
    for _ in range(CAPACITY + 4):
        model.step()
    model.request_exit(-1)
    model.request_exit(0)
    model.request_exit(CAPACITY)
    model.set_barriers(True, True)
    model.step(automatic=False)
    assert model.snapshot()["Свободно"] == CAPACITY
    assert model.snapshot()["Обслужено"] == CAPACITY
    assert not model.read_sensors().at_exit
    with pytest.raises(ValueError):
        model.arrive(0)


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_capacity_identity_and_statistics_under_high_flow(scenario):
    model = ParkingSimulation(scenario)
    for _ in range(150):
        model.step(flow=2)
        row = model.snapshot()
        ids = [car.number for car in model.slots if car] + [car.number for car in model.queue]
        assert row["Свободно"] + row["Занято"] == CAPACITY
        assert 0 <= row["Занято"] <= CAPACITY and len(ids) == len(set(ids))
        assert row["Занято"] == SCENARIOS[scenario].initial + row["Въехало"] - row["Обслужено"]
        assert row["Среднее ожидание, мин"] >= 0 and row["Пик очереди"] >= row["В очереди"]


def test_experiments_reproducible_and_csv_matches_saved_results():
    summary, timeline = run_experiments()
    assert (summary, timeline) == run_experiments()
    assert len(summary) == 6 and len(timeline) == 6 * (DURATION + 1)
    assert summary[2]["Средняя загрузка, %"] == 100
    assert summary[3]["Свободно"] == CAPACITY and summary[3]["Обслужено"] == CAPACITY
    assert summary[4]["Пик очереди"] > 0 and summary[4]["В очереди"] == 0
    assert summary[5]["Обслужено"] == 2
    content = csv_bytes(summary)
    rows = list(DictReader(StringIO(content.decode("utf-8-sig")), delimiter=";"))
    assert len(rows) == 6 and int(rows[4]["В очереди"]) == 0
    assert content == (ROOT / "results/summary.csv").read_bytes()
    assert csv_bytes(timeline) == (ROOT / "results/timeline.csv").read_bytes()


def test_streamlit_rerun_retains_queue_and_reset_restarts_selected_scenario():
    app = AppTest.from_file(ROOT / "app.py").run()
    assert not app.exception
    app.selectbox(key="scenario").set_value("manual").run()
    model = app.session_state.model
    assert app.radio(key="mode").value == "Ручной"
    app.button(key="arrive").click().run()
    assert len(model.queue) == 1
    app.button(key="manual_entry").click().run()
    app.button(key="step").click().run()
    assert not model.queue and model.snapshot()["Занято"] == 6
    app.radio(key="view").set_value("Графики и журнал").run()
    assert not app.exception and app.session_state.model is model
    assert app.get("download_button")
    app.button(key="reset").click().run()
    reset = app.session_state.model
    assert not app.exception and reset.minute == 0 and reset.snapshot()["Занято"] == 5
    assert not reset.events and not reset.entry_open
