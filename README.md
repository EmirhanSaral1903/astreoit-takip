# ☄️ Asteroit Takip Paneli

NASA'nın **NeoWs** (Near Earth Object Web Service) verisiyle Dünya'ya yaklaşan asteroitleri izleyen,
yörüngelerini 3 boyutlu gösteren ve çarpma senaryolarını simüle eden interaktif bir Streamlit paneli.

### 🚀 [Canlı demo: asteroit-takip.streamlit.app](https://asteroit-takip.streamlit.app)

![Ana sayfa: bu dönemde Dünya'nın yanından geçen asteroitlerin özeti](docs/home.png)

## Özellikler

Üstteki menüde beş sayfa var; tarih aralığı, hızlı filtreler (⚠️ Tehlikeli, 🏔️ 140 m ve üzeri,
🎯 20 Ay mesafesi içi), **Filtreler** ve **Ayarlar** menüleri her sayfada en üstte durur.
Sayfa ve sekme seçimi adres çubuğuna yazılır, bağlantıyı paylaşan kişi aynı görünümü açar.

| Sayfa | Ne yapar? |
|---|---|
| 🏠 Ana sayfa | Dönemin tek cümlelik özeti, dört sayı kartı, öne çıkan asteroitler (tıklayınca ilgili sayfada seçili açılır) ve NASA'nın Günün Astronomi Fotoğrafı (APOD) |
| 🧭 Keşfet | **Boyutlar:** Galata Kulesi, Eyfel ve Burj Khalifa ile ölçekli boyut galerisi · **Yaklaşma:** logaritmik mesafe cetveli ve gün gün takvim · **Radar:** Dünya merkezli, animasyonlu zaman kadranı |
| 🌐 Yörünge | Yakın geçiş zaman makinesi: JPL yörüngeleriyle geçişin 3D canlandırması ve Dünya merkezli geçiş yolu |
| 🔥 Çarpma | **Simülatör:** Collins vd. (2005) fiziğiyle atmosfere giriş, krater, deprem, şok dalgası ve tsunami; 81 il ve dünya şehirlerinde animasyonlu harita · **Gerçek risk:** parçalarına ayrılmış dikkat puanı, PHA tehlike haritası ve NASA/JPL Sentry'den gerçek çarpma olasılıkları (Torino/Palermo) |
| 📊 Veri | **İstatistikler:** dönem özeti ve rekorlar, boyut ve hız dağılımları, son 12 ayda Ay'dan yakın geçenler · **Tablo:** aranabilir tablo, Türkçe Excel uyumlu CSV, asteroit kimlik kartı ve 1900–2200 yaklaşma geçmişi |

<table>
<tr>
<td width="44%"><img src="docs/radar.gif" alt="Radar: tarama çizgisi dönemi tararken geçen asteroitler parlıyor"></td>
<td><img src="docs/carpma.png" alt="Çarpma simülatörü: İstanbul'a çarpma senaryosunda şok dalgası haritası ve etkilenen şehirler"></td>
</tr>
<tr>
<td align="center"><b>Radar</b>: çember seçili haftadır; tarama çizgisi dönerken o an geçen asteroit parlar</td>
<td align="center"><b>Çarpma simülatörü</b>: şok dalgası haritası ve etkilenen şehirler</td>
</tr>
</table>

![İstatistikler: dönemin rekorları ve sade dille özeti](docs/istatistik.png)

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

Sunucu anahtarı ziyaretçilere gösterilmez. Ziyaretçiler isterse sağ üstteki **Ayarlar** menüsüne kendi
anahtarlarını girebilir. NASA'ya ulaşılamazsa (ör. istek limiti) uygulama hata vermek yerine `data/` klasöründeki
en yeni örnek veriyle açılır ve 5 dakika sonra yeniden dener. Risk, istatistik ve geçmiş verileri
anahtarsız NASA/JPL servislerinden gelir.

## Proje yapısı

```
app.py            Streamlit arayüzü (üst menü, sayfalar, filtreler)
nasa_api.py       NASA API istekleri, JSON → DataFrame dönüşümü, kaydet/yükle
hesaplamalar.py   Yörünge mekaniği, dikkat puanı, çarpma etkileri (arayüzden bağımsız)
gorseller.py      Plotly grafikleri (radar, 3D, harita, göstergeler)
data/             Örnek / kaydedilmiş NeoWs JSON dosyaları
tests/            Birim testleri
docs/             README ekran görüntüleri
```

Ayrıntılı geliştirme notları için `ADIM_ADIM_ACIKLAMA.txt` dosyasına bakın.

## Testler

```bash
python -m unittest discover tests
```

## Not

Dikkat puanı ve çarpma hesapları **eğitim amaçlı yaklaşık** değerlerdir. Gerçek çarpma olasılıkları
Çarpma → Gerçek risk sekmesinde doğrudan [NASA CNEOS Sentry](https://cneos.jpl.nasa.gov/sentry/)
verisinden (anahtarsız JPL API) gösterilir.

## Lisans

Kod [MIT](LICENSE) lisansıyla dağıtılır. Üçüncü taraf veri, görsel ve kütüphaneler kendi lisanslarına tabidir.
