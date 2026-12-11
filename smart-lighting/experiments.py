from csv import DictWriter
from io import StringIO
from pathlib import Path

from simulation import SCENARIOS, SEED, STEP_MINUTES, LightingSimulation

DURATION = 480


def run_experiments(seed: int = SEED) -> tuple[list[dict], list[dict]]:
    summary, timeline = [], []
    for key, scenario in SCENARIOS.items():
        for automatic in ((True, False) if key == "comparison" else (True,)):
            model = LightingSimulation(key, seed)
            labels = {"Сценарий": scenario.title, "Режим": "Автоматический" if automatic else "Ручной"}
            for minute in range(0, DURATION, STEP_MINUTES):
                if not automatic and minute in (0, 120, 135):
                    for index in range(len(model.rooms)):
                        model.set_manual(index, minute != 120)
                model.step(automatic=automatic)
            end = model.snapshot()
            summary.append({
                **labels, "Длительность, мин": model.elapsed, "Энергия, кВт·ч": end["Энергия, кВт·ч"],
                "Базовая энергия, кВт·ч": end["Базовая энергия, кВт·ч"], "Экономия, %": end["Экономия, %"],
                "Пик присутствия": max(row["Людей"] for row in model.history),
                "Переключений": end["Переключений"],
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
