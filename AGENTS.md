# Wordpocket çalışma kuralları

Bu dosya çalışma alanının kökünde durur. Aşağıdaki mimari ve geliştirme yönergeleri `wordpocket/` projesi içindir. Bu çalışma alanındaki `lingueez/` ayrı bir uygulamadır ve Wordpocket görevleri kapsamında değiştirilmez.

## Proje özeti

Wordpocket, Python ve PySide6 ile yazılmış Windows odaklı masaüstü kelime çeviri ve öğrenme uygulamasıdır. Küçük ana pencere metin çevirisini başlatır. Dashboard sözlüğü, öğrenmeyi, genel bakışı ve ayarları barındırır. Kalıcı kullanıcı verileri SQLite içindedir.

Çalışma kodu `wordpocket/` altındadır. Uygulama tek bir Python paketi yerine aynı dizindeki modüller arasında doğrudan import kullanır. Kaynakta çalıştırma ve PyInstaller ile paketleme desteklenir.

## Mimari

- `main.py` QApplication kurulumunu, uygulama meta verilerini, tek örnek QLockFile kilidini ve olay döngüsünü yönetir.
- `main_window.py` ana pencerenin bileşim noktasıdır. Veritabanı, servisler, tema ve dil yöneticileri burada oluşturulur. Sistem tepsisi, kısayollar, seçili metni yakalama, çeviri, kelime kaydı ve Dashboard açma akışları buraya bağlıdır.
- `core.py` uygulama sabitlerini, kullanıcı/veri/asset yollarını, dil kataloğunu, dil algılamayı ve tema renklerini tanımlar.
- `database.py` SQLite şemasını ve SQL erişimini kapsüller. Çağıran UI kodu SQL çalıştırmamalıdır.
- `translator.py` Google Translate, MyMemory ve DeepL HTTP istemcilerini, sağlayıcı kod haritalarını, sonuç tipini, çeviri önbelleğini ve Qt iş parçacığı havuzu adaptörünü içerir.
- `ai.py` OpenAI ve Gemini HTTP çağrılarını, sağlayıcı/model sabitlerini, prompt ve JSON yanıt doğrulamasını ve arka plan AI görevlerini kapsar.
- `settings.py` ayar varsayılanlarını, SQLite tabanlı `SettingsManager` sınıfını, Dashboard ayar panelini ve ilk kurulum sihirbazını içerir.
- `dashboard.py` gezinme kabuğunu ve genel bakış, gömülü sözlük, öğrenme ve ayarlar sayfalarını kurar.
- `dictionary.py` düzenleme diyaloğunu, kelime listesi işlemlerini ve isteğe bağlı PDF dışa aktarmayı yönetir.
- `learning.py` SM-2 türevi tekrar zamanlayıcısını ve tekrar oturumunun UI akışını içerir.
- `localization.py` kullanıcıya görünen metinlerin anahtar tabanlı Türkçe kataloğudur. Yeni UI metni eklenirse burada anahtar tanımlayın.
- `ui_components.py` ortak Qt kontrollerini, tablo ayarlarını, ikon ve QSS yardımcılarını sağlar.
- `csv_io.py` CSV okuma, eşleme, önizleme ve içe/dışa aktarma işlevlerini sağlar.
- `services.py` konuşma, ses kuyruğu ve kelime/örnek üretimi gibi ek servisleri içerir.
- `test_wordpocket.py` unittest tabanlı zamanlayıcı, SQLite, UI ve servis regresyon testlerini barındırır.
- `assets/icons/` uygulama PNG/ICO ve kontrol SVG ikonlarını içerir.

## Bağımlılıklar

Zorunlu çalışma bağımlılıkları `requirements.txt` içindedir:

- Python standart kütüphanesi, özellikle `sqlite3`, `threading`, `json`, `datetime`
- `PySide6>=6.6`
- `requests>=2.31`
- `pynput>=1.7`
- `pyperclip>=1.8`
- `langid>=1.1.6`

PDF dışa aktarma için `reportlab>=4.0`, Arapça şekillendirme için `arabic-reshaper>=3.0` ve `python-bidi>=0.4` isteğe bağlıdır. İsteğe bağlı bağımlılık bulunmadığında PDF dışa aktarma kapatılır. AI ve çeviri HTTP çağrıları `requests` kullanır. Sağlayıcı SDK'sı zorunlu bağımlılık değildir.

## Veri ve kalıcılık kararları

- Kullanıcı verisi normalde `%LOCALAPPDATA%\Wordpocket\wordpocket.db` dosyasındadır. Uygulama veri dizini oluşturulamazsa `PathManager` geçici dizine döner.
- `Database` SQLite bağlantılarını thread-local tutar, foreign key ve WAL modunu açar, yazma işlemlerini kilitler.
- Veritabanı tablo ve indeksleri `database.py` içindeki `_SCHEMA` ile oluşturulur. Şema değişikliği var olan kullanıcı verisini korumalıdır. Yeni alan veya tablo için tekrar çalıştırılabilir şema/migration ekleyin. Eski JSON taşıması `migrate_legacy` ile yapılır ve eski dosyaları silmez.
- Kelime kimliği normalize metin ile kaynak/hedef dil çiftine göre benzersizdir. Anlamlar `meanings` tablosunda çoklu ve sıralı tutulur. İlerleme ve geçmiş ayrı `progress` ve `reviews` tablolarındadır.
- Tanım ve örnekler `word_details` tablosundadır. Örnek listesi JSON metni olarak saklanır ve en fazla iki örnek kaydedilir. Eski kelimelerde detay kaydı olmaması geçerli boş durumdur.
- Ayarların otoriter kalıcılığı SQLite `settings` tablosudur. `SettingsManager` varsayılanları yazar ve bellekte önbellekler.
- API anahtarları hassastır. Kaynak koda, test sabitlerine, loglara veya repoya alınan ayar dosyalarına eklemeyin. Mevcut AI servisinde anahtarlar `OPENAI_API_KEY` ve `GOOGLE_API_KEY` ortam değişkenlerinden okunur, ayar arayüzünde oturumluk giriş yapılabilir. Çeviri DeepL anahtarı da mevcut serviste oturum alanındadır. Kalıcı secret storage eklenirse açık metin ayar tablosuna koymayın.

## Servis ve UI kuralları

- UI olay döngüsünde ağ isteği çalıştırmayın. Çeviri ve AI görevleri Qt thread pool/QRunnable ile yürütülür ve sonuçlar sinyal üzerinden UI'a döner.
- Çeviri sonucu `TranslationResult` ile taşınır. Kaynak metin, kaynak/hedef dil ve aktif sağlayıcı hâlâ güncel değilse geç gelen sonucu ana pencerede göstermeyin.
- Sağlayıcıların kod haritaları ayrıdır. Dil anahtarlarını sağlayıcı kodu varsayarak doğrudan göndermeyin. Yeni destek eklerken kodu doğru servisin haritasına ekleyin.
- Google seçimi varsayılandır. Google başarısız olduğunda MyMemory fallback'i yalnızca Google akışında çalışır. Kullanıcının doğrudan MyMemory veya DeepL seçimini fallback ile değiştirmeyin. Birincil sağlayıcı ve fallback önbellek anahtarlarını birbirine karıştırmayın.
- AI üretimi çeviri sağlayıcısından bağımsızdır. Mevcut AI kullanımı OpenAI/Gemini sağlayıcısı ve modelini ayarlardan alır. AI sonucu doğrulanmalı ve kullanıcıya düzenlenebilir halde sunulmalıdır. UI kodunda sağlayıcı HTTP ayrıntılarını kopyalamayın.
- Birden fazla UI yerinden çağrılan AI davranışı `AIService` ve ortak kelime düzenleme diyaloğu üzerinden yürütülmelidir. Ana pencere ve sözlük akışları aynı tamamlama mantığını kullanmalıdır.
- Pencere kapatma tepsiye gizler. Uygulamadan çıkış `quit_app` yolundadır. Thread pool ve tepsi temizliği bu yaşam döngüsünde korunmalıdır.
- Tema renkleri `ThemeManager.colors` üzerinden alınır. Widget stillerinde bu paleti ve mevcut QSS yardımcılarını kullanın. Tek bir dialog için gerekli yerel QSS dışında stil sistemini kopyalamayın.
- İçe aktarma/dışa aktarma ve kelime düzenleme davranışlarını değiştirirken çoklu anlam, detay alanları ve mevcut tekrar metaverisinin korunmasını kontrol edin.

## Kodlama standardı

- Yeni kodu mevcut modül sorumluluğuna ekleyin. Bu düz modül mimarisini paketlere ayırmayın veya gereksiz ara katmanlar eklemeyin.
- Python 3.10+ sözdizimi kullanımı mevcut kaynakta görülür. Yeni public fonksiyonlarda parametre ve dönüş türlerini açıkça yazın. Projedeki mevcut isimlendirmeyi izleyin: sınıflar PascalCase, fonksiyon ve değişkenler snake_case, sabitler büyük harfli.
- DB alan adları ve JSON anahtarları mevcut adlandırma ile uyumlu olmalıdır. Kullanıcı girdisini trim/normalize işlemi yapmadan benzersizlik veya birleştirme kararında kullanmayın.
- Qt sinyallerini widget yaşam döngüsüne uygun bağlayın. Asenkron callback sırasında dialog kapanmış olabilir; sonuç uygulamasını güvenli tutun.
- Ağ hatalarında kullanıcıya anlaşılır, hassas veri içermeyen mesaj gösterin. API anahtarını, Authorization başlığını veya tam request nesnesini yazdırmayın.
- Gereksiz dosya, klasör ve bağımlılık eklemeyin. Yeni runtime bağımlılığı gerekiyorsa `requirements.txt` ve paketleme yolunu birlikte güncelleyin.
- Dosya yollarını `PathManager` üzerinden çözün. Asset'i çalışma dizinine göre sabit göreli yolla açmayın.
- Sözlük ayar sayfası ve çeviri UI metinlerini localization anahtarlarıyla ekleyin.

## Test ve çalıştırma komutları

Komutları `wordpocket/` çalışma dizininde çalıştırın.

```powershell
python -m pip install -r requirements.txt
python main.py
python -B -m unittest -v test_wordpocket
build.bat
```

Qt testleri dosya başında `QT_QPA_PLATFORM=offscreen` varsayılanını ayarlar. DB testleri geçici dizin ve geçici SQLite dosyası kullanır. Test eklerken canlı API'ye bağlanmak yerine HTTP istemcisini mock edin. Gerçek sağlayıcı isteği özellikle istenmedikçe API servisine çağrı yapmayın. Başarılı sağlayıcı testini API anahtarı olmadan iddia etmeyin.

## Paketleme

`build.bat`, PyInstaller ile `dist\Wordpocket\Wordpocket.exe` üretir, `assets` dizinini paketler ve langid/pynput gizli modüllerini toplar. Paketlenmiş uygulama kaynak asset dizininden ayrı bir PyInstaller çalışma dizini kullanabilir. Kullanıcı verisini paket içine yazmayın.
