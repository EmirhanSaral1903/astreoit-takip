"""Hesaplama ve veri dönüştürme fonksiyonları için birim testleri.

Çalıştırmak için (proje klasöründe):  python -m unittest discover tests
"""

import io
import math
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import hesaplamalar as hs  # noqa: E402
import nasa_api as na  # noqa: E402

SAMPLE = ROOT / "data" / "neo_2026-11-08_2026-11-17.json"


class KeplerTest(unittest.TestCase):
    def test_kepler_denklemi_saglanir(self):
        for e in (0.0, 0.2, 0.7, 0.95):
            for M in (0.1, 1.0, 3.0, 5.5):
                E = hs.solve_kepler(M, e)
                self.assertAlmostEqual(E - e * math.sin(E), M, places=8)

    def test_dunya_gunesten_yaklasik_1_au(self):
        el = hs.planet_elements("Dünya")
        # 3 Ocak civarı günberi (~0.983 AU), 4 Temmuz civarı günöte (~1.017 AU)
        for dt, r_beklenen in [(datetime(2026, 1, 3, tzinfo=timezone.utc), 0.983),
                               (datetime(2026, 7, 4, tzinfo=timezone.utc), 1.017)]:
            p = hs.position_at(el["a"], el["e"], el["i"], el["node"], el["argp"],
                               el["M0"], el["epoch"], el["n"], jd=hs.julian_date(dt))
            self.assertAlmostEqual(math.dist(p, (0, 0, 0)), r_beklenen, delta=0.002)


class RiskTest(unittest.TestCase):
    def test_sinirlar(self):
        self.assertEqual(hs.risk_score(1, 1000, 1, False), 0)
        self.assertEqual(hs.risk_score(10_000, 0.01, 80, True), 100)

    def test_parcalar_toplami_puana_esit(self):
        c = hs.risk_components(500, 5, 20, True)
        self.assertAlmostEqual(float(sum(c.values())), float(hs.risk_score(500, 5, 20, True)), places=0)
        self.assertAlmostEqual(float(c["pha"]), 10)

    def test_aciklama_carpma_yok_der(self):
        lines = hs.risk_explanation(1157, 20, 14.7, True)
        self.assertIn("çarpma ihtimali yok", lines[-1])
        self.assertIn("büyüklüğünden", lines[0])

    def test_olasilik_bicimi(self):
        self.assertEqual(hs.format_probability(5.717e-4), "1 / 1.749")
        self.assertEqual(hs.format_probability(0), "-")
        self.assertIn("milyon", hs.format_probability(3e-9))

    def test_sentry_isim_anahtarlari(self):
        self.assertEqual(hs.sentry_name_keys("274138 (2008 FU6)"), {"274138 (2008 FU6)", "274138", "2008 FU6"})
        self.assertEqual(hs.sentry_name_keys("2020 DR2"), {"2020 DR2"})

    def test_pha_mesafesi(self):
        self.assertAlmostEqual(hs.PHA_DISTANCE_LD, 19.46, places=1)

    def test_seviye(self):
        self.assertEqual(hs.risk_level(0)[0], "Çok düşük")
        self.assertEqual(hs.risk_level(100)[0], "Çok yüksek")


class CarpmaTest(unittest.TestCase):
    def test_kucuk_cisim_havada_patlar(self):
        eff = hs.impact_effects(20, 17)
        self.assertTrue(eff["havada_patlama"])
        self.assertEqual(eff["krater_m"], 0)

    def test_enerji_kinetik_enerjiye_esit(self):
        eff = hs.impact_effects(100, 20, density=3000)
        kutle = 3000 * 4 / 3 * math.pi * 50**3
        self.assertAlmostEqual(eff["enerji_j"], 0.5 * kutle * 20_000**2, delta=1)

    def test_buyuk_carpmada_yaricap_sinirlanir(self):
        eff = hs.impact_effects(15_000, 72)
        self.assertTrue(eff["kuresel"])
        for ring in eff["yaricaplar"]:
            self.assertLessEqual(ring["km"], hs.MAX_EFFECT_RADIUS_KM)

    def test_krater_buyuklukle_artar(self):
        kraterler = [hs.impact_effects(d, 20)["krater_m"] for d in (100, 300, 1000, 5000)]
        self.assertEqual(kraterler, sorted(kraterler))

    def test_chelyabinsk_havada_patlar(self):
        m = hs.impact_effects(19, 19, 3300, "kara", 18)
        self.assertTrue(m["havada_patlama"])
        self.assertTrue(20 < m["patlama_yuksekligi_km"] < 45)

    def test_arizona_krateri(self):
        m = hs.impact_effects(50, 12.8, 7800, "kara", 45)
        self.assertTrue(0.8 < m["krater_m"] / 1000 < 2.5)

    def test_deprem_azalmasi_surekli(self):
        m = hs.impact_effects(1000, 20)
        a, b = hs.effects_at(m, 59.999)["deprem_M"], hs.effects_at(m, 60.001)["deprem_M"]
        self.assertAlmostEqual(a, b, delta=0.05)  # Collins vd. formülündeki küçük sıçrama

    def test_gozlemci_olaylari_sirali(self):
        m = hs.impact_effects(1200, 17.4)
        ev = hs.observer_events(m, 91)
        self.assertTrue(ev)
        self.assertEqual([e["t"] for e in ev], sorted(e["t"] for e in ev))

    def test_etkilenen_sehirler_yakindan_uzaga(self):
        from sehirler import SEHIRLER, TURKIYE
        self.assertEqual(len(TURKIYE), 81)
        rows = hs.affected_cities(hs.impact_effects(1200, 17.4), *SEHIRLER["İstanbul"], SEHIRLER)
        self.assertTrue(rows)
        self.assertEqual([r["km"] for r in rows], sorted(r["km"] for r in rows))


class IstatistikTest(unittest.TestCase):
    def setUp(self):
        self.df = na.parse_feed(na.load_json(SAMPLE))

    def test_boyut_siniflari(self):
        self.assertEqual(hs.size_class(10), "Otobüs–ev")
        self.assertEqual(hs.size_class(330), "Burj Khalifa")
        self.assertEqual(hs.size_class(5000), "1 km ve üzeri")

    def test_rekorlar(self):
        rec = hs.records(self.df)
        self.assertEqual(rec["en_buyuk"]["cap_ort_m"], self.df["cap_ort_m"].max())
        self.assertEqual(rec["gun_sayisi"], 10)
        self.assertEqual(rec["yogun_gun"][1], 10)

    def test_ozet_cumleleri(self):
        lines = hs.summary_sentences(self.df)
        self.assertIn("53 asteroit", lines[0])
        self.assertTrue(any("potansiyel tehlikeli" in s for s in lines))

    def test_sure_metni(self):
        self.assertEqual(hs.time_until_text("2026-12-06", "2034-07-12"), "7 yıl 7 ay")
        self.assertEqual(hs.time_until_text("2026-12-06", "2027-02-10"), "2 ay")
        self.assertEqual(hs.time_until_text("2026-12-06", "2026-12-20"), "14 gün")

    def test_gecmis_ozeti(self):
        import pandas as pd
        hist = pd.DataFrame({"tarih": pd.to_datetime(["1990-01-01", "2026-11-14", "2034-07-12", "2097-11-11"]),
                             "mesafe_ay": [40.0, 64.7, 50.5, 10.1]})
        s = hs.history_summary(hist, "2026-12-06", "2026-11-14")
        self.assertEqual((s["gecmis"], s["gelecek"]), (2, 2))
        self.assertEqual(s["sonraki"]["tarih"].year, 2034)
        self.assertEqual(s["en_yakin"]["tarih"].year, 2097)

    def test_excel_csv(self):
        self.df["risk"] = hs.risk_score(self.df["cap_ort_m"], self.df["mesafe_ay"], self.df["hiz_kms"],
                                        self.df["tehlikeli"])
        text = na.to_excel_csv(self.df).decode("utf-8-sig")
        header, first = text.splitlines()[:2]
        self.assertTrue(header.startswith("İsim;Yaklaşma tarihi;"))
        self.assertIn(",", first.split(";")[4])  # virgüllü ondalık

    def test_h_den_cap(self):
        self.assertAlmostEqual(float(na.diameter_from_h(22)), 140, delta=10)


class YakinGecisTest(unittest.TestCase):
    # 2015 VH65'in JPL SBDB yörünge elemanları (epok JD 2461200.5). NASA: 10 Kas 2026 00:24'te 9,69 LD.
    VH65 = dict(a=0.8516176264950035, e=0.2283125313439746, i=13.37760020312938, node=227.0800922936557,
                argp=330.2547173366041, M0=30.61122371056878, epoch=2461200.5, n=1.25411427510895)

    def test_nasa_ile_uyumlu(self):
        jd = hs.julian_date(datetime(2026, 11, 10, 0, 24, tzinfo=timezone.utc))
        tr = hs.flyby_track(self.VH65, jd)
        self.assertAlmostEqual(tr["ca"]["dist_ld"], 9.69, delta=0.1)
        self.assertLess(abs(tr["ca"]["jd"] - jd) * 24, 2)  # 2 saatten az fark
        self.assertAlmostEqual(tr["ca"]["hiz_kms"], 7.98, delta=0.2)

    def test_gecis_duzleminde_en_yakin_nokta_y_ekseninde(self):
        jd = hs.julian_date(datetime(2026, 11, 10, 0, 24, tzinfo=timezone.utc))
        tr = hs.flyby_track(self.VH65, jd)
        k = int(tr["dist_ld"].argmin())
        x, y = tr["plane"][k]
        self.assertLess(abs(x), 0.5)
        self.assertAlmostEqual(y, tr["dist_ld"][k], delta=0.05)

    def test_jd_donusumu_geri_doner(self):
        dt = datetime(2026, 11, 10, 0, 24, tzinfo=timezone.utc)
        self.assertLess(abs((hs.jd_to_datetime(hs.julian_date(dt)) - dt).total_seconds()), 1)


class VeriTest(unittest.TestCase):
    def test_tarih_parcalama(self):
        parcalar = list(na._date_chunks(date(2026, 1, 1), date(2026, 1, 20)))
        self.assertEqual(len(parcalar), 3)
        self.assertEqual(parcalar[0], (date(2026, 1, 1), date(2026, 1, 7)))
        self.assertEqual(parcalar[-1][1], date(2026, 1, 20))

    def test_ornek_dosya_ayristirilir(self):
        df = na.parse_feed(na.load_json(SAMPLE))
        self.assertGreater(len(df), 0)
        self.assertTrue((df["cap_max_m"] >= df["cap_min_m"]).all())

    def test_bozuk_kayit_atlanir(self):
        raw = {"near_earth_objects": {"2026-01-01": [{"id": "1", "close_approach_data": [{}]}]}}
        self.assertTrue(na.parse_feed(raw).empty)

    def test_isim_temizleme(self):
        self.assertEqual(na._clean_name("(2020 DR2)"), "2020 DR2")
        self.assertEqual(na._clean_name("274138 (2008 FU61)"), "274138 (2008 FU61)")

    def test_bozuk_json_hata_verir(self):
        with self.assertRaises(ValueError):
            na.load_json(io.StringIO("{bozuk"))


if __name__ == "__main__":
    unittest.main()
