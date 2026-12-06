"""
hesaplamalar.py
---------------
Projedeki bilimsel hesaplamalar (arayüzden bağımsız, saf Python + numpy):

  1. Yörünge mekaniği  -> Kepler denklemiyle gezegen/asteroit konumu ve yörüngesi
  2. Risk skoru        -> Çap, mesafe ve hızdan 0-100 arası eğitsel bir puan
  3. Çarpma etkileri   -> Enerji (megaton TNT), krater çapı, etki yarıçapları

Not: Sonuçlar eğitim amaçlı YAKLAŞIK değerlerdir; resmî risk ölçeği Torino/Palermo'dur.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

import numpy as np
import pandas as pd

# ===========================================================================
# 1) YÖRÜNGE MEKANİĞİ
# ===========================================================================
J2000 = 2451545.0  # 1 Ocak 2000 12:00 TT, Jülyen günü
GAUSS_N = 0.9856076686  # 1 AU yarı büyük eksenli cismin ortalama hareketi (derece/gün)

# Gezegenlerin J2000 yörünge elemanları (NASA JPL "Approximate Positions of the Planets")
# a: yarı büyük eksen (AU), e: dışmerkezlik, i: eğim, node: çıkış düğümü boylamı (Ω),
# peri: günberi boylamı (ϖ = Ω + ω), L: ortalama boylam  (açılar derece)
PLANETS = {
    "Merkür": dict(a=0.38709893, e=0.20563069, i=7.00487, node=48.33167, peri=77.45645, L=252.25084, renk="#b5b5b5", boy=5),
    "Venüs": dict(a=0.72333199, e=0.00677323, i=3.39471, node=76.68069, peri=131.53298, L=181.97973, renk="#e8c07d", boy=7),
    "Dünya": dict(a=1.00000011, e=0.01671022, i=0.00005, node=-11.26064, peri=102.94719, L=100.46435, renk="#3fa7ff", boy=8),
    "Mars": dict(a=1.52366231, e=0.09341233, i=1.85061, node=49.57854, peri=336.04084, L=355.45332, renk="#e5603b", boy=6),
    "Jüpiter": dict(a=5.20336301, e=0.04839266, i=1.30530, node=100.55615, peri=14.75385, L=34.40438, renk="#d9a066", boy=12),
}


def julian_date(dt: datetime | None = None) -> float:
    """Tarihi Jülyen gününe çevirir (astronomide standart zaman ölçeği)."""
    dt = dt or datetime.now(timezone.utc)
    return dt.timestamp() / 86400.0 + 2440587.5


def solve_kepler(M: float, e: float, tol: float = 1e-10) -> float:
    """Kepler denklemi  E - e·sin(E) = M  'i Newton yöntemiyle çözer (radyan)."""
    E = M if e < 0.8 else math.pi
    for _ in range(50):
        dE = (E - e * math.sin(E) - M) / (1 - e * math.cos(E))
        E -= dE
        if abs(dE) < tol:
            break
    return E


def _to_ecliptic(r, nu, i, node, argp):
    """Yörünge düzlemindeki (r, ν) noktasını güneş merkezli ekliptik x,y,z'ye döndürür."""
    u = argp + nu  # enlem argümanı
    x = r * (np.cos(node) * np.cos(u) - np.sin(node) * np.sin(u) * np.cos(i))
    y = r * (np.sin(node) * np.cos(u) + np.cos(node) * np.sin(u) * np.cos(i))
    z = r * (np.sin(u) * np.sin(i))
    return x, y, z


def orbit_path(a, e, i_deg, node_deg, argp_deg, n_points: int = 360):
    """Yörünge elipsinin tamamını x,y,z dizileri olarak döndürür."""
    nu = np.linspace(0, 2 * np.pi, n_points)
    r = a * (1 - e**2) / (1 + e * np.cos(nu))
    return _to_ecliptic(r, nu, *np.radians([i_deg, node_deg, argp_deg]))


def position_at(a, e, i_deg, node_deg, argp_deg, M0_deg, epoch_jd, n_deg_day, jd=None):
    """Verilen anda (jd) cismin x,y,z konumu (AU)."""
    jd = jd or julian_date()
    M = math.radians((M0_deg + n_deg_day * (jd - epoch_jd)) % 360)
    E = solve_kepler(M, e)
    nu = 2 * math.atan2(math.sqrt(1 + e) * math.sin(E / 2), math.sqrt(1 - e) * math.cos(E / 2))
    r = a * (1 - e * math.cos(E))
    x, y, z = _to_ecliptic(np.array(r), np.array(nu), *np.radians([i_deg, node_deg, argp_deg]))
    return float(x), float(y), float(z)


def planet_elements(name: str) -> dict:
    """Gezegen elemanlarını asteroitlerle aynı biçime (ω, M0, n, epoch) çevirir."""
    p = PLANETS[name]
    return dict(
        a=p["a"], e=p["e"], i=p["i"], node=p["node"],
        argp=p["peri"] - p["node"], M0=p["L"] - p["peri"],
        epoch=J2000, n=GAUSS_N / p["a"] ** 1.5,
    )


def asteroid_elements(orbital_data: dict) -> dict:
    """NeoWs lookup yanıtındaki orbital_data'yı sayısal elemanlara çevirir."""
    f = lambda k: float(orbital_data[k])  # noqa: E731
    return dict(
        a=f("semi_major_axis"), e=f("eccentricity"), i=f("inclination"),
        node=f("ascending_node_longitude"), argp=f("perihelion_argument"),
        M0=f("mean_anomaly"), epoch=f("epoch_osculation"), n=f("mean_motion"),
    )


# ---------------------------------------------------------------------------
# 1b) YAKIN GEÇİŞ İZİ: Dünya + asteroit konumları zaman içinde
# ---------------------------------------------------------------------------
AU_KM = 149_597_870.7
LD_KM = 384_400.0
# Dünya-Ay ağırlık merkezi, J2000 elemanları ve yüzyıllık değişim hızları
# (JPL "Approximate Positions of the Planets", Tablo 1, 1800-2050). Sabit elemanlardan daha doğrudur.
EARTH_EL = dict(a=(1.00000261, 0.00000562), e=(0.01671123, -0.00004392), i=(-0.00001531, -0.01294668),
                L=(100.46457166, 35999.37244981), peri=(102.93768193, 0.32327364), node=(0.0, 0.0))


def earth_xyz(jd: float) -> tuple[float, float, float]:
    """Dünya'nın güneş merkezli ekliptik konumu (AU)."""
    T = (jd - J2000) / 36525.0
    v = {k: base + rate * T for k, (base, rate) in EARTH_EL.items()}
    M = math.radians((v["L"] - v["peri"]) % 360)
    E = solve_kepler(M, v["e"])
    nu = 2 * math.atan2(math.sqrt(1 + v["e"]) * math.sin(E / 2), math.sqrt(1 - v["e"]) * math.cos(E / 2))
    r = v["a"] * (1 - v["e"] * math.cos(E))
    x, y, z = _to_ecliptic(np.array(r), np.array(nu),
                           *np.radians([v["i"], v["node"], v["peri"] - v["node"]]))
    return float(x), float(y), float(z)


def body_xyz(el: dict, jd: float) -> tuple[float, float, float]:
    """asteroid_elements / fetch_sbdb biçimindeki elemanlarla verilen andaki konum (AU)."""
    return position_at(el["a"], el["e"], el["i"], el["node"], el["argp"], el["M0"], el["epoch"], el["n"], jd=jd)


def _track(el: dict, jds: np.ndarray):
    earth = np.array([earth_xyz(j) for j in jds])
    ast = np.array([body_xyz(el, j) for j in jds])
    return earth, ast


def flyby_track(el: dict, jd_center: float, days: int = 60, step_days: float = 0.25) -> dict:
    """
    Yakın geçiş öncesi/sonrası [-days, +days] boyunca Dünya ve asteroit konumları.
    İki cisim problemi (Kepler) ile hesaplanır; Dünya'nın çekimi ihmal edildiği için YAKLAŞIKTIR.

    Dönen sözlük:
      jd, earth (N×3 AU), ast (N×3 AU), geo_ld (N×3, Dünya merkezli, LD), dist_ld (N),
      ca: en yakın an {jd, dist_ld, hiz_kms}, plane: geçiş düzlemindeki (x, y) koordinatları (LD)
    """
    jds = jd_center + np.arange(-days, days + step_days / 2, step_days)
    earth, ast = _track(el, jds)
    geo_ld = (ast - earth) * AU_KM / LD_KM
    dist = np.linalg.norm(geo_ld, axis=1)

    # En yakın anı ince adımla (10 dk) yeniden ara
    k = int(np.argmin(dist))
    fine = np.arange(jds[max(k - 1, 0)], jds[min(k + 1, len(jds) - 1)], 10 / 1440)
    fe, fa = _track(el, fine)
    fgeo = (fa - fe) * AU_KM / LD_KM
    fd = np.linalg.norm(fgeo, axis=1)
    j = int(np.argmin(fd))
    r_ca = fgeo[j]
    vel = (fgeo[min(j + 1, len(fine) - 1)] - fgeo[max(j - 1, 0)]) / ((fine[1] - fine[0]) * 2 * 86400)  # LD/s
    speed_kms = float(np.linalg.norm(vel) * LD_KM)

    # Geçiş düzlemi: x = hareket yönü, y = Dünya'dan en yakın noktaya doğru. En yakın nokta (0, d_min) olur.
    u = vel / (np.linalg.norm(vel) or 1)
    w = r_ca - np.dot(r_ca, u) * u
    w = w / np.linalg.norm(w) if np.linalg.norm(w) > 1e-9 else np.cross(u, [0, 0, 1]) / np.linalg.norm(np.cross(u, [0, 0, 1]))
    plane = np.column_stack([geo_ld @ u, geo_ld @ w])

    return dict(jd=jds, earth=earth, ast=ast, geo_ld=geo_ld, dist_ld=dist, plane=plane,
                ca=dict(jd=float(fine[j]), dist_ld=float(fd[j]), hiz_kms=speed_kms))


def jd_to_datetime(jd: float):
    """Jülyen gününü UTC datetime'a çevirir (julian_date'in tersi)."""
    return datetime.fromtimestamp((jd - 2440587.5) * 86400.0, tz=timezone.utc)


# ===========================================================================
# 2) RİSK SKORU (eğitsel)
# ===========================================================================
def _clip01(x):
    return np.clip(x, 0.0, 1.0)


def risk_components(diameter_m, distance_ld, velocity_kms, hazardous) -> dict:
    """
    Dikkat puanının parçaları (puan cinsinden; toplamları en fazla 110, sonra 100'e kırpılır).
      - Çap    (en çok 50): 10 m -> 0, 1 km ve üzeri -> 50   (logaritmik)
      - Mesafe (en çok 35): 0,1 LD ve altı -> 35, 100 LD ve üzeri -> 0 (logaritmik)
      - Hız    (en çok 15): 5 km/s -> 0, 40 km/s -> 15
      - NASA 'potansiyel tehlikeli' dediyse +10
    pandas Series ya da tek sayı ile çalışır.
    """
    return {
        "cap": 50 * _clip01(np.log10(np.maximum(diameter_m, 1e-3) / 10) / 2),
        "mesafe": 35 * _clip01(1 - np.log10(np.maximum(distance_ld, 1e-3) / 0.1) / 3),
        "hiz": 15 * _clip01((np.asarray(velocity_kms, dtype=float) - 5) / 35),
        "pha": 10 * np.asarray(hazardous, dtype=float),
    }


def risk_score(diameter_m, distance_ld, velocity_kms, hazardous):
    """0-100 arası eğitsel 'dikkat puanı' (bkz. risk_components). Gerçek çarpma olasılığı DEĞİLDİR."""
    c = risk_components(diameter_m, distance_ld, velocity_kms, hazardous)
    return np.clip(np.round(c["cap"] + c["mesafe"] + c["hiz"] + c["pha"], 1), 0, 100)


def risk_explanation(diameter_m, distance_ld, velocity_kms, hazardous) -> list[str]:
    """Puanı sade Türkçe cümlelerle açıklar (tek asteroit için)."""
    c = {k: float(v) for k, v in risk_components(diameter_m, distance_ld, velocity_kms, hazardous).items()}
    main = max(("cap", "mesafe", "hiz"), key=lambda k: c[k])
    names = {"cap": "büyüklüğünden", "mesafe": "Dünya'ya yakınlığından", "hiz": "hızından"}
    out = [f"Puanın en büyük kısmı {names[main]} geliyor."]
    if diameter_m >= PHA_DIAMETER_M:
        out.append(f"~{_tr(diameter_m)} m çapıyla, NASA'nın dikkat ettiği {PHA_DIAMETER_M} m sınırının üzerinde.")
    else:
        out.append(f"~{_tr(diameter_m)} m çapıyla {PHA_DIAMETER_M} m sınırının altında; çarpsa bile bölgesel etki yapar.")
    if distance_ld < 1:
        out.append(f"{_tr(distance_ld, 2)} Ay mesafesi: Ay'dan bile yakın geçiyor.")
    elif distance_ld <= PHA_DISTANCE_LD:
        out.append(f"{_tr(distance_ld, 1)} Ay mesafesi: astronomik ölçekte yakın sayılır.")
    else:
        out.append(f"{_tr(distance_ld, 1)} Ay mesafesi: rahat bir uzaklık.")
    if hazardous:
        out.append("NASA bu cismi 'potansiyel tehlikeli' sınıfında tutuyor (+10 puan): büyük ve yörüngesi Dünya'nınkine yakın.")
    out.append("Bu geçişte Dünya'ya çarpma ihtimali yok; puan yalnızca ne kadar dikkat çektiğini gösterir.")
    return out


# NASA'nın "potansiyel tehlikeli asteroit" (PHA) ölçütleri: H <= 22 (~140 m) ve MOID <= 0,05 AU
PHA_DIAMETER_M = 140
PHA_DISTANCE_LD = 0.05 * AU_KM / LD_KM  # ~19,5 LD


RISK_LEVELS = [  # (üst sınır, etiket, renk)
    (20, "Çok düşük", "#2ecc71"),
    (40, "Düşük", "#a3d65c"),
    (60, "Orta", "#f1c40f"),
    (80, "Yüksek", "#e67e22"),
    (101, "Çok yüksek", "#e74c3c"),
]


def risk_level(score: float) -> tuple[str, str]:
    """Puana karşılık gelen (etiket, renk)."""
    for limit, label, color in RISK_LEVELS:
        if score < limit:
            return label, color
    return RISK_LEVELS[-1][1:]


# ===========================================================================
# 3) ÇARPMA ETKİLERİ
#    Collins, Melosh & Marcus (2005), "Earth Impact Effects Program", Meteoritics & Planetary Science 40(6).
#    Makaledeki denklemlerin eğitim amaçlı BASİTLEŞTİRİLMİŞ bir uygulamasıdır; sonuçlar yaklaşıktır.
# ===========================================================================
MT_TNT_J = 4.184e15  # 1 megaton TNT = 4.184e15 joule
KT_TNT_J = 4.184e12
G = 9.81
R_EARTH_KM = 6371.0
DENSITIES = {"Taşlı (kaya)": 3000, "Demir-nikel": 7800, "Kuyruklu yıldız (buz)": 1000}
TARGETS = {"Kara (kaya)": "kara", "Deniz / okyanus": "deniz"}
TARGET_ROCK_DENSITY = 2500
WATER_DENSITY = 1000

# Atmosfer (Collins 2005, Bölüm 3)
ATM_H = 8000.0       # ölçek yüksekliği (m)
ATM_RHO0 = 1.2       # deniz seviyesinde hava yoğunluğu (kg/m3)
DRAG_CD = 2.0
PANCAKE_FP = 7.0     # parçalanan bulutun en fazla genişleme oranı

# Bilinen patlamalar (megaton TNT)
ENERGY_REFERENCES = {
    "Hiroşima atom bombası (1945)": 0.015,
    "Çelyabinsk meteoru (2013)": 0.5,
    "Tunguska olayı (1908)": 12,
    "Çar Bombası - en büyük nükleer test": 50,
    "Krakatoa yanardağı (1883)": 200,
    "Dinozorları yok eden Chicxulub": 1e8,
}
CRATER_REFERENCES = {  # nihai krater çapı (km)
    "Arizona Meteor Krateri (ABD)": 1.2,
    "Ries Krateri (Almanya)": 24,
    "Chicxulub Krateri (Meksika)": 180,
}
QUAKE_REFERENCES = {  # moment büyüklüğü
    "1999 Gölcük depremi": 7.6,
    "2023 Kahramanmaraş depremi": 7.8,
    "1960 Şili depremi (kayıtlardaki en büyük)": 9.5,
}

# Hava şoku basınç eşikleri (Pa) -> hasar
BLAST_LEVELS = [
    # (eşik Pa, halka adı, renk, açıklama)
    (138_000, "Ağır hasar (20 psi)", "#e74c3c", "Betonarme binalar yıkılır"),
    (34_500, "Orta hasar (5 psi)", "#f1c40f", "Konutların çoğu çöker"),
    (20_700, "Yaralanma (3 psi)", "#e67e22", "Ağır yaralanmalar, ağaçlar devrilir"),
    (6_900, "Hafif hasar (1 psi)", "#3498db", "Hafif yapı hasarı, uçan camlar yaralar"),
    (1_000, "Cam kırılması (0,15 psi)", "#85c1e9", "Pencereler kırılır (Çelyabinsk 2013'teki gibi)"),
]
# Isı eşikleri (J/m²), 1 Mt için; enerjiyle E^(1/6) ölçeklenir (Collins 2005, Tablo 2)
THERMAL_LEVELS_1MT = [
    (1.0e6, "Giysiler tutuşur", "#ff6b6b"),
    (0.42e6, "3. derece yanık", "#f39c12"),
    (0.25e6, "2. derece yanık", "#f8c471"),
]
SOUND_SPEED_KMS = 0.34
SEISMIC_SPEED_KMS = 5.0

MAX_EFFECT_RADIUS_KM = math.pi * R_EARTH_KM  # ≈ 20.015 km: Dünya üzerindeki en uzak nokta


def _yield_strength(rho_i: float) -> float:
    """Cismin dayanımı (Pa), yoğunluktan (Collins 2005, denk. 10)."""
    return 10 ** (2.107 + 0.0624 * math.sqrt(rho_i))


def _atmospheric_entry(L0: float, v0: float, rho_i: float, theta: float) -> dict:
    """Parçalanma yüksekliği, havada patlama yüksekliği ve yere çarpma hızı (Collins 2005, denk. 8-20)."""
    Yi = _yield_strength(rho_i)
    If = 4.07 * DRAG_CD * ATM_H * Yi / (rho_i * L0 * v0**2 * math.sin(theta))
    # Parçalanmadan inen cisim için yere varış hızı (denk. 8, z = 0)
    v_ground = v0 * math.exp(-3 * ATM_RHO0 * DRAG_CD * ATM_H / (4 * rho_i * L0 * math.sin(theta)))
    if If >= 1:  # dayanım yeterli: parçalanmadan yere ulaşır
        return dict(breakup_m=None, burst_m=None, v_ground=v_ground)
    z_star = -ATM_H * (math.log(Yi / (ATM_RHO0 * v0**2)) + 1.308 - 0.314 * If - 1.303 * math.sqrt(1 - If))
    rho_z = ATM_RHO0 * math.exp(-z_star / ATM_H)
    l_disp = L0 * math.sin(theta) * math.sqrt(rho_i / (DRAG_CD * rho_z))
    z_burst = z_star - 2 * ATM_H * math.log(1 + l_disp / (2 * ATM_H) * math.sqrt(PANCAKE_FP**2 - 1))
    if z_burst > 0:
        return dict(breakup_m=max(z_star, 0), burst_m=z_burst, v_ground=0.0)
    return dict(breakup_m=max(z_star, 0), burst_m=None, v_ground=v_ground)


def _transient_crater(L: float, v: float, rho_i: float, rho_t: float, theta: float, coef: float = 1.161) -> float:
    """Geçici krater çapı (m) (Collins 2005, denk. 21; su için katsayı 1.365, denk. 22)."""
    return coef * (rho_i / rho_t) ** (1 / 3) * L**0.78 * v**0.44 * G**-0.22 * math.sin(theta) ** (1 / 3)


def _final_crater(d_tc: float) -> tuple[float, float]:
    """Nihai krater çapı ve derinliği (m). Basit/karmaşık ayrımı 3,2 km (denk. 25-28)."""
    if 1.25 * d_tc <= 3200:
        return 1.25 * d_tc, d_tc / (2 * math.sqrt(2))
    d_fr = 1.17 * d_tc**1.13 / 3200**0.13
    return d_fr, 400 * (d_fr / 1000) ** 0.3


def impact_effects(diameter_m: float, velocity_kms: float, density: float = 3000,
                   target: str = "kara", angle_deg: float = 45, water_depth_m: float = 3600) -> dict:
    """
    Bir çarpmanın tüm ana sonuçlarını hesaplar. Uzaklığa bağlı etkiler için effects_at() kullanılır.
    target: "kara" ya da "deniz" (deniz için water_depth_m su derinliği).
    """
    L0, v0, theta = float(diameter_m), float(velocity_kms) * 1000, math.radians(angle_deg)
    mass = density * (4 / 3) * math.pi * (L0 / 2) ** 3
    energy_j = 0.5 * mass * v0**2
    energy_mt = energy_j / MT_TNT_J

    entry = _atmospheric_entry(L0, v0, density, theta)
    airburst = entry["burst_m"] is not None
    v_g = entry["v_ground"]
    ground_j = 0.0 if airburst else 0.5 * mass * v_g**2
    blast_j = energy_j if airburst else ground_j  # hava şoku: havada patlamada tüm enerji, aksi halde yere ulaşan

    ocean = target == "deniz"
    crater_m = depth_m = d_tc = 0.0
    water_cavity_m = rim_wave_m = 0.0
    if not airburst:
        v_floor = v_g
        if ocean:
            water_cavity_m = _transient_crater(L0, v_g, density, WATER_DENSITY, theta, coef=1.365)
            rim_wave_m = min(water_cavity_m / 14.1, water_depth_m)
            v_floor = v_g * math.exp(-3 * WATER_DENSITY * DRAG_CD * water_depth_m / (2 * density * L0 * math.sin(theta)))
        if v_floor > 100:  # deniz tabanına anlamlı hızla ulaşıyorsa krater oluşur
            d_tc = _transient_crater(L0, v_floor, density, TARGET_ROCK_DENSITY, theta)
            crater_m, depth_m = _final_crater(d_tc)

    fireball_m = 0.002 * ground_j ** (1 / 3) if (not airburst and v_g >= 15_000) else 0.0
    quake_M = 0.67 * math.log10(ground_j) - 5.87 if ground_j > 0 else None

    model = dict(
        kutle_kg=mass, enerji_j=energy_j, enerji_mt=energy_mt,
        hirosima_kati=energy_mt / ENERGY_REFERENCES["Hiroşima atom bombası (1945)"],
        havada_patlama=airburst,
        patlama_yuksekligi_km=(entry["burst_m"] / 1000) if airburst else None,
        parcalanma_yuksekligi_km=(entry["breakup_m"] / 1000) if entry["breakup_m"] is not None else None,
        yere_hiz_kms=v_g / 1000, yere_enerji_mt=ground_j / MT_TNT_J,
        yere_enerji_orani=ground_j / energy_j if energy_j else 0,
        _blast_j=blast_j, _ground_j=ground_j, _burst_m=entry["burst_m"] or 0.0,
        gecici_krater_m=d_tc, krater_m=crater_m, krater_derinlik_m=depth_m,
        ates_topu_km=fireball_m / 1000, deprem_M=quake_M,
        deniz=ocean, su_derinligi_m=water_depth_m if ocean else 0, su_boslugu_m=water_cavity_m,
        kiyi_dalgasi_m=rim_wave_m,
    )
    model["yaricaplar"], model["kuresel"] = _effect_radii(model)
    return model


# ---------------------------------------------------------------------------
# Uzaklığa bağlı etkiler
# ---------------------------------------------------------------------------
def _overpressure(model: dict, r_km: float) -> float:
    """Hava şoku aşırı basıncı (Pa), 1 kt ölçekli (Collins 2005, denk. 54). Havada patlamada eğik mesafe."""
    E_kt = model["_blast_j"] / KT_TNT_J
    if E_kt <= 0:
        return 0.0
    r_m = math.hypot(r_km * 1000, model["_burst_m"])
    r1 = max(r_m, 1.0) / E_kt ** (1 / 3)
    px, rx = 75_000.0, 290.0
    return px * rx / (4 * r1) * (1 + 3 * (rx / r1) ** 1.3)


def _wind_speed(p: float) -> float:
    """Şok dalgası arkasındaki rüzgâr hızı (m/s) (denk. 57)."""
    P0, c0 = 1e5, 330.0
    return 5 * p / (7 * P0) * c0 / math.sqrt(1 + 6 * p / (7 * P0))


def _thermal(model: dict, r_km: float) -> float:
    """Isı enerjisi akısı (J/m²); ateş topunun ufkun üstünde kalan kısmı hesaba katılır (denk. 32-37)."""
    Rf = model["ates_topu_km"] * 1000
    if Rf <= 0:
        return 0.0
    r = max(r_km * 1000, 1.0)
    delta = r / (R_EARTH_KM * 1000)
    h = (1 - math.cos(delta)) * R_EARTH_KM * 1000  # ufkun altında kalan yükseklik
    if h >= Rf:
        return 0.0
    d = math.acos(h / Rf)
    f = (2 / math.pi) * (d - (h / Rf) * math.sin(d))
    return f * 3e-3 * model["_ground_j"] / (2 * math.pi * r**2)


def _thermal_thresholds(model: dict):
    e_mt = max(model["_ground_j"] / MT_TNT_J, 1e-9)
    return [(phi * e_mt ** (1 / 6), name, color) for phi, name, color in THERMAL_LEVELS_1MT]


def _quake_at(model: dict, r_km: float) -> float | None:
    """Uzaklıktaki etkin deprem büyüklüğü (Collins 2005, denk. 40). r km, Δ radyan."""
    M = model["deprem_M"]
    if M is None:
        return None
    if r_km < 60:
        return M - 0.0238 * r_km
    if r_km < 700:
        return M - 0.0048 * r_km - 1.1644
    return M - 1.66 * math.log10(r_km / R_EARTH_KM) - 6.399


def _ejecta_m(model: dict, r_km: float) -> float:
    """Fırlatılan malzeme kalınlığı (m) (denk. 47)."""
    d_tc = model["gecici_krater_m"]
    r = r_km * 1000
    if d_tc <= 0 or r <= d_tc / 2:
        return 0.0
    return d_tc**4 / (112 * r**3)


def _tsunami_m(model: dict, r_km: float) -> float:
    """Tsunami dalga yüksekliği (m), kıyı dalgasının 1/r ile azalması (Collins 2005, Bölüm 10)."""
    if not model["deniz"] or model["su_boslugu_m"] <= 0:
        return 0.0
    R_rw = 0.75 * model["su_boslugu_m"]
    r = r_km * 1000
    return model["kiyi_dalgasi_m"] if r <= R_rw else model["kiyi_dalgasi_m"] * R_rw / r


def effects_at(model: dict, r_km: float) -> dict:
    """Çarpma noktasından r_km uzaklıkta etkiler ve varış süreleri (saniye)."""
    p = _overpressure(model, r_km)
    slant_km = math.hypot(r_km, model["_burst_m"] / 1000)
    return dict(
        uzaklik_km=r_km,
        krater_icinde=r_km * 1000 <= model["krater_m"] / 2,
        ates_topu_icinde=r_km <= model["ates_topu_km"],
        isi_jm2=_thermal(model, r_km),
        isi_esikleri=_thermal_thresholds(model),
        basinc_pa=p, ruzgar_ms=_wind_speed(p), sok_varis_s=slant_km / SOUND_SPEED_KMS,
        deprem_M=_quake_at(model, r_km), deprem_varis_s=r_km / SEISMIC_SPEED_KMS,
        ejekta_m=_ejecta_m(model, r_km), ejekta_varis_s=math.sqrt(2 * r_km * 1000 / G),
        tsunami_m=_tsunami_m(model, r_km),
        tsunami_varis_s=(r_km * 1000 / math.sqrt(G * model["su_derinligi_m"])) if model["deniz"] else None,
    )


def _solve_radius(fn, threshold: float, hi: float = MAX_EFFECT_RADIUS_KM) -> tuple[float, bool]:
    """fn(r) azalan; fn(r) = threshold olduğu r (km). Dünya yarı çevresinde bile aşılıyorsa (hi, True)."""
    if fn(0.001) < threshold:
        return 0.0, False
    if fn(hi) >= threshold:
        return hi, True
    lo = 0.001
    for _ in range(60):
        mid = math.sqrt(lo * hi)
        lo, hi = (mid, hi) if fn(mid) >= threshold else (lo, mid)
    return hi, False


def _effect_radii(model: dict) -> tuple[list[dict], bool]:
    radii = []
    if model["ates_topu_km"] > 0:
        radii.append(dict(isim="Ateş topu", km=model["ates_topu_km"], renk="#ffffff",
                          aciklama="Her şey buharlaşır", sinirlandi=False))
    for phi, name, color in _thermal_thresholds(model)[1:2]:  # haritada yalnızca 3. derece yanık
        km, capped = _solve_radius(lambda r: _thermal(model, r), phi)
        if km > model["ates_topu_km"]:
            radii.append(dict(isim=name, km=km, renk=color, aciklama="Açıkta olan herkes ağır yanık alır",
                              sinirlandi=capped))
    for p, name, color, desc in BLAST_LEVELS:
        km, capped = _solve_radius(lambda r: _overpressure(model, r), p)
        if km > 0:
            radii.append(dict(isim=name, km=km, renk=color, aciklama=desc, sinirlandi=capped))
    for r in radii:
        if r["sinirlandi"]:
            r["aciklama"] += " (küresel etki – tüm gezegen)"
    radii.sort(key=lambda r: r["km"], reverse=True)
    return radii, any(r["sinirlandi"] for r in radii)


def worst_effect(model: dict, r_km: float) -> tuple[int, str, str]:
    """Bir noktadaki en ağır etki: (şiddet 0-9, kısa açıklama, renk). 0 = etkilenmez."""
    e = effects_at(model, r_km)
    if e["krater_icinde"]:
        return 9, "Krater içinde kalır", "#6e2c00"
    if e["ates_topu_icinde"]:
        return 9, "Ateş topu: buharlaşır", "#ffffff"
    levels = []
    for i, (p, _, color, desc) in enumerate(BLAST_LEVELS):
        if e["basinc_pa"] >= p:
            levels.append(((8, 6, 5, 4, 2)[i], desc, color))
            break
    for phi, name, color in e["isi_esikleri"]:
        if e["isi_jm2"] >= phi:
            levels.append((7 if name != "2. derece yanık" else 4, name, color))
            break
    if e["deprem_M"] is not None and e["deprem_M"] >= 5:
        levels.append((5 if e["deprem_M"] >= 6.5 else 3, f"Deprem (etkin {_tr(e['deprem_M'], 1)})", "#9b59b6"))
    if e["tsunami_m"] >= 1:
        levels.append((6 if e["tsunami_m"] >= 5 else 3, f"Tsunami ~{_tr(e['tsunami_m'])} m (kıyıda)", "#1abc9c"))
    if e["ejekta_m"] >= 0.01:
        levels.append((3, f"Kaya yağmuru ~{_tr(e['ejekta_m'] * 100)} cm", "#95a5a6"))
    return max(levels) if levels else (0, "Etkilenmez", "#7f8c8d")


# ---------------------------------------------------------------------------
# Biçimlendirme ve kıyaslama
# ---------------------------------------------------------------------------
def _tr(x: float, d: int = 0) -> str:
    return f"{x:,.{d}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def format_energy(mt: float) -> str:
    """Megaton değerini Türkçe okunur metne çevirir."""
    if mt < 0.001:
        return f"{_tr(mt * 1e6, 1)} ton TNT"
    if mt < 1:
        return f"{_tr(mt * 1000, 1)} kiloton TNT"
    return f"{_tr(mt, 1)} megaton TNT"


def format_duration(s: float) -> str:
    if s < 1:
        return "anında"
    if s < 60:
        return f"{s:.0f} sn"
    if s < 3600:
        m, sec = divmod(round(s), 60)
        return f"{m} dk {sec} sn" if m < 10 and sec else f"{m} dk"
    h, m = divmod(round(s / 60), 60)
    return f"{h} sa {m} dk" if m else f"{h} sa"


def _ratio_text(value: float, ref_name: str, ref_value: float) -> str:
    """'≈ 492 × Krakatoa yanardağı (1883)' biçiminde kıyas (Türkçe ek uyumu sorunlarından kaçınır)."""
    ratio = value / ref_value
    if 0.8 <= ratio <= 1.25:
        return f"≈ {ref_name} kadar"
    digits = 2 if ratio < 1 else (1 if ratio < 10 else 0)
    return f"≈ {_tr(ratio, digits)} × {ref_name}"


def _nearest_ref(value: float, refs: dict) -> tuple[str, float]:
    return min(refs.items(), key=lambda kv: abs(math.log10(max(value, 1e-12) / kv[1])))


def compare_energy(mt: float) -> str:
    name, ref = _nearest_ref(mt, ENERGY_REFERENCES)
    return _ratio_text(mt, name, ref)


def compare_crater(km: float) -> str:
    name, ref = _nearest_ref(km, CRATER_REFERENCES)
    return _ratio_text(km, name, ref)


def compare_quake(M: float) -> str:
    """Deprem enerjisi 10^(1.5·ΔM) ile ölçeklenir."""
    name, ref = min(QUAKE_REFERENCES.items(), key=lambda kv: abs(kv[1] - M))
    ratio = 10 ** (1.5 * (M - ref))
    if 0.7 <= ratio <= 1.4:
        return f"≈ {name} kadar"
    return f"≈ {_tr(ratio, 2 if ratio < 1 else (1 if ratio < 10 else 0))} × {name} (enerji)"


def quake_feel(M: float | None) -> str:
    """Etkin deprem büyüklüğünün hissedilişi (Mercalli ölçeğine yaklaşık karşılık)."""
    if M is None or M < 2:
        return "hissedilmez"
    for limit, text in ((3, "çok hafif; yalnızca bazı kişiler hisseder"), (4, "hafif sallantı, asılı eşyalar sallanır"),
                        (5, "herkes hisseder, camlar ve kapılar titrer"), (6, "eşyalar devrilir, sıvalar çatlar"),
                        (7, "zayıf binalarda ağır hasar"), (8, "sağlam binalarda bile hasar, bazıları yıkılır")):
        if M < limit:
            return text
    return "yapıların çoğu yıkılır, zemin yarılır"


# ---------------------------------------------------------------------------
# Harita yardımcıları
# ---------------------------------------------------------------------------
def circle_coords(lat: float, lon: float, radius_km: float, n: int = 120):
    """Harita üzerinde verilen merkez etrafında radius_km yarıçaplı daire koordinatları."""
    ang = radius_km / R_EARTH_KM
    lat1, lon1 = math.radians(lat), math.radians(lon)
    brg = np.linspace(0, 2 * np.pi, n)
    lat2 = np.arcsin(np.sin(lat1) * np.cos(ang) + np.cos(lat1) * np.sin(ang) * np.cos(brg))
    lon2 = lon1 + np.arctan2(np.sin(brg) * np.sin(ang) * np.cos(lat1), np.cos(ang) - np.sin(lat1) * np.sin(lat2))
    return np.degrees(lat2), (np.degrees(lon2) + 540) % 360 - 180


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """İki nokta arasındaki büyük çember uzaklığı (km)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH_KM * math.asin(min(1.0, math.sqrt(a)))


# ---------------------------------------------------------------------------
# "Ben buradayım" zaman çizelgesi ve etkilenen şehirler
# ---------------------------------------------------------------------------
def _thickness_text(m: float) -> str:
    if m >= 1:
        return f"{_tr(m, 1)} m"
    if m >= 0.01:
        return f"{_tr(m * 100, 1)} cm"
    return f"{_tr(m * 1000, 1)} mm"


def observer_events(model: dict, r_km: float) -> list[dict]:
    """Çarpma noktasından r_km uzaktaki bir gözlemcinin yaşayacakları, zamana göre sıralı."""
    e = effects_at(model, r_km)
    if e["krater_icinde"]:
        return [dict(t=0, baslik="Çarpma noktasındasın", renk="#e74c3c",
                     aciklama="Krater içinde kalırsın; hayatta kalma şansı yok.")]
    events = []
    if model["havada_patlama"]:
        events.append(dict(t=0, baslik="Gökyüzünde göz kamaştırıcı parlama", renk="#f5b041",
                           aciklama=f"Asteroit {_tr(model['patlama_yuksekligi_km'], 1)} km yükseklikte parçalanıp "
                                    "patlar; birkaç saniye boyunca Güneş'ten parlak görünür."))
    elif model["ates_topu_km"] > 0:
        if e["ates_topu_icinde"]:
            return [dict(t=0, baslik="Ateş topunun içindesin", renk="#e74c3c",
                         aciklama="Sıcaklık binlerce derece; her şey anında buharlaşır.")]
        phi = e["isi_jm2"]
        if phi <= 0:
            events.append(dict(t=0, baslik="Ateş topu ufkun altında", renk="#7f8c8d",
                               aciklama="Dünya'nın eğimi nedeniyle ateş topunu göremezsin; ısı sana ulaşmaz."))
        else:
            clothes, burn3, burn2 = (t for t, _, _ in e["isi_esikleri"])
            text, color = ("Isı dalgası giysileri tutuşturur, ağaçlar ve ahşap yapılar alev alır.", "#e74c3c") \
                if phi >= clothes else ("Açıktaysan 3. derece yanıklar; kuru otlar tutuşur.", "#e67e22") \
                if phi >= burn3 else ("Açık tende 2. derece yanıklar.", "#f5b041") \
                if phi >= burn2 else ("Yoğun bir ısı hissedilir ama yanık oluşmaz.", "#f8c471")
            events.append(dict(t=0, baslik="Ufukta ateş topu belirir", renk=color, aciklama=text))
    if e["deprem_M"] is not None and e["deprem_M"] >= 2:
        events.append(dict(t=e["deprem_varis_s"], baslik=f"Deprem (etkin büyüklük {_tr(e['deprem_M'], 1)})",
                           renk="#9b59b6", aciklama=quake_feel(e["deprem_M"]).capitalize() + "."))
    if e["ejekta_m"] >= 0.001:
        events.append(dict(t=e["ejekta_varis_s"], baslik="Kaya ve toz yağmuru", renk="#95a5a6",
                           aciklama=f"Kraterden fırlayan malzeme yaklaşık {_thickness_text(e['ejekta_m'])} "
                                    "kalınlığında birikir."))
    p = e["basinc_pa"]
    if p >= BLAST_LEVELS[-1][0]:
        desc = next(d for t, _, _, d in BLAST_LEVELS if p >= t)
        events.append(dict(t=e["sok_varis_s"], baslik="Şok dalgası ulaşır", renk="#3498db",
                           aciklama=f"{desc}. Rüzgâr ~{_tr(e['ruzgar_ms'] * 3.6)} km/sa."))
    elif p >= 200:
        events.append(dict(t=e["sok_varis_s"], baslik="Uzaktan gök gürültüsü", renk="#5d6d7e",
                           aciklama="Güçlü bir patlama sesi duyulur; zarar vermez."))
    if e["tsunami_m"] >= 0.5:
        events.append(dict(t=e["tsunami_varis_s"], baslik="Tsunami (kıyıdaysan)", renk="#1abc9c",
                           aciklama=f"~{_tr(e['tsunami_m'], 1)} m yüksekliğinde dalgalar. "
                                    "Kıyıdan uzak ve yüksekteysen etkilenmezsin."))
    if not events:
        events.append(dict(t=0, baslik="Hissedilir bir etki yok", renk="#2ecc71",
                           aciklama="Bu uzaklıkta çarpmayı yalnızca haberlerden duyarsın."))
    return sorted(events, key=lambda ev: ev["t"])


def affected_cities(model: dict, lat: float, lon: float, cities: dict, limit: int = 30) -> list[dict]:
    """Etkilenen şehirler: uzaklık, şok dalgası varış süresi ve en ağır etki (uzaklığa göre sıralı)."""
    rows = []
    for name, (la, lo) in cities.items():
        r = haversine_km(lat, lon, la, lo)
        level, text, color = worst_effect(model, r)
        if level > 0:
            rows.append(dict(sehir=name, lat=la, lon=lo, km=r, siddet=level, etki=text, renk=color,
                             sok_varis=effects_at(model, r)["sok_varis_s"]))
    return sorted(rows, key=lambda x: x["km"])[:limit]


# ===========================================================================
# 4) NASA SENTRY: GERÇEK ÇARPMA OLASILIKLARI
# ===========================================================================
TORINO_LEVELS = [  # (en düşük seviye, en yüksek, renk, ad, açıklama)
    (0, 0, "#ffffff", "Tehlike yok", "Çarpma olasılığı sıfır ya da ihmal edilebilir."),
    (1, 1, "#2ecc71", "Normal", "Rutin keşif; ek gözlemle büyük olasılıkla 0'a iner."),
    (2, 4, "#f1c40f", "Dikkat gerektirir", "Gökbilimcilerin yakından izlemesi gereken yakın geçiş."),
    (5, 7, "#e67e22", "Tehdit edici", "Ciddi ama belirsiz tehdit; hükümetlerle acil durum planı."),
    (8, 10, "#e74c3c", "Kesin çarpma", "Yerel felaketten küresel felakete kadar kesin çarpma."),
]


def format_probability(ip: float) -> str:
    """0.000571 -> '1 / 1.749' biçiminde, okunur olasılık."""
    if ip is None or ip <= 0:
        return "-"
    n = 1 / ip
    if n < 10:
        return f"%{_tr(ip * 100, 1)}"
    if n >= 1e6:
        return f"1 / {_tr(n / 1e6, 1)} milyon"
    return f"1 / {_tr(n)}"


def palermo_text(ps: float) -> tuple[str, str]:
    """Palermo ölçeği değerine (etiket, renk)."""
    if ps >= 0:
        return "Arka plan riskinden yüksek – endişe verici", "#e74c3c"
    if ps >= -2:
        return "İzlenmeye değer", "#f1c40f"
    return "Arka plan riskinin çok altında", "#2ecc71"


def sentry_name_keys(name: str) -> set[str]:
    """'274138 (2008 FU6)' -> {'274138', '2008 FU6'}; Sentry 'des' alanıyla eşleştirmek için."""
    name = name.strip()
    keys = {name}
    if "(" in name:
        head, _, rest = name.partition("(")
        keys |= {head.strip(), rest.rstrip(")").strip()}
    return {k for k in keys if k}


# ===========================================================================
# 5) İSTATİSTİKLER: ÖZET, REKORLAR, SINIFLAR
# ===========================================================================
SIZE_CLASSES = [  # (üst sınır m, etiket, açıklama)
    (30, "Otobüs–ev", "30 m'den küçük: çoğu atmosferde yanar ya da havada patlar"),
    (100, "Futbol sahası", "30–100 m: şehir ölçeğinde hasar verebilir"),
    (330, "Eyfel Kulesi", "100–330 m: bölgesel felaket"),
    (1000, "Burj Khalifa", "330 m–1 km: ülke ölçeğinde felaket"),
    (float("inf"), "1 km ve üzeri", "Küresel etki: iklimi değiştirebilir"),
]

SPEED_REFERENCES = [  # (km/s, etiket)
    (7.7, "Uluslararası Uzay İstasyonu"),
    (11.2, "Dünya'dan kaçış hızı"),
    (29.8, "Dünya'nın Güneş etrafındaki hızı"),
]

GEO_ORBIT_LD = 42_164 / LD_KM  # yerdurağan uydu yörüngesi (Dünya merkezinden)


def size_class(diameter_m: float) -> str:
    for limit, label, _ in SIZE_CLASSES:
        if diameter_m < limit:
            return label
    return SIZE_CLASSES[-1][1]


def records(df) -> dict:
    """Seçili veri kümesinin rekorları (satırlar)."""
    daily = df.groupby(df["tarih"].dt.date).size()
    return {
        "en_buyuk": df.loc[df["cap_ort_m"].idxmax()],
        "en_kucuk": df.loc[df["cap_ort_m"].idxmin()],
        "en_hizli": df.loc[df["hiz_kms"].idxmax()],
        "en_yakin": df.loc[df["mesafe_ay"].idxmin()],
        "yogun_gun": (daily.idxmax(), int(daily.max())),
        "gun_sayisi": int((df["tarih"].dt.date.max() - df["tarih"].dt.date.min()).days) + 1,
    }


def summary_sentences(df, size_phrase=None) -> list[str]:
    """Veriden otomatik Türkçe özet cümleleri üretir. size_phrase: çap -> 'yaklaşık bir X' (isteğe bağlı)."""
    n = len(df)
    if n == 0:
        return []
    rec = records(df)
    days = rec["gun_sayisi"]
    out = [f"{days} günde **{n} asteroit** Dünya'nın yanından geçti; günde ortalama **{_tr(n / days, 1)}**."]
    k = int(df["tehlikeli"].sum())
    if k:
        out.append(f"Bunların **{k} tanesi** potansiyel tehlikeli sınıfında: yaklaşık her **{_tr(n / k)}** "
                   "asteroitten 1'i.")
    else:
        out.append("Hiçbiri potansiyel tehlikeli sınıfında değil.")
    med = float(df["cap_ort_m"].median())
    tail = f": {size_phrase(med)}" if size_phrase else ""
    out.append(f"Tipik (ortanca) asteroit **~{_tr(med)} m**{tail}.")
    v = float(df["hiz_kms"].mean())
    out.append(f"Ortalama hızları **{_tr(v, 1)} km/s**: İstanbul–Ankara arasını (~350 km) "
               f"**{_tr(350 / v)} saniyede** geçerler; bir tüfek mermisinden ~{_tr(v)} kat hızlı.")
    near = rec["en_yakin"]
    out.append(f"En yakın geçiş **{near['isim']}**: {_tr(near['mesafe_ay'], 1)} Ay mesafesi "
               f"({_tr(near['mesafe_ay'] * LD_KM)} km).")
    n_moon = int((df["mesafe_ay"] < 1).sum())
    out.append(f"Ay'dan yakın geçen: **{n_moon}**." if n_moon else
               "Bu listede Ay'dan daha yakın geçen yok.")
    return out


# ===========================================================================
# 6) YAKLAŞMA GEÇMİŞİ ÖZETİ
# ===========================================================================
def time_until_text(start, end) -> str:
    """İki tarih arası süreyi '3 yıl 5 ay' / '12 gün' biçiminde verir."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    months = (end.year - start.year) * 12 + (end.month - start.month) - (end.day < start.day)
    if months >= 12:
        y, m = divmod(months, 12)
        return f"{y} yıl" + (f" {m} ay" if m else "")
    if months >= 1:
        return f"{months} ay"
    return f"{max((end - start).days, 0)} gün"


def history_summary(hist, today, current_date=None) -> dict:
    """
    Yakın geçiş geçmişinden özet: toplam/geçmiş/gelecek sayısı, en yakın geçiş, bir sonraki geçiş.
    current_date: listede seçili olan geçişin tarihi (sonraki geçişi ondan sonra arar).
    """
    today = pd.Timestamp(today)
    ref = max(today, pd.Timestamp(current_date) + pd.Timedelta(days=2)) if current_date is not None else today
    past, future = hist[hist["tarih"] < today], hist[hist["tarih"] >= today]
    nxt = hist[hist["tarih"] > ref]
    nxt = nxt.iloc[0] if len(nxt) else None
    return {
        "toplam": len(hist), "gecmis": len(past), "gelecek": len(future),
        "en_yakin": hist.loc[hist["mesafe_ay"].idxmin()] if len(hist) else None,
        "sonraki": nxt,
        "sonraki_sure": time_until_text(today, nxt["tarih"]) if nxt is not None else None,
    }
