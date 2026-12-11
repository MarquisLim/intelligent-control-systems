from csv import DictWriter
from io import StringIO
from pathlib import Path

from simulation import CAPACITY, SCENARIOS, SEED, ParkingSimulation

DURATION = 60


def run_experiments(seed: int = SEED) -> tuple[list[dict], list[dict]]:
    summary, timeline = [], []
    for key, scenario in SCENARIOS.items():
        model = ParkingSimulation(key, seed)
        automatic = key != "manual"
        labels = {"Сценарий": scenario.title, "Режим": "Автоматический" if automatic else "Ручной"}
        for minute in range(1, DURATION + 1):
            if key == "manual":
                if minute in (1, 2, 3, 15):
                    model.arrive(stay=100)
                if minute in (4, 16):
                    model.set_barriers(True, False)
                if minute in (7, 17):
                    model.set_barriers(False, False)
                if minute in (8, 9):
                    model.request_exit(minute - 8)
                if minute == 10:
                    model.set_barriers(False, True)
                if minute == 12:
                    model.set_barriers(False, False)
            model.step(automatic=automatic)
        end = model.snapshot()
        summary.append({
            **labels, "Длительность, мин": model.minute, "Свободно": end["Свободно"], "Занято": end["Занято"],
            "Средняя загрузка, %": round(100 * sum(r["Занято"] for r in model.history[1:]) / (CAPACITY * DURATION), 2),
            "Пик очереди": end["Пик очереди"], "В очереди": end["В очереди"],
            "Среднее ожидание, мин": end["Среднее ожидание, мин"],
            "Въехало": end["Въехало"], "Обслужено": end["Обслужено"],
        })
        timeline.extend({**labels, **row} for row in model.history)
    return summary, timeline


def csv_bytes(rows: list[dict]) -> bytes:
    if not rows:
        return b""
    buffer = StringIO(newline="")
    writer = DictWriter(buffer, fieldnames=list(rows[0]), delimiter=";", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


if __name__ == "__main__":
    directory = Path(__file__).with_name("results")
    directory.mkdir(exist_ok=True)
    summary, timeline = run_experiments()
    (directory / "summary.csv").write_bytes(csv_bytes(summary))
    (directory / "timeline.csv").write_bytes(csv_bytes(timeline))
