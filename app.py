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
import time
import subprocess
import sys
from datetime import date, timedelta, timezone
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
from sehirler import SEHIRLER
from nasa_api import (
    DATA_DIR,
    NasaApiError,
    fetch_apod,
    fetch_cad,
    history_from_cad,
    fetch_feed,
    fetch_sbdb,
    fetch_sentry,
    load_json,
    parse_feed,
    save_json,
    size_comparison,
    to_excel_csv,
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
def get_sbdb(neo_id: str) -> dict:
    """JPL SBDB yörünge elemanları - anahtarsız, 1 gün önbellek."""
    return fetch_sbdb(neo_id)


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def get_cad(start: date, end: date, dist_max_ld: float):
    """NASA/JPL yakın geçiş veritabanı - anahtarsız, 6 saat önbellek."""
    return fetch_cad(start, end, dist_max_ld)


@st.cache_data(ttl=86400, show_spinner=False)
def get_history(spk: str):
    """Bir asteroidin 1900-2200 Dünya yakın geçişleri (NASA/JPL, anahtarsız) - 1 gün önbellek."""
    return history_from_cad(spk)


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def get_sentry():
    """NASA/JPL Sentry izleme listesi - anahtarsız, 6 saat önbellek."""
    return fetch_sentry()


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def get_apod(api_key: str) -> dict:
    """NASA günün fotoğrafı - 6 saat önbellek."""
    return fetch_apod(api_key)


@st.cache_data(show_spinner=False, max_entries=32)
def cached_figure(builder: str, *args, **kwargs):
    """Ağır grafikleri (radar, galeri, 3D, Sentry) aynı girdiler için yeniden hesaplamaz."""
    return getattr(gr, builder)(*args, **kwargs)


def server_api_key() -> str | None:
    """Sunucuya tanımlı anahtar: önce NASA_API_KEY ortam değişkeni, sonra Streamlit secrets. Yoksa None."""
    key = os.getenv("NASA_API_KEY")
    if key:
        return key.strip()
    try:
        return str(st.secrets["NASA_API_KEY"]).strip() or None
    except Exception:
        return None


def sample_file() -> Path | None:
    """data/ klasöründeki en yeni NeoWs örnek dosyası (NASA'ya ulaşılamazsa yedek olarak kullanılır)."""
    files = sorted(DATA_DIR.glob("neo_*.json"))
    return files[-1] if files else None


API_RETRY_SECONDS = 300  # NASA hata verdiyse bu süre boyunca tekrar denemeden yedek veriyi kullan


# ---------------------------------------------------------------------------
# KENAR ÇUBUĞU (KONTROLLER)
# ---------------------------------------------------------------------------
st.sidebar.title("☄️ Kontrol Paneli")

source = st.sidebar.radio("Veri kaynağı", ["NASA API (canlı)", "JSON dosyası yükle"])

raw: dict | None = None
using_sample = False
server_key = server_api_key()
api_key = server_key or "DEMO_KEY"

if source == "NASA API (canlı)":
    # Sunucu anahtarı kutuya YAZILMAZ: şifre kutusunun göz düğmesiyle ziyaretçiler görebilirdi.
    user_key = st.sidebar.text_input(
        "Kendi NASA API anahtarın (isteğe bağlı)",
        type="password",
        placeholder="Boş bırakılabilir",
        help="api.nasa.gov adresinden ücretsiz alınabilir. Boş bırakırsan "
             + ("uygulamanın kendi anahtarı kullanılır." if server_key else "saatlik limitli DEMO_KEY kullanılır."),
    )
    if user_key.strip():
        api_key = user_key.strip()
    st.sidebar.caption("🔑 " + ("Kendi anahtarın kullanılıyor." if user_key.strip() else
                               "Uygulamanın anahtarı kullanılıyor." if server_key else
                               "DEMO_KEY kullanılıyor (saatte ~30 istek)."))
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

    request_id = (start_date, end_date, api_key)
    failed = st.session_state.get("api_fail")
    recently_failed = failed and failed[0] == request_id and time.time() - failed[1] < API_RETRY_SECONDS
    error_text = failed[2] if recently_failed else None
    if not recently_failed:
        with st.spinner("NASA'dan asteroit verileri çekiliyor..."):
            try:
                raw = get_data(start_date, end_date, api_key)
                st.session_state.pop("api_fail", None)
            except NasaApiError as err:
                error_text = str(err)
                st.session_state["api_fail"] = (request_id, time.time(), error_text)

    if raw is None:  # NASA'ya ulaşılamadı -> örnek veriye geç
        sample = sample_file()
        if sample is None:
            st.error(f"🚫 {error_text}")
            st.stop()
        raw = load_json(sample)
        using_sample = True
        first, last = sorted(raw["near_earth_objects"])[0], sorted(raw["near_earth_objects"])[-1]
        fmt = lambda s: f"{s[8:10]}.{s[5:7]}.{s[:4]}"  # noqa: E731
        st.warning(
            f"NASA'dan canlı veri şu an alınamadı: {error_text}  \n"
            f"Bu yüzden kayıtlı **örnek veri** ({fmt(first)}–{fmt(last)}) gösteriliyor. NASA 5 dakika "
            f"sonra yeniden denenir; hemen denemek için kenar çubuğundaki düğmeyi kullan"
            + (" ya da oraya kendi ücretsiz anahtarını gir." if not user_key.strip() else "."),
            icon="📦")
        if st.sidebar.button("🔄 Şimdi yeniden dene"):
            st.session_state.pop("api_fail", None)
            st.rerun()

    if not using_sample and st.sidebar.button("💾 Ham JSON'u data/ klasörüne kaydet"):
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

# Her asteroide eğitsel dikkat puanı (0-100) hesapla -> hesaplamalar.py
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
     "Dikkat puanı (yüksekten düşüğe)"],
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
    "Dikkat puanı (yüksekten düşüğe)": ("risk", False),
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
    # Hata önbelleklenmediği için başarısız istek her tıklamada tekrarlanıp ~1 sn kaybettiriyordu
    # ve aynı anahtarın kotasını tüketiyordu: hatadan sonra 5 dakika yeniden denenmez.
    apod_fail = st.session_state.get("apod_fail")
    apod, apod_err = None, None
    if apod_fail and apod_fail[0] == api_key and time.time() - apod_fail[1] < API_RETRY_SECONDS:
        apod_err = apod_fail[2]
    else:
        try:
            apod = get_apod(api_key)
            st.session_state.pop("apod_fail", None)
        except NasaApiError as err:
            apod_err = str(err)
            st.session_state["apod_fail"] = (api_key, time.time(), apod_err)
    if apod is None:
        st.caption(f"🌌 Günün fotoğrafı yüklenemedi: {apod_err}")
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
m3.metric("En büyük (ort. çap)", f"{gr.tr_sayi(biggest['cap_ort_m'])} m", biggest["isim"], delta_color="off",
          delta_arrow="off")
closest = fdf.loc[fdf["mesafe_km"].idxmin()]
m4.metric("En yakın geçiş", f"{gr.tr_sayi(closest['mesafe_ay'], 2)} LD", closest["isim"], delta_color="off",
          delta_arrow="off")
fastest = fdf.loc[fdf["hiz_kms"].idxmax()]
m5.metric("En hızlı", f"{gr.tr_sayi(fastest['hiz_kms'], 1)} km/s", fastest["isim"], delta_color="off",
          delta_arrow="off")

# ---------------------------------------------------------------------------
# SEKMELER
# ---------------------------------------------------------------------------
(tab1, tab2, tab_radar, tab_3d, tab_impact, tab_risk, tab3, tab4) = st.tabs([
    "📏 Çap Sıralaması", "🌍 Yaklaşma & Mesafe", "🎯 Radar", "🪐 3D Güneş Sistemi",
    "💥 Çarpma Simülatörü", "⚠️ Risk Analizi", "📊 İstatistikler", "📋 Veri Tablosu",
], key="sekme", bind="query-params")
# Yalnızca açık sekme çalıştırılır (tab.open): her tıklamada 8 sekmenin hepsini hesaplamak yerine tek sekme.
# bind="query-params": açık sekme adres çubuğuna yazılır, sekme linki paylaşılabilir.


# --- Sekme 1: Çaplara göre sıralama ---
if tab1.open:
    with tab1:
        st.subheader("Gerçek ölçekte: en büyük asteroitler")
        st.caption("Daireler ve yapılar aynı ölçekte çizildi. Kırmızı = potansiyel tehlikeli, mavi = tehlikesiz. "
                   "Üzerine gelince NASA'nın çap tahmin aralığı görünür.")
        st.plotly_chart(cached_figure("size_gallery", fdf, n=min(6, len(fdf))), width="stretch",
                        config={"displayModeBar": False})

        st.subheader(f"Sıralama: en büyük {min(top_n, len(fdf))} asteroit")
        st.markdown(gr.size_cards_html(fdf, size_comparison, n=top_n), unsafe_allow_html=True)
        st.caption("Çaplar asteroidin parlaklığından tahmin edilir; gerçek boyut parantez içindeki aralıkta bir yerdedir. "
                   "Kaç asteroit gösterileceğini kenar çubuğundan değiştirebilirsin.")

# --- Sekme 2: Yaklaşma tarihleri ve mesafeler ---
if tab2.open:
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
            st.plotly_chart(cached_figure("timeline_animation", fdf), width="stretch")
            st.caption("▶ Oynat'a bas: her gün o güne kadar yaklaşan asteroitler birikerek belirir.")

# --- Sekme: Radar ---
if tab_radar.open:
    with tab_radar:
        st.subheader("🎯 Asteroit radarı – zaman kadranı")
        r1, r2, r3 = st.columns(3)
        r1.markdown("**🕐 Açı = zaman**  \nÇember seçili tarih aralığıdır; tepeden başlar, saat yönünde ilerler. "
                    "Kenardaki etiketler günleri gösterir.")
        r2.markdown("**📏 Merkeze uzaklık = mesafe**  \nDünya merkezde. Kesikli halka Ay'ın uzaklığı; "
                    "her halka 10 kat daha uzak (logaritmik).")
        r3.markdown("**▶ Oynat**  \nTarama çizgisi dönemi ~10 saniyede tarar; o an geçen asteroit parlar ve "
                    "adı belirir. Kırmızı = potansiyel tehlikeli.")
        st.plotly_chart(cached_figure("radar_figure", fdf), width="stretch", config={"displayModeBar": False})
        st.caption("Nokta boyutu asteroidin çapını gösterir. Üzerine gelince ayrıntılar görünür. "
                   "Alttaki kaydırıcıyla istediğin ana gidebilirsin.")

# --- Sekme: 3D Güneş Sistemi -> Yakın geçiş zaman makinesi ---
if tab_3d.open:
    with tab_3d:
        st.subheader("🪐 Yakın geçiş zaman makinesi")
        st.write(
            "Bir asteroit seç: yörüngesi NASA JPL'den çekilir ve Kepler denklemiyle Dünya'ya en yakın geçişinden "
            "60 gün önce ile 60 gün sonrası arası hesaplanır. **▶ Oynat** ile ikisini yörüngelerinde izle; "
            "sağdaki grafik aynı geçişi Dünya'dan bakınca gösterir."
        )
        opts = fdf.sort_values("mesafe_ay")
        sel = st.selectbox(
            "Asteroit seç (en yakından geçenler üstte)", opts.index,
            format_func=lambda i: (f"{opts.at[i, 'isim']} · {gr.tr_sayi(opts.at[i, 'mesafe_ay'], 1)} LD · "
                                   f"{gr.tr_tarih(opts.at[i, 'tarih'], True)}"
                                   + (" · ⚠️ tehlikeli" if opts.at[i, "tehlikeli"] else "")),
        )
        row3 = fdf.loc[sel]
        try:
            with st.spinner("Yörünge NASA JPL'den çekiliyor..."):
                orb = get_sbdb(str(row3["id"]))
        except NasaApiError as err:
            st.warning(f"{row3['isim']} için yörünge verisi alınamadı: {err}")
        else:
            t_ca = gr._approach_time(fdf.loc[[sel]]).iloc[0].to_pydatetime().replace(tzinfo=timezone.utc)
            track = hs.flyby_track(orb["el"], hs.julian_date(t_ca))
            ca = track["ca"]
            q1, q2, q3, q4 = st.columns(4)
            q1.metric("En yakın geçiş (NASA)", f"{gr.tr_sayi(row3['mesafe_ay'], 2)} LD",
                      f"{gr.tr_sayi(row3['mesafe_km'] / 1e6, 2)} milyon km", delta_color="off")
            q2.metric("Bizim hesabımız", f"{gr.tr_sayi(ca['dist_ld'], 2)} LD",
                      f"fark {gr.tr_sayi(abs(ca['dist_ld'] - row3['mesafe_ay']), 2)} LD", delta_color="off",
                      help="İki cisim (Kepler) hesabı; Dünya'nın çekimi ve gezegen etkileri ihmal edildiği için yaklaşıktır.")
            q3.metric("Göreli hız", f"{gr.tr_sayi(row3['hiz_kms'], 1)} km/s",
                      f"{gr.tr_sayi(row3['hiz_kms'] * 3600)} km/sa", delta_color="off")
            q4.metric("Yörünge sınıfı", orb["sinif"].split(" (")[0],
                      orb["sinif"].split(" (")[1].rstrip(")") if " (" in orb["sinif"] else None, delta_color="off")

            g1, g2 = st.columns([3, 2])
            with g1:
                st.plotly_chart(cached_figure("flyby_3d", track, orb["el"], row3["isim"], bool(row3["tehlikeli"])),
                                width="stretch", config={"displayModeBar": False})
                st.caption("Güneş merkezli görünüm. Mavi = Dünya ve yörüngesi; "
                           f"{'kırmızı' if row3['tehlikeli'] else 'turuncu'} = asteroit. Fareyle döndür, tekerlekle yakınlaştır. "
                           "Ölçekte 1 LD çok küçük olduğundan en yakın anda iki cisim üst üste görünebilir.")
            with g2:
                st.plotly_chart(gr.flyby_geocentric(track, row3["isim"], bool(row3["tehlikeli"])),
                                width="stretch", config={"displayModeBar": False})
                st.caption("Dünya merkezli görünüm: asteroidin Dünya'nın yanından geçiş yolu. Kesikli çember Ay'ın "
                           "yörüngesi. '-10 g' = en yakın andan 10 gün önce. Çizginin üzerine gelince tarih ve mesafe görünür.")

            with st.expander("📐 Yörünge bilgileri"):
                el3 = orb["el"]
                st.dataframe(pd.DataFrame([
                    ("Yörünge sınıfı", orb["sinif"]),
                    ("Yarı büyük eksen", f"{gr.tr_sayi(el3['a'], 3)} AU"),
                    ("Dışmerkezlik", gr.tr_sayi(el3["e"], 3)),
                    ("Eğim (ekliptiğe göre)", f"{gr.tr_sayi(el3['i'], 2)}°"),
                    ("Güneş etrafında bir tur", f"{gr.tr_sayi(orb['periyot_gun'] or 0)} gün"),
                    ("Güneş'e en yakın (günberi)", f"{gr.tr_sayi(orb['gunberi_au'] or 0, 3)} AU"),
                    ("Güneş'e en uzak (günöte)", f"{gr.tr_sayi(orb['gunote_au'] or 0, 3)} AU"),
                    ("Dünya yörüngesine en yakın mesafe (MOID)",
                     f"{gr.tr_sayi(orb['moid_au'] * hs.AU_KM / hs.LD_KM, 1)} LD" if orb["moid_au"] else "-"),
                ], columns=["Özellik", "Değer"]), hide_index=True, width="stretch")
                st.caption("AU (astronomik birim) = Dünya–Güneş ortalama uzaklığı ≈ 149,6 milyon km. "
                           "MOID, iki yörüngenin birbirine en çok yaklaştığı yerdir; 0,05 AU (~19,5 LD) altı ve "
                           "yeterince büyük cisimler 'potansiyel tehlikeli' sayılır. Kaynak: NASA JPL Small-Body Database.")

# --- Sekme: Çarpma simülatörü ---
if tab_impact.open:
    with tab_impact:
        st.subheader("💥 Bu asteroit Dünya'ya çarpsaydı ne olurdu?")
        st.caption("Tamamen varsayımsal bir senaryodur; listedeki asteroitlerin hiçbiri bu tarihlerde çarpmayacak.")

        # --- 1) Senaryo ---
        with st.container(border=True):
            s1, s2, s3 = st.columns(3)
            with s1:
                imp_name = st.selectbox("☄️ Asteroit", fdf["isim"].unique(), key="impact_ast")
                imp_row = fdf[fdf["isim"] == imp_name].iloc[0]
                custom = st.checkbox("Çapı ve hızı kendim ayarlayacağım")
                if custom:
                    imp_d = st.slider("Çap (m)", 1, 15000, int(min(max(imp_row["cap_ort_m"], 1), 15000)))
                    imp_v = st.slider("Hız (km/s)", 11.0, 72.0, float(min(max(imp_row["hiz_kms"], 11.0), 72.0)))
                else:
                    imp_d, imp_v = float(imp_row["cap_ort_m"]), float(imp_row["hiz_kms"])
                    st.markdown(f"Çap **~{gr.tr_sayi(imp_d)} m** · Hız **{gr.tr_sayi(imp_v, 1)} km/s**  \n"
                                "<span style='color:#8a94b3;font-size:.85em'>NASA tahmini; Dünya'ya çarpan cisim "
                                "en az 11 km/s hızla girer.</span>", unsafe_allow_html=True)
                    imp_v = max(imp_v, 11.0)
            with s2:
                density_name = st.selectbox("🪨 Bileşim", list(hs.DENSITIES))
                angle = st.slider("📐 Çarpma açısı (°)", 15, 90, 45, help="90° = dik, 45° en olası açıdır.")
            with s3:
                city_names = list(SEHIRLER)
                city = st.selectbox("💥 Çarpma noktası", city_names, index=city_names.index("İstanbul"))
                target_label = st.radio("Zemin", list(hs.TARGETS), horizontal=True)
                water = 3600
                if hs.TARGETS[target_label] == "deniz":
                    water = st.slider("Su derinliği (m)", 100, 8000, 3600, step=100,
                                      help="Okyanus ortalaması ~3.600 m; Marmara Denizi en derin ~1.270 m.")

        model = hs.impact_effects(imp_d, imp_v, hs.DENSITIES[density_name], hs.TARGETS[target_label], angle, water)
        lat, lon = SEHIRLER[city]
        affected = hs.affected_cities(model, lat, lon, SEHIRLER)

        # --- 2) Sonuçlar (tam fizik modeli) ---
        st.markdown(gr.impact_cards_html(model), unsafe_allow_html=True)
        if model["kuresel"]:
            st.error("🌍 Bu enerji **küresel ölçekte** bir felakettir: bazı etkiler tüm gezegeni kaplar. Bu ölçekte "
                     "basitleştirilmiş formüller geçerliliğini yitirir; halkalar Dünya'nın yarı çevresiyle sınırlandı.")

        # --- 3) Ben buradayım ---
        st.markdown("#### 📍 Ben buradayım: çarpmadan sonra neler yaşarsın?")
        others = [c for c in city_names if c != city]
        nearest = min(others, key=lambda c: hs.haversine_km(lat, lon, *SEHIRLER[c]))
        b1, b2 = st.columns([1, 2])
        with b1:
            me = st.selectbox("Senin konumun", others, index=others.index(nearest),
                              help="Varsayılan olarak çarpma noktasına en yakın şehir seçilir.")
            me_km = hs.haversine_km(lat, lon, *SEHIRLER[me])
            me_level, me_text, me_color = hs.worst_effect(model, me_km)
            st.markdown(
                f"<div style='border-left:6px solid {me_color};padding:8px 12px;background:#161c33;border-radius:0'>"
                f"<div style='color:#8a94b3;font-size:.85em'>{me} için en ağır etki</div>"
                f"<div style='font-size:1.2em;font-weight:700;color:#e8ecf5'>{me_text}</div></div>",
                unsafe_allow_html=True)
            st.caption("Süreler çarpma anından itibaren. Isı ışık hızıyla anında, deprem dalgası ~5 km/s, "
                       "şok dalgası ses hızıyla (~0,34 km/s) gelir.")
        with b2:
            st.markdown(gr.observer_timeline_html(hs.observer_events(model, me_km), me, me_km), unsafe_allow_html=True)

        # --- 4) Harita ve etkilenen şehirler ---
        st.markdown("#### 🗺️ Haritada etki alanı")
        mcol, tcol = st.columns([3, 2])
        with mcol:
            st.plotly_chart(gr.impact_map(lat, lon, model, city, affected, (me, *SEHIRLER[me])),
                            width="stretch", config={"displayModeBar": False})
            st.caption("Halkalar: " + " · ".join(f"{r['isim']} {gr.tr_sayi(r['km'])} km" for r in model["yaricaplar"]))
        with tcol:
            if affected:
                st.markdown(f"**Etkilenen şehirler** ({len(affected)}{'+' if len(affected) == 30 else ''})")
                st.dataframe(
                    pd.DataFrame([{"Şehir": a["sehir"], "Uzaklık": f"{gr.tr_sayi(a['km'])} km",
                                   "Şok dalgası": hs.format_duration(a["sok_varis"]), "En ağır etki": a["etki"]}
                                  for a in affected]),
                    hide_index=True, width="stretch", height=560)
            else:
                st.info("Listedeki hiçbir il merkezi ya da dünya şehri etkilenmiyor.")

        st.plotly_chart(gr.energy_comparison(model["enerji_mt"], imp_name), width="stretch",
                        config={"displayModeBar": False})
        st.caption("Model: Collins, Melosh & Marcus (2005), *Earth Impact Effects Program* denklemlerinin eğitim amaçlı "
                   "basitleştirilmiş uygulaması (atmosferde parçalanma, krater, deprem, ısı, şok dalgası, fırlatılan "
                   "malzeme, tsunami). Sonuçlar yaklaşıktır; şehirler il merkezi koordinatlarıyla temsil edilir.")

# --- Sekme: Risk analizi ---
if tab_risk.open:
    with tab_risk:
        st.subheader("⚠️ Risk analizi")
        st.info(
            "Bu sekmede **iki farklı ölçü** var: **Dikkat puanı** bu panelin eğitsel puanıdır ve bir asteroidin "
            "ne kadar dikkat çektiğini gösterir (çarpma olasılığı değildir). **NASA Sentry** ise gerçek çarpma "
            "olasılıklarını hesaplayan resmî izleme sistemidir.", icon="ℹ️")

        # --- A) Dikkat puanı: neden bu puan? ---
        st.markdown("#### 🔎 Dikkat puanı: neden bu puan?")
        a1, a2 = st.columns([2, 3])
        with a1:
            risk_name = st.selectbox("Asteroit seç", fdf.sort_values("risk", ascending=False)["isim"].unique(),
                                     key="risk_ast")
            rr = fdf[fdf["isim"] == risk_name].iloc[0]
            st.markdown(gr.score_card_html(rr), unsafe_allow_html=True)
            st.caption("Puan = Çap (en çok 50) + Yakınlık (en çok 35) + Hız (en çok 15) + NASA 'potansiyel tehlikeli' "
                       "etiketi (+10); 100 ile sınırlı.")
        with a2:
            st.plotly_chart(gr.score_breakdown(fdf, top_n), width="stretch", config={"displayModeBar": False})

        # --- B) Tehlike haritası ---
        st.markdown("#### 🗺️ Tehlike haritası")
        st.plotly_chart(gr.hazard_map(fdf), width="stretch", config={"displayModeBar": False})
        st.caption(
            f"NASA bir asteroidi **potansiyel tehlikeli** sayarsa: çapı ~{hs.PHA_DIAMETER_M} m'den büyük ve yörüngesi "
            f"Dünya yörüngesine 0,05 AU'dan (≈ {gr.tr_sayi(hs.PHA_DISTANCE_LD, 1)} LD) daha çok yaklaşabiliyor. "
            "Grafikteki mesafe bu geçişteki mesafedir; NASA ise yörüngelerin en yakın olabileceği mesafeye (MOID) "
            "bakar. Bu yüzden kırmızı noktalar kırmızı köşenin dışında da görünebilir: bu geçişte uzaktan geçiyorlar "
            "ama yörüngeleri ileride yakınlaşabilir.")

        # --- C) NASA Sentry: gerçek çarpma olasılıkları ---
        st.markdown("#### 🛰️ NASA Sentry: gerçek çarpma olasılıkları")
        try:
            sdf = get_sentry()
        except NasaApiError as exc:
            st.warning(f"Sentry verisi şu an alınamadı: {exc}")
            sdf = None
        if sdf is not None:
            keys = {k: name for name in fdf["isim"].unique() for k in hs.sentry_name_keys(name)}
            on_list = sdf[sdf["des"].isin(keys) | sdf["isim"].isin(keys)]
            flagged = sorted(set(fdf.loc[fdf["sentry"].astype(bool), "isim"]))
            mine = sorted({keys.get(d) or keys.get(n) for d, n in zip(on_list["des"], on_list["isim"])} | set(flagged))
            mine = [m for m in mine if m]

            s1, s2, s3 = st.columns(3)
            s1.metric("Sentry'nin izlediği cisim", gr.tr_sayi(len(sdf)))
            s2.metric("En yüksek Torino seviyesi", int(sdf["torino"].max()),
                      help="0 = tehlike yok. Şu anda hiçbir cisim 1'in üzerinde değil.")
            s3.metric("Senin listende Sentry'de olan", len(mine))
            if mine:
                st.success("Listendeki şu asteroitler Sentry izleme listesinde: **" + "**, **".join(mine) + "**. "
                           "Bu, çarpma olasılıklarının sıfır olmadığı anlamına gelir; ama olasılık son derece küçüktür.")
                if not on_list.empty:
                    st.dataframe(
                        pd.DataFrame({"Asteroit": on_list["isim"],
                                      "Çarpma olasılığı": on_list["olasilik"].map(hs.format_probability),
                                      "Olası yıllar": [f"{a}–{b}" if a != b else f"{a}" for a, b in
                                                       zip(on_list["ilk_yil"], on_list["son_yil"])],
                                      "Palermo": on_list["palermo"].map(lambda v: gr.tr_sayi(v, 2)),
                                      "Torino": on_list["torino"]}),
                        hide_index=True, width="stretch")
            else:
                st.success("Listendeki asteroitlerin hiçbiri Sentry izleme listesinde değil: önümüzdeki 100 yılda "
                           "Dünya'ya çarpma olasılıkları sıfır kabul ediliyor.")

            st.markdown("**Palermo ölçeğine göre en çok izlenen cisimler**")
            st.markdown(gr.sentry_cards_html(sdf, 4), unsafe_allow_html=True)
            st.write("")
            st.plotly_chart(cached_figure("sentry_scatter", sdf, frozenset(mine)), width="stretch", config={"displayModeBar": False})

            st.markdown("**Torino ölçeği** (halka açık tehlike ölçeği, 0–10)")
            st.markdown(gr.torino_scale_html(int(sdf["torino"].max())), unsafe_allow_html=True)
            st.caption(
                "Torino ölçeği olasılığı ve çarpmanın etkisini birlikte değerlendirir. **Palermo ölçeği** ise bilimsel "
                "karşılaştırma içindir: 0'ın üzeri endişe vericidir, −2 ile 0 arası izlenmeye değer, −2'nin altı "
                "arka plandaki doğal riskten çok küçüktür. Yeni gözlemler geldikçe olasılıklar genellikle sıfıra iner.")

            with st.expander("🔍 Sentry listesinin tamamı"):
                q = st.text_input("Asteroit ara", placeholder="Bennu, 2008 JL3 …")
                view = sdf if not q else sdf[sdf["isim"].str.contains(q, case=False, regex=False)]
                st.dataframe(
                    pd.DataFrame({"Asteroit": view["isim"],
                                  "Çarpma olasılığı": view["olasilik"].map(hs.format_probability),
                                  "Olası yıllar": [f"{a}–{b}" if a != b else f"{a}" for a, b in
                                                   zip(view["ilk_yil"], view["son_yil"])],
                                  "Çap (m)": view["cap_m"].round(0),
                                  "Palermo": view["palermo"], "Torino": view["torino"],
                                  "Son gözlem": view["son_gozlem"]}),
                    hide_index=True, width="stretch", height=400)
            st.caption("Kaynak: NASA/JPL Center for Near-Earth Object Studies – Sentry (ssd-api.jpl.nasa.gov). "
                       "Veri günde bir güncellenir.")

# --- Sekme 3: İstatistikler ---
if tab3.open:
    with tab3:
        st.subheader("📊 İstatistikler")

        # --- A) Dönemin özeti ---
        st.markdown("#### 🏆 Bu dönemin özeti")
        st.markdown(gr.records_html(fdf), unsafe_allow_html=True)
        st.write("")
        st.markdown(gr.summary_html(hs.summary_sentences(fdf, size_comparison)), unsafe_allow_html=True)

        # --- B) Dağılımlar ---
        st.markdown("#### 📊 Dağılımlar")
        st.plotly_chart(gr.daily_counts(fdf), width="stretch", config={"displayModeBar": False})
        d1, d2 = st.columns(2)
        with d1:
            st.plotly_chart(gr.size_classes_chart(fdf), width="stretch", config={"displayModeBar": False})
            st.caption("Sınıfın üzerine gelince o büyüklükte bir cismin çarpması hâlinde neler olabileceğini görürsün.")
        with d2:
            st.plotly_chart(gr.speed_chart(fdf), width="stretch", config={"displayModeBar": False})
            st.caption("Hızlar Dünya'ya göre ölçülür. Çarpan bir cisim atmosfere en az 11,2 km/s ile girer, çünkü "
                       "Dünya'nın çekimi onu bu hıza kadar ivmelendirir.")

        # --- C) Büyük resim: NASA/JPL yakın geçiş veritabanı ---
        st.markdown("#### 🌍 Büyük resim: son 12 ayda Ay'dan yakın geçenler")
        today = date.today()
        try:
            cad_year = get_cad(date(today.year - 1, today.month, 1), today, 1.0)
            cad_next = get_cad(today, today + timedelta(days=30), 10.0)
        except NasaApiError as exc:
            st.warning(f"NASA/JPL yakın geçiş verisi şu an alınamadı: {exc}")
            cad_year = cad_next = None
        if cad_year is not None and not cad_year.empty:
            last12 = cad_year[cad_year["tarih"] >= pd.Timestamp(today - timedelta(days=365))]
            closest = last12.loc[last12["mesafe_ay"].idxmin()]
            n_geo = int((last12["mesafe_ay"] < hs.GEO_ORBIT_LD).sum())
            c1, c2, c3 = st.columns(3)
            c1.metric("Ay'dan yakın geçiş (12 ay)", gr.tr_sayi(len(last12)),
                      f"ayda ~{gr.tr_sayi(len(last12) / 12)}", delta_color="off")
            c2.metric("Yılın en yakını", f"{gr.tr_sayi(closest['mesafe_ay'] * hs.LD_KM)} km",
                      f"{closest['isim']} · {gr.tr_tarih(closest['tarih'])}", delta_color="off",
                      help="Dünya'nın merkezinden ölçülen uzaklık; Dünya'nın yarıçapı ~6.371 km.")
            c3.metric("Uydu yörüngesinin içinden geçen", n_geo,
                      help="Yerdurağan iletişim uydularının yörüngesi (Dünya merkezinden ~42.164 km) içinden geçenler.")

            st.plotly_chart(gr.cad_monthly(cad_year, (fdf["tarih"].min(), fdf["tarih"].max())), width="stretch",
                            config={"displayModeBar": False})
            in_range = cad_year[(cad_year["tarih"] >= fdf["tarih"].min().normalize())
                                & (cad_year["tarih"] < fdf["tarih"].max().normalize() + pd.Timedelta(days=1))]
            n_days = max((fdf["tarih"].max().normalize() - fdf["tarih"].min().normalize()).days + 1, 1)
            if len(in_range) or fdf["tarih"].min() >= pd.Timestamp(today - timedelta(days=365)):
                st.caption(
                    f"Açık mavi sütunlar senin seçtiğin dönemi içeren aylar. Bu dönemde ({n_days} gün) NASA kayıtlarına göre "
                    f"**{len(in_range)}** cisim Ay'dan yakın geçti; yıllık ortalamaya göre beklenen "
                    f"~{gr.tr_sayi(len(last12) / 365 * n_days, 1)}."
                    + (f" Yüklediğin listede ise {int((fdf['mesafe_ay'] < 1).sum())} tane var: bu kadar küçük cisimler "
                       "çoğunlukla geçişe çok yakın ya da geçişten sonra keşfedildiği için veri indirildiğinde "
                       "listede olmayabilirler." if int((fdf["mesafe_ay"] < 1).sum()) < len(in_range) else ""))

            l1, l2 = st.columns(2)
            with l1:
                st.markdown("**Yılın en yakın 5 geçişi**")
                st.markdown(gr.cad_list_html(last12, 5, "mesafe_ay"), unsafe_allow_html=True)
            with l2:
                st.markdown("**Önümüzdeki 30 gün** (10 Ay mesafesi içinde)")
                if cad_next is not None and not cad_next.empty:
                    st.markdown(gr.cad_list_html(cad_next, 6, "tarih"), unsafe_allow_html=True)
                else:
                    st.info("Önümüzdeki 30 günde 10 Ay mesafesinden yakın geçecek bilinen bir cisim yok.")
            st.caption(
                "Ay'dan yakın geçenlerin çoğu birkaç metre ile birkaç on metre arasındadır ve genellikle geçişten "
                "yalnızca günler önce, bazen sonra keşfedilir; bu yüzden 'önümüzdeki 30 gün' listesi zamanla dolar. "
                "Çaplar parlaklıktan tahmin edilmiştir. Kaynak: NASA/JPL CNEOS yakın geçiş veritabanı (ssd-api.jpl.nasa.gov).")

# --- Sekme 4: Tablo + detay ---
if tab4.open:
    with tab4:
        st.subheader("📋 Asteroit listesi")

        # --- A) Akıllı tablo ---
        QUICK = {
            "Tümü": lambda d: d,
            "⚠️ Tehlikeli": lambda d: d[d["tehlikeli"]],
            "🛰️ Sentry": lambda d: d[d["sentry"].astype(bool)],
            "🌕 Ay'dan yakın": lambda d: d[d["mesafe_ay"] < 1],
            "🏔️ 1 km+": lambda d: d[d["cap_ort_m"] >= 1000],
        }
        f1, f2 = st.columns([3, 2])
        with f1:
            quick = st.segmented_control("Hızlı filtre", list(QUICK), default="Tümü", key="tbl_quick") or "Tümü"
        with f2:
            q = st.text_input("Ara", placeholder="İsim, örn. 2020 DR2", key="tbl_q")
        tdf = QUICK[quick](fdf)
        if q:
            tdf = tdf[tdf["isim"].str.contains(q.strip(), case=False, regex=False)]
        tdf = tdf.sort_values("risk", ascending=False)

        if tdf.empty:
            st.info("Bu filtreye uyan asteroit yok.")
        else:
            view = pd.DataFrame({
                "İsim": tdf["isim"],
                "Tarih": tdf["tarih"].dt.date,
                "Çap (m)": tdf["cap_ort_m"].round(0),
                "Boyut sınıfı": tdf["cap_ort_m"].map(hs.size_class),
                "Mesafe (LD)": tdf["mesafe_ay"].round(2),
                "Mesafe (km)": tdf["mesafe_km"].round(0),
                "Hız (km/s)": tdf["hiz_kms"].round(1),
                "Dikkat puanı": tdf["risk"].round(0),
                "Durum": tdf["tehlikeli"].map({True: "⚠️ Tehlikeli", False: "—"})
                         + tdf["sentry"].astype(bool).map({True: " · 🛰️", False: ""}),
                "JPL": tdf["jpl_url"],
            })
            st.session_state["tbl_names"] = list(view["İsim"])

            def _pick_from_table():
                rows = st.session_state["tbl"].selection.rows
                if rows:
                    st.session_state["detail_ast"] = st.session_state["tbl_names"][rows[0]]

            st.dataframe(
                view, width="stretch", hide_index=True, height=min(38 + 35 * len(view), 460),
                on_select=_pick_from_table, selection_mode="single-row", key="tbl",
                column_config={
                    "Tarih": st.column_config.DateColumn(format="DD.MM.YYYY"),
                    "Çap (m)": st.column_config.NumberColumn(format="localized", help="Ortalama tahmini çap"),
                    "Mesafe (LD)": st.column_config.NumberColumn(format="localized", help="1 LD = Ay'ın uzaklığı"),
                    "Mesafe (km)": st.column_config.NumberColumn(format="localized"),
                    "Hız (km/s)": st.column_config.NumberColumn(format="localized"),
                    "Dikkat puanı": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d",
                                                                    help="Eğitsel puan; Risk Analizi sekmesine bak"),
                    "JPL": st.column_config.LinkColumn(display_text="Aç ↗"),
                },
            )
            st.caption(f"{len(view)} asteroit · Dikkat puanına göre sıralı; başlığa tıklayarak sıralamayı değiştir. "
                       "Bir satırı seçince detayı aşağıda açılır.")

            d1, d2, _ = st.columns([1, 1, 2])
            d1.download_button("⬇️ Excel için CSV", to_excel_csv(tdf), "asteroitler.csv", "text/csv",
                               help="Türkçe Excel'de doğrudan açılır (; ayraç, virgüllü ondalık).")
            d2.download_button("⬇️ Ham JSON", json.dumps(raw, ensure_ascii=False, indent=2).encode("utf-8"),
                               "neows_raw.json", "application/json")

        # --- B) Kimlik kartı ---
        st.markdown("#### 🪪 Asteroit kimlik kartı")
        names = list(fdf.sort_values("risk", ascending=False)["isim"].unique())
        if st.session_state.get("detail_ast") not in names:
            st.session_state["detail_ast"] = names[0]
        choice = st.selectbox("Asteroit seç (ya da tablodan bir satır seç)", names, key="detail_ast")
        row = fdf[fdf["isim"] == choice].iloc[0]
        try:
            orbit = get_sbdb(str(row["id"]))
        except NasaApiError:
            orbit = None
        st.markdown(gr.id_card_html(row, orbit), unsafe_allow_html=True)
        st.caption(f"Boyut olarak {size_comparison(row['cap_ort_m'])}. Yörünge bilgisi: NASA/JPL SBDB."
                   + ("" if orbit else " (Yörünge bilgisi şu an alınamadı.)"))

        # --- C) Yaklaşma geçmişi ---
        st.markdown("#### 🕰️ Yaklaşma geçmişi ve geleceği")
        try:
            with st.spinner("NASA/JPL'den yakın geçiş kayıtları alınıyor..."):
                hist = get_history(str(row["id"]))
        except NasaApiError as err:
            st.warning(f"Yakın geçiş kayıtları alınamadı: {err}")
            hist = None
        if hist is not None and not hist.empty:
            hsum = hs.history_summary(hist, date.today(), row["tarih"])
            best = hsum["en_yakin"]
            h1, h2, h3 = st.columns(3)
            h1.metric("Kayıtlı yakın geçiş", hsum["toplam"], f"{hsum['gecmis']} geçmiş · {hsum['gelecek']} gelecek",
                      delta_color="off", help="1900–2200 arası, Dünya'ya 0,2 AU (≈ 78 LD) içindeki geçişler.")
            if hsum["sonraki"] is not None:
                nx = hsum["sonraki"]
                h2.metric("Bir sonraki yaklaşma", f"{hsum['sonraki_sure']} sonra",
                          f"{gr.tr_tarih(nx['tarih'])} {nx['tarih'].year} · {gr.tr_sayi(nx['mesafe_ay'], 1)} LD",
                          delta_color="off")
            else:
                h2.metric("Bir sonraki yaklaşma", "2200'e kadar yok")
            h3.metric("Kayıtlardaki en yakın geçiş", f"{gr.tr_sayi(best['mesafe_ay'], 2)} LD",
                      f"{gr.tr_tarih(best['tarih'])} {best['tarih'].year} · {gr.tr_sayi(best['mesafe_ay'] * hs.LD_KM)} km",
                      delta_color="off")
            st.plotly_chart(gr.history_timeline(hist, row["isim"], row["tarih"]), width="stretch",
                            config={"displayModeBar": False})
            st.caption("Gri: geçmiş, mavi: gelecek geçişler. Yeşil halka listedeki bu geçiş, kırmızı halka kayıtlardaki "
                       "en yakın geçiş. Uzak gelecekteki tarihlerin belirsizliği artar. Kaynak: NASA/JPL yakın geçiş "
                       "veritabanı (anahtarsız).")
        elif hist is not None:
            st.info("Bu asteroit için 1900–2200 arasında 0,2 AU içinde kayıtlı bir Dünya geçişi bulunamadı.")

st.sidebar.markdown("---")
st.sidebar.caption("Veri: NASA NeoWs • api.nasa.gov")
