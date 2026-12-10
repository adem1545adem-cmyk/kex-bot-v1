# ⚡ KEX SİSTEM V1

Telegram üzerinden bot barındırma · Compute (GPU-benzeri iş motoru) · Site / alan adı barındırma.
Giriş dosyası: `KEX_BOT_V_1.py` (modüller `kex/` klasöründe).

## Railway'e kurulum (GitHub → Railway)
1. Bu klasörün içeriğini GitHub'a yükle (`.gitignore` hazır; **token yok**).
2. Railway → *New Project → Deploy from GitHub*. `Procfile` / `railway.json` otomatik algılanır.
3. **Variables**: `BOT_TOKEN`, `OWNER_ID`, `PUBLIC_URL` (+ `.env.example`'a bak).
4. **Volume** ekle, *Mount Path* = `/data` ve `KEX_DATA_DIR=/data`. (Volume yoksa her deploy'da
   dosyalar silinir; bot buna karşı DB'yi admin'e yedekleyip sabitler ve açılışta geri yükler, ama
   Volume en sağlam çözümdür.)
5. Deploy → bota `/start` yaz.

> ⚠️ Token güvenliği: token sohbette paylaşıldı ve eski dosyada koda gömülüydü. BotFather → `/revoke`
> ile yenile ve yeni token'ı **sadece Railway Variables**'a gir.

## Zorunlu kanal
Özel davet linkiyle (`t.me/+...`) üyelik **ancak botun kanalda yönetici olması ve kanal ID'sinin
bilinmesiyle** doğrulanabilir: botu kanala yönetici ekle → Admin › 📣 Zorunlu Kanal › *ID ayarla* →
kanaldan bir gönderiyi bota ilet. ID girilene kadar kullanıcılar kilitlenmez (butona basmaları yeterli),
admin'e uyarı gider.

## Özellikler
| Alan | Ne yapar |
|---|---|
| Dil | İlk `/start`'ta TR/EN seçilir, Ayarlar'dan değişir |
| Onay sistemi | Yeni kullanıcı, şüpheli yükleme, site, alan adı, compute işi, Premium isteği → Admin › ✅ Onaylar |
| Koruma | Flood = geçici sessiz (ban değil) · kelime-sınırlı tarayıcı: kesin tehlike *engel*, belirsiz *inceleme* · 3 red → sadece yükleme geçici kapanır · ban sadece admin |
| İnaktivite | 12 sa kullanılmayan bot → sahibine uyarı → cevap yoksa durdur → 24 sa içinde açılmazsa sil + dosya yedeği admin'e. Süreler Admin › ⏱'dan |
| Özellik bayrakları | Admin › 🎛: global anahtar, plan bazlı ve **kullanıcı bazlı** aç/kapa (varsayılan → açık → kapalı döngüsü) |
| Compute (⚡) | Betik/zip gönder → kuyruk → limitli çalıştır → çıktıyı geri al. Varsayılan sadece Premium |
| Siteler (🌐) | Zip/HTML yükle → `ad.SITE_BASE_DOMAIN` veya `PUBLIC_URL/s/ad/`. Kendi alan adı: onaylı. Varsayılan sadece Premium |
| Premium emoji | Admin › 🎨: bota premium emoji gönder, slot'lara otomatik bağlanır |
| Menü | Her ekranda `🏠 Ana Menü › Bölüm › Alt bölüm` yolu + Geri/Ana Menü |
| Öneriler | SQL_VEYAT GitHub indirme + kanal butonu |

## Dürüst sınırlar
- **GPU:** Railway'de GPU yok. `nvidia-smi` olan bir sunucuda otomatik algılanır; yoksa işler CPU'da koşar.
- **.com:** Bot yeni alan adı *tescil edemez*. `SITE_BASE_DOMAIN` (senin .com'un, joker DNS `*`) ile alt alan adı
  dağıtır; kullanıcının kendi alan adını bağlamak için admin Railway › Domains'e de eklemelidir.
  Path tabanlı (`/s/ad/`) siteler aynı origin'i paylaşır; izolasyon için `SITE_BASE_DOMAIN` kullan.
- **İnaktivite tespiti sezgiseldir:** son 5 dk'da log çıktısı/CPU var mı, sahibi panele girdi mi. Botun gerçek
  kullanıcı sayısını Telegram'dan ölçemeyiz. Eşik: Admin › ⏱ › *Aktiflik CPU eşiği*.
- **İzolasyon:** hosted süreçler aynı konteynerde, aynı kullanıcıyla çalışır (ortam değişkenleri temizdir,
  RAM sınırı izlenir, tarayıcı `kex.db` erişimini engeller) ama bu bir sandbox değildir. Güvenilmeyen kod için
  Docker/ayrı konteyner gerekir.
- **Premium emoji:** Telegram yalnızca izin verdiği botlarda özel emoji gösterir (bot sahibi Premium / Fragment
  kullanıcı adı). İzin yoksa mesajlar otomatik normal emojiyle gider. Buton ikonu deneysel (`icon_buttons`).
- **Eski sürümden çıkarılan:** filigran sistemi (requests/httpx/aiohttp'ye enjekte ediyordu, hata kaynağıydı),
  bağış tablosu (yerine Premium isteği + onay geldi), alt-admin rolleri, ticket/geri bildirim istatistikleri.

## Test
`tests/test_flows.py` Telegram'sız (sahte telebot) uçtan uca akışları doğrular.
