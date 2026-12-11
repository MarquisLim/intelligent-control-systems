import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from experiments import DURATION, csv_bytes, run_experiments
from panel import TICK_SECONDS, hero, line, load_style, metrics, plot, report_table, start, stop, timer_due
from simulation import CAPACITY, SCENARIOS, SEED, ParkingSimulation

AUTO = "Автоматический"
MANUAL = "Ручной"
OVERVIEW = "Обзор"
DYNAMICS = "Графики и журнал"
EXPERIMENTS = "Эксперименты"
st.set_page_config(page_title="Умная парковка", page_icon="🚗", layout="wide")
load_style()


def reset():
    st.session_state.model = ParkingSimulation(st.session_state.scenario)
    stop()


def select_scenario():
    st.session_state.mode = MANUAL if st.session_state.scenario == "manual" else AUTO
    reset()


def close_barriers():
    st.session_state.model.set_barriers(False, False)


def step():
    state = st.session_state
    state.model.step(automatic=state.mode == AUTO, flow=state.flow / 100)


def set_gate(entry: bool):
    model = st.session_state.model
    if entry:
        model.set_barriers(not model.entry_open, model.exit_open)
    else:
        model.set_barriers(model.entry_open, not model.exit_open)


def bay_html(index: int, car) -> str:
    content = f'<i class="car" aria-hidden="true"></i><small>№{car.number}</small>' if car else '<span class="free">Свободно</span>'
    return f'<div class="bay{" taken" if car else ""}"><b>{index + 1:02d}</b>{content}</div>'


def overview(model):
    current = model.snapshot()
    metrics([
        ("Свободно", current["Свободно"], "мест"), ("Занято", current["Занято"], "мест"),
        ("Загрузка", f'{current["Загрузка, %"]:.0f}', "%"), ("В очереди", current["В очереди"], "авто"),
        ("Среднее ожидание", f'{current["Среднее ожидание, мин"]:.2f}', "мин"),
        ("Обслужено", current["Обслужено"], "авто"),
    ])
    entry_state = "открыт" if model.entry_open else "закрыт"
    exit_state = "открыт" if model.exit_open else "закрыт"
    sensors = model.read_sensors()
    bays = [bay_html(index, car) for index, car in enumerate(model.slots)]
    waiting = ", ".join(f"№{car.number}" for car in list(model.queue)[:6]) or "пусто"
    if len(model.queue) > 6:
        waiting += f" и ещё {len(model.queue) - 6}"
    board = f'Свободно {current["Свободно"]} из {CAPACITY}' if current["Свободно"] else "Свободных мест нет"
    st.html(f"""
    <section class="object-panel">
      <div class="panel-title"><h2>Схема парковки</h2>
      <div class="legend"><span><i class="active"></i>Свободно</span><span><i></i>Занято</span></div></div>
      <div class="parking-bays">{''.join(bays[:10])}</div>
      <div class="lane"><span><strong>Въезд:</strong> {entry_state}</span><div class="dash"></div>
        <span>Проезд</span><div class="dash"></div><span><strong>Выезд:</strong> {exit_state}</span></div>
      <div class="parking-bays">{''.join(bays[10:])}</div>
      <div class="board"><span><strong>Табло:</strong> {board}</span>
        <span><strong>Очередь:</strong> {waiting}</span>
        <span><strong>Датчики:</strong> на въезде {'есть авто' if sensors.at_entry else 'свободно'},
        на выезде {'есть авто' if sensors.at_exit else 'свободно'}</span></div>
    </section>
    """)
    if st.session_state.mode == MANUAL:
        st.subheader("Ручные команды")
        st.caption("Укажите события и положение шлагбаумов. Проезд выполняется на следующем шаге модели.")
        left, right = st.columns(2)
        left.button("Закрыть въезд" if model.entry_open else "Открыть въезд",
                    key="manual_entry", on_click=set_gate, args=(True,), width="stretch")
        right.button("Закрыть выезд" if model.exit_open else "Открыть выезд",
                     key="manual_exit", on_click=set_gate, args=(False,), width="stretch")
        left.button("Добавить автомобиль в очередь", key="arrive", on_click=model.arrive, width="stretch")
        options = [i for i, car in enumerate(model.slots) if car and i not in model.exit_requests]
        if options:
            index = right.selectbox("Место для выезда", options,
                                    format_func=lambda i: f"{i + 1:02d} · Автомобиль №{model.slots[i].number}")
            right.button("Запросить выезд", key="request_exit", on_click=model.request_exit,
                         args=(index,), width="stretch")
        else:
            right.caption("Нет автомобилей для нового запроса на выезд.")


def occupancy_chart(frame, chart_key):
    fig = go.Figure()
    line(fig, frame["Минута"], frame["Загрузка, %"], "Загрузка парковки", "#197a55", "%", shape="hv")
    fig.update_yaxes(range=[0, 105])
    plot(fig, x="Минуты с начала", y="Загрузка, %", chart_key=chart_key)


def dynamics(model):
    frame = pd.DataFrame(model.history)
    left, right = st.columns(2)
    with left:
        st.subheader("Загрузка парковки")
        occupancy_chart(frame, "occupancy")
    with right:
        st.subheader("Длина очереди")
        fig = go.Figure()
        line(fig, frame["Минута"], frame["В очереди"], "В очереди", "#b07523", "авто", shape="hv")
        fig.update_yaxes(rangemode="tozero", dtick=1 if frame["В очереди"].max() < 8 else None)
        plot(fig, x="Минуты с начала", y="Автомобили", chart_key="queue")
    st.subheader("Журнал событий")
    if model.events:
        st.dataframe(pd.DataFrame(model.events[::-1]), hide_index=True)
    else:
        st.info("Событий пока нет. Выполните шаг или запустите модель.")
    st.download_button("Скачать историю модели", csv_bytes(model.history), "parking-history.csv",
                       "text/csv", on_click="ignore", key="history_csv")
    if model.events:
        st.download_button("Скачать журнал событий", csv_bytes(model.events), "parking-events.csv",
                           "text/csv", on_click="ignore", key="events_csv")


def experiment_panel():
    st.subheader("Результаты экспериментов")
    st.caption(f"6 сценариев · {DURATION} модельных минут в каждом прогоне · Зерно {SEED} · Интенсивность 100%")
    if st.button("Выполнить эксперименты", type="primary", key="run_exp"):
        st.session_state.experiment_data = run_experiments()
    if "experiment_data" not in st.session_state:
        return
    summary, timeline = st.session_state.experiment_data
    frame = pd.DataFrame(summary)
    report_table(frame)
    chosen = st.selectbox("Сценарий на графике", frame["Сценарий"], index=4, key="scenario_plot")
    history = pd.DataFrame(timeline)
    occupancy_chart(history[history["Сценарий"] == chosen], "experiment_occupancy")
    left, right = st.columns(2)
    left.download_button("Скачать сводку экспериментов", csv_bytes(summary), "parking-summary.csv",
                         "text/csv", on_click="ignore")
    right.download_button("Скачать временные ряды", csv_bytes(timeline), "parking-timeline.csv",
                          "text/csv", on_click="ignore")


if "model" not in st.session_state:
    st.session_state.scenario = "normal"
    reset()

with st.sidebar:
    st.header("Управление моделью")
    st.selectbox("Сценарий", SCENARIOS.keys(), format_func=lambda key: SCENARIOS[key].title,
                 key="scenario", on_change=select_scenario)
    st.radio("Режим управления", (AUTO, MANUAL), key="mode", on_change=close_barriers)
    first, second = st.columns(2)
    first.button("Запустить", key="start", type="primary", on_click=start,
                 disabled=st.session_state.running, width="stretch")
    second.button("Остановить", key="stop", on_click=stop, disabled=not st.session_state.running, width="stretch")
    first.button("Один шаг", key="step", on_click=step, disabled=st.session_state.running, width="stretch")
    second.button("Сбросить", key="reset", on_click=reset, width="stretch")
    st.caption("Один шаг — 1 модельная минута.")
    st.slider("Интенсивность потока, %", 0, 200, 100, step=10, key="flow",
              help="Множитель вероятности прибытия из выбранного сценария. За минуту прибывает максимум один автомобиль из потока.")
    st.divider()
    st.caption("Актан Шуленов · МИС-22н")


@st.fragment(run_every=TICK_SECONDS if st.session_state.running else None)
def dashboard():
    if timer_due():
        step()
    model = st.session_state.model
    hero("Транспортная площадка · Тема № 3", "Умная парковка",
         model.scenario.title, f"{model.minute:02d} мин")
    selected = st.radio("Раздел панели", (OVERVIEW, DYNAMICS, EXPERIMENTS), horizontal=True,
                        label_visibility="collapsed", key="view")
    if selected == OVERVIEW:
        overview(model)
    elif selected == DYNAMICS:
        dynamics(model)
    else:
        experiment_panel()


dashboard()
