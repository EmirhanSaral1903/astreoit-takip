# ☄️ Asteroit Takip Paneli

NASA'nın **NeoWs** (Near Earth Object Web Service) verisiyle Dünya'ya yaklaşan asteroitleri izleyen,
yörüngelerini 3 boyutlu gösteren ve çarpma senaryolarını simüle eden interaktif bir Streamlit paneli.

## Özellikler

| Sekme | Ne yapar? |
|---|---|
| 📏 Çap Sıralaması | En büyük asteroitler, NASA'nın min–maks çap tahmin aralığıyla |
| 🌍 Yaklaşma & Mesafe | Tarih–mesafe balon grafiği, hız–mesafe ilişkisi, animasyonlu zaman çizelgesi |
| 🎯 Radar | Dünya merkezli, logaritmik mesafeli radar ekranı (gün gün oynatılabilir) |
| 🪐 3D Güneş Sistemi | Kepler denklemiyle gerçek yörüngeler ve bugünkü konumlar |
| 💥 Çarpma Simülatörü | Enerji, krater çapı ve hasar halkaları harita üzerinde (Collins vd. 2005) |
| ⚠️ Risk Analizi | Parçalarına ayrılmış eğitsel dikkat puanı, NASA'nın PHA ölçütleriyle tehlike haritası ve NASA/JPL Sentry'den gerçek çarpma olasılıkları (Torino/Palermo) |
| 📊 İstatistikler | Dönem özeti ve rekorlar, boyut sınıfları ve hız dağılımı, NASA/JPL verisiyle son 12 ayda Ay'dan yakın geçenler |
| 📋 Veri Tablosu | Arama ve hızlı filtreli tablo, Türkçe Excel uyumlu CSV, asteroit kimlik kartı (yörünge bilgisiyle) ve 1900–2200 yaklaşma geçmişi (anahtarsız) |

Ayrıca NASA'nın **Günün Astronomi Fotoğrafı (APOD)** da gösterilir.

## Kurulum ve çalıştırma

**Windows (tek tık):** `baslat.bat` dosyasına çift tıklayın. İlk çalıştırmada sanal ortamı kurar,
sonra tarayıcıda `http://localhost:8501` açılır.

**Elle:**

```bash
python -m venv .venv
.venv\Scripts\activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Python 3.10 veya üstü gerekir.

## NASA API anahtarı

Varsayılan `DEMO_KEY` saatte yaklaşık 30 istekle sınırlıdır. [api.nasa.gov](https://api.nasa.gov)
adresinden ücretsiz kişisel anahtar alıp şu yollardan biriyle verebilirsiniz:

- Kenar çubuğundaki **NASA API anahtarı** alanına yazmak
- `NASA_API_KEY` ortam değişkeni
- `.streamlit/secrets.toml` dosyası: `NASA_API_KEY = "anahtarınız"` (bu dosya git'e gönderilmez)

## Proje yapısı

```
app.py            Streamlit arayüzü (kenar çubuğu, sekmeler)
nasa_api.py       NASA API istekleri, JSON → DataFrame dönüşümü, kaydet/yükle
hesaplamalar.py   Yörünge mekaniği, dikkat puanı, çarpma etkileri (arayüzden bağımsız)
gorseller.py      Plotly grafikleri (radar, 3D, harita, göstergeler)
data/             Örnek / kaydedilmiş NeoWs JSON dosyaları
tests/            Birim testleri
```

Ayrıntılı geliştirme notları için `ADIM_ADIM_ACIKLAMA.txt` dosyasına bakın.

## Testler

```bash
python -m unittest discover tests
```

## Not

Dikkat puanı ve çarpma hesapları **eğitim amaçlı yaklaşık** değerlerdir. Gerçek çarpma olasılıkları
Risk Analizi sekmesinde doğrudan [NASA CNEOS Sentry](https://cneos.jpl.nasa.gov/sentry/)
verisinden (anahtarsız JPL API) gösterilir.
