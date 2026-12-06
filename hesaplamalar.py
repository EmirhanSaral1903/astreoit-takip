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


def risk_score(diameter_m, distance_ld, velocity_kms, hazardous):
    """
    0-100 arası eğitsel risk puanı (pandas Series ya da tek sayı ile çalışır).
      - Çap   (%50): 10 m -> 0, 1 km ve üzeri -> 1   (logaritmik)
      - Mesafe(%35): 0.1 LD ve altı -> 1, 100 LD ve üzeri -> 0 (logaritmik)
      - Hız   (%15): 5 km/s -> 0, 40 km/s -> 1
      - NASA 'potansiyel tehlikeli' dediyse +10 puan
    """
    s = _clip01(np.log10(np.maximum(diameter_m, 1e-3) / 10) / 2)
    d = _clip01(1 - np.log10(np.maximum(distance_ld, 1e-3) / 0.1) / 3)
    v = _clip01((velocity_kms - 5) / 35)
    score = 100 * (0.50 * s + 0.35 * d + 0.15 * v) + 10 * np.asarray(hazardous, dtype=float)
    return np.clip(np.round(score, 1), 0, 100)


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
# 3) ÇARPMA ETKİLERİ  (Collins, Melosh & Marcus 2005 - Earth Impact Effects Program)
# ===========================================================================
MT_TNT_J = 4.184e15  # 1 megaton TNT = 4.184e15 joule
DENSITIES = {"Taşlı (kaya)": 3000, "Demir-nikel": 7800, "Kuyruklu yıldız (buz)": 1000}
TARGET_DENSITY = {"Kara (kaya)": 2500, "Okyanus / tortul": 1500}

# Bilinen patlamalar (megaton TNT)
ENERGY_REFERENCES = {
    "Hiroşima atom bombası (1945)": 0.015,
    "Çelyabinsk meteoru (2013)": 0.5,
    "Çar Bombası - en büyük nükleer test": 50,
    "Tunguska olayı (1908)": 12,
    "Krakatoa yanardağı (1883)": 200,
    "Dinozorları yok eden Chicxulub": 1e8,
}

# 1 megatonluk patlama için yaklaşık etki yarıçapları (km); enerjiyle ölçeklenir.
EFFECT_RADII_1MT = [
    # (isim, yarıçap_km, üs, renk, açıklama)
    ("Ateş topu", 1.0, 0.40, "#ffffff", "Her şey buharlaşır"),
    ("Ağır hasar (20 psi)", 2.2, 1 / 3, "#e74c3c", "Betonarme binalar yıkılır"),
    ("3. derece yanık", 10.0, 0.41, "#f39c12", "Açıkta olan herkes ağır yanık alır"),
    ("Orta hasar (5 psi)", 4.7, 1 / 3, "#f1c40f", "Konutların çoğu çöker"),
    ("Hafif hasar (1 psi)", 11.6, 1 / 3, "#3498db", "Camlar kırılır, yaralanmalar"),
]


MAX_EFFECT_RADIUS_KM = math.pi * 6371.0  # ≈ 20.015 km: Dünya üzerindeki en uzak nokta


def impact_effects(diameter_m: float, velocity_kms: float, density: float = 3000,
                   target_density: float = 2500, angle_deg: float = 45) -> dict:
    """Bir çarpmanın kütle, enerji, krater ve hasar yarıçaplarını hesaplar."""
    radius = diameter_m / 2
    mass = density * (4 / 3) * math.pi * radius**3          # kg
    v = velocity_kms * 1000                                 # m/s
    energy_j = 0.5 * mass * v**2
    energy_mt = energy_j / MT_TNT_J

    # Atmosferde parçalanma: küçük, düşük yoğunluklu cisimler yere ulaşmadan patlar.
    airburst = (density < 5000 and diameter_m < 50) or (density >= 5000 and diameter_m < 10)

    # Geçici krater (Collins 2005, denklem 21) ve nihai krater çapı
    g = 9.81
    theta = math.radians(angle_deg)
    d_tc = 1.161 * (density / target_density) ** (1 / 3) * diameter_m**0.78 * v**0.44 * g**-0.22 * math.sin(theta) ** (1 / 3)
    # Basit krater 1.25·D_tc; bu değer 3.2 km'yi aşarsa karmaşık krater formülü (Collins 2005, denk. 27)
    d_final = 1.25 * d_tc if 1.25 * d_tc <= 3200 else 1.17 * d_tc**1.13 / 3200**0.13
    if airburst:
        d_final = 0.0

    # Nükleer ölçekleme çok büyük enerjilerde geçerliliğini yitirir; yarıçapı Dünya'nın
    # yarı çevresiyle (karşı kutup noktası) sınırlarız -> "küresel etki".
    radii = []
    for name, r1, exp, color, desc in EFFECT_RADII_1MT:
        km = r1 * energy_mt**exp
        capped = km > MAX_EFFECT_RADIUS_KM
        radii.append(dict(isim=name, km=min(km, MAX_EFFECT_RADIUS_KM), renk=color,
                          aciklama=desc + (" (küresel etki – tüm gezegen)" if capped else ""),
                          sinirlandi=capped))
    return dict(
        kutle_kg=mass, enerji_j=energy_j, enerji_mt=energy_mt,
        hirosima_kati=energy_mt / ENERGY_REFERENCES["Hiroşima atom bombası (1945)"],
        havada_patlama=airburst, krater_m=d_final, krater_derinlik_m=d_final / 5,
        yaricaplar=sorted(radii, key=lambda r: r["km"], reverse=True),
        kuresel=any(r["sinirlandi"] for r in radii),
    )


def circle_coords(lat: float, lon: float, radius_km: float, n: int = 120):
    """Harita üzerinde verilen merkez etrafında radius_km yarıçaplı daire koordinatları."""
    R = 6371.0
    ang = radius_km / R
    lat1, lon1 = math.radians(lat), math.radians(lon)
    brg = np.linspace(0, 2 * np.pi, n)
    lat2 = np.arcsin(np.sin(lat1) * np.cos(ang) + np.cos(lat1) * np.sin(ang) * np.cos(brg))
    lon2 = lon1 + np.arctan2(np.sin(brg) * np.sin(ang) * np.cos(lat1), np.cos(ang) - np.sin(lat1) * np.sin(lat2))
    return np.degrees(lat2), (np.degrees(lon2) + 540) % 360 - 180


CITIES = {
    "İstanbul": (41.0082, 28.9784),
    "Ankara": (39.9334, 32.8597),
    "İzmir": (38.4237, 27.1428),
    "New York": (40.7128, -74.0060),
    "Londra": (51.5074, -0.1278),
    "Paris": (48.8566, 2.3522),
    "Tokyo": (35.6762, 139.6503),
}


def format_energy(mt: float) -> str:
    """Megaton değerini okunur metne çevirir."""
    if mt < 0.001:
        return f"{mt * 1e6:,.1f} ton TNT"
    if mt < 1:
        return f"{mt * 1000:,.1f} kiloton TNT"
    return f"{mt:,.1f} megaton TNT"

