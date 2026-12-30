# Wordpocket proje analizi

## Genel bakış

Wordpocket, Python ve PySide6 ile geliştirilen, Windows odaklı bir masaüstü çeviri ve kelime öğrenme uygulamasıdır. Küçük çeviri penceresi günlük kullanım girişidir. Dashboard sözlük, öğrenme, genel bakış ve ayarları bir araya getirir. Kalıcı veriler SQLite içinde tutulur.

Bu belge kaynak kodun statik incelemesine dayanır. Uygulama çalıştırılmadı, testler yürütülmedi. `lingueez` incelenmedi.

## Mimari ve bağımlılıklar

Uygulama düz bir Python modül yapısı kullanır. Ayrı paketler veya bağımlılık enjeksiyonu çerçevesi yoktur. `DictionaryApp` merkezi bileşim noktasıdır. Servisleri ve yöneticileri oluşturur, pencerelere erişim sağlar ve ayar değişikliklerini uygular. Qt sinyal ve slotları kullanıcı olaylarını işler. Veritabanı işlemleri `Database` üzerinden yürütülür.

```text
main.py → DictionaryApp (main_window.py)
          ├─ PathManager / LanguageManager / ThemeManager (core.py)
          ├─ Database (database.py) ← SettingsManager (settings.py)
          ├─ TranslationService (translator.py) → MyMemory
          ├─ Sistem tepsisi ve kısayol yöneticileri
          └─ DashboardWindow (dashboard.py)
             ├─ Genel bakış
             ├─ DictionaryWindow / WordEditDialog
             ├─ ReviewWindow / SM2Scheduler
             └─ SettingsPanel
```

### Dosya haritası

| Dosya | Sorumluluk |
| --- | --- |
| main.py | QApplication kurulumu, uygulama kimliği, tek örnek kilidi ve olay döngüsü. |
| main_window.py | Ana çeviri arayüzü, tepsi, uygulama ve global kısayollar, sabitleme, dashboard açma ve ayarları uygulama. |
| core.py | Sabitler, yollar, dil kataloğu, langid tabanlı algılama ve tema paletleri. |
| database.py | SQLite şeması, sorgular, ayarlar, kelimeler, anlamlar, tekrar geçmişi ve çeviri önbelleği. Eski JSON verilerinin taşınması. |
| translator.py | MyMemory istemcisi, çıktı normalizasyonu, alternatifler ve Qt iş parçacığı havuzuyla çeviri. |
| dashboard.py | Kenar çubuğu, sayfa geçişleri, günlük ilerleme ve istatistik görünümü. |
| dictionary.py | Sözlük tablosu, dil çifti seçimi, arama, sıralama, kelime düzenleme ve isteğe bağlı PDF çıktısı. |
| learning.py | Kart durumu, SM-2 türevi zamanlama ve cevap gösterme/değerlendirme penceresi. |
| settings.py | Varsayılanlar, SQLite ayar önbelleği, ayar paneli ve ilk açılış sihirbazı. |
| localization.py | Kimlik tabanlı arayüz metinleri ve dil seçimi. |
| ui_components.py | Paylaşılan QSS üreticileri, simgeler, kartlar, başlıklar, gezinme ve iletişim kutusu yardımcıları. |
| csv_io.py | CSV okuma, sütun eşleme, önizleme, içe ve dışa aktarma yardımcıları. |
| services.py | Konuşma/ses kuyruğu, kelime ve örnek üretimi, CSV yardımcıları gibi ek servisler. Ana arayüz akışına bağlantıları ayrıca doğrulanmalı. |
| test_wordpocket.py | Zamanlayıcı, veritabanı, taşıma ve Qt sayfa/tema testleri. |
| build.bat | PyInstaller ile Windows uygulaması paketleme. |
| assets/icons/ | PNG, ICO ve SVG simgeleri. |
| README.md, requirements.txt, todo.md | Kullanım bilgisi, bağımlılıklar ve geliştirme notları. |

## Başlatma ve veri yolları

`main()` uygulama meta verilerini ayarlar, son pencere kapanınca otomatik çıkışı kapatır ve geçici dizinde QLockFile alır. Kilit alınamazsa bilgilendirme gösterilir. `DictionaryApp` veritabanını açar, eski verileri taşımayı dener, ayarları ve tema yöneticisini kurar, arayüzü ve kısayolları hazırlar. İlk kurulum tamamlanmadıysa sihirbaz zamanlayıcıyla açılır. Pencereyi kapatma tepsiye gizler. Açık çıkış işlemi uygulamayı sonlandırır.

`PathManager` kaynak çalıştırmada modül dizinini, paketli çalıştırmada executable ve PyInstaller kaynak dizinini kullanır. Kullanıcı verisi normalde `%LOCALAPPDATA%\Wordpocket\wordpocket.db` altında bulunur. Dizin oluşturulamazsa geçici dizine geçilir. Eski `settings.json` ve `dict_<SRC>_<TGT>.json` dosyaları göç için kullanılır.

## Çeviri akışı

1. Kullanıcı metin girer. `textChanged` 500 ms tek seferlik zamanlayıcıyı yeniden başlatır. Enter doğrudan çeviri başlatır.
2. `translate_word` kaynak/hedef anahtarlarıyla `TranslationService.translate_async` çağırır.
3. Servis dil kodlarını çözer ve normalize edilmiş metinle SQLite önbelleğini kontrol eder. İsabet halinde sonucu hemen sinyalle döndürür.
4. Diğer istekler en fazla dört iş parçacıklı Qt havuzunda çalışır. MyMemory istemcisi 480 karakter sınırı ve 12 saniye zaman aşımı kullanır. Çıktıdaki işaretleme ayrıştırılır, alternatifler tekilleştirilir ve başarılı sonuç önbelleğe yazılır.
5. Ana pencere sonuç metni ve dil çiftinin hâlâ güncel olduğunu denetler. Eski sonuçlar gösterilmez. Hata durumunda yerelleştirilmiş bulunamadı metni gösterilir.

Kaynak dil algılama, kaynak favorileriyle sınırlı langid kullanır. Kaynak ve hedef seçimleri ayarlara yazılır. Global kısayol isteğe bağlı pynput ve pyperclip üzerinden seçili metni kopyalar, panonun MIME verisini saklar, metni ana pencereye taşır ve panoyu geri yüklemeyi dener. Uygulama içi kısayollar QAction ile yönetilir.

## Kalıcılık ve veri modeli

`Database` iş parçacığı başına bağlantı, WAL modu, yabancı anahtarlar ve yazma kilidi kullanır. Zaman damgaları çoğunlukla UTC ISO biçimindedir. Yerel gün sınırları istatistikler için hesaplanır.

| Tablo | İçerik |
| --- | --- |
| words | Metin, normalize edilmiş metin, kaynak/hedef, durum ve tarihler. Normalize metin ve dil çifti benzersizdir. |
| meanings | Kelimeye bağlı sıralı anlamlar ve auto/user kökeni. |
| progress | Sonraki tekrar zamanı, aralık, ease, tekrar ve unutma sayıları. |
| reviews | Her değerlendirme ve önceki/yeni zamanlama geçmişi. |
| translation_cache | Dil çifti ve kaynak anahtarına göre çeviri, alternatifler ve sağlayıcı. |
| settings | Anahtar/değer ayarları. |
| added_days, completed_days | Etkinlik ve günlük tamamlanma günleri. |
| schema_meta | Göç ve veri dönüştürme işaretleri. |

Kelime kaydı aynı kimlik varsa mevcut anlamları koruyarak yenilerini birleştirir. Yeni kayıt başlangıç ilerlemesi oluşturur. `normalize` boşlukları düzenler ve casefold uygular. Sözlük sorguları dil çifti, durum, arama ve sıralamayı destekler. Ayar yöneticisi değerleri bellekte önbellekler ve değişiklikleri hemen veritabanına yazar.

## Öğrenme ve dashboard

Dashboard dört sayfayı QStackedWidget ile barındırır. Görünür genel bakış ve öğrenme sayfaları 60 saniyede bir yenilenir. Genel bakış dönem seçimi, toplam kelime, eklenenler, seri, tekrar ve doğruluk göstergelerini sunar. Günlük çalışma tüm dil çiftlerinin vadesi gelen kartlarını açabilir. Öğrenme sayfası favorilerden seçilen dil çiftine göre oturum başlatır.

`ReviewWindow` kuyruğu yükler, önce kelimeyi gösterir, cevap açılınca dört değerlendirme sunar. `SM2Scheduler` unutma durumunda kısa yeniden öğrenme aralığı, diğer derecelerde ease ve önceki aralığa göre büyüme hesaplar. Aralık 7 günden itibaren review, 30 günden itibaren mastered durumuna geçebilir. Bu kartlar tekrar kuyruğunda kalır. `record_review` ilerleme, durum ve geçmişi birlikte kaydeder.

## UI ve stil sistemi

Ana pencere kompakt, iki metin satırı ve eylem düğmeleri içerir. Dil düğmeleri favori menülerini açar. Sabitleme modu pencere konum ve üstte kalma davranışını değiştirir. Dashboard yaklaşık 1040 × 700 başlangıç boyutunda, 232 piksel sabit kenar çubuğu ve kaydırılabilir içerik kullanır. Sözlük bileşeni hem bağımsız hem gömülü kullanılabilir.

Tema seçimi system/light/dark değerlerinden gelir. `ThemeManager` sistem tercihini Windows üzerinden okur. Etkin paletler `_neutral_palette` ile sonradan nötr renklere dönüştürülür. Yeni stil eklerken ilk renk sözlükleri yerine etkin `colors` değerlerini esas alın. Temel anahtarlar `background`, `surface`, `text`, `text_hint`, `border`, `track`, `button_primary` ve hover/pressed karşılıklarıdır. Dashboard için sidebar, card, divider ve accent anahtarları bulunur.

`window_qss(colors)` Qt kontrollerini, `dashboard_qss(colors)` ise objectName tabanlı dashboard stillerini üretir. Örnek adlar `NavButton`, `StatCard`, `PageTitle`, `DashboardHero`, `PrimaryAction` şeklindedir. Ana pencere bazı kontrolleri yerel QSS ile biçimlendirir ve arka planı QPainter ile çizer. Öğrenme penceresinin ayrı QSS üreticisi, sihirbazın ayrı koyu paleti vardır. Tema değişikliklerinde yerel stillerin de yenilenmesi gerekir. Varsayılan uygulama yazı boyutu 10 puntodur. Metinler `LocalizationManager.get` kimlikleriyle alınır.

## Çalıştırma ve geliştirme

README kurulumu `python -m pip install -r requirements.txt`, çalıştırmayı `python main.py` olarak tarif eder. PySide6, requests, pynput, pyperclip ve langid listelenir. PDF için reportlab, arabic-reshaper ve python-bidi isteğe bağlıdır. `build.bat` PyInstaller ile `dist/Wordpocket/Wordpocket.exe` üretir ve önceki build/dist dizinlerini temizler.

Değişiklik yaparken önce ilgili akışı belirleyin. Yeni kalıcı alanlar için şema ve göç davranışını, yeni UI metinleri için localization kayıtlarını, yeni bileşenler için hem açık hem koyu tema QSS davranışını birlikte değerlendirin. Test dosyasında zamanlama, veri kalıcılığı ve Qt görünüm kontrolleri bulunur.

## Sonraki geliştirmelerde doğrulanacak noktalar

- `csv_io.apply_import`, `database.transaction()` çağırır. İncelenen Database yöntemleri arasında bu yöntem görünmüyor. CSV akışının bağlandığı yer ve işlem desteği doğrulanmalı.
- `services.py` içindeki konuşma ve üretim işlevlerinin mevcut UI ile kullanım kapsamı netleştirilmeli. Bunların tamamının etkin olduğu varsayılmamalı.
- MyMemory yanıtı kaynak metinle aynı olduğunda istemci boş olmayan sonucu kabul edebilir. Kullanıcı deneyimi açısından davranış test edilebilir.
- Ana pencerede kaydetme, çeviri sürerken boş anlamla kayıt oluşturabilir. Sözlük düzenleme diyaloğu ise anlam ister. Bu ayrım ürün davranışı olarak doğrulanmalı.
- Çeviri alternatifleri servis ve önbellekte tutulur. Ana pencere kaydı görünen tek çeviriyi kullanır.
- Günlük istatistiklerde hazır kart ile gün sonuna kadar vadesi gelecek kart ayrıdır. Değişikliklerde bu ayrım ve yerel gün sınırları korunmalı.

## İnceleme sınırı

Yalnızca Wordpocket kaynakları ve proje belgeleri incelendi. Çalışma zamanı, paketleme, ağ yanıtları ve test sonuçları doğrulanmadı. Bu dosya dışında değişiklik yapılmadı.
