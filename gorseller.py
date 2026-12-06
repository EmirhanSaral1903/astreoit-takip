"""
gorseller.py
------------
Plotly grafiklerini üreten fonksiyonlar. app.py sadece bu fonksiyonları çağırır;
böylece arayüz kodu kısa ve okunur kalır.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

import hesaplamalar as hs

DARK_BG = "#0b0f1e"
HAZARD_COLORS = {True: "#e74c3c", False: "#3fa7ff"}


def _dark(fig: go.Figure, height: int = 550) -> go.Figure:
    fig.update_layout(
        template="plotly_dark", paper_bgcolor=DARK_BG, plot_bgcolor=DARK_BG,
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
# 1) RADAR EKRANI (animasyonlu)
# ---------------------------------------------------------------------------
def radar_figure(df: pd.DataFrame) -> go.Figure:
    """
    Dünya merkezde; asteroitler Dünya'ya olan uzaklıklarına (LD, log ölçek) göre dizilir.
    NeoWs yön bilgisi vermediği için açı temsilidir (her asteroide sabit bir açı atanır).
    Alt kısımdaki kaydırıcı / ▶ ile günler arasında gezilir.
    """
    df = df.copy()
    df["aci"] = (df["id"].astype(int) * 137.508) % 360  # altın açı -> eşit dağılım
    df["boy"] = _marker_sizes(df["cap_ort_m"])
    df["renk"] = df["tehlikeli"].map(HAZARD_COLORS)
    df["gun"] = df["tarih"].dt.strftime("%d.%m.%Y")
    r_max = max(df["mesafe_ay"].max() * 1.3, 2)

    def asteroid_trace(sub: pd.DataFrame) -> go.Scatterpolar:
        return go.Scatterpolar(
            r=sub["mesafe_ay"], theta=sub["aci"], mode="markers+text",
            text=sub["isim"].where(sub["cap_ort_m"] >= sub["cap_ort_m"].quantile(0.8), ""),
            textposition="top center", textfont=dict(size=10, color="#cfd8e3"),
            marker=dict(size=sub["boy"], color=sub["renk"], line=dict(width=1, color="white"), opacity=0.9),
            hovertext=_hover(sub), hoverinfo="text", name="Asteroitler",
        )

    theta = np.linspace(0, 360, 181)
    static = [
        # Radar halkaları için tarama efekti (dekoratif yeşil koni)
        go.Scatterpolar(r=[0.1, r_max, r_max, 0.1], theta=[0, 0, 25, 25], fill="toself",
                        fillcolor="rgba(46,204,113,0.10)", line=dict(width=0), hoverinfo="skip", showlegend=False),
        go.Scatterpolar(r=np.ones_like(theta), theta=theta, mode="lines", name="Ay'ın yörüngesi (1 LD)",
                        line=dict(color="#bdc3c7", dash="dot"), hoverinfo="name"),
        go.Scatterpolar(r=[0.1], theta=[0], mode="markers+text", text=["🌍"], textfont=dict(size=26),
                        marker=dict(size=1, color="rgba(0,0,0,0)"), name="Dünya", hoverinfo="name", showlegend=False),
    ]
    fig = go.Figure(data=static + [asteroid_trace(df)])
    asteroid_idx = len(static)

    days = sorted(df["tarih"].unique())
    labels = ["Tümü"] + [pd.Timestamp(d).strftime("%d.%m.%Y") for d in days]
    frames = [go.Frame(data=[asteroid_trace(df)], traces=[asteroid_idx], name="Tümü")]
    for d, lab in zip(days, labels[1:]):
        frames.append(go.Frame(data=[asteroid_trace(df[df["tarih"] == d])], traces=[asteroid_idx], name=lab))
    fig.frames = frames

    fig.update_layout(
        polar=dict(
            bgcolor="#06210f",
            radialaxis=dict(type="log", range=[-1, np.log10(r_max)], gridcolor="#1e8449",
                            tickfont=dict(color="#7dcea0"), title=dict(text="LD")),
            angularaxis=dict(gridcolor="#1e8449", showticklabels=False),
        ),
        showlegend=True, legend=dict(orientation="h", y=-0.05),
        updatemenus=[dict(
            type="buttons", direction="left", x=0.0, y=1.08, showactive=False,
            buttons=[
                dict(label="▶ Oynat", method="animate",
                     args=[labels[1:], dict(frame=dict(duration=900, redraw=True), fromcurrent=False, transition=dict(duration=300))]),
                dict(label="⏸ Durdur", method="animate",
                     args=[[None], dict(frame=dict(duration=0, redraw=False), mode="immediate")]),
            ],
        )],
        sliders=[dict(
            active=0, y=-0.02, currentvalue=dict(prefix="Gün: ", font=dict(color="#7dcea0")),
            steps=[dict(label=lab, method="animate",
                        args=[[lab], dict(frame=dict(duration=0, redraw=True), mode="immediate")]) for lab in labels],
        )],
    )
    return _dark(fig, 720)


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
                          bgcolor="#161c33", bordercolor="#2c3566", font=dict(color="#e8ecf5"), buttons=[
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
# 3) 3D GÜNEŞ SİSTEMİ
# ---------------------------------------------------------------------------
def solar_system_3d(asteroids: list[dict], show_jupiter: bool = False) -> go.Figure:
    """
    asteroids: [{"isim": str, "el": hesaplamalar.asteroid_elements(...), "tehlikeli": bool}, ...]
    Gezegenler ve asteroitlerin yörüngeleri ile BUGÜNKÜ konumları çizilir.
    """
    fig = go.Figure()
    # Güneş
    fig.add_trace(go.Scatter3d(x=[0], y=[0], z=[0], mode="markers", name="Güneş",
                               marker=dict(size=14, color="#ffd60a", line=dict(width=0))))

    planets = [p for p in hs.PLANETS if show_jupiter or p != "Jüpiter"]
    for name in planets:
        el = hs.planet_elements(name)
        style = hs.PLANETS[name]
        x, y, z = hs.orbit_path(el["a"], el["e"], el["i"], el["node"], el["argp"])
        fig.add_trace(go.Scatter3d(x=x, y=y, z=z, mode="lines", name=f"{name} yörüngesi",
                                   line=dict(color=style["renk"], width=2), opacity=0.5, showlegend=False,
                                   hoverinfo="skip"))
        px_, py_, pz_ = hs.position_at(el["a"], el["e"], el["i"], el["node"], el["argp"], el["M0"], el["epoch"], el["n"])
        fig.add_trace(go.Scatter3d(x=[px_], y=[py_], z=[pz_], mode="markers+text", text=[name],
                                   textposition="top center", name=name,
                                   marker=dict(size=style["boy"], color=style["renk"])))

    palette = ["#ff4d6d", "#c77dff", "#80ffdb", "#ffbe0b", "#fb5607"]
    for k, ast in enumerate(asteroids):
        el = ast["el"]
        color = palette[k % len(palette)]
        x, y, z = hs.orbit_path(el["a"], el["e"], el["i"], el["node"], el["argp"], 500)
        fig.add_trace(go.Scatter3d(x=x, y=y, z=z, mode="lines", name=f"☄️ {ast['isim']}",
                                   line=dict(color=color, width=4, dash="dash" if not ast["tehlikeli"] else "solid")))
        px_, py_, pz_ = hs.position_at(el["a"], el["e"], el["i"], el["node"], el["argp"], el["M0"], el["epoch"], el["n"])
        fig.add_trace(go.Scatter3d(x=[px_], y=[py_], z=[pz_], mode="markers+text", text=[ast["isim"]],
                                   textposition="bottom center", showlegend=False,
                                   marker=dict(size=6, color=color, symbol="diamond", line=dict(width=1, color="white")),
                                   hovertext=f"{ast['isim']}<br>a={el['a']:.2f} AU, e={el['e']:.2f}, i={el['i']:.1f}°",
                                   hoverinfo="text"))

    # Arka plana rastgele yıldızlar (sabit tohum -> her seferinde aynı gökyüzü)
    rng = np.random.default_rng(42)
    lim = 6 if show_jupiter else 3
    stars = rng.uniform(-lim, lim, size=(400, 3))
    fig.add_trace(go.Scatter3d(x=stars[:, 0], y=stars[:, 1], z=stars[:, 2] / 2, mode="markers",
                               marker=dict(size=1.2, color="white", opacity=0.5), hoverinfo="skip", showlegend=False))

    axis = dict(showbackground=False, showgrid=False, zeroline=False, showticklabels=False, title="",
                range=[-lim, lim])
    fig.update_layout(
        scene=dict(xaxis=axis, yaxis=axis, zaxis=dict(axis, range=[-lim / 2, lim / 2]),
                   aspectmode="manual", aspectratio=dict(x=1, y=1, z=0.5),
                   bgcolor="#02030a", camera=dict(eye=dict(x=0.9, y=0.9, z=0.7))),
        legend=dict(orientation="h", y=0.02),
    )
    return _dark(fig, 720)


# ---------------------------------------------------------------------------
# 4) ÇARPMA SİMÜLATÖRÜ
# ---------------------------------------------------------------------------
def impact_map(lat: float, lon: float, effects: dict, city: str) -> go.Figure:
    """Seçilen şehrin üzerine hasar halkalarını çizer (büyükten küçüğe)."""
    fig = go.Figure()
    for ring in effects["yaricaplar"]:
        la, lo = hs.circle_coords(lat, lon, ring["km"])
        fig.add_trace(go.Scattermap(
            lat=la, lon=lo, mode="lines", fill="toself", name=f"{ring['isim']}: {ring['km']:,.1f} km",
            line=dict(color=ring["renk"], width=2), fillcolor=_rgba(ring["renk"], 0.18),
            hovertext=f"{ring['isim']} – {ring['km']:,.1f} km<br>{ring['aciklama']}", hoverinfo="text",
        ))
    if effects["krater_m"] > 0:
        la, lo = hs.circle_coords(lat, lon, effects["krater_m"] / 2000)
        fig.add_trace(go.Scattermap(lat=la, lon=lo, mode="lines", fill="toself",
                                    name=f"Krater: {effects['krater_m'] / 1000:,.2f} km",
                                    line=dict(color="#6e2c00", width=2), fillcolor="rgba(110,44,0,0.7)"))
    fig.add_trace(go.Scattermap(lat=[lat], lon=[lon], mode="markers+text", text=[f"💥 {city}"],
                                textposition="top right", marker=dict(size=12, color="#ff0000"), name="Çarpma noktası"))

    biggest = max(r["km"] for r in effects["yaricaplar"])
    zoom = float(np.clip(9.5 - np.log2(max(biggest, 0.5)), 1, 13))
    fig.update_layout(
        map=dict(style="carto-darkmatter", center=dict(lat=lat, lon=lon), zoom=zoom),
        legend=dict(bgcolor="rgba(11,15,30,0.8)", x=0.01, y=0.99),
    )
    return _dark(fig, 600)


def energy_comparison(energy_mt: float, name: str) -> go.Figure:
    """Çarpma enerjisini bilinen olaylarla logaritmik ölçekte kıyaslar."""
    items = dict(hs.ENERGY_REFERENCES)
    items[f"☄️ {name}"] = energy_mt
    df = pd.DataFrame({"olay": list(items), "mt": list(items.values())}).sort_values("mt")
    colors = ["#f39c12" if o.startswith("☄️") else "#5d6d7e" for o in df["olay"]]
    fig = go.Figure(go.Bar(x=df["mt"], y=df["olay"], orientation="h", marker_color=colors,
                           text=[hs.format_energy(v) for v in df["mt"]], textposition="outside"))
    fig.update_layout(title="Enerji kıyaslaması (logaritmik ölçek)", xaxis=dict(type="log", title="Megaton TNT"))
    return _dark(fig, 420)


# ---------------------------------------------------------------------------
# 5) RİSK GÖSTERGELERİ
# ---------------------------------------------------------------------------
def risk_gauge(score: float, title: str) -> go.Figure:
    label, color = hs.risk_level(score)
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=score, title=dict(text=f"{title}<br><span style='font-size:0.8em;color:{color}'>{label}</span>"),
        number=dict(suffix=" / 100"),
        gauge=dict(
            axis=dict(range=[0, 100]), bar=dict(color="white", thickness=0.25),
            steps=[dict(range=[lo, hi], color=c) for (lo, (hi, _, c)) in
                   zip([0] + [lv[0] for lv in hs.RISK_LEVELS[:-1]], hs.RISK_LEVELS)],
            threshold=dict(line=dict(color="white", width=4), value=score),
        ),
    ))
    return _dark(fig, 320)


def risk_bar(df: pd.DataFrame, top_n: int = 15) -> go.Figure:
    top = df.nlargest(top_n, "risk").sort_values("risk")
    colors = [hs.risk_level(s)[1] for s in top["risk"]]
    fig = go.Figure(go.Bar(x=top["risk"], y=top["isim"], orientation="h", marker_color=colors,
                           text=top["risk"].map(lambda s: f"{s:.0f}"), textposition="outside",
                           hovertext=_hover(top), hoverinfo="text"))
    fig.update_layout(title=f"En riskli {len(top)} asteroit", xaxis=dict(range=[0, 105], title="Risk puanı"))
    return _dark(fig, max(400, len(top) * 28))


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
        fig.add_annotation(x=cx, y=0, yshift=-14, text=f"{name}<br><span style='color:#8a94b3'>{h} m</span>",
                           showarrow=False, font=dict(size=11, color="#aab4d4"))
        x += max(w, slot) + gap

    x += gap  # yapılar ile asteroitler arasında biraz boşluk
    for r in top.itertuples():
        d = float(r.cap_ort_m)
        cx = x + max(d, slot) / 2
        color = HAZARD_COLORS[bool(r.tehlikeli)]
        fig.add_shape(type="circle", x0=cx - d / 2, x1=cx + d / 2, y0=0, y1=d,
                      fillcolor=_rgba(color, 0.85), line=dict(color="white", width=1))
        fig.add_annotation(x=cx, y=0, yshift=-14,
                           text=f"<b>{r.isim}</b><br><span style='color:#8a94b3'>~{tr_sayi(d)} m</span>",
                           showarrow=False, font=dict(size=11, color="#e8ecf5"))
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
            f"<div style='display:flex;gap:14px;align-items:center;background:#161c33;border:1px solid #2c3566;"
            f"border-radius:12px;padding:12px 16px'>"
            f"<div style='font-size:1.4em;font-weight:700;color:#5d6d9e;min-width:2ch;text-align:right'>{rank}</div>"
            f"<div style='flex:1;min-width:0'>"
            f"<div style='font-weight:600;color:#e8ecf5'>☄️ {r.isim}{badge}</div>"
            f"<div style='color:#aab4d4;font-size:.88em;margin:2px 0 6px'>~{tr_sayi(r.cap_ort_m)} m "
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
    fig.add_shape(type="line", x0=x_min * 0.8, x1=x_max, y0=0, y1=0, line=dict(color="#2c3566", width=1))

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
                             textposition="bottom center", textfont=dict(size=12, color="#e8ecf5"),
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
    full = pd.to_datetime(df["tam_zaman"], format="%Y-%b-%d %H:%M", errors="coerce")
    df["zaman"] = full.fillna(df["tarih"] + pd.Timedelta(hours=12))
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

