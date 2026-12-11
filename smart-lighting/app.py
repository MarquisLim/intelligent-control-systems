from html import escape

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from controller import Settings
from experiments import DURATION, csv_bytes, run_experiments
from panel import TICK_SECONDS, hero, line, load_style, metrics, plot, report_table, start, stop, timer_due
from simulation import SCENARIOS, SEED, STEP_MINUTES, LightingSimulation

AUTO = "Автоматический"
MANUAL = "Ручной"
OVERVIEW = "Обзор"
DYNAMICS = "Графики и журнал"
EXPERIMENTS = "Эксперименты"
st.set_page_config(page_title="Освещение университета", page_icon="💡", layout="wide")
load_style()


def reset():
    st.session_state.model = LightingSimulation(st.session_state.scenario)
    stop()


def step():
    state = st.session_state
    settings = Settings(state.classroom, state.corridor, state.hysteresis, state.hold)
    state.model.step(automatic=state.mode == AUTO, settings=settings)


def toggle_lamp():
    model, index = st.session_state.model, st.session_state.room
    model.set_manual(index, not model.rooms[index].on)


def room_card(room) -> str:
    sensor = room.read_sensors()
    active = " active" if room.on else ""
    return f"""
    <article class="room{' lit' if room.on else ''}">
      <span class="status"><i class="dot{active}"></i>{'Свет включён' if room.on else 'Свет выключен'}</span>
      <b>{escape(room.spec.name)}</b><strong>{sensor.total_lux} лк</strong>
      <div class="data">Людей {sensor.people} · Дневной свет {sensor.daylight} лк<br>
      {room.spec.power_w} Вт · {room.energy_kwh:.3f} кВт·ч</div>
    </article>
    """


def overview(model):
    current = model.snapshot()
    metrics([
        ("Помещения", len(model.rooms), ""), ("В корпусе", current["Людей"], "чел."),
        ("Светильников включено", current["Светильников включено"], ""),
        ("Мощность", f'{current["Мощность, кВт"]:.2f}', "кВт"),
        ("Энергия", f'{current["Энергия, кВт·ч"]:.2f}', "кВт·ч"),
        ("Экономия", f'{current["Экономия, %"]:.1f}', "%"),
    ])
    st.caption("Экономия относительно непрерывно включённого освещения с начала моделирования.")
    floors = ((0, 1, 2, 6), (3, 4, 5, 7))
    rows = "".join(
        f'<div class="floor">{index} этаж</div><div class="room-grid">'
        + "".join(room_card(model.rooms[i]) for i in order) + "</div>"
        for index, order in enumerate(floors, 1)
    )
    st.html(f"""
    <section class="object-panel">
      <div class="panel-title"><h2>Помещения корпуса</h2>
      <div class="legend"><span><i class="active"></i>Свет включён</span><span><i></i>Свет выключен</span></div></div>
      {rows}
    </section>
    """)
    if st.session_state.mode == MANUAL:
        room_col, command_col = st.columns([2, 1], vertical_alignment="bottom")
        with room_col:
            index = st.selectbox("Выберите помещение", range(len(model.rooms)),
                                 format_func=lambda i: model.rooms[i].spec.name, key="room")
        with command_col:
            st.button("Выключить свет" if model.rooms[index].on else "Включить свет",
                      on_click=toggle_lamp, width="stretch", key="lamp_command")


def dynamics(model):
    frame = pd.DataFrame(model.history)
    left, right = st.columns(2)
    with left:
        st.subheader("Освещённость")
        st.caption("Средняя по восьми помещениям")
        fig = go.Figure()
        for name, color in [("Дневной свет, лк", "#ac721a"), ("Общий свет, лк", "#197a55")]:
            line(fig, frame["Минута"], frame[name], name.split(",")[0], color, "лк")
        plot(fig, x="Минуты с начала", y="Освещённость, лк", chart_key="lux")
    with right:
        st.subheader("Энергопотребление")
        st.caption("Фактическое и при постоянно включённом свете")
        fig = go.Figure()
        line(fig, frame["Минута"], frame["Энергия, кВт·ч"], "Фактическое", "#197a55", "кВт·ч")
        line(fig, frame["Минута"], frame["Базовая энергия, кВт·ч"], "Базовое", "#6b817b", "кВт·ч")
        plot(fig, x="Минуты с начала", y="Энергия, кВт·ч", chart_key="energy")
    st.subheader("Журнал событий")
    if model.events:
        st.dataframe(pd.DataFrame(model.events[::-1]), hide_index=True)
    else:
        st.info("Переключений пока нет. Выполните шаг или запустите модель.")
    st.download_button("Скачать историю модели", csv_bytes(model.history), "lighting-history.csv",
                       "text/csv", on_click="ignore", key="history_csv")
    if model.events:
        st.download_button("Скачать журнал событий", csv_bytes(model.events), "lighting-events.csv",
                           "text/csv", on_click="ignore", key="events_csv")


def experiment_panel():
    st.subheader("Результаты экспериментов")
    st.caption(f"6 сценариев · {DURATION} модельных минут в каждом прогоне · Зерно {SEED} · Стандартные пороги")
    if st.button("Выполнить эксперименты", type="primary", key="run_exp"):
        st.session_state.experiment_data = run_experiments()
    if "experiment_data" not in st.session_state:
        return
    summary, timeline = st.session_state.experiment_data
    frame = pd.DataFrame(summary)
    comparison = frame[frame["Сценарий"] == SCENARIOS["comparison"].title]
    actual, manual = comparison["Энергия, кВт·ч"].tolist()
    metrics([("Автоматическое управление", f"{actual:.2f}", "кВт·ч"),
             ("Ручное расписание", f"{manual:.2f}", "кВт·ч"),
             ("Экономия относительно расписания", f"{(manual - actual) / manual:.1%}", "")])
    st.caption("Ручное расписание включает все светильники, кроме перерыва со 120-й по 135-ю минуту.")
    report_table(frame)
    fig = px.bar(comparison, x="Режим", y="Энергия, кВт·ч", color="Режим",
                 color_discrete_sequence=["#197a55", "#73978b"])
    fig.update_traces(hovertemplate="%{x}<br>%{y:.2f} кВт·ч<extra></extra>")
    fig.update_layout(showlegend=False)
    plot(fig, x="Режим управления", y="Энергия, кВт·ч", chart_key="comparison")
    left, right = st.columns(2)
    left.download_button("Скачать сводку экспериментов", csv_bytes(summary), "lighting-summary.csv",
                         "text/csv", on_click="ignore")
    right.download_button("Скачать временные ряды", csv_bytes(timeline), "lighting-timeline.csv",
                          "text/csv", on_click="ignore")


if "model" not in st.session_state:
    st.session_state.scenario = "sunny"
    reset()

with st.sidebar:
    st.header("Управление моделью")
    st.selectbox("Сценарий", SCENARIOS.keys(), format_func=lambda key: SCENARIOS[key].title,
                 key="scenario", on_change=reset)
    st.radio("Режим управления", (AUTO, MANUAL), key="mode")
    first, second = st.columns(2)
    first.button("Запустить", key="start", type="primary", on_click=start,
                 disabled=st.session_state.running, width="stretch")
    second.button("Остановить", key="stop", on_click=stop, disabled=not st.session_state.running, width="stretch")
    first.button("Один шаг", key="step", on_click=step, disabled=st.session_state.running, width="stretch")
    second.button("Сбросить", key="reset", on_click=reset, width="stretch")
    st.caption(f"Один шаг — {STEP_MINUTES} модельных минут.")
    with st.expander("Параметры освещения"):
        st.slider("Порог в аудиториях, лк", 150, 600, 350, step=10, key="classroom")
        st.slider("Порог в коридорах, лк", 60, 350, 150, step=10, key="corridor")
        st.slider("Гистерезис, ± лк", 5, 55, 35, step=5, key="hysteresis")
        st.slider("Пауза между переключениями, мин", 0, 30, 10, step=5, key="hold")
        st.caption("Значения служат параметрами учебной модели.")
    st.divider()
    st.caption("Актан Шуленов · МИС-22н")


@st.fragment(run_every=TICK_SECONDS if st.session_state.running else None)
def dashboard():
    if timer_due():
        step()
    state = st.session_state
    model = state.model
    scope = "Учебный корпус · Тема № 7"
    hero(scope, "Освещение университета", f"{model.scenario.title} · {model.scenario.weather}", model.clock)
    selected = st.radio("Раздел панели", (OVERVIEW, DYNAMICS, EXPERIMENTS), horizontal=True,
                        label_visibility="collapsed", key="view")
    if selected == OVERVIEW:
        overview(model)
    elif selected == DYNAMICS:
        dynamics(model)
    else:
        experiment_panel()


dashboard()
