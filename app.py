"""
app.py
------
Asteroit Takip Paneli - Streamlit + Plotly ile interaktif kontrol paneli.

Çalıştırmak için:
    streamlit run app.py
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

# ---------------------------------------------------------------------------
# OTOMATİK BAŞLATICI
# Dosya "python app.py" ya da VS Code'un ▶ (Run) butonu ile çalıştırılırsa
# Streamlit henüz yüklü değildir. Bu durumda uygulamayı projenin sanal
# ortamındaki (.venv) Python ile "streamlit run" komutuyla yeniden başlatırız.
# ---------------------------------------------------------------------------
if __name__ == "__main__" and "streamlit" not in sys.modules:
    _venv_python = Path(__file__).parent / ".venv" / "Scripts" / "python.exe"
    _python = str(_venv_python) if _venv_python.exists() else sys.executable
    print(f"Streamlit başlatılıyor ({_python}) ... Kapatmak için Ctrl+C")
    import threading
    import webbrowser

    # headless=true: Streamlit'in ilk açılışta e-posta sormasını engeller;
    # tarayıcıyı birkaç saniye sonra kendimiz açıyoruz.
    threading.Timer(4, lambda: webbrowser.open("http://localhost:8501")).start()
    try:
        subprocess.run([
            _python, "-m", "streamlit", "run", str(Path(__file__).resolve()),
            "--server.headless", "true", "--server.port", "8501",
            "--browser.gatherUsageStats", "false",
        ])
    except KeyboardInterrupt:
        pass
    sys.exit(0)

import pandas as pd
import plotly.express as px
import streamlit as st

import gorseller as gr
import hesaplamalar as hs
from nasa_api import (
    SIZE_REFERENCES,
    NasaApiError,
    fetch_apod,
    fetch_feed,
    fetch_neo,
    load_json,
    parse_feed,
    parse_history,
    save_json,
    size_comparison,
)

# ---------------------------------------------------------------------------
# SAYFA AYARLARI
# ---------------------------------------------------------------------------
st.set_page_config(page_title="Asteroit Takip Paneli", page_icon="☄️", layout="wide")


@st.cache_data(ttl=3600, show_spinner=False)
def get_data(start: date, end: date, api_key: str) -> dict:
    """API çağrısını 1 saat önbellekler; aynı aralık tekrar istenirse API'ye gidilmez."""
    return fetch_feed(start, end, api_key)


@st.cache_data(ttl=86400, show_spinner=False)
def get_neo(neo_id: str, api_key: str) -> dict:
    """Tek asteroit sorgusunu 1 gün önbellekler."""
    return fetch_neo(neo_id, api_key)


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def get_apod(api_key: str) -> dict:
    """NASA günün fotoğrafı - 6 saat önbellek."""
    return fetch_apod(api_key)


def default_api_key() -> str:
    """Önce ortam değişkenine, sonra Streamlit secrets'a bakar; yoksa DEMO_KEY."""
    key = os.getenv("NASA_API_KEY")
    if key:
        return key
    try:
        return st.secrets["NASA_API_KEY"]
    except Exception:
        return "DEMO_KEY"


# ---------------------------------------------------------------------------
# KENAR ÇUBUĞU (KONTROLLER)
# ---------------------------------------------------------------------------
st.sidebar.title("☄️ Kontrol Paneli")

source = st.sidebar.radio("Veri kaynağı", ["NASA API (canlı)", "JSON dosyası yükle"])

raw: dict | None = None
api_key = default_api_key()

if source == "NASA API (canlı)":
    api_key = st.sidebar.text_input(
        "NASA API anahtarı",
        value=api_key,
        type="password",
        help="api.nasa.gov adresinden ücretsiz alınabilir. DEMO_KEY saatlik limitlidir.",
    )
    today = date.today()
    date_range = st.sidebar.date_input(
        "Tarih aralığı",
        value=(today, today + timedelta(days=6)),
        help="7 günden uzun aralıklar otomatik olarak parçalara bölünür (en fazla 30 gün).",
    )
    if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
        start_date, end_date = date_range
    else:
        st.sidebar.warning("Lütfen başlangıç ve bitiş tarihini seçin.")
        st.stop()

    if (end_date - start_date).days >= 30:  # başlangıç ve bitiş dahil en fazla 30 gün
        st.sidebar.error("En fazla 30 günlük aralık seçebilirsiniz.")
        st.stop()

    with st.spinner("NASA'dan asteroit verileri çekiliyor..."):
        try:
            raw = get_data(start_date, end_date, api_key)
        except NasaApiError as err:
            st.error(f"🚫 {err}")
            st.stop()

    if st.sidebar.button("💾 Ham JSON'u data/ klasörüne kaydet"):
        path = save_json(raw, start_date, end_date)
        st.sidebar.success(f"Kaydedildi: {path.name}")
else:
    uploaded = st.sidebar.file_uploader("NeoWs JSON dosyası", type="json")
    if uploaded is None:
        st.info("Kenar çubuğundan bir JSON dosyası yükleyin (örn. data/ klasöründe kaydedilenler).")
        st.stop()
    try:
        raw = load_json(uploaded)
        if not isinstance(raw, dict) or "near_earth_objects" not in raw:
            raise ValueError("Dosyada 'near_earth_objects' alanı yok; NeoWs feed JSON'u değil.")
    except (ValueError, UnicodeDecodeError) as err:  # JSONDecodeError da ValueError'dır
        st.error(f"🚫 JSON dosyası okunamadı: {err}")
        st.stop()

df = parse_feed(raw)
if df.empty:
    st.warning("Seçilen aralıkta asteroit bulunamadı.")
    st.stop()

# Her asteroide eğitsel risk puanı (0-100) hesapla -> hesaplamalar.py
df["risk"] = hs.risk_score(df["cap_ort_m"], df["mesafe_ay"], df["hiz_kms"], df["tehlikeli"])

# --- Filtreler ---
st.sidebar.markdown("---")
st.sidebar.subheader("Filtreler")
only_hazard = st.sidebar.checkbox("Sadece potansiyel tehlikeliler")
min_d, max_d = float(df["cap_ort_m"].min()), float(df["cap_ort_m"].max())
d_range = st.sidebar.slider(
    "Ortalama çap (metre)", min_value=0.0, max_value=round(max_d + 1, 0),
    value=(0.0, round(max_d + 1, 0)),
)
# Üst sınır en az 2.0 olmalı; aksi halde (tüm cisimler < 0.5 LD) min == max olur ve slider çöker.
ld_upper = float(max(math.ceil(df["mesafe_ay"].max()), 1) + 1)
max_ld = st.sidebar.slider("Maksimum mesafe (Ay mesafesi, LD)", 1.0, ld_upper, ld_upper)
sort_col_label = st.sidebar.selectbox(
    "Sıralama ölçütü",
    ["Çap (büyükten küçüğe)", "Mesafe (yakından uzağa)", "Hız (hızlıdan yavaşa)", "Tarih",
     "Risk puanı (yüksekten düşüğe)"],
)
top_n = st.sidebar.slider("Grafikte gösterilecek asteroit sayısı", 5, 50, 15)
show_apod = st.sidebar.toggle("🌌 NASA günün fotoğrafını göster", value=True)

# Filtreleri uygula
mask = (
    df["cap_ort_m"].between(*d_range)
    & (df["mesafe_ay"] <= max_ld)
)
if only_hazard:
    mask &= df["tehlikeli"]
fdf = df[mask].copy()

sort_map = {
    "Çap (büyükten küçüğe)": ("cap_ort_m", False),
    "Mesafe (yakından uzağa)": ("mesafe_km", True),
    "Hız (hızlıdan yavaşa)": ("hiz_kms", False),
    "Tarih": ("tarih", True),
    "Risk puanı (yüksekten düşüğe)": ("risk", False),
}
col, asc = sort_map[sort_col_label]
fdf = fdf.sort_values(col, ascending=asc).reset_index(drop=True)

# ---------------------------------------------------------------------------
# BAŞLIK VE ÖZET METRİKLER
# ---------------------------------------------------------------------------
st.markdown(
    """
    <div style="padding:22px 28px;border-radius:16px;margin-bottom:10px;
         background:linear-gradient(120deg,#0b0f1e 0%,#1b2452 55%,#3a1c4a 100%);
         border:1px solid #2c3566;">
      <h1 style="margin:0;color:#fff;">☄️ Asteroit Takip Paneli</h1>
      <p style="margin:4px 0 0;color:#aab4d4;">
        NASA NeoWs verisiyle Dünya'ya yaklaşan cisimleri izle, yörüngelerini keşfet, çarpma senaryolarını simüle et.
      </p>
    </div>
    """,
    unsafe_allow_html=True,
)
st.caption(
    f"Kaynak: NASA NeoWs API • {df['tarih'].min():%d.%m.%Y} – {df['tarih'].max():%d.%m.%Y} • "
    f"Filtre sonrası {len(fdf)} / {len(df)} kayıt"
)

# --- NASA Günün Astronomi Fotoğrafı (APOD) ---
if show_apod:
    try:
        apod = get_apod(api_key)
    except NasaApiError as err:
        st.caption(f"🌌 Günün fotoğrafı yüklenemedi: {err}")
    else:
        with st.expander(f"🌌 NASA Günün Fotoğrafı – {apod.get('title', '')} ({apod.get('date', '')})", expanded=True):
            p1, p2 = st.columns([3, 2])
            with p1:
                if apod.get("media_type") == "image":
                    st.image(apod.get("url"), width="stretch")
                elif apod.get("url"):
                    st.video(apod["url"])
            with p2:
                st.markdown(f"### {apod.get('title', '')}")
                st.write(apod.get("explanation", ""))
                if apod.get("copyright"):
                    st.caption(f"© {apod['copyright'].strip()}")
                if apod.get("hdurl"):
                    st.markdown(f"[🔭 Yüksek çözünürlüklü görüntü]({apod['hdurl']})")

if fdf.empty:
    st.warning("Filtrelere uyan asteroit yok. Filtreleri gevşetin.")
    st.stop()

m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Toplam asteroit", fdf["id"].nunique())
m2.metric("Potansiyel tehlikeli", int(fdf["tehlikeli"].sum()))
biggest = fdf.loc[fdf["cap_ort_m"].idxmax()]
m3.metric("En büyük (ort. çap)", f"{biggest['cap_ort_m']:,.0f} m", biggest["isim"])
closest = fdf.loc[fdf["mesafe_km"].idxmin()]
m4.metric("En yakın geçiş", f"{closest['mesafe_ay']:.2f} LD", closest["isim"])
fastest = fdf.loc[fdf["hiz_kms"].idxmax()]
m5.metric("En hızlı", f"{fastest['hiz_kms']:.1f} km/s", fastest["isim"])

# ---------------------------------------------------------------------------
# SEKMELER
# ---------------------------------------------------------------------------
(tab1, tab2, tab_radar, tab_3d, tab_impact, tab_risk, tab3, tab4) = st.tabs([
    "📏 Çap Sıralaması", "🌍 Yaklaşma & Mesafe", "🎯 Radar", "🪐 3D Güneş Sistemi",
    "💥 Çarpma Simülatörü", "⚠️ Risk Analizi", "📊 İstatistikler", "📋 Veri Tablosu",
])

color_map = {True: "#e74c3c", False: "#3498db"}

# --- Sekme 1: Çaplara göre sıralama ---
with tab1:
    st.subheader("Gerçek ölçekte: en büyük asteroitler")
    st.caption("Daireler ve yapılar aynı ölçekte çizildi. Kırmızı = potansiyel tehlikeli, mavi = tehlikesiz. "
               "Üzerine gelince NASA'nın çap tahmin aralığı görünür.")
    st.plotly_chart(gr.size_gallery(fdf, n=min(6, len(fdf))), width="stretch",
                    config={"displayModeBar": False})

    st.subheader(f"Sıralama: en büyük {min(top_n, len(fdf))} asteroit")
    st.markdown(gr.size_cards_html(fdf, size_comparison, n=top_n), unsafe_allow_html=True)
    st.caption("Çaplar asteroidin parlaklığından tahmin edilir; gerçek boyut parantez içindeki aralıkta bir yerdedir. "
               "Kaç asteroit gösterileceğini kenar çubuğundan değiştirebilirsin.")

# --- Sekme 2: Yaklaşma tarihleri ve mesafeler ---
with tab2:
    n_moon = int((fdf["mesafe_ay"] < 1).sum())
    n_ten = int((fdf["mesafe_ay"] < 10).sum())
    nearest = fdf.loc[fdf["mesafe_ay"].idxmin()]
    k1, k2, k3 = st.columns(3)
    k1.metric("Ay'dan yakın geçen", n_moon, help="Dünya'ya Ay'dan (384.400 km) daha yakından geçen asteroit sayısı.")
    k2.metric("10 Ay mesafesi içinde", n_ten)
    k3.metric("En yakın geçiş", f"{gr.tr_sayi(nearest['mesafe_ay'], 2)} LD",
              f"{nearest['isim']} · {gr.tr_tarih(nearest['tarih'])}", delta_color="off")

    st.subheader("Ne kadar yakından geçiyorlar?")
    st.caption("Dünya solda, Ay 1 LD'de. Sağa gittikçe uzaklık 10 kat artar (logaritmik cetvel). "
               "Nokta boyutu = çap. En yakın 3 asteroidin adı yazılı; diğerleri için üzerine gel.")
    st.plotly_chart(gr.distance_ruler(fdf), width="stretch", config={"displayModeBar": False})

    st.subheader("Hangi gün, ne kadar yakın?")
    st.caption("Her nokta bir geçiş: yatayda gün ve saat, dikeyde Dünya'ya mesafe. "
               "Alttaki kırmızı bant Ay'dan yakın, turuncu bant 10 Ay mesafesi içi.")
    st.plotly_chart(gr.approach_calendar(fdf), width="stretch", config={"displayModeBar": False})
    st.caption("1 LD (Ay mesafesi) ≈ 384.400 km.")

    with st.expander("📈 Ek grafikler: hız–mesafe ilişkisi ve animasyon"):
        fig2 = px.scatter(
            fdf.assign(durum=fdf["tehlikeli"].map(gr.DURUM)), x="mesafe_km", y="hiz_kms", color="durum",
            size="cap_ort_m", color_discrete_map={gr.DURUM[k]: v for k, v in gr.HAZARD_COLORS.items()},
            hover_name="isim", log_x=True,
            labels={"mesafe_km": "Mesafe (km, logaritmik)", "hiz_kms": "Göreceli hız (km/s)",
                    "durum": "", "cap_ort_m": "Çap (m)"},
        )
        st.plotly_chart(gr._dark(fig2, 420), width="stretch")
        st.caption("Hızlı geçen cisimler daha fazla enerji taşır; çarpma simülatöründe bunun etkisini görebilirsin.")
        st.plotly_chart(gr.timeline_animation(fdf), width="stretch")
        st.caption("▶ Oynat'a bas: her gün o güne kadar yaklaşan asteroitler birikerek belirir.")

# --- Sekme: Radar ---
with tab_radar:
    st.subheader("🎯 Asteroit radarı – zaman kadranı")
    r1, r2, r3 = st.columns(3)
    r1.markdown("**🕐 Açı = zaman**  \nÇember seçili tarih aralığıdır; tepeden başlar, saat yönünde ilerler. "
                "Kenardaki etiketler günleri gösterir.")
    r2.markdown("**📏 Merkeze uzaklık = mesafe**  \nDünya merkezde. Kesikli halka Ay'ın uzaklığı; "
                "her halka 10 kat daha uzak (logaritmik).")
    r3.markdown("**▶ Oynat**  \nTarama çizgisi dönemi ~10 saniyede tarar; o an geçen asteroit parlar ve "
                "adı belirir. Kırmızı = potansiyel tehlikeli.")
    st.plotly_chart(gr.radar_figure(fdf), width="stretch", config={"displayModeBar": False})
    st.caption("Nokta boyutu asteroidin çapını gösterir. Üzerine gelince ayrıntılar görünür. "
               "Alttaki kaydırıcıyla istediğin ana gidebilirsin.")

# --- Sekme: 3D Güneş Sistemi ---
with tab_3d:
    st.subheader("🪐 3D Güneş Sistemi – gerçek yörüngeler")
    st.write(
        "Seçtiğin asteroitlerin yörünge elemanları NASA'dan çekilir ve Kepler denklemiyle 3 boyutlu "
        "yörüngeleri ile **bugünkü konumları** hesaplanır. Fareyle döndürebilir, tekerlekle yakınlaştırabilirsin."
    )
    default_pick = fdf.nlargest(2, "risk")["isim"].tolist()
    picks = st.multiselect("Asteroit seç (en fazla 5)", fdf["isim"].unique(), default=default_pick,
                           max_selections=5)
    show_jup = st.checkbox("Jüpiter'i de göster (ölçek büyür)")
    # Streamlit her yenilemede tüm sekmeleri çalıştırır; bu sekme açılmasa bile API'ye istek
    # gitmesin diye yörüngeler yalnızca kullanıcı isteyince çekilir (DEMO_KEY limitini korur).
    load_orbits = st.toggle("🛰️ Seçili asteroitlerin yörüngelerini NASA'dan yükle",
                            help="Her asteroit için 1 API isteği atar (sonuç 1 gün önbelleklenir).")
    asteroids_3d = []
    for name in (picks if load_orbits else []):
        r = fdf[fdf["isim"] == name].iloc[0]
        try:
            with st.spinner(f"{name} yörüngesi çekiliyor..."):
                neo = get_neo(str(r["id"]), api_key)
            asteroids_3d.append({"isim": name, "el": hs.asteroid_elements(neo["orbital_data"]),
                                 "tehlikeli": bool(r["tehlikeli"]), "orbit": neo["orbital_data"]})
        except (NasaApiError, KeyError, ValueError) as err:
            st.warning(f"{name} için yörünge verisi alınamadı: {err}")
    st.plotly_chart(gr.solar_system_3d(asteroids_3d, show_jupiter=show_jup), width="stretch")
    if asteroids_3d:
        st.dataframe(pd.DataFrame([{
            "Asteroit": a["isim"],
            "Yarı büyük eksen (AU)": round(a["el"]["a"], 3),
            "Dışmerkezlik": round(a["el"]["e"], 3),
            "Eğim (°)": round(a["el"]["i"], 2),
            "Periyot (gün)": round(float(a["orbit"].get("orbital_period", 0)), 0),
            "Günberi (AU)": round(float(a["orbit"].get("perihelion_distance", 0)), 3),
            "Günöte (AU)": round(float(a["orbit"].get("aphelion_distance", 0)), 3),
            "Yörünge sınıfı": a["orbit"].get("orbit_class", {}).get("orbit_class_type", "-"),
        } for a in asteroids_3d]), hide_index=True, width="stretch")
        st.caption("Düz çizgi = potansiyel tehlikeli, kesikli çizgi = tehlikesiz. "
                   "AU (astronomik birim) = Dünya–Güneş arası ortalama uzaklık ≈ 149,6 milyon km.")

# --- Sekme: Çarpma simülatörü ---
with tab_impact:
    st.subheader("💥 Bu asteroit Dünya'ya çarpsaydı ne olurdu?")
    st.caption("Tamamen varsayımsal bir senaryodur; listedeki asteroitlerin hiçbiri bu tarihlerde çarpmayacak.")
    s1, s2, s3 = st.columns(3)
    with s1:
        imp_name = st.selectbox("Asteroit", fdf["isim"].unique(), key="impact_ast")
        imp_row = fdf[fdf["isim"] == imp_name].iloc[0]
        custom = st.checkbox("Çapı ve hızı kendim ayarlayacağım")
    with s2:
        if custom:
            imp_d = st.slider("Çap (m)", 1, 15000, int(max(imp_row["cap_ort_m"], 1)))
            imp_v = st.slider("Hız (km/s)", 11.0, 72.0, float(max(imp_row["hiz_kms"], 11.0)))
        else:
            imp_d, imp_v = float(imp_row["cap_ort_m"]), float(imp_row["hiz_kms"])
            st.metric("Çap", f"{imp_d:,.0f} m")
            st.metric("Hız", f"{imp_v:.1f} km/s")
        density_name = st.selectbox("Bileşim", list(hs.DENSITIES))
    with s3:
        city = st.selectbox("Çarpma noktası", list(hs.CITIES))
        target = st.radio("Zemin", list(hs.TARGET_DENSITY), horizontal=True)
        angle = st.slider("Çarpma açısı (°)", 15, 90, 45)

    eff = hs.impact_effects(imp_d, imp_v, hs.DENSITIES[density_name], hs.TARGET_DENSITY[target], angle)
    e1, e2, e3, e4 = st.columns(4)
    e1.metric("Kütle", f"{eff['kutle_kg'] / 1e9:,.2f} milyon ton")
    e2.metric("Enerji", hs.format_energy(eff["enerji_mt"]))
    e3.metric("Hiroşima bombası", f"{eff['hirosima_kati']:,.0f} katı")
    e4.metric("Krater çapı", "Krater yok (havada patlar)" if eff["havada_patlama"]
              else f"{eff['krater_m'] / 1000:,.2f} km")
    if eff["havada_patlama"]:
        st.warning("Bu boyuttaki bir cisim büyük olasılıkla atmosferde parçalanıp **havada patlar** "
                   "(Çelyabinsk 2013 ve Tunguska 1908 gibi). Şok dalgası yine de geniş alanda hasar yapar.")
    if eff["kuresel"]:
        st.error("🌍 Bu enerji **küresel ölçekte** bir felakettir: bazı etki halkaları tüm gezegeni kaplar. "
                 "Bu büyüklükte basit patlama formülleri geçerliliğini yitirir; halkalar Dünya'nın "
                 "yarı çevresiyle (~20.000 km) sınırlandı.")

    lat, lon = hs.CITIES[city]
    mcol, rcol = st.columns([3, 2])
    with mcol:
        st.plotly_chart(gr.impact_map(lat, lon, eff, city), width="stretch")
    with rcol:
        st.markdown("##### Etki halkaları")
        for ring in eff["yaricaplar"]:
            st.markdown(
                f"<div style='border-left:6px solid {ring['renk']};padding:6px 10px;margin:6px 0;"
                f"background:#161c33;border-radius:6px'><b>{ring['isim']}</b> – {ring['km']:,.1f} km"
                f"<br><span style='color:#aab4d4'>{ring['aciklama']}</span></div>",
                unsafe_allow_html=True,
            )
        st.caption("Yarıçaplar nükleer patlama ölçeklendirmesiyle yaklaşık hesaplanmıştır "
                   "(Collins vd. 2005, Earth Impact Effects Program).")
    st.plotly_chart(gr.energy_comparison(eff["enerji_mt"], imp_name), width="stretch")

# --- Sekme: Risk analizi ---
with tab_risk:
    st.subheader("⚠️ Risk analizi")
    st.caption(
        "Risk puanı bu proje için tasarlanmış **eğitsel** bir ölçüdür: çap %50, mesafe %35, hız %15 ağırlıklı; "
        "NASA'nın 'potansiyel tehlikeli' dediği cisimlere +10 puan. Resmî ölçek Torino/Palermo ölçeğidir."
    )
    top3 = fdf.nlargest(3, "risk")
    cards = st.columns(len(top3))
    for col_, (_, r) in zip(cards, top3.iterrows()):
        label, color = hs.risk_level(r["risk"])
        col_.markdown(
            f"<div style='border:2px solid {color};border-radius:14px;padding:14px;background:#161c33;"
            f"text-align:center'><div style='font-size:2.2em;font-weight:700;color:{color}'>{r['risk']:.0f}</div>"
            f"<div style='color:{color};font-weight:600'>{label}</div><div style='font-size:1.1em;margin-top:6px'>"
            f"☄️ {r['isim']}</div><div style='color:#aab4d4;font-size:0.9em'>~{r['cap_ort_m']:,.0f} m • "
            f"{r['mesafe_ay']:.1f} LD • {r['hiz_kms']:.1f} km/s • {r['tarih']:%d.%m}</div></div>",
            unsafe_allow_html=True,
        )
    st.write("")
    g1, g2 = st.columns([2, 3])
    with g1:
        risk_name = st.selectbox("Gösterge için asteroit seç", fdf.sort_values("risk", ascending=False)["isim"].unique())
        rr = fdf[fdf["isim"] == risk_name].iloc[0]
        st.plotly_chart(gr.risk_gauge(float(rr["risk"]), risk_name), width="stretch")
        dist = (fdf["risk"].apply(lambda s: hs.risk_level(s)[0]).value_counts()
                .reindex([lv[1] for lv in hs.RISK_LEVELS], fill_value=0))
        st.plotly_chart(
            gr._dark(px.pie(values=dist.values, names=dist.index, hole=0.5, color=dist.index,
                            color_discrete_map={lv[1]: lv[2] for lv in hs.RISK_LEVELS},
                            title="Risk seviyelerine göre dağılım"), 330),
            width="stretch",
        )
    with g2:
        st.plotly_chart(gr.risk_bar(fdf, top_n), width="stretch")

# --- Sekme 3: İstatistikler ---
with tab3:
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Günlük asteroit sayısı")
        daily = fdf.groupby([fdf["tarih"].dt.date, "tehlikeli"]).size().reset_index(name="adet")
        fig = px.bar(daily, x="tarih", y="adet", color="tehlikeli", color_discrete_map=color_map,
                     labels={"tarih": "Tarih", "adet": "Asteroit sayısı", "tehlikeli": "Tehlikeli"})
        st.plotly_chart(fig, width="stretch")
    with c2:
        st.subheader("Tehlike oranı")
        pie = fdf["tehlikeli"].map({True: "Potansiyel tehlikeli", False: "Tehlikesiz"}).value_counts()
        fig = px.pie(values=pie.values, names=pie.index, hole=0.45,
                     color=pie.index,
                     color_discrete_map={"Potansiyel tehlikeli": "#e74c3c", "Tehlikesiz": "#3498db"})
        st.plotly_chart(fig, width="stretch")

    st.subheader("Çap dağılımı")
    fig = px.histogram(fdf, x="cap_ort_m", nbins=30, color="tehlikeli", color_discrete_map=color_map,
                       labels={"cap_ort_m": "Ortalama çap (m)", "tehlikeli": "Tehlikeli"})
    st.plotly_chart(fig, width="stretch")

# --- Sekme 4: Tablo + detay ---
with tab4:
    st.subheader("Asteroit listesi")
    view = fdf[[
        "isim", "tarih", "cap_min_m", "cap_max_m", "cap_ort_m", "mesafe_km", "mesafe_ay",
        "hiz_kms", "tehlikeli", "jpl_url",
    ]].rename(columns={
        "isim": "İsim", "tarih": "Yaklaşma Tarihi", "cap_min_m": "Min Çap (m)",
        "cap_max_m": "Maks Çap (m)", "cap_ort_m": "Ort. Çap (m)", "mesafe_km": "Mesafe (km)",
        "mesafe_ay": "Mesafe (LD)", "hiz_kms": "Hız (km/s)", "tehlikeli": "Tehlikeli",
        "jpl_url": "JPL Bağlantısı",
    })
    st.dataframe(
        view, width="stretch", hide_index=True,
        column_config={
            "Yaklaşma Tarihi": st.column_config.DateColumn(format="DD.MM.YYYY"),
            "Min Çap (m)": st.column_config.NumberColumn(format="%.1f"),
            "Maks Çap (m)": st.column_config.NumberColumn(format="%.1f"),
            "Ort. Çap (m)": st.column_config.NumberColumn(format="%.1f"),
            "Mesafe (km)": st.column_config.NumberColumn(format="%.0f"),
            "Mesafe (LD)": st.column_config.NumberColumn(format="%.2f"),
            "Hız (km/s)": st.column_config.NumberColumn(format="%.2f"),
            "JPL Bağlantısı": st.column_config.LinkColumn(display_text="Aç"),
        },
    )

    d1, d2 = st.columns(2)
    d1.download_button("⬇️ CSV indir", fdf.to_csv(index=False).encode("utf-8"),
                       "asteroitler.csv", "text/csv")
    d2.download_button("⬇️ Ham JSON indir", json.dumps(raw, ensure_ascii=False, indent=2).encode("utf-8"),
                       "neows_raw.json", "application/json")

    st.markdown("---")
    st.subheader("🔍 Asteroit detayı")
    choice = st.selectbox("Bir asteroit seçin", fdf["isim"].unique())
    row = fdf[fdf["isim"] == choice].iloc[0]
    a, b, c = st.columns(3)
    a.metric("Tahmini çap", f"{row['cap_min_m']:.0f} – {row['cap_max_m']:.0f} m")
    b.metric("Mesafe", f"{row['mesafe_km']:,.0f} km", f"{row['mesafe_ay']:.2f} LD", delta_color="off")
    c.metric("Hız", f"{row['hiz_kms']:.2f} km/s", f"{row['hiz_kmh']:,.0f} km/sa", delta_color="off")
    st.write(
        f"**Yaklaşma zamanı:** {row['tam_zaman'] or row['tarih'].strftime('%d.%m.%Y')}  \n"
        f"**Mutlak parlaklık (H):** {row['parlaklik_H']}  \n"
        f"**Potansiyel tehlikeli:** {'⚠️ Evet' if row['tehlikeli'] else '✅ Hayır'}  \n"
        f"**Sentry (çarpma izleme) nesnesi:** {'Evet' if row['sentry'] else 'Hayır'}  \n"
        f"**NASA JPL sayfası:** {row['jpl_url']}"
    )

    # --- Boyut kıyaslaması ---
    st.markdown(f"#### 📐 Boyut kıyaslaması\nBu asteroit {size_comparison(row['cap_ort_m'])}.")
    comp = pd.DataFrame(
        [{"nesne": k, "boy_m": v, "tur": "Bilinen yapı"} for k, v in SIZE_REFERENCES.items()]
        + [{"nesne": f"☄️ {row['isim']}", "boy_m": row["cap_ort_m"], "tur": "Asteroit"}]
    ).sort_values("boy_m")
    fig = px.bar(
        comp, x="boy_m", y="nesne", orientation="h", color="tur",
        color_discrete_map={"Bilinen yapı": "#7f8c8d", "Asteroit": "#f39c12"},
        labels={"boy_m": "Boy / çap (metre)", "nesne": "", "tur": ""},
    )
    fig.update_layout(height=380)
    st.plotly_chart(fig, width="stretch")

    # --- Tüm yaklaşma geçmişi (lookup) ---
    st.markdown("#### 🛰️ Tüm yaklaşma geçmişi")
    if st.toggle("NASA'dan bu asteroidin geçmiş ve gelecek tüm yaklaşmalarını getir",
                 help="Her asteroit için 1 ek API isteği atar (sonuç 1 gün önbelleklenir)."):
        try:
            with st.spinner("Asteroit kaydı çekiliyor..."):
                neo = get_neo(str(row["id"]), api_key)
        except NasaApiError as err:
            st.error(f"🚫 {err}")
        else:
            hist = parse_history(neo)
            earth = hist[hist["govde"] == "Earth"]
            orbit = neo.get("orbital_data", {})
            h1, h2, h3, h4 = st.columns(4)
            h1.metric("Kayıtlı yaklaşma", len(hist))
            h2.metric("Dünya'ya yaklaşma", len(earth))
            h3.metric("Yörünge periyodu", f"{float(orbit.get('orbital_period', 0)):.0f} gün")
            h4.metric("İlk gözlem", orbit.get("first_observation_date", "-"))
            if not earth.empty:
                closest_ever = earth.loc[earth["mesafe_km"].idxmin()]
                st.info(
                    f"Kayıtlardaki en yakın Dünya geçişi: **{closest_ever['tarih']:%d.%m.%Y}** – "
                    f"**{closest_ever['mesafe_ay']:.2f} LD** ({closest_ever['mesafe_km']:,.0f} km)"
                )
                fig = px.scatter(
                    earth, x="tarih", y="mesafe_ay", color="hiz_kms",
                    color_continuous_scale="Turbo",
                    labels={"tarih": "Yıl", "mesafe_ay": "Mesafe (LD)", "hiz_kms": "Hız (km/s)"},
                )
                fig.add_vline(x=pd.Timestamp(date.today()), line_dash="dot", line_color="white")
                fig.add_hline(y=1, line_dash="dash", line_color="gray", annotation_text="1 LD")
                st.plotly_chart(fig, width="stretch")
                st.caption("Noktalı dikey çizgi bugünü gösterir; sağındakiler gelecekteki yaklaşmalardır.")

st.sidebar.markdown("---")
st.sidebar.caption("Veri: NASA NeoWs • api.nasa.gov")
