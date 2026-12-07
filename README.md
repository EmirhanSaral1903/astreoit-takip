# ☄️ Asteroit Takip Paneli

NASA'nın **NeoWs** (Near Earth Object Web Service) verisiyle Dünya'ya yaklaşan asteroitleri izleyen,
yörüngelerini 3 boyutlu gösteren ve çarpma senaryolarını simüle eden interaktif bir Streamlit paneli.

### 🚀 [Canlı demo: asteroit-takip.streamlit.app](https://asteroit-takip.streamlit.app)

## Özellikler

| Sekme | Ne yapar? |
|---|---|
| 📏 Çap Sıralaması | Ölçekli boyut galerisi (Galata Kulesi, Eyfel, Burj Khalifa ile) ve en büyük asteroitlerin kartları |
| 🌍 Yaklaşma & Mesafe | Logaritmik mesafe cetveli (Ay, 10 LD), gün gün yaklaşma takvimi, ek grafikler |
| 🎯 Radar | Dünya merkezli zaman kadranı: asteroitlerin gün gün yaklaşıp uzaklaştığı animasyonlu radar |
| 🪐 3D Güneş Sistemi | Yakın geçiş zaman makinesi: JPL yörüngeleriyle geçişin 3D canlandırması ve Dünya merkezli geçiş yolu |
| 💥 Çarpma Simülatörü | Collins vd. (2005) fiziğiyle atmosfere giriş, krater, deprem, şok dalgası ve tsunami; 81 il + dünya şehirlerinde animasyonlu harita ve "Ben buradayım" zaman çizelgesi |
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

Varsayılan `DEMO_KEY` saatte yaklaşık 30 istekle sınırlıdır ve Streamlit Cloud'da tüm ziyaretçiler
aynı kotayı paylaşır. [api.nasa.gov](https://api.nasa.gov) adresinden ücretsiz kişisel anahtar alıp
şu yollardan biriyle verin:

- **Streamlit Cloud:** uygulamanın **⋮ → Settings → Secrets** bölümüne `NASA_API_KEY = "anahtarınız"`
  yazıp kaydedin (uygulama kendiliğinden yeniden başlar).
- **Yerelde:** `.streamlit/secrets.toml` dosyasına aynı satırı yazın (bu dosya git'e gönderilmez)
  ya da `NASA_API_KEY` ortam değişkenini ayarlayın.

Sunucu anahtarı ziyaretçilere gösterilmez. Ziyaretçiler isterse kenar çubuğuna kendi anahtarlarını
girebilir. NASA'ya ulaşılamazsa (ör. istek limiti) uygulama hata vermek yerine `data/` klasöründeki
en yeni örnek veriyle açılır ve 5 dakika sonra yeniden dener. Risk, istatistik ve geçmiş verileri
anahtarsız NASA/JPL servislerinden gelir.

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
