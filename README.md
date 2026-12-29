# Makine bakım

Çiftlikteki 14 makinenin yağ, filtre ve parça değişimlerini çalışma saatine (araçlarda km'ye) ve takvime göre takip eder. Kayıtlar Telegram botundan düğmelerle girilir; durum web sayfasında görünür. Tarla takip programından tamamen ayrıdır.

- **Sayfa:** `https://emregurdall.github.io/makine-bakim/` (yalnızca görüntüleme)
- **Bot:** her gün yaklaşık 08:00–20:00 arası anında cevap verir. Bu saatler dışında yazılanlar ertesi sabah işlenir. Otomatik mesajlar 10:00–19:00 arası gider.

## Nasıl çalışır
- **Kullanım hızı:** Son 150 günün sayaç okumalarından günlük ortalama bulunur, bugünkü sayaç tahmin edilir. Silaj makinesinde yalnızca Mart, Nisan, Temmuz ve Ağustos günleri sayılır.
- **Zamanı gelme:** Son bakımdan beri geçen saat/km ya da ay aralığı dolunca. Hangisi önce dolarsa.
- **Yaklaşma uyarısı:** 50 saat, 1.000 km ya da 30 gün kala (kısa aralıklarda aralığın dörtte biri kala) ve kullanım hızına göre 30 gün içinde dolacaksa.
- **Aylık özet:** Her ayın 1'inde; ardından saatler sorulur. Ayın 5'inde güncellenmeyenler bir kez hatırlatılır.
- **Gecikenler:** Haftada bir, pazartesi.
- **Sezon öncesi:** 1 Şubat ve 1 Haziran'da, sezon sonuna kadar dolacak bakımlar. Eylülde silaj makinesinin sezon sonu bakımı.
- **Bilinmeyen son bakım:** Zamanı gelmiş sayılır, motor yağından başlayarak aylık özette listelenir.

## Dosyalar
- `bakim/plan.py`: makineler, aralıklar, parça listesi. `guven` alanı aralığın dayanağını gösterir; `gecici` olanlar kılavuzla doğrulanmalı. Yeni iş eklerken listenin sonuna ekleyin.
- `bakim/hesap.py`: sayaç tahmini ve durum hesabı. `bakim/bot.py`: Telegram botu ve bildirimler.
- `docs/veri/kayitlar.json`: bütün kayıtlar ve botta değiştirilen ayarlar. `durum.json`: sayfanın okuduğu hesaplanmış durum. `bot.json`: botun notları (Telegram kimliği şifreli).
- `test/test.py`: sahte Telegram ile uçtan uca testler.

## Gizlilik
Depo herkese açıktır; tam plaka yazılmaz. Bot anahtarı yalnızca GitHub Secrets'ta (`TELEGRAM_TOKEN`) durur. Bota ilk `/start` yazan kişi sahibi olur, başkalarının mesajları yok sayılır.
