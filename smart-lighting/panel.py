from html import escape
from pathlib import Path
from time import monotonic

import plotly.graph_objects as go
import streamlit as st

TICK_SECONDS = 1.0


def load_style():
    css = Path(__file__).with_name("panel.css").read_text(encoding="utf-8")
    st.html(f"<style>{css}</style>")


def hero(scope: str, title: str, context: str, clock: str):
    status = "Модель запущена" if st.session_state.running else "Модель на паузе"
    st.html(f"""
    <section class="hero">
      <div><div class="scope">{escape(scope)}</div><h1>{escape(title)}</h1>
        <div class="context">{escape(context)}</div></div>
      <div class="clock"><strong>{escape(clock)}</strong><span>{status}</span></div>
    </section>
    """)


def metrics(values):
    cards = "".join(
        f'<div class="metric"><span>{label}</span><strong>{value}</strong><small>{unit}</small></div>'
        for label, value, unit in values
    )
    st.html(f'<div class="metrics">{cards}</div>')


def timer_due() -> bool:
    if not st.session_state.running or monotonic() < st.session_state.next_tick:
        return False
    st.session_state.next_tick = monotonic() + TICK_SECONDS
    return True


def start():
    st.session_state.running = True
    st.session_state.next_tick = monotonic() + TICK_SECONDS


def stop():
    st.session_state.running = False


def plot(fig: go.Figure, *, x: str, y: str, chart_key: str):
    fig.update_layout(
        template="plotly_white", height=295, margin=dict(l=15, r=16, t=16, b=12),
        paper_bgcolor="white", plot_bgcolor="white", font=dict(color="#234638"),
        legend=dict(orientation="h", y=1.02, x=0), separators=", ",
    )
    fig.update_xaxes(title=x, gridcolor="#edf2ef", automargin=True)
    fig.update_yaxes(title=y, gridcolor="#e7eeea", automargin=True, rangemode="nonnegative")
    st.plotly_chart(fig, key=chart_key, config={"displayModeBar": False, "displaylogo": False}, theme=None)


def line(fig: go.Figure, x, y, label: str, color: str, unit: str, *, shape: str = "linear"):
    if len(x) == 1:
        fig.update_xaxes(range=[0, 5], dtick=1)
    fig.add_trace(go.Scatter(
        x=x, y=y, name=label, mode="lines+markers" if len(x) == 1 else "lines",
        line=dict(color=color, width=2.5, shape=shape), marker=dict(size=8),
        hovertemplate=f"{label}: %{{y:.2f}} {unit}<extra></extra>",
    ))


def report_table(frame):
    table = frame.to_html(index=False, border=0, classes="report-table",
                          float_format=lambda value: f"{value:.2f}".replace(".", ","))
    st.html(f'<div class="report-wrap">{table}</div>')

