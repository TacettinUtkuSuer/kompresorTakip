"""
figure_export.py
Sunucu tarafında Plotly figürü oluşturur ve Kaleido ile PNG'ye çevirir.
Canlı arayüzdeki çizimle aynı katmanlar: hız çizgileri, iso-verim, surge/choke,
yılan kuyruğu ve anlık çalışma noktası; eksen kilidi açıksa aynı aralıklar.
"""
from __future__ import annotations

import plotly.graph_objects as go

LEVEL_COLORS = {"OK": "#1f9d55", "WARNING": "#e0a800", "CRITICAL": "#d62828", "NA": "#6c757d"}


def build_figure(geom: dict, history: list[dict], plot_cfg: dict, live: dict | None) -> go.Figure:
    fig = go.Figure()
    m = geom.get("map") or {}

    contour = m.get("eff_contour")
    if contour and plot_cfg.get("show_eff", True):
        fig.add_trace(go.Contour(
            x=contour["x"], y=contour["y"], z=contour["z"], showscale=False, hoverinfo="skip",
            contours=dict(coloring="none", showlabels=True, labelfont=dict(size=10, color="#5b6b8c")),
            line=dict(color="rgba(91,107,140,0.55)", width=1, dash="dot"), name="η"))
    for c in m.get("eff_lines") or []:
        fig.add_trace(go.Scatter(x=c["flow"], y=c["y"], mode="lines", name=c["label"],
                                 line=dict(color="rgba(91,107,140,0.7)", width=1, dash="dot")))
    for c in m.get("speed_lines") or []:
        fig.add_trace(go.Scatter(x=c["flow"], y=c["y"], mode="lines", name=c["label"],
                                 line=dict(color="#8a94a6", width=1.5), showlegend=False))
        if c["flow"]:
            fig.add_annotation(x=c["flow"][-1], y=c["y"][-1], text=c["label"], showarrow=False,
                               xanchor="left", font=dict(size=10, color="#5b6472"))
    if m.get("surge"):
        fig.add_trace(go.Scatter(x=m["surge"]["flow"], y=m["surge"]["y"], mode="lines", name="Surge",
                                 line=dict(color="#d62828", width=3)))
    if m.get("choke"):
        fig.add_trace(go.Scatter(x=m["choke"]["flow"], y=m["choke"]["y"], mode="lines", name="Choke",
                                 line=dict(color="#f08c00", width=3, dash="dash")))

    if history:
        n = len(history)
        fig.add_trace(go.Scatter(
            x=[p["x"] for p in history], y=[p["y"] for p in history], mode="lines+markers",
            name="Yılan", line=dict(color="rgba(37,99,235,0.45)", width=2),
            marker=dict(size=[3 + 5 * i / max(1, n - 1) for i in range(n)],
                        color=[LEVEL_COLORS.get(p.get("level"), "#2563eb") for p in history],
                        opacity=[0.15 + 0.85 * i / max(1, n - 1) for i in range(n)])))
    if live and live.get("x") is not None:
        lvl = (live.get("alarm") or {}).get("level", "OK")
        fig.add_trace(go.Scatter(x=[live["x"]], y=[live["y"]], mode="markers", name="Çalışma noktası",
                                 marker=dict(size=16, color=LEVEL_COLORS.get(lvl, "#2563eb"),
                                             line=dict(color="white", width=2))))

    lock = plot_cfg.get("axis_lock") or {}
    xaxis = dict(title=geom.get("x_title"), gridcolor="#e5e7eb", zeroline=False)
    yaxis = dict(title=geom.get("y_title"), gridcolor="#e5e7eb", zeroline=False)
    if lock.get("locked"):
        if lock.get("x_min") is not None and lock.get("x_max") is not None:
            xaxis.update(range=[lock["x_min"], lock["x_max"]], autorange=False)
        if lock.get("y_min") is not None and lock.get("y_max") is not None:
            yaxis.update(range=[lock["y_min"], lock["y_max"]], autorange=False)
    fig.update_layout(title=geom.get("title"), template="plotly_white", xaxis=xaxis, yaxis=yaxis,
                      legend=dict(orientation="h", y=-0.15), margin=dict(l=70, r=40, t=60, b=80))
    return fig


def figure_to_png(fig: go.Figure, width: int, height: int) -> bytes:
    return fig.to_image(format="png", width=width, height=height, scale=1, engine="kaleido")
