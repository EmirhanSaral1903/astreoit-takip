"""
gorseller.py
------------
Plotly grafiklerini üreten fonksiyonlar. app.py sadece bu fonksiyonları çağırır;
böylece arayüz kodu kısa ve okunur kalır.
"""

from __future__ import annotations

import math
import re
import numpy as np
import pandas as pd
import plotly.graph_objects as go

import hesaplamalar as hs

DARK_BG = "#131a26"
HAZARD_COLORS = {True: "#ef6461", False: "#5b9cf0"}


def _dark(fig: go.Figure, height: int = 550) -> go.Figure:
    fig.update_layout(
        template="plotly_dark", paper_bgcolor=DARK_BG, plot_bgcolor=DARK_BG,
        font=dict(family="Inter, sans-serif", color="#cfd6e1", size=13),
        title_font=dict(family="Inter, sans-serif", size=16, color="#e2e7ef"),
        height=height, margin=dict(l=10, r=10, t=50, b=10),
    )
    return fig


def _marker_sizes(diameters_m, min_px=6, max_px=40):
    """Çapı ekranda okunur nokta boyutuna çevirir (karekök ölçek)."""
    d = np.sqrt(np.asarray(diameters_m, dtype=float))
    if d.max() == d.min():
        return np.full_like(d, (min_px + max_px) / 2)
    return min_px + (d - d.min()) / (d.max() - d.min()) * (max_px - min_px)


def _hover(df: pd.DataFrame) -> list[str]:
    return [
        f"<b>{r.isim}</b><br>Tarih: {r.tarih:%d.%m.%Y}<br>Çap: ~{r.cap_ort_m:,.0f} m"
        f"<br>Mesafe: {r.mesafe_ay:.2f} LD ({r.mesafe_km:,.0f} km)<br>Hız: {r.hiz_kms:.1f} km/s"
        for r in df.itertuples()
    ]


# ---------------------------------------------------------------------------
# 1) RADAR EKRANI: ZAMAN KADRANI (animasyonlu)
# ---------------------------------------------------------------------------
RADAR_BG = "#04170c"
RADAR_RING = "#1e8449"
RADAR_TEXT = "#7dcea0"
RADAR_SWEEP = "46,204,113"


def _approach_time(df: pd.DataFrame) -> pd.Series:
    """Yaklaşmanın tam zamanı ('2026-Nov-08 12:34'); yoksa günün ortası."""
    full = pd.to_datetime(df["tam_zaman"], format="%Y-%b-%d %H:%M", errors="coerce")
    return full.fillna(df["tarih"] + pd.Timedelta(hours=12))


def _xy(r, deg):
    """Kutupsal (r, açı) -> düzlem (x, y). Açı tepeden (12 yönü) saat yönünde ölçülür."""
    rad = np.radians(np.asarray(deg, dtype=float))
    r = np.asarray(r, dtype=float)
    return r * np.sin(rad), r * np.cos(rad)


def radar_figure(df: pd.DataFrame, n_frames: int = 72) -> go.Figure:
    """
    Zaman kadranı: Dünya merkezde, merkeze uzaklık = Dünya'ya mesafe (LD, logaritmik).
    Açı = geçiş zamanı; çemberin tamamı seçili tarih aralığıdır (saat gibi, tepeden saat yönünde).
    ▶ Oynat ile tarama çizgisi döner; o an geçen asteroitler parlar ve adları görünür.

    Not: Kutupsal (Scatterpolar) grafikler her karede baştan çizildiği için animasyon yavaştı.
    Bu yüzden radar düz x-y koordinatlarında çizilir; Plotly bu izleri yeniden çizmeden canlandırır.
    """
    df = df.copy()
    df["zaman"] = _approach_time(df)
    t0 = df["tarih"].min().normalize()
    t1 = df["tarih"].max().normalize() + pd.Timedelta(days=1)
    span = (t1 - t0).total_seconds()
    df["aci"] = (df["zaman"] - t0).dt.total_seconds() / span * 360

    # Yarıçap: log10(LD) merkezden kaydırılmış. Ay halkası (1 LD) her zaman görünsün diye alt sınır <= 0.5 LD.
    lo = min(float(df["mesafe_ay"].min()) * 0.4, 0.5)
    hi = float(df["mesafe_ay"].max()) * 1.4
    L0 = np.log10(lo)
    R = np.log10(hi) - L0

    def rr(ld):
        return np.log10(ld) - L0

    df["x"], df["y"] = _xy(rr(df["mesafe_ay"]), df["aci"])
    df["boy"] = _marker_sizes(df["cap_ort_m"], 6, 24)
    df["renk"] = df["tehlikeli"].map(HAZARD_COLORS)
    df["hover"] = _hover_tr(df)

    circle = np.linspace(0, 360, 241)

    def ring(r):
        x, y = _xy(np.full(circle.shape, r), circle)
        return [*x, None], [*y, None]

    fig = go.Figure()
    # Radar zemini
    fig.add_shape(type="circle", x0=-R, x1=R, y0=-R, y1=R, fillcolor=RADAR_BG,
                  line=dict(color=RADAR_RING, width=2), layer="below")

    # --- Mesafe halkaları (yalnızca 1 / 10 / 100 / 1000 LD), tek iz ---
    rx, ry, lx, ly, lt = [], [], [], [], []
    for ld in (10, 100, 1000):
        if lo < ld < hi * 0.97:
            x, y = ring(rr(ld))
            rx += x; ry += y
            lx.append(0); ly.append(rr(ld)); lt.append(f"{ld} LD")
    fig.add_trace(go.Scatter(x=rx, y=ry, mode="lines", line=dict(color=RADAR_RING, width=1), hoverinfo="skip"))
    mx, my = ring(rr(1))
    fig.add_trace(go.Scatter(x=mx, y=my, mode="lines", line=dict(color="#bdc3c7", width=1, dash="dash"),
                             hoverinfo="skip"))
    lx.append(0); ly.append(rr(1)); lt.append("Ay")
    fig.add_trace(go.Scatter(x=lx, y=ly, mode="text", text=lt, textposition="top right",
                             textfont=dict(size=10, color=RADAR_TEXT), hoverinfo="skip"))

    # --- Gün dilimleri: ince ışınlar (tek iz) ve dış kenarda gün adları ---
    days = pd.date_range(t0, t1 - pd.Timedelta(days=1), freq="D")
    n = len(days)
    sx, sy = [], []
    for i in range(n):
        x, y = _xy([rr(lo * 1.6), R], [i * 360 / n] * 2)
        sx += [*x, None]; sy += [*y, None]
    fig.add_trace(go.Scatter(x=sx, y=sy, mode="lines", line=dict(color="rgba(30,132,73,0.35)", width=1),
                             hoverinfo="skip"))
    step = max(1, int(np.ceil(n / 12)))
    lab_idx = list(range(0, n, step))
    dx, dy = _xy([R * 1.09] * len(lab_idx), [(i + 0.5) * 360 / n for i in lab_idx])
    fig.add_trace(go.Scatter(x=dx, y=dy, mode="text", text=[tr_tarih(days[i], True) for i in lab_idx],
                             textfont=dict(size=11, color=RADAR_TEXT), hoverinfo="skip"))

    # --- Dünya ---
    fig.add_trace(go.Scatter(x=[0], y=[0], mode="markers+text", text=["Dünya"], textposition="bottom center",
                             textfont=dict(size=11, color="#e2e7ef"),
                             marker=dict(size=16, color="#3fa7ff", line=dict(width=2, color="#9fd3ff")),
                             hoverinfo="skip"))

    # --- Dinamik izler: [kama, tarama çizgisi, tüm asteroitler, geçilenler, parlayanlar] ---
    def wedge(a=None):
        if a is None:
            return go.Scatter(x=[0], y=[0], mode="lines", fill="toself", line=dict(width=0),
                              fillcolor=f"rgba({RADAR_SWEEP},0.16)", hoverinfo="skip")
        x, y = _xy([R] * 15, np.linspace(a - 28, a, 15))
        x, y = np.round(x, 2), np.round(y, 2)
        return go.Scatter(x=[0, *x, 0], y=[0, *y, 0], mode="lines", fill="toself", line=dict(width=0),
                          fillcolor=f"rgba({RADAR_SWEEP},0.16)", hoverinfo="skip")

    def sweep(a=None):
        x, y = ([0, 0], [0, 0]) if a is None else _xy([0, R], [a, a])
        return go.Scatter(x=list(x), y=list(y), mode="lines", line=dict(color=f"rgb({RADAR_SWEEP})", width=2),
                          hoverinfo="skip")

    def dots(sub, opacity, labels=None, scale=1.0, glow=False, hover=True):
        # Koordinatlar yuvarlanır ve karelerdeki soluk katmanda üzerine gelme metni taşınmaz:
        # 72 karelik animasyonun tarayıcıya giden boyutu ~1,6 MB'tan birkaç yüz KB'a iner.
        if sub.empty:
            # Boş iz yerine tek görünmez nokta: yeniden çizimsiz animasyonda Plotly, boşalan izin
            # eski yazı ve noktalarını ekranda bırakıyordu ("Tümünü göster"de üst üste binen etiket).
            return go.Scatter(x=[0], y=[0], mode="markers+text", text=[""], hoverinfo="skip",
                              marker=dict(size=1, opacity=0))
        return go.Scatter(
            x=sub["x"].round(2), y=sub["y"].round(2), mode="markers+text",
            text=labels if labels is not None else [""] * len(sub),
            textposition="top center", textfont=dict(size=11, color="#ffffff" if glow else "#cfd8e3"),
            marker=dict(size=(sub["boy"] * scale).round(1), color=sub["renk"], opacity=opacity,
                        line=dict(width=2 if glow else 1, color="#ffffff" if glow else "rgba(255,255,255,0.6)")),
            hovertext=sub["hover"] if hover else None, hoverinfo="text" if hover else "skip",
        )

    empty = df.iloc[0:0]
    closest = set(df.nsmallest(3, "mesafe_ay").index)
    all_labels = [df.at[i, "isim"] if i in closest else "" for i in df.index]
    # Üzerine gelme bilgisi tek bir sabit, görünmez katmanda: animasyon karelerinde tekrar etmez.
    fig.add_trace(go.Scatter(x=df["x"].round(2), y=df["y"].round(2), mode="markers",
                             marker=dict(size=(df["boy"] * 1.3).round(1), color="rgba(0,0,0,0)"),
                             hovertext=df["hover"], hoverinfo="text"))
    n_static = len(fig.data)
    initial = [wedge(), sweep(), dots(df, 0.9, all_labels, hover=False), dots(empty, 0.6, hover=False),
               dots(empty, 1, [], 1.6, True, hover=False)]
    for tr in initial:
        fig.add_trace(tr)
    dyn = list(range(n_static, n_static + len(initial)))

    win = 360 / n_frames * 1.5  # parlama penceresi (derece)
    frames = [go.Frame(data=initial, traces=dyn, name="Tümü")]
    for k in range(n_frames):
        a = (k + 1) * 360 / n_frames
        passed = df[df["aci"] <= a - win]
        glow = df[(df["aci"] > a - win) & (df["aci"] <= a)]
        glow_lbl = [f"{r.isim} · {tr_sayi(r.mesafe_ay, 1)} LD" for r in glow.itertuples()]
        when = t0 + pd.Timedelta(seconds=a / 360 * span - 1)  # son kare "ertesi gün 00:00" olmasın
        frames.append(go.Frame(
            data=[wedge(a), sweep(a), dots(df, 0.18, hover=False), dots(passed, 0.6, hover=False),
                  dots(glow, 1, glow_lbl, 1.6, True, hover=False)],
            traces=dyn, name=f"{tr_tarih(when, True)} {when:%H}:00"))
    fig.frames = frames
    names = [f.name for f in frames]

    play = dict(frame=dict(duration=140, redraw=False), fromcurrent=True, transition=dict(duration=0),
                mode="immediate")
    jump = dict(frame=dict(duration=0, redraw=False), transition=dict(duration=0), mode="immediate")
    # "Tümü" tam yeniden çizilir: yeniden çizimsiz geçişte Plotly yeni etiket eklemiyor, eskisini silmiyordu.
    reset = dict(frame=dict(duration=0, redraw=True), transition=dict(duration=0), mode="immediate")
    lim = R * 1.2
    fig.update_layout(
        xaxis=dict(visible=False, range=[-lim, lim]),
        yaxis=dict(visible=False, range=[-lim, lim], scaleanchor="x", scaleratio=1),
        showlegend=False, hovermode="closest",
        updatemenus=[dict(
            type="buttons", direction="left", x=0, y=1.07, xanchor="left", showactive=False,
            bgcolor="#1b2433", bordercolor="#2a3446", font=dict(color="#e2e7ef"),
            buttons=[
                dict(label="▶ Oynat", method="animate", args=[names[1:], play]),
                dict(label="⏸ Durdur", method="animate", args=[[None], jump]),
                dict(label="↺ Tümünü göster", method="animate", args=[["Tümü"], reset]),
            ],
        )],
        sliders=[dict(
            active=0, y=0, len=1, pad=dict(t=10), ticklen=0, font=dict(color="rgba(0,0,0,0)", size=1),
            currentvalue=dict(prefix="Zaman: ", font=dict(color=RADAR_TEXT, size=13)),
            bgcolor=RADAR_RING, activebgcolor="#2ecc71", bordercolor=RADAR_RING,
            steps=[dict(label=nm, method="animate", args=[[nm], reset if nm == "Tümü" else jump]) for nm in names],
        )],
    )
    fig = _dark(fig, 760)
    fig.update_layout(margin=dict(l=10, r=10, t=60, b=10))
    return fig


# ---------------------------------------------------------------------------
# 2) ANİMASYONLU ZAMAN ÇİZELGESİ
# ---------------------------------------------------------------------------
def timeline_animation(df: pd.DataFrame) -> go.Figure:
    """Her karede o güne kadar yaklaşan asteroitler birikerek belirir."""
    df = df.sort_values("tarih").copy()
    df["boy"] = _marker_sizes(df["cap_ort_m"])
    df["renk"] = df["tehlikeli"].map(HAZARD_COLORS)
    days = sorted(df["tarih"].unique())

    def trace(sub):
        return go.Scatter(
            x=sub["tarih"], y=sub["mesafe_ay"], mode="markers",
            marker=dict(size=sub["boy"], color=sub["renk"], line=dict(width=1, color="white"), opacity=0.85),
            hovertext=_hover(sub), hoverinfo="text", name="Asteroitler",
        )

    first = df[df["tarih"] == days[0]]
    fig = go.Figure(data=[trace(first)])
    fig.frames = [go.Frame(data=[trace(df[df["tarih"] <= d])], name=tr_tarih(d)) for d in days]
    pad = pd.Timedelta(hours=12)
    fig.update_layout(
        xaxis=dict(range=[df["tarih"].min() - pad, df["tarih"].max() + pad], title="",
                   tickvals=days, ticktext=[tr_tarih(d) for d in days]),
        yaxis=dict(type="log", range=[np.log10(max(df["mesafe_ay"].min() * 0.7, 0.05)),
                                      np.log10(df["mesafe_ay"].max() * 1.4)], title="Mesafe (LD, log)", dtick=1),
        showlegend=False,
        updatemenus=[dict(type="buttons", x=0, y=1.12, xanchor="left", direction="left", showactive=False,
                          bgcolor="#1b2433", bordercolor="#2a3446", font=dict(color="#e2e7ef"), buttons=[
            dict(label="▶ Oynat", method="animate",
                 args=[None, dict(frame=dict(duration=700, redraw=True), fromcurrent=True, transition=dict(duration=250))]),
            dict(label="⏸ Durdur", method="animate",
                 args=[[None], dict(frame=dict(duration=0, redraw=False), mode="immediate")]),
        ])],
        sliders=[dict(currentvalue=dict(prefix="Gün: "), steps=[
            dict(label=f.name, method="animate", args=[[f.name], dict(frame=dict(duration=0, redraw=True), mode="immediate")])
            for f in fig.frames
        ])],
    )
    fig.add_hline(y=1, line_dash="dash", line_color="gray", annotation_text="Ay (1 LD)")
    return _dark(fig, 520)


# ---------------------------------------------------------------------------
# 3) 3D: YAKIN GEÇİŞ ZAMAN MAKİNESİ + DÜNYA MERKEZLİ GEÇİŞ YOLU
# ---------------------------------------------------------------------------
EARTH_COLOR = "#3fa7ff"


def _asteroid_color(hazardous: bool) -> str:
    # Mavi Dünya'ya ayrıldığı için tehlikesiz asteroit turuncu çizilir
    return "#e74c3c" if hazardous else "#f39c12"


def _days_label(d: float) -> str:
    d = round(d)
    return "en yakın an" if d == 0 else (f"{-d} gün önce" if d < 0 else f"{d} gün sonra")


def flyby_3d(track: dict, el: dict, name: str, hazardous: bool, frame_every_days: float = 2) -> go.Figure:
    """Güneş merkezli 3D: Dünya ve asteroit yörüngelerinde ilerler, aralarındaki mesafe canlı gösterilir."""
    jd, earth, ast, dist = track["jd"], track["earth"], track["ast"], track["dist_ld"]
    jd_ca = track["ca"]["jd"]
    color = _asteroid_color(hazardous)
    step = max(1, int(round(frame_every_days / (jd[1] - jd[0]))))
    idx = list(range(0, len(jd), step))
    k_ca = int(np.argmin(np.abs(jd - jd_ca)))
    if k_ca not in idx:
        idx = sorted(idx + [k_ca])

    fig = go.Figure()
    fig.add_trace(go.Scatter3d(x=[0], y=[0], z=[0], mode="markers", name="Güneş", hoverinfo="name",
                               marker=dict(size=12, color="#ffd60a")))
    # Gezegen yörüngeleri (Dünya belirgin, diğerleri soluk)
    for pname in ("Merkür", "Venüs", "Mars"):
        p = hs.planet_elements(pname)
        x, y, z = hs.orbit_path(p["a"], p["e"], p["i"], p["node"], p["argp"])
        fig.add_trace(go.Scatter3d(x=x, y=y, z=z, mode="lines", name=pname, hoverinfo="name",
                                   line=dict(color=hs.PLANETS[pname]["renk"], width=1), opacity=0.35))
    p = hs.planet_elements("Dünya")
    x, y, z = hs.orbit_path(p["a"], p["e"], p["i"], p["node"], p["argp"])
    fig.add_trace(go.Scatter3d(x=x, y=y, z=z, mode="lines", name="Dünya yörüngesi", hoverinfo="name",
                               line=dict(color=EARTH_COLOR, width=3)))
    x, y, z = hs.orbit_path(el["a"], el["e"], el["i"], el["node"], el["argp"], 500)
    fig.add_trace(go.Scatter3d(x=x, y=y, z=z, mode="lines", name=f"{name} yörüngesi", hoverinfo="name",
                               line=dict(color=color, width=3)))
    n_static = len(fig.data)

    def frame_traces(k: int):
        tail = slice(max(0, k - int(20 / (jd[1] - jd[0]))), k + 1)  # son 20 günlük iz
        e, a = earth[k], ast[k]
        mid = (e + a) / 2
        return [
            go.Scatter3d(x=ast[tail, 0], y=ast[tail, 1], z=ast[tail, 2], mode="lines", hoverinfo="skip",
                         line=dict(color=color, width=7), opacity=0.5),
            go.Scatter3d(x=[e[0], a[0]], y=[e[1], a[1]], z=[e[2], a[2]], mode="lines", hoverinfo="skip",
                         line=dict(color="white", width=3, dash="dash")),
            go.Scatter3d(x=[e[0]], y=[e[1]], z=[e[2]], mode="markers+text", text=["Dünya"],
                         textposition="bottom center", textfont=dict(color=EARTH_COLOR, size=12),
                         marker=dict(size=9, color=EARTH_COLOR, line=dict(width=1, color="white")), hoverinfo="skip"),
            go.Scatter3d(x=[a[0]], y=[a[1]], z=[a[2]], mode="markers+text", text=[name],
                         textposition="top center", textfont=dict(color=color, size=12),
                         marker=dict(size=7, color=color, symbol="diamond", line=dict(width=1, color="white")),
                         hoverinfo="skip"),
            go.Scatter3d(x=[mid[0]], y=[mid[1]], z=[mid[2]], mode="text", text=[f"{tr_sayi(dist[k], 1)} LD"],
                         textfont=dict(color="white", size=13), hoverinfo="skip"),
        ]

    def title(k: int) -> str:
        when = hs.jd_to_datetime(jd[k])
        return (f"<b>{tr_tarih(when, True)} {when.year}</b> · Dünya'ya mesafe: <b>{tr_sayi(dist[k], 1)} LD</b>"
                f" ({tr_sayi(dist[k] * hs.LD_KM / 1e6, 2)} milyon km) · {_days_label(jd[k] - jd_ca)}")

    for tr in frame_traces(k_ca):
        fig.add_trace(tr)
    dyn = list(range(n_static, len(fig.data)))
    fig.frames = [go.Frame(data=frame_traces(k), traces=dyn, name=str(i), layout=dict(title_text=title(k)))
                  for i, k in enumerate(idx)]
    ca_pos = idx.index(k_ca)

    lim = float(np.clip(el["a"] * (1 + el["e"]) * 1.1, 1.3, 3.5))
    axis = dict(showbackground=False, showgrid=False, zeroline=False, showticklabels=False, title="",
                range=[-lim, lim], showspikes=False)
    play = dict(frame=dict(duration=180, redraw=True), fromcurrent=True, transition=dict(duration=0), mode="immediate")
    jump = dict(frame=dict(duration=0, redraw=True), transition=dict(duration=0), mode="immediate")
    fig.update_layout(
        title=dict(text=title(k_ca), x=0.01, y=0.98, font=dict(size=14)),
        scene=dict(xaxis=axis, yaxis=axis, zaxis=dict(axis, range=[-lim / 2, lim / 2]),
                   aspectmode="manual", aspectratio=dict(x=1, y=1, z=0.5), bgcolor="#02030a",
                   camera=dict(eye=dict(x=0.0, y=-1.05, z=0.75))),
        showlegend=False,
        updatemenus=[dict(
            type="buttons", direction="left", x=0, y=1.0, yanchor="bottom", xanchor="left", showactive=False,
            pad=dict(t=30), bgcolor="#1b2433", bordercolor="#2a3446", font=dict(color="#e2e7ef"),
            buttons=[
                dict(label="▶ Oynat", method="animate", args=[[str(i) for i in range(len(idx))], play]),
                dict(label="⏸ Durdur", method="animate", args=[[None], jump]),
                dict(label="◎ En yakın an", method="animate", args=[[str(ca_pos)], jump]),
            ],
        )],
        sliders=[dict(
            active=ca_pos, y=0, len=1, pad=dict(t=0), ticklen=0, font=dict(color="rgba(0,0,0,0)", size=1),
            currentvalue=dict(visible=False),
            steps=[dict(label=str(i), method="animate", args=[[str(i)], jump]) for i in range(len(idx))],
        )],
    )
    fig = _dark(fig, 640)
    fig.update_layout(margin=dict(l=0, r=0, t=90, b=0))
    return fig


def flyby_geocentric(track: dict, name: str, hazardous: bool, mark_every_days: int = 10) -> go.Figure:
    """
    Dünya merkezli geçiş yolu (LD). Düzlem: x = asteroidin hareket yönü, y = en yakın noktaya doğru.
    Böylece en yakın nokta tam olarak (0, en yakın mesafe) olur ve Ay yörüngesiyle doğrudan kıyaslanır.
    """
    pl, jd, dist = track["plane"], track["jd"], track["dist_ld"]
    jd_ca, d_ca = track["ca"]["jd"], track["ca"]["dist_ld"]
    color = _asteroid_color(hazardous)
    rel_days = jd - jd_ca
    hover = [f"{tr_tarih(hs.jd_to_datetime(j), True)} · {tr_sayi(d, 1)} LD<br>{_days_label(r)}"
             for j, d, r in zip(jd, dist, rel_days)]

    fig = go.Figure()
    th = np.linspace(0, 2 * np.pi, 181)
    fig.add_trace(go.Scatter(x=np.cos(th), y=np.sin(th), mode="lines", line=dict(color="#bdc3c7", dash="dash", width=1),
                             hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=pl[:, 0], y=pl[:, 1], mode="lines", line=dict(color=color, width=3),
                             hovertext=hover, hoverinfo="text"))
    # Gün işaretleri
    marks = [i for i, r in enumerate(rel_days) if abs(r - round(r)) < 1e-6 and round(r) % mark_every_days == 0
             and round(r) != 0]
    fig.add_trace(go.Scatter(
        x=pl[marks, 0], y=pl[marks, 1], mode="markers+text", marker=dict(size=6, color=color),
        text=[f"{int(round(rel_days[i])):+d} g" for i in marks], textposition="top center",
        textfont=dict(size=10, color="#a9b3c4"), hoverinfo="skip"))
    # Dünya ve en yakın nokta
    fig.add_trace(go.Scatter(x=[0], y=[0], mode="markers+text", text=["Dünya"], textposition="bottom center",
                             textfont=dict(color="#e2e7ef"), hoverinfo="skip",
                             marker=dict(size=16, color=EARTH_COLOR, line=dict(width=2, color="#9fd3ff"))))
    fig.add_trace(go.Scatter(x=[0, 0], y=[0, d_ca], mode="lines", line=dict(color="white", dash="dot", width=1),
                             hoverinfo="skip"))
    when = hs.jd_to_datetime(jd_ca)
    fig.add_trace(go.Scatter(x=[0], y=[d_ca], mode="markers", marker=dict(size=11, color=color, symbol="diamond",
                                                                          line=dict(width=1, color="white")),
                             hoverinfo="skip"))
    fig.add_annotation(x=0, y=d_ca, text=(f"<b>En yakın: {tr_sayi(d_ca, 2)} LD</b><br>"
                                          f"{tr_sayi(d_ca * hs.LD_KM / 1e6, 2)} milyon km · {tr_tarih(when, True)} {when:%H:%M}"),
                       showarrow=True, arrowcolor="#a9b3c4", ax=70, ay=-40, font=dict(size=11, color="#e2e7ef"),
                       bgcolor="rgba(22,28,51,0.85)", bordercolor="#2a3446")
    # Hareket yönü oku: en yakın noktadan biraz sonra
    k_ca = int(np.argmin(np.abs(jd - jd_ca)))
    k_arrow = min(len(pl) - 1, k_ca + max(2, int(1.5 / (jd[1] - jd[0]))))
    fig.add_annotation(x=pl[k_arrow, 0], y=pl[k_arrow, 1], ax=pl[k_ca, 0], ay=pl[k_ca, 1],
                       xref="x", yref="y", axref="x", ayref="y", text="", showarrow=True,
                       arrowhead=3, arrowsize=1.6, arrowwidth=2, arrowcolor=color)
    fig.add_annotation(x=0.72, y=-0.72, text="Ay yörüngesi", showarrow=False, font=dict(size=10, color="#bdc3c7"),
                       xanchor="left")

    lim = max(d_ca * 2.2, 3.0)
    fig.update_layout(
        xaxis=dict(range=[-lim, lim], title="LD (Ay mesafesi)", zeroline=False, gridcolor="#1c2342"),
        yaxis=dict(range=[-lim * 0.55, lim * 1.15], scaleanchor="x", scaleratio=1, zeroline=False,
                   gridcolor="#1c2342", title=""),
        showlegend=False, hovermode="closest",
    )
    fig = _dark(fig, 640)
    fig.update_layout(margin=dict(l=10, r=10, t=20, b=10))
    return fig


# ---------------------------------------------------------------------------
# 4) ÇARPMA SİMÜLATÖRÜ
# ---------------------------------------------------------------------------
def impact_map(lat: float, lon: float, model: dict, city: str, affected: list[dict] | None = None,
               observer: tuple[str, float, float] | None = None, n_frames: int = 24) -> go.Figure:
    """
    Hasar halkaları, krater, etkilenen şehirler ve (▶ ile) genişleyen şok dalgası cephesi.
    affected: hesaplamalar.affected_cities çıktısı; observer: (isim, enlem, boylam).
    """
    fig = go.Figure()
    for ring in model["yaricaplar"]:
        la, lo = hs.circle_coords(lat, lon, ring["km"])
        fig.add_trace(go.Scattermap(
            lat=la, lon=lo, mode="lines", fill="toself", line=dict(color=ring["renk"], width=2),
            fillcolor=_rgba(ring["renk"], 0.14), hoverinfo="text",
            hovertext=f"{ring['isim']} – {tr_sayi(ring['km'], 1)} km<br>{ring['aciklama']}"))
    if model["krater_m"] > 0:
        la, lo = hs.circle_coords(lat, lon, model["krater_m"] / 2000)
        fig.add_trace(go.Scattermap(lat=la, lon=lo, mode="lines", fill="toself", hoverinfo="text",
                                    hovertext=f"Krater: {tr_sayi(model['krater_m'] / 1000, 2)} km",
                                    line=dict(color="#6e2c00", width=2), fillcolor="rgba(110,44,0,0.75)"))
    if affected:
        others = [a for a in affected if a["km"] > 1]
        fig.add_trace(go.Scattermap(
            lat=[a["lat"] for a in others], lon=[a["lon"] for a in others], mode="markers+text",
            text=[a["sehir"] for a in others], textposition="top right", textfont=dict(size=11, color="#e2e7ef"),
            marker=dict(size=9, color=[a["renk"] for a in others]), hoverinfo="text",
            hovertext=[f"<b>{a['sehir']}</b> · {tr_sayi(a['km'])} km<br>{a['etki']}<br>"
                       f"Şok dalgası: {hs.format_duration(a['sok_varis'])}" for a in others]))
    if observer:
        fig.add_trace(go.Scattermap(lat=[observer[1]], lon=[observer[2]], mode="markers+text",
                                    text=[f"📍 Sen: {observer[0]}"], textposition="bottom right",
                                    textfont=dict(size=13, color="#2ecc71"), hoverinfo="skip",
                                    marker=dict(size=16, color="#2ecc71")))
    fig.add_trace(go.Scattermap(lat=[lat], lon=[lon], mode="markers+text", text=[f"💥 {city}"],
                                textposition="top left", textfont=dict(size=13, color="#ff6b6b"),
                                marker=dict(size=14, color="#ff0000"), hoverinfo="skip"))

    # Şok dalgası cephesi (animasyon): yarıçap = ses hızı × süre (havada patlamada eğik mesafe düzeltmesi)
    biggest = max([r["km"] for r in model["yaricaplar"]] + [model["krater_m"] / 2000, 1.0])
    h_km = model["_burst_m"] / 1000
    t_end = math.hypot(biggest, h_km) / hs.SOUND_SPEED_KMS

    def front(t):
        r = math.sqrt(max((hs.SOUND_SPEED_KMS * t) ** 2 - h_km**2, 0.0))
        la, lo = hs.circle_coords(lat, lon, max(r, 0.01))
        return go.Scattermap(lat=la, lon=lo, mode="lines", line=dict(color="#ffffff", width=3), hoverinfo="skip")

    fig.add_trace(front(0))
    front_idx = len(fig.data) - 1
    times = np.linspace(0, t_end, n_frames)
    fig.frames = [go.Frame(data=[front(t)], traces=[front_idx], name=str(i),
                           layout=dict(title_text=f"Şok dalgası cephesi: çarpmadan {hs.format_duration(t)} sonra"))
                  for i, t in enumerate(times)]

    zoom = float(np.clip(9.3 - np.log2(max(min(biggest, 4000), 0.5)), 1, 13))
    play = dict(frame=dict(duration=250, redraw=True), fromcurrent=True, transition=dict(duration=0), mode="immediate")
    fig.update_layout(
        map=dict(style="carto-darkmatter", center=dict(lat=lat, lon=lon), zoom=zoom),
        showlegend=False, title=dict(text="▶ ile şok dalgasının yayılışını izle", x=0.01, y=0.98, font=dict(size=13)),
        updatemenus=[dict(type="buttons", direction="left", x=0.99, xanchor="right", y=0.99, yanchor="top",
                          showactive=False, bgcolor="#1b2433", bordercolor="#2a3446", font=dict(color="#e2e7ef"),
                          buttons=[dict(label="▶ Oynat", method="animate",
                                        args=[[str(i) for i in range(n_frames)], play]),
                                   dict(label="⏸", method="animate",
                                        args=[[None], dict(frame=dict(duration=0, redraw=False), mode="immediate")])])],
    )
    fig = _dark(fig, 620)
    fig.update_layout(margin=dict(l=0, r=0, t=40, b=0))
    return fig


def impact_cards_html(model: dict) -> str:
    """Tam fizik modeli sonuç kartları (HTML ızgara)."""
    m = model

    def card(icon, title, value, sub, color="#e2e7ef"):
        return (f"<div style='background:#1b2433;border:1px solid #2a3446;border-radius:12px;padding:14px 16px'>"
                f"<div style='color:#8a94a6;font-size:.85em'>{icon} {title}</div>"
                f"<div style='font-size:1.45em;font-weight:700;color:{color};margin:4px 0'>{value}</div>"
                f"<div style='color:#a9b3c4;font-size:.85em;line-height:1.4'>{sub}</div></div>")

    if m["havada_patlama"]:
        entry = card("🌠", "Atmosfere giriş", f"Havada patlama · {tr_sayi(m['patlama_yuksekligi_km'], 1)} km",
                     f"{tr_sayi(m['parcalanma_yuksekligi_km'], 1)} km'de parçalanmaya başlar; yere ulaşmaz, krater açmaz.",
                     "#f5b041")
    elif m["parcalanma_yuksekligi_km"] is not None:
        entry = card("🌠", "Atmosfere giriş", f"Yere ulaşır · {tr_sayi(m['yere_hiz_kms'], 1)} km/s",
                     f"{tr_sayi(m['parcalanma_yuksekligi_km'], 1)} km'de çatlamaya başlar ama dağılmadan iner; "
                     f"enerjinin %{tr_sayi(m['yere_enerji_orani'] * 100)} kadarı yere ulaşır.")
    else:
        entry = card("🌠", "Atmosfere giriş", f"Parçalanmadan iner · {tr_sayi(m['yere_hiz_kms'], 1)} km/s",
                     "Atmosfer bu cismi parçalayacak kadar güçlü değil.")
    energy = card("⚡", "Enerji", hs.format_energy(m["enerji_mt"]), hs.compare_energy(m["enerji_mt"]), "#f39c12")
    if m["krater_m"] > 0:
        crater = card("🕳️", "Krater" + (" (deniz tabanında)" if m["deniz"] else ""),
                      f"{tr_sayi(m['krater_m'] / 1000, 2)} km çap",
                      f"Derinlik ~{tr_sayi(m['krater_derinlik_m'])} m · {hs.compare_crater(m['krater_m'] / 1000)}")
    else:
        crater = card("🕳️", "Krater", "Oluşmaz",
                      "Cisim havada patlıyor." if m["havada_patlama"] else "Su, cismi deniz tabanına ulaşmadan durduruyor.")
    if m["deprem_M"] is not None:
        quake = card("📈", "Deprem", f"{tr_sayi(m['deprem_M'], 1)} büyüklüğünde", hs.compare_quake(m["deprem_M"]), "#bb8fce")
    else:
        quake = card("📈", "Deprem", "Oluşmaz", "Enerji havada açığa çıkıyor.")
    if m["ates_topu_km"] > 0:
        burn = next((r["km"] for r in m["yaricaplar"] if r["isim"] == "3. derece yanık"), m["ates_topu_km"])
        fire = card("🔥", "Ateş topu", f"{tr_sayi(m['ates_topu_km'], 1)} km yarıçap",
                    f"3. derece yanıklar {tr_sayi(burn)} km'ye kadar (açıktaysan).", "#ff6b6b")
    else:
        fire = card("🔥", "Ateş topu", "Oluşmaz",
                    "Havada patlamada ısı kısa sürer." if m["havada_patlama"] else "Çarpma hızı 15 km/s'nin altında.")
    if m["deniz"]:
        e100, e1000 = hs.effects_at(m, 100), hs.effects_at(m, 1000)
        last = card("🌊", "Tsunami", f"Kıyı dalgası {tr_sayi(m['kiyi_dalgasi_m'])} m",
                    f"100 km'de ~{tr_sayi(e100['tsunami_m'], 1)} m · 1.000 km'de ~{tr_sayi(e1000['tsunami_m'], 1)} m "
                    "(açık denizde; kıyıda daha da yükselebilir).", "#48c9b0")
    else:
        widest = m["yaricaplar"][0] if m["yaricaplar"] else None
        last = card("💨", "Şok dalgası", f"{tr_sayi(widest['km'])} km" if widest else "Zayıf",
                    f"{widest['aciklama']} — bu mesafeye kadar." if widest else "Hissedilir hasar yok.", "#5dade2")
    return ("<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:10px'>"
            + entry + energy + crater + quake + fire + last + "</div>")


def observer_timeline_html(events: list[dict], name: str, km: float) -> str:
    """'Ben buradayım' zaman çizelgesi (HTML)."""
    rows = []
    for ev in events:
        rows.append(
            f"<div style='display:flex;gap:14px;align-items:flex-start;margin:0 0 14px'>"
            f"<div style='min-width:86px;text-align:right;color:#8a94a6;font-size:.9em;padding-top:2px'>"
            f"{hs.format_duration(ev['t'])}</div>"
            f"<div style='width:14px;height:14px;border-radius:50%;background:{ev['renk']};margin-top:4px;"
            f"box-shadow:0 0 0 4px {_rgba(ev['renk'], 0.25)};flex:none'></div>"
            f"<div><div style='font-weight:600;color:#e2e7ef'>{ev['baslik']}</div>"
            f"<div style='color:#a9b3c4;font-size:.92em'>{ev['aciklama']}</div></div></div>")
    head = (f"<div style='color:#a9b3c4;margin-bottom:12px'>📍 <b style='color:#2ecc71'>{name}</b> · "
            f"çarpma noktasına {tr_sayi(km)} km</div>")
    return (f"<div style='background:#1b2433;border:1px solid #2a3446;border-radius:12px;padding:16px 18px'>"
            f"{head}{''.join(rows)}</div>")


def energy_comparison(energy_mt: float, name: str) -> go.Figure:
    """Çarpma enerjisini bilinen olaylarla logaritmik ölçekte kıyaslar."""
    items = dict(hs.ENERGY_REFERENCES)
    items[f"☄️ {name}"] = energy_mt
    df = pd.DataFrame({"olay": list(items), "mt": list(items.values())}).sort_values("mt")
    colors = ["#f39c12" if o.startswith("☄️") else "#5d6d7e" for o in df["olay"]]
    fig = go.Figure(go.Bar(x=df["mt"], y=df["olay"], orientation="h", marker_color=colors,
                           text=[hs.format_energy(v) for v in df["mt"]], textposition="outside",
                           hoverinfo="skip"))
    fig.update_layout(title="Enerji kıyaslaması (logaritmik ölçek)",
                      xaxis=dict(type="log", title="Megaton TNT", range=[np.log10(df["mt"].min()) - 0.5,
                                                                         np.log10(df["mt"].max()) + 1.5]))
    return _dark(fig, 400)


# ---------------------------------------------------------------------------
# 5) RİSK GÖSTERGELERİ
# ---------------------------------------------------------------------------
PART_COLORS = {"cap": "#7F77DD", "mesafe": "#1D9E75", "hiz": "#D85A30", "pha": "#E24B4A"}
PART_NAMES = {"cap": "Çap", "mesafe": "Yakınlık", "hiz": "Hız", "pha": "NASA PHA etiketi"}


def _parts(df: pd.DataFrame) -> dict:
    return hs.risk_components(df["cap_ort_m"], df["mesafe_ay"], df["hiz_kms"], df["tehlikeli"])


def score_breakdown(df: pd.DataFrame, top_n: int = 15) -> go.Figure:
    """Dikkat puanını parçalarına ayıran yığılmış yatay çubuklar."""
    top = df.nlargest(top_n, "risk").sort_values("risk")
    parts = _parts(top)
    fig = go.Figure()
    for key, vals in parts.items():
        fig.add_trace(go.Bar(
            x=np.asarray(vals), y=top["isim"], orientation="h", name=PART_NAMES[key],
            marker_color=PART_COLORS[key],
            hovertemplate="<b>%{y}</b><br>" + PART_NAMES[key] + ": %{x:.0f} puan<extra></extra>"))
    fig.add_trace(go.Scatter(
        x=top["risk"] + 2, y=top["isim"], mode="text", text=top["risk"].map(lambda s: f"{s:.0f}"),
        textposition="middle right", textfont=dict(color="#e2e7ef", size=12), hoverinfo="skip", showlegend=False))
    fig.update_layout(barmode="stack", title=f"En dikkat çekici {len(top)} asteroit: puan nereden geliyor?",
                      xaxis=dict(range=[0, 112], title="Dikkat puanı"),
                      legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0))
    fig = _dark(fig, max(420, len(top) * 30 + 120))
    fig.update_layout(margin=dict(l=10, r=10, t=80, b=10))
    return fig


def score_card_html(row) -> str:
    """Seçilen asteroidin puan kartı: büyük sayı, parça çubuğu ve sade açıklama."""
    label, color = hs.risk_level(row["risk"])
    parts = {k: float(v) for k, v in hs.risk_components(
        row["cap_ort_m"], row["mesafe_ay"], row["hiz_kms"], row["tehlikeli"]).items()}
    segs = "".join(
        f"<div title='{PART_NAMES[k]}: {v:.0f}' style='width:{v:.1f}%;background:{PART_COLORS[k]}'></div>"
        for k, v in parts.items() if v > 0.3)
    legend = " · ".join(f"<span style='color:{PART_COLORS[k]}'>■</span> {PART_NAMES[k]} {v:.0f}"
                        for k, v in parts.items())
    lines = "".join(f"<li style='margin-bottom:4px'>{t}</li>" for t in hs.risk_explanation(
        row["cap_ort_m"], row["mesafe_ay"], row["hiz_kms"], bool(row["tehlikeli"])))
    return (
        f"<div style='background:#1b2433;border:1px solid #2a3446;border-radius:12px;padding:16px 18px'>"
        f"<div style='display:flex;align-items:baseline;gap:12px'>"
        f"<span style='font-size:2.4em;font-weight:700;color:{color}'>{row['risk']:.0f}</span>"
        f"<span style='color:#8a94a6'>/ 100</span>"
        f"<span style='margin-left:auto;color:{color};font-weight:600'>{label} dikkat</span></div>"
        f"<div style='display:flex;height:16px;border-radius:4px;overflow:hidden;background:#243045;margin:8px 0 6px'>"
        f"{segs}</div><div style='color:#a9b3c4;font-size:.85em;margin-bottom:12px'>{legend}</div>"
        f"<ul style='color:#cfd6e1;font-size:.95em;padding-left:18px;margin:0'>{lines}</ul></div>")


def hazard_map(df: pd.DataFrame) -> go.Figure:
    """Büyüklük × yakınlık haritası; NASA'nın PHA sınırları (140 m, 0,05 AU) çizgi olarak."""
    x_min = max(df["cap_ort_m"].min() / 2, 1)
    x_max = max(df["cap_ort_m"].max() * 2, 2000)
    y_min = max(df["mesafe_ay"].min() / 2, 0.01)
    y_max = max(df["mesafe_ay"].max() * 2, 100)
    px_, py_ = hs.PHA_DIAMETER_M, hs.PHA_DISTANCE_LD

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[px_, x_max, x_max, px_, px_], y=[y_min, y_min, py_, py_, y_min], fill="toself",
                             mode="lines", line=dict(color="rgba(231,76,60,0.8)", width=1.5, dash="dash"),
                             fillcolor="rgba(231,76,60,0.12)", hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(x=[px_, px_], y=[py_, y_max], mode="lines", hoverinfo="skip", showlegend=False,
                             line=dict(color="rgba(231,76,60,0.45)", width=1, dash="dot")))
    fig.add_trace(go.Scatter(x=[x_min, px_], y=[py_, py_], mode="lines", hoverinfo="skip", showlegend=False,
                             line=dict(color="rgba(231,76,60,0.45)", width=1, dash="dot")))
    for haz, name, color in [(False, "Tehlikesiz", "#8a94a6"), (True, "NASA: potansiyel tehlikeli", "#e74c3c")]:
        sub = df[df["tehlikeli"] == haz]
        if sub.empty:
            continue
        fig.add_trace(go.Scatter(
            x=sub["cap_ort_m"], y=sub["mesafe_ay"], mode="markers", name=name,
            marker=dict(size=_marker_sizes(sub["cap_ort_m"], 8, 22) if len(sub) > 1 else 12, color=color,
                        line=dict(color="#0e1117", width=1), opacity=0.9),
            hovertext=[f"<b>{r.isim}</b><br>Çap ~{tr_sayi(r.cap_ort_m)} m<br>Mesafe {tr_sayi(r.mesafe_ay, 1)} LD"
                       f"<br>Dikkat puanı {r.risk:.0f}" for r in sub.itertuples()], hoverinfo="text"))
    lx, ly = np.log10(px_), np.log10(py_)
    fig.add_annotation(x=lx, y=np.log10(y_max), text=f"{px_} m", showarrow=False, yanchor="top", xanchor="left",
                       font=dict(color="#ff8a80", size=12))
    fig.add_annotation(x=np.log10(x_min), y=ly, text=f"0,05 AU ≈ {tr_sayi(py_, 1)} LD", showarrow=False,
                       yanchor="bottom", xanchor="left", font=dict(color="#ff8a80", size=12))
    fig.add_annotation(x=np.log10(x_max), y=np.log10(y_min), text="<b>büyük ve yakın</b>", showarrow=False,
                       xanchor="right", yanchor="bottom", font=dict(color="#ff8a80", size=13))
    fig.update_layout(
        title="Tehlike haritası: büyüklük × yakınlık",
        xaxis=dict(type="log", title="Ortalama çap (m) →  daha büyük", range=[np.log10(x_min), np.log10(x_max)],
                   tickvals=[1, 10, 100, 1000, 10000], ticktext=["1", "10", "100", "1.000", "10.000"]),
        yaxis=dict(type="log", title="Bu geçişteki mesafe (LD) →  daha uzak", range=[np.log10(y_min), np.log10(y_max)],
                   tickvals=[0.01, 0.1, 1, 10, 100, 1000], ticktext=["0,01", "0,1", "1", "10", "100", "1.000"]),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0))
    fig = _dark(fig, 520)
    fig.update_layout(margin=dict(l=10, r=10, t=80, b=10))
    return fig


def torino_scale_html(current_max: int = 0) -> str:
    """Torino ölçeği şeridi (0-10)."""
    cells = []
    for lo, hi, color, name, desc in hs.TORINO_LEVELS:
        active = lo <= current_max <= hi
        cells.append(
            f"<div style='flex:{hi - lo + 1};background:{color};padding:8px 6px;color:#0e1117;"
            f"{'outline:3px solid #5dade2;outline-offset:-3px;' if active else ''}' title='{desc}'>"
            f"<div style='font-weight:700'>{lo if lo == hi else f'{lo}–{hi}'}</div>"
            f"<div style='font-size:.8em'>{name}</div></div>")
    return ("<div style='display:flex;gap:2px;border-radius:8px;overflow:hidden;text-align:center'>"
            + "".join(cells) + "</div>")


def sentry_cards_html(sdf: pd.DataFrame, n: int = 4) -> str:
    """Palermo ölçeğine göre en öne çıkan Sentry cisimleri."""
    cards = []
    for r in sdf.head(n).itertuples():
        label, color = hs.palermo_text(r.palermo)
        years = f"{r.ilk_yil}" if r.ilk_yil == r.son_yil else f"{r.ilk_yil}–{r.son_yil}"
        cards.append(
            f"<div style='background:#1b2433;border:1px solid #2a3446;border-top:4px solid {color};"
            f"border-radius:12px;padding:12px 14px'>"
            f"<div style='font-weight:600;color:#e2e7ef'>☄️ {r.isim}</div>"
            f"<div style='font-size:1.5em;font-weight:700;color:{color};margin:6px 0 2px'>"
            f"{hs.format_probability(r.olasilik)}</div>"
            f"<div style='color:#8a94a6;font-size:.8em;margin-bottom:6px'>toplam çarpma olasılığı · {years}</div>"
            f"<div style='color:#a9b3c4;font-size:.85em;line-height:1.5'>~{tr_sayi(r.cap_m)} m · "
            f"Palermo {tr_sayi(r.palermo, 2)}<br>{label}</div></div>")
    return ("<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px'>"
            + "".join(cards) + "</div>")


def sentry_scatter(sdf: pd.DataFrame, highlight: set[str] | None = None) -> go.Figure:
    """Sentry listesi: olası çarpma yılı × olasılık, nokta boyutu = çap, renk = Palermo."""
    d = sdf.dropna(subset=["olasilik", "ilk_yil"])
    d = d[d["olasilik"] > 0]
    fig = go.Figure(go.Scatter(
        x=d["ilk_yil"], y=d["olasilik"], mode="markers",
        marker=dict(size=np.clip(np.sqrt(d["cap_m"].fillna(10)) / 1.6, 4, 30), color=d["palermo"],
                    colorscale=[[0, "#2c3e70"], [0.6, "#5dade2"], [0.85, "#f1c40f"], [1, "#e74c3c"]],
                    cmin=-8, cmax=0, opacity=0.75, line=dict(width=0),
                    colorbar=dict(title="Palermo", thickness=12)),
        hovertext=[f"<b>{r.isim}</b><br>Olasılık {hs.format_probability(r.olasilik)}<br>"
                   f"İlk olası çarpma {r.ilk_yil}<br>Çap ~{tr_sayi(r.cap_m)} m<br>Palermo {tr_sayi(r.palermo, 2)}"
                   for r in d.itertuples()], hoverinfo="text", showlegend=False))
    if highlight:
        h = d[d["isim"].isin(highlight) | d["des"].isin(highlight)]
        if not h.empty:
            fig.add_trace(go.Scatter(x=h["ilk_yil"], y=h["olasilik"], mode="markers+text", text=h["isim"],
                                     textposition="top center", textfont=dict(color="#2ecc71"),
                                     marker=dict(size=16, color="rgba(0,0,0,0)", line=dict(color="#2ecc71", width=2)),
                                     hoverinfo="skip", showlegend=False))
    fig.update_layout(title=f"NASA Sentry izleme listesi ({tr_sayi(len(d))} cisim)",
                      xaxis=dict(title="İlk olası çarpma yılı"),
                      yaxis=dict(type="log", title="Çarpma olasılığı", tickvals=[1e-10, 1e-8, 1e-6, 1e-4, 1e-2],
                                 ticktext=["1/10 milyar", "1/100 milyon", "1/1 milyon", "1/10.000", "1/100"]))
    return _dark(fig, 480)


# ---------------------------------------------------------------------------
# 6) TÜRKÇE BİÇİMLENDİRME YARDIMCILARI
# ---------------------------------------------------------------------------
AYLAR = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
GUNLER = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]
DURUM = {True: "Potansiyel tehlikeli", False: "Tehlikesiz"}


def tr_sayi(x: float, ondalik: int = 0) -> str:
    """1234.5 -> '1.234,5' (Türkçe binlik/ondalık ayırıcı)."""
    return f"{x:,.{ondalik}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def tr_tarih(ts, gun_adi: bool = False) -> str:
    ts = pd.Timestamp(ts)
    s = f"{ts.day} {AYLAR[ts.month - 1]}"
    return f"{s} {GUNLER[ts.weekday()]}" if gun_adi else s


def _hover_tr(df: pd.DataFrame) -> list[str]:
    return [
        f"<b>{r.isim}</b>{' ⚠️' if r.tehlikeli else ''}<br>{tr_tarih(r.tarih, True)}"
        f"<br>Çap: ~{tr_sayi(r.cap_ort_m)} m<br>Mesafe: {tr_sayi(r.mesafe_ay, 2)} LD "
        f"({tr_sayi(r.mesafe_km)} km)<br>Hız: {tr_sayi(r.hiz_kms, 1)} km/s"
        for r in df.itertuples()
    ]


# ---------------------------------------------------------------------------
# 7) ÇAP: ÖLÇEKLİ BOYUT GALERİSİ
# ---------------------------------------------------------------------------
# Dikey yapılar (yükseklik, metre) - asteroitlerle aynı ölçekte çizilir.
LANDMARKS = {
    "10 katlı bina": 30,
    "Galata Kulesi": 63,
    "Özgürlük Heykeli": 93,
    "Eyfel Kulesi": 330,
    "Burj Khalifa": 828,
}


def size_gallery(df: pd.DataFrame, n: int = 6) -> go.Figure:
    """En büyük n asteroidi gerçek ölçekte daire, yanlarında tanıdık yapılarla çizer."""
    top = df.nlargest(n, "cap_ort_m")
    biggest = float(top["cap_ort_m"].max())
    # Asteroitlerden çok daha uzun yapılar ölçeği bozar. Etiketler sığsın diye en fazla 3 yapı:
    # öncelik Galata / Eyfel / Burj; hiçbiri sığmıyorsa küçük bir referans yapı.
    fits = {k: v for k, v in LANDMARKS.items() if v <= biggest * 1.3}
    marks = {k: fits[k] for k in ("Galata Kulesi", "Eyfel Kulesi", "Burj Khalifa") if k in fits}
    if not marks:
        marks = {"10 katlı bina": 30}
    H = max(biggest, max(marks.values()))
    slot = H * 0.55  # küçük nesnelerin etiketleri çakışmasın diye asgari yer
    gap = H * 0.15

    fig = go.Figure()
    x = 0.0
    hx, hy, htext = [], [], []

    for name, h in marks.items():
        w = max(h * 0.22, H * 0.05)
        cx = x + max(w, slot) / 2
        # Basit kule silueti: tabanı geniş, tepesi sivri yamuk + anten
        fig.add_shape(type="path", path=(f"M {cx - w / 2} 0 L {cx - w / 6} {h * 0.92} L {cx} {h} "
                                         f"L {cx + w / 6} {h * 0.92} L {cx + w / 2} 0 Z"),
                      fillcolor="#5d6d7e", line=dict(width=0))
        fig.add_annotation(x=cx, y=0, yshift=-14, text=f"{name}<br><span style='color:#8a94a6'>{h} m</span>",
                           showarrow=False, font=dict(size=11, color="#a9b3c4"))
        x += max(w, slot) + gap

    x += gap  # yapılar ile asteroitler arasında biraz boşluk
    for r in top.itertuples():
        d = float(r.cap_ort_m)
        cx = x + max(d, slot) / 2
        color = HAZARD_COLORS[bool(r.tehlikeli)]
        fig.add_shape(type="circle", x0=cx - d / 2, x1=cx + d / 2, y0=0, y1=d,
                      fillcolor=_rgba(color, 0.85), line=dict(color="white", width=1))
        fig.add_annotation(x=cx, y=0, yshift=-14,
                           text=f"<b>{r.isim}</b><br><span style='color:#8a94a6'>~{tr_sayi(d)} m</span>",
                           showarrow=False, font=dict(size=11, color="#e2e7ef"))
        hx.append(cx); hy.append(d / 2)
        htext.append(f"<b>{r.isim}</b><br>Ortalama çap: ~{tr_sayi(d)} m<br>"
                     f"Tahmin aralığı: {tr_sayi(r.cap_min_m)}–{tr_sayi(r.cap_max_m)} m<br>{DURUM[bool(r.tehlikeli)]}")
        x += max(d, slot) + gap

    # Şekillerin üzerine gelince bilgi görünsün diye görünmez noktalar
    fig.add_trace(go.Scatter(x=hx, y=hy, mode="markers", marker=dict(size=30, opacity=0),
                             hovertext=htext, hoverinfo="text", showlegend=False))
    fig.add_shape(type="line", x0=-gap, x1=x, y0=0, y1=0, line=dict(color="#3a4470", width=2))
    fig.update_layout(
        xaxis=dict(visible=False, range=[-gap, x]),
        yaxis=dict(visible=False, range=[-H * 0.3, H * 1.05], scaleanchor="x", scaleratio=1),
        hovermode="closest",
    )
    fig = _dark(fig, 300)
    fig.update_layout(margin=dict(l=0, r=0, t=0, b=0))
    return fig


def size_cards_html(df: pd.DataFrame, compare_fn, n: int = 15) -> str:
    """En büyük n asteroit için sıralı kart listesi (HTML)."""
    import re

    top = df.nlargest(n, "cap_ort_m")
    biggest = float(top["cap_ort_m"].max()) or 1
    cards = []
    for rank, r in enumerate(top.itertuples(), start=1):
        color = HAZARD_COLORS[bool(r.tehlikeli)]
        badge = ("<span style='background:rgba(231,76,60,.18);color:#ff8a7a;font-size:.75em;"
                 "padding:2px 8px;border-radius:10px;margin-left:8px'>⚠️ potansiyel tehlikeli</span>"
                 if r.tehlikeli else "")
        cmp_txt = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", compare_fn(float(r.cap_ort_m)))
        pct = max(float(r.cap_ort_m) / biggest * 100, 1.5)
        cards.append(
            f"<div style='display:flex;gap:14px;align-items:center;background:#1b2433;border:1px solid #2a3446;"
            f"border-radius:12px;padding:12px 16px'>"
            f"<div style='font-size:1.4em;font-weight:700;color:#5d6d9e;min-width:2ch;text-align:right'>{rank}</div>"
            f"<div style='flex:1;min-width:0'>"
            f"<div style='font-weight:600;color:#e2e7ef'>☄️ {r.isim}{badge}</div>"
            f"<div style='color:#a9b3c4;font-size:.88em;margin:2px 0 6px'>~{tr_sayi(r.cap_ort_m)} m "
            f"<span style='color:#6f7aa3'>(tahmin {tr_sayi(r.cap_min_m)}–{tr_sayi(r.cap_max_m)} m)</span> · "
            f"{cmp_txt}</div>"
            f"<div style='height:6px;background:#232b4d;border-radius:3px'>"
            f"<div style='width:{pct:.1f}%;height:6px;background:{color};border-radius:3px'></div></div>"
            f"</div></div>"
        )
    return ("<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(380px,1fr));gap:10px'>"
            + "".join(cards) + "</div>")


# ---------------------------------------------------------------------------
# 8) YAKLAŞMA: MESAFE CETVELİ VE TAKVİM
# ---------------------------------------------------------------------------
ZONE_CLOSE = "rgba(231,76,60,0.20)"   # Ay'dan yakın (< 1 LD)
ZONE_NEAR = "rgba(243,156,18,0.13)"   # 1-10 LD


def distance_ruler(df: pd.DataFrame, label_n: int = 3) -> go.Figure:
    """Dünya solda, Ay 1 LD'de; asteroitler uzaklıklarına göre tek bir log cetvelde."""
    df = df.copy()
    x_min = min(0.1, float(df["mesafe_ay"].min()) * 0.5)
    x_max = max(float(df["mesafe_ay"].max()) * 1.4, 20)
    # Aynı mesafedeki noktalar üst üste binmesin diye id'den türetilen sabit dikey kaydırma
    df["y"] = ((df["id"].astype(int) * 0.6180339887) % 1) * 1.6 - 0.8
    df["boy"] = _marker_sizes(df["cap_ort_m"], 7, 34)

    fig = go.Figure()
    fig.add_vrect(x0=x_min * 0.8, x1=1, fillcolor=ZONE_CLOSE, line_width=0, layer="below")
    fig.add_vrect(x0=1, x1=10, fillcolor=ZONE_NEAR, line_width=0, layer="below")
    # Log eksende annotation x'i log10 cinsindendir; etiketleri bantların ortasına elle koyarız
    for text, x, color in (("Ay'dan yakın", np.log10(np.sqrt(x_min * 0.8 * 1)), "#ff8a7a"),
                           ("10 Ay mesafesi içinde", 0.5, "#f5b041")):
        fig.add_annotation(text=text, x=x, yref="paper", y=0.98, yanchor="top", showarrow=False,
                           font=dict(color=color, size=11))
    fig.add_shape(type="line", x0=x_min * 0.8, x1=x_max, y0=0, y1=0, line=dict(color="#2a3446", width=1))

    for flag in (False, True):
        sub = df[df["tehlikeli"] == flag]
        if sub.empty:
            continue
        fig.add_trace(go.Scatter(
            x=sub["mesafe_ay"], y=sub["y"], mode="markers", name=DURUM[flag],
            marker=dict(size=sub["boy"], color=HAZARD_COLORS[flag], opacity=0.85, line=dict(width=1, color="white")),
            hovertext=_hover_tr(sub), hoverinfo="text",
        ))
    closest = df.nsmallest(label_n, "mesafe_ay")
    fig.add_trace(go.Scatter(x=closest["mesafe_ay"], y=closest["y"], mode="text", text=closest["isim"],
                             textposition=(["top center", "bottom center"] * label_n)[:len(closest)], textfont=dict(size=10, color="#cfd8e3"),
                             hoverinfo="skip", showlegend=False))
    # Dünya ve Ay
    fig.add_trace(go.Scatter(x=[x_min, 1], y=[0, 0], mode="markers+text", text=["Dünya", "Ay"],
                             textposition="bottom center", textfont=dict(size=12, color="#e2e7ef"),
                             marker=dict(size=[26, 12], color=["#3fa7ff", "#bdc3c7"], line=dict(width=0)),
                             hoverinfo="skip", showlegend=False))

    ticks = [v for v in (0.1, 1, 10, 100, 1000) if x_min * 0.8 <= v <= x_max]
    fig.update_layout(
        xaxis=dict(type="log", range=[np.log10(x_min * 0.8), np.log10(x_max)], title="Dünya'dan uzaklık (Ay mesafesi · logaritmik)",
                   tickvals=ticks, ticktext=[f"{tr_sayi(v, 1 if v < 1 else 0)} LD" for v in ticks],
                   showgrid=False, zeroline=False),
        yaxis=dict(visible=False, range=[-1.3, 1.3]),
        legend=dict(orientation="h", y=-0.3), margin=dict(l=10, r=10, t=30, b=10), hovermode="closest",
    )
    return _dark(fig, 340)


def approach_calendar(df: pd.DataFrame) -> go.Figure:
    """Günler yatayda, mesafe dikeyde (log); yakınlık bölgeleri renkli."""
    df = df.copy()
    # Gün içindeki tam saati kullan -> aynı gündeki noktalar yatayda biraz ayrılır
    df["zaman"] = _approach_time(df)
    df["boy"] = _marker_sizes(df["cap_ort_m"], 7, 32)
    y_lo = min(float(df["mesafe_ay"].min()) * 0.6, 0.5)
    y_hi = max(float(df["mesafe_ay"].max()) * 1.6, 20)

    fig = go.Figure()
    fig.add_hrect(y0=y_lo, y1=1, fillcolor=ZONE_CLOSE, line_width=0, layer="below")
    fig.add_hrect(y0=1, y1=10, fillcolor=ZONE_NEAR, line_width=0, layer="below")
    # Log eksende annotation y'si log10 cinsindendir; etiketleri bantların ortasına koy
    for text, y, color in (("Ay'dan yakın", np.log10(np.sqrt(y_lo * 1)), "#ff8a7a"),
                           ("10 Ay mesafesi içinde", np.log10(np.sqrt(10)), "#f5b041")):
        fig.add_annotation(text=text, xref="paper", x=0.005, xanchor="left", y=y, showarrow=False,
                           font=dict(color=color, size=11))
    fig.add_hline(y=1, line_dash="dot", line_color="#bdc3c7", line_width=1)

    for flag in (False, True):
        sub = df[df["tehlikeli"] == flag]
        if sub.empty:
            continue
        fig.add_trace(go.Scatter(
            x=sub["zaman"], y=sub["mesafe_ay"], mode="markers", name=DURUM[flag],
            marker=dict(size=sub["boy"], color=HAZARD_COLORS[flag], opacity=0.85, line=dict(width=1, color="white")),
            hovertext=_hover_tr(sub), hoverinfo="text",
        ))

    days = pd.date_range(df["tarih"].min(), df["tarih"].max(), freq="D")
    step = max(1, int(np.ceil(len(days) / 12)))
    shown = days[::step]
    fig.update_layout(
        xaxis=dict(tickvals=shown + pd.Timedelta(hours=12), ticktext=[tr_tarih(d, True) for d in shown],
                   range=[days[0], days[-1] + pd.Timedelta(days=1)], showgrid=False, title=""),
        yaxis=dict(type="log", range=[np.log10(y_lo), np.log10(y_hi)], title="Mesafe (Ay mesafesi, LD)",
                   tickvals=[v for v in (0.1, 1, 10, 100) if y_lo <= v <= y_hi], gridcolor="#1c2342"),
        legend=dict(orientation="h", y=-0.15), margin=dict(l=10, r=10, t=20, b=10), hovermode="closest",
    )
    # Gün sınırlarına ince ayırıcılar
    for d in days[1:]:
        fig.add_vline(x=d, line_color="#1c2342", line_width=1)
    return _dark(fig, 460)


def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha})"


# ---------------------------------------------------------------------------
# 9) İSTATİSTİKLER: REKORLAR, DAĞILIMLAR, BÜYÜK RESİM
# ---------------------------------------------------------------------------
def records_html(df: pd.DataFrame) -> str:
    """Rekor kartları (en büyük, en hızlı, en yakın, en yoğun gün)."""
    rec = hs.records(df)

    def card(icon, title, value, sub, color="#e2e7ef"):
        return (f"<div style='background:#1b2433;border:1px solid #2a3446;border-radius:12px;padding:12px 14px'>"
                f"<div style='color:#8a94a6;font-size:.85em'>{icon} {title}</div>"
                f"<div style='font-size:1.5em;font-weight:700;color:{color};margin:2px 0'>{value}</div>"
                f"<div style='color:#a9b3c4;font-size:.85em'>{sub}</div></div>")

    b, f, n = rec["en_buyuk"], rec["en_hizli"], rec["en_yakin"]
    day, cnt = rec["yogun_gun"]
    cards = [
        card("🏔️", "En büyük", f"~{tr_sayi(b['cap_ort_m'])} m", f"☄️ {b['isim']}", "#f39c12"),
        card("⚡", "En hızlı", f"{tr_sayi(f['hiz_kms'], 1)} km/s", f"☄️ {f['isim']}", "#5dade2"),
        card("🎯", "En yakın", f"{tr_sayi(n['mesafe_ay'], 1)} LD", f"☄️ {n['isim']} · {tr_tarih(n['tarih'])}", "#2ecc71"),
        card("📅", "En yoğun gün", f"{tr_tarih(day, True)}", f"{cnt} asteroit geçti", "#bb8fce"),
    ]
    return ("<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px'>"
            + "".join(cards) + "</div>")


def summary_html(sentences: list[str]) -> str:
    """Özet cümlelerini (markdown **kalın** destekli) kutu içinde listeler."""
    items = "".join(
        "<li style='margin-bottom:6px'>" + re.sub(r"\*\*(.+?)\*\*", r"<b style='color:#e2e7ef'>\1</b>", s) + "</li>"
        for s in sentences)
    return ("<div style='background:#1b2433;border:1px solid #2a3446;border-left:4px solid #7F77DD;"
            "border-radius:0 12px 12px 0;padding:14px 18px'><ul style='margin:0;padding-left:18px;"
            f"color:#c5cdd9;line-height:1.6'>{items}</ul></div>")


def daily_counts(df: pd.DataFrame) -> go.Figure:
    """Günlük geçiş sayısı (tehlikeliler istiflenmiş), Türkçe tarih ve ortalama çizgisi."""
    days = pd.date_range(df["tarih"].dt.normalize().min(), df["tarih"].dt.normalize().max(), freq="D")
    fig = go.Figure()
    for haz in (False, True):
        sub = df[df["tehlikeli"] == haz]
        cnt = sub.groupby(sub["tarih"].dt.normalize()).size().reindex(days, fill_value=0)
        fig.add_trace(go.Bar(x=[tr_tarih(d, True) for d in days], y=cnt.values, name=DURUM[haz],
                             marker_color=HAZARD_COLORS[haz],
                             hovertemplate="%{x}<br>%{y} asteroit<extra>" + DURUM[haz] + "</extra>"))
    avg = len(df) / len(days)
    fig.add_hline(y=avg, line=dict(color="#f1c40f", dash="dash", width=1.5),
                  annotation_text=f"ortalama {tr_sayi(avg, 1)}", annotation_position="top left",
                  annotation_font_color="#f1c40f")
    fig.update_layout(barmode="stack", title="Her gün kaç asteroit geçti?", yaxis_title="Asteroit sayısı",
                      legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0))
    fig = _dark(fig, 380)
    fig.update_layout(margin=dict(l=10, r=10, t=80, b=10))
    return fig


def size_classes_chart(df: pd.DataFrame) -> go.Figure:
    """Boyut sınıflarına göre asteroit sayısı (tanıdık yapılarla)."""
    labels = [c[1] for c in hs.SIZE_CLASSES]
    descs = {c[1]: c[2] for c in hs.SIZE_CLASSES}
    cls = df["cap_ort_m"].map(hs.size_class)
    fig = go.Figure()
    for haz in (False, True):
        cnt = cls[df["tehlikeli"] == haz].value_counts().reindex(labels, fill_value=0)
        fig.add_trace(go.Bar(y=labels, x=cnt.values, orientation="h", name=DURUM[haz],
                             marker_color=HAZARD_COLORS[haz],
                             hovertext=[f"<b>{lb}</b><br>{descs[lb]}<br>{v} asteroit" for lb, v in zip(labels, cnt.values)],
                             hoverinfo="text"))
    total = cls.value_counts().reindex(labels, fill_value=0)
    fig.add_trace(go.Scatter(y=labels, x=total.values + max(total.max(), 1) * 0.03, mode="text",
                             text=[str(v) for v in total.values], textposition="middle right",
                             textfont=dict(color="#e2e7ef"), hoverinfo="skip", showlegend=False))
    fig.update_layout(barmode="stack", title="Ne büyüklükteler?",
                      xaxis=dict(title="Asteroit sayısı", range=[0, max(total.max(), 1) * 1.15]),
                      yaxis=dict(autorange="reversed"), legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0))
    fig = _dark(fig, 360)
    fig.update_layout(margin=dict(l=10, r=10, t=80, b=10))
    return fig


def speed_chart(df: pd.DataFrame) -> go.Figure:
    """Hız dağılımı, tanıdık hızlarla referans çizgileri."""
    fig = go.Figure()
    for haz in (False, True):
        sub = df[df["tehlikeli"] == haz]
        fig.add_trace(go.Histogram(x=sub["hiz_kms"], xbins=dict(start=0, size=2.5), name=DURUM[haz],
                                   marker_color=HAZARD_COLORS[haz],
                                   hovertemplate="%{x} km/s<br>%{y} asteroit<extra></extra>"))
    top = max(df["hiz_kms"].max(), 31)
    for i, (v, label) in enumerate(hs.SPEED_REFERENCES):
        fig.add_vline(x=v, line=dict(color="#f1c40f", dash="dot", width=1.5))
        fig.add_annotation(x=v, y=1 - i * 0.09, yref="paper", text=f"{label} ({tr_sayi(v, 1)})", showarrow=False,
                           xanchor="left", font=dict(color="#f1c40f", size=11), bgcolor="rgba(11,15,30,0.75)")
    fig.update_layout(barmode="stack", title="Ne kadar hızlılar?",
                      xaxis=dict(title="Dünya'ya göre hız (km/s)", range=[0, top + 2]), yaxis_title="Asteroit sayısı",
                      legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0))
    fig = _dark(fig, 360)
    fig.update_layout(margin=dict(l=10, r=10, t=80, b=10))
    return fig


def cad_monthly(cad: pd.DataFrame, highlight: tuple | None = None) -> go.Figure:
    """Ay'dan yakın geçişlerin aylık sayısı; seçili veri aralığının ayları vurgulu."""
    months = cad["tarih"].dt.to_period("M")
    rng = pd.period_range(months.min(), months.max(), freq="M")
    cnt = months.value_counts().reindex(rng, fill_value=0)
    hl = set()
    if highlight:
        hl = set(pd.period_range(pd.Timestamp(highlight[0]).to_period("M"),
                                 pd.Timestamp(highlight[1]).to_period("M"), freq="M"))
    current = pd.Timestamp.today().to_period("M")
    colors = ["#3fa7ff" if p in hl else "#2c4a7a" for p in rng]
    labels = [f"{AYLAR[p.month - 1]} {str(p.year)[2:]}" + (" (sürüyor)" if p == current else "") for p in rng]
    fig = go.Figure(go.Bar(x=labels, y=cnt.values, marker_color=colors, text=cnt.values, textposition="outside",
                           marker_pattern_shape=["/" if p == current else "" for p in rng],
                           hovertemplate="%{x}: %{y} geçiş<extra></extra>"))
    full = cnt[[p != current for p in rng]]
    avg = full.mean() if len(full) else cnt.mean()
    fig.add_hline(y=avg, line=dict(color="#f1c40f", dash="dash", width=1.5),
                  annotation_text=f"aylık ortalama {tr_sayi(avg, 1)}", annotation_position="top left",
                  annotation_font_color="#f1c40f")
    fig.update_layout(title="Her ay kaç cisim Ay'dan yakın geçti?",
                      yaxis=dict(title="Geçiş sayısı", range=[0, cnt.max() * 1.25]))
    return _dark(fig, 360)


def cad_list_html(cad: pd.DataFrame, n: int = 5, by: str = "mesafe_ay") -> str:
    """Yakın geçiş listesi (by='mesafe_ay' -> en yakınlar, by='tarih' -> tarih sırası)."""
    rows_df = cad.nsmallest(n, "mesafe_ay") if by == "mesafe_ay" else cad.sort_values("tarih").head(n)
    rows = []
    for i, r in enumerate(rows_df.itertuples(), 1):
        km = r.mesafe_ay * hs.LD_KM
        if r.mesafe_ay < hs.GEO_ORBIT_LD:
            note = " · <span style='color:#f5b041'>uydu yörüngesinin içinden</span>"
        elif r.mesafe_ay < 1:
            note = " · <span style='color:#f5b041'>Ay'dan yakın</span>"
        else:
            note = ""
        rows.append(
            "<div style='display:flex;gap:12px;align-items:center;padding:8px 0;border-bottom:1px solid #243045'>"
            "<div style='width:26px;height:26px;border-radius:50%;background:#243045;color:#a9b3c4;display:flex;"
            f"align-items:center;justify-content:center;font-size:.85em;flex:none'>{i}</div>"
            f"<div style='flex:1'><div style='color:#e2e7ef;font-weight:600'>☄️ {r.isim}</div>"
            f"<div style='color:#8a94a6;font-size:.85em'>{r.tarih.day} {AYLAR[r.tarih.month - 1]} {r.tarih.year} · "
            f"~{tr_sayi(r.cap_m)} m · {tr_sayi(r.hiz_kms, 1)} km/s{note}</div></div>"
            f"<div style='text-align:right'><div style='color:#2ecc71;font-weight:700'>{tr_sayi(km)} km</div>"
            f"<div style='color:#8a94a6;font-size:.8em'>{tr_sayi(r.mesafe_ay, 3)} LD</div></div></div>")
    return ("<div style='background:#1b2433;border:1px solid #2a3446;border-radius:12px;padding:6px 16px'>"
            + "".join(rows) + "</div>")


# ---------------------------------------------------------------------------
# 10) VERİ TABLOSU: KİMLİK KARTI VE YAKLAŞMA GEÇMİŞİ
# ---------------------------------------------------------------------------
def _badge(text: str, color: str) -> str:
    return (f"<span style='background:{_rgba(color, 0.18)};color:{color};border:1px solid {_rgba(color, 0.45)};"
            f"padding:2px 10px;border-radius:999px;font-size:.82em;margin-right:6px;white-space:nowrap'>{text}</span>")


def id_card_html(row, orbit: dict | None = None) -> str:
    """Seçilen asteroidin kimlik kartı (rozetler + temel bilgiler + yörünge)."""
    badges = []
    if row["tehlikeli"]:
        badges.append(_badge("⚠️ Potansiyel tehlikeli", "#e74c3c"))
    else:
        badges.append(_badge("✅ Tehlikesiz", "#2ecc71"))
    if row.get("sentry"):
        badges.append(_badge("🛰️ Sentry izleme listesinde", "#f1c40f"))
    if orbit and orbit.get("sinif"):
        badges.append(_badge(f"🪐 {orbit['sinif']}", "#bb8fce"))
    badges.append(_badge(f"📏 {hs.size_class(row['cap_ort_m'])} sınıfı", "#5dade2"))
    label, color = hs.risk_level(row["risk"])
    badges.append(_badge(f"Dikkat {row['risk']:.0f}/100", color))

    def stat(title, value, sub=""):
        return (f"<div><div style='color:#8a94a6;font-size:.8em'>{title}</div>"
                f"<div style='color:#e2e7ef;font-weight:600;font-size:1.1em'>{value}</div>"
                f"<div style='color:#8a94a6;font-size:.8em'>{sub}</div></div>")

    when = row["tam_zaman"] or ""
    stats = [
        stat("Tahmini çap", f"{tr_sayi(row['cap_min_m'])}–{tr_sayi(row['cap_max_m'])} m",
             f"ortalama ~{tr_sayi(row['cap_ort_m'])} m"),
        stat("Bu geçişteki mesafe", f"{tr_sayi(row['mesafe_ay'], 2)} LD", f"{tr_sayi(row['mesafe_km'])} km"),
        stat("Hız", f"{tr_sayi(row['hiz_kms'], 1)} km/s", f"{tr_sayi(row['hiz_kmh'])} km/sa"),
        stat("Yaklaşma", f"{tr_tarih(row['tarih'])} {pd.Timestamp(row['tarih']).year}",
             GUNLER[pd.Timestamp(row["tarih"]).weekday()] + (f" · {when.split(' ')[-1]}" if " " in when else "")),
        stat("Mutlak parlaklık (H)", tr_sayi(row["parlaklik_H"], 1), "küçük H = büyük cisim"),
    ]
    if orbit:
        per = orbit.get("periyot_gun")
        stats.append(stat("Güneş etrafında bir tur", f"{tr_sayi(per / 365.25, 2)} yıl" if per else "-",
                          f"{tr_sayi(per)} gün" if per else ""))
        if orbit.get("moid_au") is not None:
            moid_ld = orbit["moid_au"] * hs.AU_KM / hs.LD_KM
            stats.append(stat("MOID (yörüngeler arası en kısa mesafe)", f"{tr_sayi(orbit['moid_au'], 4)} AU",
                              f"≈ {tr_sayi(moid_ld, 1)} LD"))
        if orbit.get("gunberi_au") is not None:
            stats.append(stat("Güneş'e en yakın / en uzak", f"{tr_sayi(orbit['gunberi_au'], 2)} / "
                              f"{tr_sayi(orbit['gunote_au'], 2)} AU", "Dünya = 1 AU"))
    return (
        "<div style='background:#1b2433;border:1px solid #2a3446;border-radius:14px;padding:16px 20px'>"
        f"<div style='display:flex;align-items:center;gap:12px;flex-wrap:wrap'>"
        f"<div style='font-size:1.5em;font-weight:700;color:#e2e7ef'>☄️ {row['isim']}</div>"
        f"<a href='{row['jpl_url']}' target='_blank' style='margin-left:auto;color:#5dade2;font-size:.9em'>"
        "NASA JPL sayfası ↗</a></div>"
        f"<div style='margin:10px 0 14px;line-height:2'>{''.join(badges)}</div>"
        "<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px'>"
        + "".join(stats) + "</div></div>")


def history_timeline(hist: pd.DataFrame, name: str, current_date=None) -> go.Figure:
    """1900-2200 arası tüm Dünya yakın geçişleri: geçmiş gri, gelecek mavi, en yakını halkalı, bugün çizgili."""
    today = pd.Timestamp.today().normalize()
    past = hist["tarih"] < today
    fig = go.Figure()
    for mask, label, color in [(past, "Geçmiş", "#8a94a6"), (~past, "Gelecek", "#3fa7ff")]:
        sub = hist[mask]
        if sub.empty:
            continue
        fig.add_trace(go.Scatter(
            x=sub["tarih"], y=sub["mesafe_ay"], mode="markers", name=label,
            marker=dict(size=11, color=color, line=dict(color="#131a26", width=1)),
            hovertext=[f"{d.day} {AYLAR[d.month - 1]} {d.year}<br>{tr_sayi(m, 2)} LD ({tr_sayi(m * hs.LD_KM)} km)"
                       f"<br>{tr_sayi(v, 1)} km/s" for d, m, v in zip(sub["tarih"], sub["mesafe_ay"], sub["hiz_kms"])],
            hoverinfo="text"))
    best = hist.loc[hist["mesafe_ay"].idxmin()]
    fig.add_trace(go.Scatter(x=[best["tarih"]], y=[best["mesafe_ay"]], mode="markers+text",
                             text=[f"en yakın: {best['tarih'].year}"], textposition="bottom center",
                             textfont=dict(color="#ff6b6b"), hoverinfo="skip", showlegend=False,
                             marker=dict(size=22, color="rgba(0,0,0,0)", line=dict(color="#ff6b6b", width=2))))
    if current_date is not None:
        cur = hist.iloc[(hist["tarih"] - pd.Timestamp(current_date)).abs().argsort()[:1]]
        fig.add_trace(go.Scatter(x=cur["tarih"], y=cur["mesafe_ay"], mode="markers", hoverinfo="skip",
                                 showlegend=False, marker=dict(size=20, color="rgba(0,0,0,0)",
                                                               line=dict(color="#2ecc71", width=2))))
    fig.add_vline(x=today, line=dict(color="#2ecc71", dash="dot", width=1.5))
    fig.add_annotation(x=today, y=1, yref="paper", text="bugün", showarrow=False, xanchor="left",
                       font=dict(color="#2ecc71"))
    if hist["mesafe_ay"].min() < 3:
        fig.add_hline(y=1, line=dict(color="#f5b041", dash="dash", width=1),
                      annotation_text="Ay'ın uzaklığı", annotation_font_color="#f5b041")
    fig.update_layout(title=f"{name}: 1900–2200 arası Dünya'ya yakın geçişleri",
                      xaxis_title="Yıl", yaxis=dict(title="Mesafe (LD)", rangemode="tozero"),
                      legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0))
    fig = _dark(fig, 420)
    fig.update_layout(margin=dict(l=10, r=10, t=80, b=10))
    return fig


# ---------------------------------------------------------------------------
# 11) GENEL GÖRÜNÜM VE ANA SAYFA
# ---------------------------------------------------------------------------
# Sakin, okunaklı düzen: içerik genişliği sınırlı (uzun satırlar göz yorar), satır aralığı rahat.
APP_CSS = """
<style>
.block-container {padding-top: 4.75rem; max-width: 1280px;}
.stMarkdown p, .stMarkdown li {line-height: 1.65;}
h1, h2, h3 {letter-spacing: -0.01em;}
[data-testid="stCaptionContainer"] {color: #97a1b3;}
/* Üst menü: büyük, kolay tıklanır sekmeler; açık sayfa vurgulu */
[data-testid="stTopNavLinkContainer"] {margin-right: 6px;}
[data-testid="stTopNavLink"] {height: 42px; padding: 0 16px; border-radius: 10px; gap: 8px;
  border: 1px solid transparent; transition: background .15s;}
[data-testid="stTopNavLink"] p {font-size: 1.08rem; font-weight: 500; color: #c5cdd9;}
[data-testid="stTopNavLink"] [data-testid="stIconMaterial"] {font-size: 1.35rem; color: #8a94a6;}
[data-testid="stTopNavLink"]:hover {background: #1b2433;}
[data-testid="stTopNavLink"][aria-current="page"] {background: rgba(122,162,247,.14); border-color: rgba(122,162,247,.45);}
[data-testid="stTopNavLink"][aria-current="page"] p {color: #e2e7ef; font-weight: 600;}
[data-testid="stTopNavLink"][aria-current="page"] [data-testid="stIconMaterial"] {color: #8ab4ff;}
</style>
"""

CARD_BG, CARD_BORDER = "#1b2433", "#2a3446"
TEXT, TEXT_2, TEXT_3 = "#e2e7ef", "#a9b3c4", "#8a94a6"


def home_hero_html(fdf: pd.DataFrame, nearest) -> str:
    """Ana sayfa başlığı: tek cümlelik özet."""
    start, end = fdf["tarih"].min(), fdf["tarih"].max()
    span = (f"{start.day}–{end.day} {AYLAR[end.month - 1]} {end.year}" if start.month == end.month
            else f"{tr_tarih(start)} – {tr_tarih(end)} {end.year}")
    return (
        "<div style='margin:6px 0 18px'>"
        f"<div style='color:{TEXT_3};font-size:.95em;margin-bottom:6px'>☄️ Asteroit Takip · {span}</div>"
        f"<h1 style='margin:0 0 8px;font-size:2.1rem;line-height:1.25;color:{TEXT}'>"
        f"Bu dönemde <span style='color:#8ab4ff'>{len(fdf)} asteroit</span> Dünya'nın yanından geçiyor</h1>"
        f"<div style='color:{TEXT_2};font-size:1.08em'>En yakını <b style='color:{TEXT}'>{nearest['isim']}</b>: "
        f"{tr_sayi(nearest['mesafe_ay'], 1)} Ay mesafesi ({tr_sayi(nearest['mesafe_km'])} km), "
        f"{tr_tarih(nearest['tarih'], True)}. Hiçbiri Dünya'ya çarpmayacak.</div></div>")


def home_kpis_html(fdf: pd.DataFrame) -> str:
    """Dört sade sayı kartı."""
    k = int(fdf["tehlikeli"].sum())
    big = fdf.loc[fdf["cap_ort_m"].idxmax()]
    fast = fdf.loc[fdf["hiz_kms"].idxmax()]
    items = [
        ("Asteroit", f"{len(fdf)}", "seçili dönemde"),
        ("Potansiyel tehlikeli", f"{k}", "NASA sınıflandırması"),
        ("En büyük", f"~{tr_sayi(big['cap_ort_m'])} m", big["isim"]),
        ("En hızlı", f"{tr_sayi(fast['hiz_kms'], 1)} km/s", fast["isim"]),
    ]
    cells = "".join(
        f"<div style='background:{CARD_BG};border:1px solid {CARD_BORDER};border-radius:12px;padding:14px 16px'>"
        f"<div style='color:{TEXT_3};font-size:.88em'>{t}</div>"
        f"<div style='color:{TEXT};font-size:1.6em;font-weight:600;margin:2px 0'>{v}</div>"
        f"<div style='color:{TEXT_3};font-size:.85em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis'>{s}</div>"
        "</div>" for t, v, s in items)
    return ("<div style='display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;"
            f"margin-bottom:8px'>{cells}</div>")


def highlight_html(label: str, name: str, value: str, sub: str, hazardous: bool) -> str:
    """Öne çıkan asteroit kartının içeriği (çerçeveyi Streamlit konteyneri çizer)."""
    tag = (" <span style='color:#ef6461;font-size:.8em;border:1px solid rgba(239,100,97,.45);border-radius:999px;"
           "padding:1px 8px;margin-left:4px'>tehlikeli</span>") if hazardous else ""
    return (f"<div style='color:{TEXT_3};font-size:.9em'>{label}</div>"
            f"<div style='color:{TEXT};font-weight:600;font-size:1.1em;margin:4px 0 2px'>{name}{tag}</div>"
            f"<div style='color:#8ab4ff;font-size:1.35em;font-weight:600'>{value}</div>"
            f"<div style='color:{TEXT_2};font-size:.9em;margin-top:4px;min-height:2.8em'>{sub}</div>")


def nav_card_html(icon: str, title: str, desc: str) -> str:
    return (f"<div style='font-size:1.6em'>{icon}</div>"
            f"<div style='color:{TEXT};font-weight:600;font-size:1.1em;margin:4px 0'>{title}</div>"
            f"<div style='color:{TEXT_2};font-size:.92em;line-height:1.55;min-height:4.6em'>{desc}</div>")
