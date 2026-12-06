"""
nasa_api.py
-----------
NASA NeoWs (Near Earth Object Web Service) API'si ile konuşan yardımcı modül.

Görevleri:
  1. Belirli bir tarih aralığı için API'den ham JSON verisini çekmek
     (API tek istekte en fazla 7 gün verir; daha uzun aralıkları parçalara böleriz).
  2. Gelen iç içe (nested) JSON'u düz bir pandas DataFrame'e dönüştürmek.
  3. Ham JSON'u diske kaydetmek / diskten okumak.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

FEED_URL = "https://api.nasa.gov/neo/rest/v1/feed"
MAX_DAYS_PER_REQUEST = 7  # NASA NeoWs feed limiti
DATA_DIR = Path(__file__).parent / "data"


class NasaApiError(Exception):
    """API kaynaklı hataları kullanıcıya anlaşılır biçimde iletmek için."""


# ---------------------------------------------------------------------------
# 1) VERİ ÇEKME
# ---------------------------------------------------------------------------
def _date_chunks(start: date, end: date, size: int = MAX_DAYS_PER_REQUEST):
    """[start, end] aralığını en fazla `size` günlük parçalara böler."""
    current = start
    while current <= end:
        chunk_end = min(current + timedelta(days=size - 1), end)
        yield current, chunk_end
        current = chunk_end + timedelta(days=1)


def fetch_feed(start: date, end: date, api_key: str = "DEMO_KEY", timeout: int = 30) -> dict:
    """
    NeoWs /feed uç noktasından veriyi çeker ve tek bir JSON sözlüğünde birleştirir.

    Dönen yapı:
        {
          "element_count": int,
          "near_earth_objects": { "YYYY-MM-DD": [ {...asteroit...}, ... ], ... }
        }
    """
    if end < start:
        raise NasaApiError("Bitiş tarihi başlangıç tarihinden önce olamaz.")

    merged: dict = {"element_count": 0, "near_earth_objects": {}}

    for chunk_start, chunk_end in _date_chunks(start, end):
        params = {
            "start_date": chunk_start.isoformat(),
            "end_date": chunk_end.isoformat(),
            "api_key": api_key or "DEMO_KEY",
        }
        try:
            response = requests.get(FEED_URL, params=params, timeout=timeout)
        except requests.RequestException as exc:
            raise NasaApiError(f"NASA API'sine bağlanılamadı: {exc}") from exc

        if response.status_code == 429:
            raise NasaApiError(
                "İstek limiti aşıldı (HTTP 429). DEMO_KEY saatte ~30 istekle sınırlıdır; "
                "api.nasa.gov adresinden ücretsiz kişisel anahtar alabilirsiniz."
            )
        if response.status_code == 403:
            raise NasaApiError("API anahtarı geçersiz (HTTP 403).")
        if not response.ok:
            raise NasaApiError(f"API hatası: HTTP {response.status_code} - {response.text[:200]}")

        payload = response.json()
        merged["element_count"] += payload.get("element_count", 0)
        merged["near_earth_objects"].update(payload.get("near_earth_objects", {}))

    return merged


# ---------------------------------------------------------------------------
# 2) JSON -> DATAFRAME
# ---------------------------------------------------------------------------
def _clean_name(name: str) -> str:
    """'(2020 DR2)' -> '2020 DR2'; '274138 (2008 FU61)' olduğu gibi kalır."""
    name = name.strip()
    if name.startswith("(") and name.endswith(")") and name.count("(") == 1:
        return name[1:-1].strip()
    return name


def parse_feed(raw: dict) -> pd.DataFrame:
    """İç içe NeoWs JSON'unu her satırı bir 'yaklaşma olayı' olan tabloya çevirir."""
    rows = []
    for day, asteroids in raw.get("near_earth_objects", {}).items():
        for neo in asteroids:
            diameter = neo.get("estimated_diameter", {})
            km = diameter.get("kilometers", {})
            m = diameter.get("meters", {})

            # Bir asteroidin birden fazla yaklaşma kaydı olabilir; feed'de genelde 1 tanedir.
            for approach in neo.get("close_approach_data", []):
                d_min_m = float(m.get("estimated_diameter_min", 0))
                d_max_m = float(m.get("estimated_diameter_max", 0))
                try:
                    miss, vel = approach["miss_distance"], approach["relative_velocity"]
                    float(miss["kilometers"]), float(vel["kilometers_per_second"])
                except (KeyError, TypeError, ValueError):
                    continue  # eksik/bozuk kayıt: tüm tabloyu düşürmek yerine atla
                rows.append(
                    {
                        "id": neo.get("id"),
                        "isim": _clean_name(neo.get("name", "")),
                        "tarih": approach.get("close_approach_date") or day,
                        "tam_zaman": approach.get("close_approach_date_full"),
                        "cap_min_m": d_min_m,
                        "cap_max_m": d_max_m,
                        "cap_ort_m": (d_min_m + d_max_m) / 2,
                        "cap_ort_km": (
                            float(km.get("estimated_diameter_min", 0))
                            + float(km.get("estimated_diameter_max", 0))
                        ) / 2,
                        "mesafe_km": float(approach["miss_distance"]["kilometers"]),
                        "mesafe_ay": float(approach["miss_distance"]["lunar"]),
                        "mesafe_au": float(approach["miss_distance"]["astronomical"]),
                        "hiz_kms": float(approach["relative_velocity"]["kilometers_per_second"]),
                        "hiz_kmh": float(approach["relative_velocity"]["kilometers_per_hour"]),
                        "yorunge_govdesi": approach.get("orbiting_body"),
                        "parlaklik_H": neo.get("absolute_magnitude_h"),
                        "tehlikeli": bool(neo.get("is_potentially_hazardous_asteroid")),
                        "sentry": bool(neo.get("is_sentry_object")),
                        "jpl_url": neo.get("nasa_jpl_url"),
                    }
                )

    df = pd.DataFrame(rows)
    if df.empty:
        return df

    df["tarih"] = pd.to_datetime(df["tarih"])
    df = df.sort_values("cap_ort_m", ascending=False).reset_index(drop=True)
    return df


# ---------------------------------------------------------------------------
# 3) JSON KAYDET / OKU
# ---------------------------------------------------------------------------
def save_json(raw: dict, start: date, end: date) -> Path:
    """Ham JSON'u data/ klasörüne kaydeder ve dosya yolunu döndürür."""
    DATA_DIR.mkdir(exist_ok=True)
    path = DATA_DIR / f"neo_{start.isoformat()}_{end.isoformat()}.json"
    path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_json(source) -> dict:
    """Dosya yolu ya da dosya benzeri nesneden (Streamlit upload) JSON okur."""
    if isinstance(source, (str, Path)):
        return json.loads(Path(source).read_text(encoding="utf-8"))
    return json.load(source)



# ---------------------------------------------------------------------------
# 4) TEK ASTEROİT SORGUSU (LOOKUP) - TÜM YAKLAŞMA GEÇMİŞİ
# ---------------------------------------------------------------------------
LOOKUP_URL = "https://api.nasa.gov/neo/rest/v1/neo/{neo_id}"


def fetch_neo(neo_id: str, api_key: str = "DEMO_KEY", timeout: int = 30) -> dict:
    """/neo/{id} uç noktasından tek bir asteroidin tüm kaydını (geçmiş + gelecek) çeker."""
    try:
        response = requests.get(
            LOOKUP_URL.format(neo_id=neo_id), params={"api_key": api_key or "DEMO_KEY"}, timeout=timeout
        )
    except requests.RequestException as exc:
        raise NasaApiError(f"NASA API'sine bağlanılamadı: {exc}") from exc
    if response.status_code == 429:
        raise NasaApiError("İstek limiti aşıldı (HTTP 429). Kendi API anahtarınızı kullanın.")
    if not response.ok:
        raise NasaApiError(f"API hatası: HTTP {response.status_code}")
    return response.json()


def parse_history(neo: dict) -> pd.DataFrame:
    """Lookup yanıtındaki close_approach_data listesini tabloya çevirir."""
    rows = [
        {
            "tarih": pd.to_datetime(a["close_approach_date"]),
            "mesafe_km": float(a["miss_distance"]["kilometers"]),
            "mesafe_ay": float(a["miss_distance"]["lunar"]),
            "hiz_kms": float(a["relative_velocity"]["kilometers_per_second"]),
            "govde": a.get("orbiting_body"),
        }
        for a in neo.get("close_approach_data", [])
    ]
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 4b) JPL KÜÇÜK CİSİM VERİTABANI (SBDB) - YÖRÜNGE ELEMANLARI
# ---------------------------------------------------------------------------
# NeoWs'un aksine API anahtarı ve saatlik istek limiti yoktur; 3D sekmesi bunu kullanır.
SBDB_URL = "https://ssd-api.jpl.nasa.gov/sbdb.api"
ORBIT_CLASSES_TR = {
    "APO": "Apollo (Dünya yörüngesini dışarıdan keser)",
    "ATE": "Aten (Dünya yörüngesini içeriden keser)",
    "AMO": "Amor (Dünya yörüngesinin hemen dışında)",
    "IEO": "Atira (tamamen Dünya yörüngesinin içinde)",
}


def fetch_sbdb(neo_id: str, timeout: int = 30) -> dict:
    """
    NeoWs id'si (JPL SPK-ID ile aynıdır) ile tam hassasiyetli yörünge elemanlarını çeker.
    Dönen sözlük hesaplamalar.position_at ile uyumlu 'el' alanını içerir.
    """
    try:
        response = requests.get(SBDB_URL, params={"spk": neo_id, "full-prec": "true"}, timeout=timeout)
    except requests.RequestException as exc:
        raise NasaApiError(f"JPL SBDB'ye bağlanılamadı: {exc}") from exc
    if not response.ok:
        raise NasaApiError(f"JPL SBDB hatası: HTTP {response.status_code}")
    data = response.json()
    if "orbit" not in data:
        raise NasaApiError(data.get("message", "JPL SBDB bu cisim için yörünge döndürmedi."))

    orbit = data["orbit"]
    el = {e["name"]: float(e["value"]) for e in orbit["elements"] if e.get("value") not in (None, "")}
    cls = (data.get("object", {}).get("orbit_class") or {})
    return {
        "isim": data.get("object", {}).get("fullname", str(neo_id)).strip(),
        "el": dict(a=el["a"], e=el["e"], i=el["i"], node=el["om"], argp=el["w"], M0=el["ma"],
                   epoch=float(orbit["epoch"]), n=el["n"]),
        "periyot_gun": el.get("per"),
        "gunberi_au": el.get("q"),
        "gunote_au": el.get("ad"),
        "moid_au": float(orbit["moid"]) if orbit.get("moid") else None,
        "sinif": ORBIT_CLASSES_TR.get(cls.get("code"), cls.get("name", "-")),
    }


# ---------------------------------------------------------------------------
# 5) BOYUT KIYASLAMASI
# ---------------------------------------------------------------------------
SIZE_REFERENCES = {
    "Otobüs": 12,
    "Basketbol sahası": 28,
    "Galata Kulesi": 63,
    "Futbol sahası": 105,
    "Özgürlük Heykeli": 93,
    "Eyfel Kulesi": 330,
    "Burj Khalifa": 828,
    "Boğaz Köprüsü (açıklık)": 1074,
}


def size_comparison(diameter_m: float) -> str:
    """Asteroit çapını en yakın bilinen yapıyla kıyaslayan Türkçe bir cümle döndürür."""
    name, ref = min(SIZE_REFERENCES.items(), key=lambda kv: abs(kv[1] - diameter_m))
    ratio = diameter_m / ref
    if 0.85 <= ratio <= 1.15:
        return f"yaklaşık bir **{name}** ({ref} m) büyüklüğünde"
    if ratio > 1:
        return f"**{name}** ({ref} m) boyunun yaklaşık **{ratio:.1f} katı**".replace(".", ",")
    return f"**{name}** ({ref} m) boyunun yaklaşık **%{ratio * 100:.0f}**'i kadar"


# ---------------------------------------------------------------------------
# 6) NASA GÜNÜN ASTRONOMİ FOTOĞRAFI (APOD)
# ---------------------------------------------------------------------------
APOD_URL = "https://api.nasa.gov/planetary/apod"


def fetch_apod(api_key: str = "DEMO_KEY", timeout: int = 20) -> dict:
    """Günün fotoğrafını döndürür: title, explanation, url, hdurl, media_type, date, copyright."""
    try:
        response = requests.get(APOD_URL, params={"api_key": api_key or "DEMO_KEY"}, timeout=timeout)
    except requests.RequestException as exc:
        raise NasaApiError(f"APOD alınamadı: {exc}") from exc
    if not response.ok:
        raise NasaApiError(f"APOD alınamadı: HTTP {response.status_code}")
    return response.json()


# ---------------------------------------------------------------------------
# 7) JPL SENTRY - GERÇEK ÇARPMA OLASILIKLARI (anahtarsız)
# ---------------------------------------------------------------------------
SENTRY_URL = "https://ssd-api.jpl.nasa.gov/sentry.api"


def fetch_sentry(timeout: int = 30) -> pd.DataFrame:
    """
    NASA/JPL Sentry izleme listesini (önümüzdeki 100 yılda Dünya'ya çarpma olasılığı sıfır olmayan
    cisimler) tablo olarak döndürür.
    """
    try:
        response = requests.get(SENTRY_URL, timeout=timeout)
    except requests.RequestException as exc:
        raise NasaApiError(f"JPL Sentry'ye bağlanılamadı: {exc}") from exc
    if not response.ok:
        raise NasaApiError(f"JPL Sentry hatası: HTTP {response.status_code}")
    rows = response.json().get("data", [])
    if not rows:
        raise NasaApiError("JPL Sentry boş liste döndürdü.")

    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    out = []
    for r in rows:
        years = str(r.get("range") or "").split("-")
        out.append({
            "isim": _clean_name(r.get("fullname") or r.get("des", "")),
            "des": r.get("des", ""),
            "olasilik": num(r.get("ip")),
            "palermo": num(r.get("ps_cum")),
            "torino": int(num(r.get("ts_max")) or 0),
            "cap_m": (num(r.get("diameter")) or 0) * 1000 or None,
            "hiz_kms": num(r.get("v_inf")),
            "H": num(r.get("h")),
            "olasi_carpma_sayisi": int(r.get("n_imp") or 0),
            "ilk_yil": int(years[0]) if years and years[0].isdigit() else None,
            "son_yil": int(years[-1]) if years and years[-1].isdigit() else None,
            "son_gozlem": r.get("last_obs"),
        })
    df = pd.DataFrame(out)
    # Sentry'nin çap vermediği cisimler için parlaklıktan tahmin (albedo 0,14)
    est = 1329 / (0.14 ** 0.5) * 10 ** (-df["H"].astype(float) / 5) * 1000
    df["cap_m"] = df["cap_m"].fillna(est)
    return df.sort_values("palermo", ascending=False).reset_index(drop=True)


# ---------------------------------------------------------------------------
# 8) JPL CAD - YAKIN GEÇİŞ VERİTABANI (anahtarsız)
# ---------------------------------------------------------------------------
CAD_URL = "https://ssd-api.jpl.nasa.gov/cad.api"
LD_AU = 384_400.0 / 149_597_870.7


def diameter_from_h(h, albedo: float = 0.14):
    """Mutlak parlaklıktan (H) yaklaşık çap (m). Albedo bilinmediğinden ±%50 belirsizdir."""
    return 1329 / albedo**0.5 * 10 ** (-pd.to_numeric(h, errors="coerce") / 5) * 1000


def fetch_cad(start: date, end: date, dist_max_ld: float = 1.0, spk: str | None = None,
              timeout: int = 30) -> pd.DataFrame:
    """
    NASA/JPL yakın geçiş veritabanından [start, end] arasında Dünya'ya dist_max_ld Ay mesafesinden
    yakın geçen tüm cisimleri döndürür (geçmiş ve gelecek tarihler için çalışır).
    spk verilirse yalnızca o cismin (NeoWs id'si = SPK-ID) geçişleri döner.
    """
    params = {"date-min": start.isoformat(), "date-max": end.isoformat(), "dist-max": f"{dist_max_ld}LD",
              "diameter": "true", "fullname": "true", "sort": "date"}
    if spk:
        params["spk"] = str(spk)
    try:
        response = requests.get(CAD_URL, params=params, timeout=timeout)
    except requests.RequestException as exc:
        raise NasaApiError(f"JPL yakın geçiş servisine bağlanılamadı: {exc}") from exc
    if not response.ok:
        raise NasaApiError(f"JPL yakın geçiş servisi hatası: HTTP {response.status_code}")
    data = response.json()
    cols = ["isim", "tarih", "mesafe_ay", "hiz_kms", "H", "cap_m"]
    if not data.get("data"):
        return pd.DataFrame(columns=cols)
    raw = pd.DataFrame(data["data"], columns=data["fields"])
    df = pd.DataFrame({
        "isim": [_clean_name(n or d) for n, d in zip(raw["fullname"], raw["des"])],
        "tarih": pd.to_datetime(raw["cd"], format="%Y-%b-%d %H:%M"),
        "mesafe_ay": pd.to_numeric(raw["dist"]) / LD_AU,
        "hiz_kms": pd.to_numeric(raw["v_rel"]),
        "H": pd.to_numeric(raw["h"], errors="coerce"),
    })
    measured = pd.to_numeric(raw["diameter"], errors="coerce") * 1000
    df["cap_m"] = measured.fillna(diameter_from_h(df["H"]))
    return df[cols]


def history_from_cad(spk: str, timeout: int = 30) -> pd.DataFrame:
    """Bir asteroidin 1900-2200 arası tüm Dünya yakın geçişleri (0,2 AU ≈ 78 LD içinde), anahtarsız."""
    return fetch_cad(date(1900, 1, 1), date(2200, 1, 1), 0.2 / LD_AU, spk=spk, timeout=timeout)


# ---------------------------------------------------------------------------
# 9) DIŞA AKTARMA
# ---------------------------------------------------------------------------
EXPORT_COLUMNS = {
    "isim": "İsim", "tarih": "Yaklaşma tarihi", "cap_min_m": "En küçük çap (m)", "cap_max_m": "En büyük çap (m)",
    "cap_ort_m": "Ortalama çap (m)", "mesafe_km": "Mesafe (km)", "mesafe_ay": "Mesafe (Ay mesafesi)",
    "hiz_kms": "Hız (km/s)", "parlaklik_H": "Mutlak parlaklık (H)", "tehlikeli": "Potansiyel tehlikeli",
    "sentry": "Sentry nesnesi", "risk": "Dikkat puanı", "jpl_url": "JPL bağlantısı",
}


def to_excel_csv(df: pd.DataFrame) -> bytes:
    """Türkçe Excel'de doğrudan açılan CSV: ';' ayraç, virgüllü ondalık, Türkçe başlıklar, UTF-8 BOM."""
    cols = [c for c in EXPORT_COLUMNS if c in df.columns]
    out = df[cols].rename(columns=EXPORT_COLUMNS).copy()
    for c in ("Potansiyel tehlikeli", "Sentry nesnesi"):
        if c in out:
            out[c] = out[c].map({True: "Evet", False: "Hayır"})
    if "Yaklaşma tarihi" in out:
        out["Yaklaşma tarihi"] = pd.to_datetime(out["Yaklaşma tarihi"]).dt.strftime("%d.%m.%Y")
    return out.to_csv(index=False, sep=";", decimal=",", float_format="%.2f").encode("utf-8-sig")
