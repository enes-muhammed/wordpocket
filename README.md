# Wordpocket

Hızlı, hafif bir masaüstü çeviri ve kelime öğrenme uygulaması (Windows / PySide6).
Tek bir ana pencere üzerinden kelime çevirir, seçili metni global kısayolla çevirir,
kişisel sözlük tutar ve aralıklı tekrar (spaced repetition) ile kelime çalışmanızı sağlar.

## Özellikler

- **Anında çeviri:** Yazarken otomatik çeviri; anahtar gerektirmeyen ücretsiz **MyMemory** API'si kullanılır.
- **Sabitleme (Pin) modu:** Frameless + yuvarlatılmış kenarlı, her zaman üstte duran sürüklenebilir pencere.
- **Global çeviri kısayolu:** Başka bir uygulamada metni seçip `Ctrl+Alt+T` ile çevirin; pano korunur.
- **Kişisel sözlük:** Kelime ekleme/düzenleme/silme, çoklu anlam, arama, durum filtresi ve sıralama; dil çiftlerine göre ayrı saklama; aynı dil çiftinde tekrar engeli.
- **Aralıklı tekrar:** 4 dereceli (Hatırlamadım / Zor / Hatırladım / Kolay) SM-2 tabanlı tekrar; tekrar geçmişi ve istatistikler.
- **Sistem tepsisi:** Tepsiye küçültme, menüden pencerelere erişim ve temiz çıkış; tek örnek (single instance) koruması.
- **Tema & dil:** Sistem / açık / koyu tema. Arayüz metinleri merkezî ve kimlik tabanlıdır (şu an yalnızca Türkçe).

## Kurulum

```bat
python -m pip install -r requirements.txt
```

> `reportlab`, `arabic-reshaper` ve `python-bidi` **isteğe bağlıdır** (PDF dışa aktarma).
> Kurulu değilse uygulama çalışır; yalnızca "PDF Olarak Dışa Aktar" düğmesi devre dışı kalır.

## Çalıştırma

```bat
python main.py
```

## Paketleme (EXE)

```bat
build.bat
```

Çıktı: `dist\Wordpocket\Wordpocket.exe`.

## Dosya Yapısı

| Dosya | Görev |
| --- | --- |
| `main.py` | Giriş noktası, tek örnek koruması, `QApplication` kurulumu |
| `main_window.py` | Ana çeviri penceresi, tepsi ve kısayol yönetimi |
| `core.py` | Sabitler, yol yönetimi, dil kataloğu, tema renkleri |
| `localization.py` | Arayüz metinleri (kimlik tabanlı) |
| `database.py` | SQLite3 kalıcılık katmanı ve eski JSON verilerinin taşınması |
| `translator.py` | MyMemory istemcisi ve arka plan çeviri servisi |
| `dictionary.py` | Sözlük penceresi, kelime düzenleme ve PDF dışa aktarma |
| `learning.py` | SM-2 zamanlayıcı ve tekrar (flash-card) penceresi |
| `settings.py` | Ayar yönetimi, tercihler penceresi ve ilk kurulum sihirbazı |
| `ui_components.py` | Paylaşılan arayüz bileşenleri ve stil yardımcıları |
| `assets/icons/` | Uygulama simgeleri (`app.png`, `app.ico`) |

## Veri Konumu

Tüm kullanıcı verileri (sözlük, ayarlar, tekrar geçmişi, çeviri önbelleği) tek bir
SQLite dosyasında saklanır:

```
%LOCALAPPDATA%\Wordpocket\wordpocket.db
```

Eski sürümdeki `settings.json` ve `dict_<SRC>_<TGT>.json` dosyaları ilk çalıştırmada
otomatik olarak veritabanına **taşınır**; mevcut veriler asla silinmez.

## Notlar

- Çeviri sağlayıcısı ücretsiz ve anahtarsızdır; yoğun kullanımda sağlayıcı sınırı
  (rate limit) uygulanabilir. Sonuçlar önbelleğe alınır.
- Tek kelime çevirilerinde sağlayıcı zaman zaman yanlış karşılık döndürebilir;
  sözlüğe kaydedilen anlamları dilediğiniz zaman düzenleyebilirsiniz.
