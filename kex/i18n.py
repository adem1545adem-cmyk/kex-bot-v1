"""TR / EN metinler. t(kullanici_id | 'tr'|'en', anahtar, **degerler)"""
from . import db


class _Safe(dict):
    def __missing__(self, k):
        return ""


TR = {
    # genel
    "home": "Ana Menü", "back": "Geri", "cancel": "İptal", "cancelled": "İptal edildi.", "refresh": "Yenile",
    "download": "İndir", "delete": "Sil", "deleted": "Silindi.", "yes_delete": "Evet, sil", "start": "Başlat",
    "stop": "Durdur", "restart": "Yeniden başlat", "logs": "Loglar", "files": "Dosyalar", "backup": "Yedek",
    "error_generic": "Bir hata oluştu. Lütfen tekrar dene; sürerse destek talebi aç.",
    "expect_text": "Lütfen düz metin gönder (iptal: /cancel).", "expect_file": "Lütfen bir dosya gönder (iptal: /cancel).",
    "expect_any": "Lütfen bir mesaj gönder (iptal: /cancel).",
    "session_expired": "Oturum süresi doldu. Menüden tekrar aç.",
    "delete_confirm": "<b>{name}</b> silinsin mi? Bu işlem geri alınamaz.",
    "pick_section": "Bir bölüm seç 👇",
    # menü
    "my_bots": "Botlarım", "upload_bot": "Bot Yükle", "compute": "Compute (GPU)", "my_sites": "Sitelerim",
    "plan_features": "Plan & Özellikler", "account": "Hesabım", "suggestions": "Öneriler", "support": "Destek",
    "settings": "Ayarlar", "help": "Yardım", "admin_panel": "Admin Paneli", "language": "Dil", "lang_saved": "Dil kaydedildi.",
    # kapılar
    "tos_title": "Kullanım Koşulları",
    "tos_text": ("Devam etmek için kuralları kabul et:\n\n"
                 "• Yasa dışı, zararlı veya başkalarına zarar veren içerik/bot yüklenemez (hesap ele geçirme, SMS bomber, "
                 "phishing, DDoS, casus yazılım, madencilik vb.).\n"
                 "• Yüklediğin her şeyin sorumluluğu sana aittir; sistem şüpheli içeriği incelemeye alabilir veya kaldırabilir.\n"
                 "• Uzun süre kullanılmayan botlar uyarı sonrası durdurulur, sonra silinir (silinirse dosya yedeği yöneticiye gider).\n"
                 "• Kaynak sınırlarını (RAM/CPU/süre) aşan süreçler durdurulur.\n"
                 "• Hesabını yalnızca yönetici kısıtlayabilir; itiraz için Destek bölümünü kullanabilirsin."),
    "tos_accept": "Kabul ediyorum",
    "chan_title": "Zorunlu Kanal",
    "chan_text": "Botu kullanmak için kanalımıza katılmalısın. Katıldıktan sonra aşağıdaki butona bas.",
    "chan_note_unv": "\n\n<i>Not: Üyelik şu an otomatik doğrulanamıyor; butona basman yeterli.</i>",
    "chan_join": "Kanala Katıl", "chan_check": "Katıldım, kontrol et",
    "chan_not_yet": "Henüz kanala katılmamışsın.", "chan_ok": "Doğrulandı!",
    "wait_title": "Onay Bekleniyor", "wait_text": "Hesabın yönetici onayına gönderildi. Onaylanınca sana haber vereceğim.",
    "approved_msg": "Hesabın onaylandı! /start ile devam edebilirsin.", "rejected_msg": "Hesap başvurun reddedildi.",
    "banned_title": "Hesabın kısıtlandı", "banned_short": "Hesabın kısıtlı.",
    "banned_appeal": "Bir hata olduğunu düşünüyorsan aşağıdan itiraz edebilirsin.", "appeal": "İtiraz et",
    "unbanned": "Kısıtlaman kaldırıldı. /start ile devam edebilirsin.",
    "muted_short": "Çok hızlı işlem yaptın, kısa süre bekle.",
    "flood_muted": "Çok hızlı işlem yapıyorsun. {s} saniye boyunca yanıt vermeyeceğim (geçici, ban değil).",
    "maintenance": "Sistem bakımda, kısa süre sonra tekrar dene.", "no_perm": "Bu işlem için yetkin yok.",
    # hesap / plan
    "plan": "Plan", "expires": "Bitiş", "joined": "Katılım", "features": "Özellikler", "jobs": "İşler",
    "strikes_24h": "Uyarı (24 sa)",
    "plan_free": "Ücretsiz", "plan_statu": "Statü", "plan_premium": "Premium",
    "feat_hosting": "Bot barındırma", "feat_files": "Dosya yöneticisi", "feat_backups": "Yedekler",
    "feat_autorestart": "Otomatik yeniden başlatma", "feat_envvars": "Ortam değişkenleri",
    "feat_gpu": "Compute / GPU", "feat_sites": "Site barındırma", "feat_domains": "Kendi alan adı (.com)",
    "feat_legend_user": "sana özel ayarlandı", "feat_legend_global": "geçici olarak kapalı",
    "premium_pitch": "Premium ile Compute/GPU, site barındırma ve kendi alan adı gibi özelliklerin kilidini aç.",
    "premium_request": "Premium iste", "premium_sent": "İsteğin yöneticiye iletildi. Onaylanınca haber vereceğim.",
    "premium_already": "Zaten bekleyen bir isteğin var.", "pay_info": "Ödeme bilgisi",
    "premium_granted": "Premium planın {d} gün için aktif edildi!", "premium_denied": "Premium isteğin onaylanmadı.",
    "plan_changed": "Planın güncellendi: {plan}", "plan_expired": "Plan süren doldu, Ücretsiz plana döndün.",
    "feature_locked": "Bu özellik şu an hesabında kapalı.",
    "locked_plan": "<b>{feat}</b> planında kapalı. Premium iste veya yöneticiden aç.",
    "locked_global": "Bu özellik yönetici tarafından geçici olarak kapatıldı.",
    # öneriler / yardım / destek
    "sug_text": "Sana önerilen araçlar ve topluluk bağlantıları:", "our_channel": "Kanalımız",
    "help_text": ("<b>Nasıl kullanılır?</b>\n\n🤖 <b>Bot Yükle</b>: .py / .js / .zip dosyanı bota gönder; bağımlılıklar otomatik kurulur.\n"
                  "▶️ Botlarım bölümünden başlat/durdur, log ve dosyaları yönet.\n"
                  "⏱ Uzun süre kullanılmayan botlar için uyarı gelir; cevap vermezsen durdurulur, sonra silinir.\n"
                  "⚡ <b>Compute</b>: Python işi gönder, sınırlı kaynakla çalışsın, çıktı sana dönsün.\n"
                  "🌐 <b>Siteler</b>: statik site yayınla, kendi adresini al.\n\n"
                  "Komutlar: /start /lang /support /cancel /id\nGeliştirici: {dev}"),
    "support_text": "Sorunun veya şikayetin için talep aç; yönetici yanıtlayacak.",
    "ticket_new": "Destek talebi", "complaint": "Şikayet",
    "ticket_ask_support": "Sorunu yaz:", "ticket_ask_complaint": "Şikayetini yaz:", "ticket_ask_appeal": "İtirazını yaz:",
    "ticket_saved": "Talebin alındı (#{n}).",
    # projeler
    "no_bots": "Henüz botun yok. Bir dosya göndererek ekle.", "proj_gone": "Proje bulunamadı.", "not_yours": "Bu proje sana ait değil.",
    "st_running": "Çalışıyor", "st_warned": "Çalışıyor (inaktivite uyarısı)", "st_stopped": "Durdu",
    "st_idle_stopped": "İnaktiviteden durduruldu", "st_pending": "Onay bekliyor",
    "uptime": "Süre", "last_activity": "Son kullanım", "deps": "Bağımlılıklar", "autorestart": "Oto yeniden başlatma",
    "deps_none": "—", "deps_installing": "kuruluyor…", "deps_ready": "hazır", "deps_failed": "hata",
    "wd_pending_short": "Uzun süredir kullanılmıyor — cevap bekleniyor.", "wd_delete_in": "Başlatılmazsa {d} sonra silinecek.",
    "wd_exempt": "İnaktivite muafiyeti", "wd_keep": "Kullanıyorum",
    "wd_warn": "<b>{name}</b> botu {h} saattir kullanılmıyor görünüyor. {r} saat içinde cevap vermezsen durdurulacak.",
    "wd_kept": "<b>{name}</b> aktif tutuldu. Teşekkürler!",
    "wd_stopped": "<b>{name}</b> cevap gelmediği için durduruldu. {d} saat içinde tekrar başlatmazsan sistemden silinir (yedeği yöneticiye gider).",
    "wd_deleted": "<b>{name}</b> uzun süre kullanılmadığı için silindi. Dosya yedeği yöneticiye iletildi.",
    "crash_stopped": "<b>{name}</b> çöktü ve durduruldu.", "crash_restarted": "<b>{name}</b> çöktü, otomatik yeniden başlatıldı ({n}/{m}).",
    "mem_killed": "<b>{name}</b> RAM sınırını aştı ({used}/{lim} MB) ve durduruldu.",
    "starting": "Başlatılıyor…", "started": "Başlatıldı.", "stopped": "Durduruldu.", "still_pending": "Bu proje henüz onaylanmadı.",
    "crash_on_start": "Başladı ama hemen çöktü:", "startfail_already_running": "Zaten çalışıyor.",
    "startfail_main_missing": "Ana dosya bulunamadı.", "startfail_deps_installing": "Bağımlılıklar hâlâ kuruluyor, biraz bekle.",
    "startfail_node_missing": "Bu sunucuda Node.js yok.", "no_logs": "Henüz log yok.",
    "backup_too_big": "Yedek Telegram sınırını aşıyor.", "update_code": "Kodu güncelle",
    "update_ask": "Yeni dosyayı (.py / .js / .zip) gönder. Eski dosyaların yerine geçer; ortam değişkenleri korunur.",
    "update_ok": "Kod güncellendi.", "update_flagged": "Güncelleme incelemeye takıldı. Destek bölümünden yöneticiye ulaş.",
    "envvars": "Ortam değişkenleri", "env_add": "Değişken ekle",
    "env_help": "Gizli anahtarları (BOT_TOKEN gibi) koda gömmek yerine buraya ekle; bot çalışırken ortam değişkeni olarak görür.\n",
    "env_ask": "<code>ANAHTAR=değer</code> biçiminde gönder (mesaj güvenlik için silinir):", "env_bad": "Geçersiz biçim ya da yasak anahtar.",
    "env_saved": "<code>{k}</code> kaydedildi.", "env_limit": "En fazla 30 değişken.",
    # yükleme
    "upload_help": ("Bota bir <b>.py / .js / .zip</b> dosyası gönder (en fazla {mb} MB).\n\nKapasite: {used}/{cap}\n"
                    "ZIP içinde ana dosya (main.py, bot.py, app.py, index.js…) olmalı. requirements.txt varsa kullanılır, yoksa importlardan tespit edilir.\n"
                    "Bot token'ını koda gömmek yerine Ortam değişkenleri bölümünü kullanman önerilir."),
    "uploading": "Dosya işleniyor…", "upload_bad_ext": "Sadece .py, .js ve .zip kabul edilir.",
    "upload_too_big": "Dosya çok büyük (en fazla {mb} MB).", "capacity_full": "Bot kapasiten dolu. Plan yükselt veya bir bot sil.",
    "upload_blocked": "Yüklemelerin geçici olarak kapalı. Kalan süre: {d}.",
    "upload_blocked_content": "Dosya güvenlik kontrolünden geçemedi ve reddedildi. Uyarı: {n}/{lim}. Yanlış olduğunu düşünüyorsan Destek'ten yaz.",
    "upload_suspended": "Çok sayıda red nedeniyle yüklemelerin {h} saat kapatıldı (hesabın banlı değil).",
    "zip_bad": "ZIP açılamadı: {why}", "no_main": "Ana dosya bulunamadı. main.py / bot.py / app.py / index.js gibi bir dosya ekle.",
    "token_is_platform": "Bu token KEX SİSTEM'in kendi botuna ait; kendi bot token'ını kullan.",
    "upload_pending": "Yüklemen yönetici onayına gönderildi. Onaylanınca haber vereceğim.",
    "upload_ok": "Yüklendi: <b>{name}</b> (bot: {ident})", "deps_installing_now": "Bağımlılıklar kuruluyor…",
    "deps_done": "Hazır! Bağımlılıklar: {s}", "deps_failed": "Bağımlılık sorunu: {s}\nYine de başlatmayı deneyebilirsin.",
    "project_approved": "<b>{name}</b> onaylandı.", "project_rejected": "Yüklemen onaylanmadı ve silindi.",
    # dosya yöneticisi
    "fm_empty": "Klasör boş.", "fm_up": "Üst klasör", "fm_put": "Dosya yükle", "fm_view": "Görüntüle",
    "fm_put_ask": "Bu klasöre kaydedilecek dosyayı gönder:", "fm_saved": "<b>{name}</b> kaydedildi.",
    "fm_no_preview": "Bu dosya önizlenemez, indir.", "fm_main_protected": "Ana dosya silinemez.",
    # compute
    "gpu_none": "yok (CPU modu)", "compute_help": "Python betiği (.py) veya main.py içeren .zip gönder. Çıktıyı <code>KEX_OUTPUT_DIR</code> klasörüne yaz; iş bitince zip olarak gelir.",
    "job_limits": "Süre ≤ {m} dk • RAM ≤ {r} MB • eşzamanlı {p}", "job_new": "Yeni iş", "job_list": "İşlerim",
    "job_ask": "Python kodunu mesaj olarak yapıştır ya da .py / .zip gönder:", "no_jobs": "Henüz iş yok.",
    "job_bad_file": "Sadece .py veya .zip.", "job_queued": "İş kuyruğa alındı (<code>{id}</code>).",
    "job_review": "İş yönetici incelemesine gönderildi.", "job_approved": "İşin onaylandı ve kuyruğa alındı.",
    "job_rejected": "İşin onaylanmadı.", "job_out_big": "Çıktı çok büyük, gönderilemedi.",
    "job_result": "<b>{name}</b> — {status} ({sec} sn)",
    "job_err_too_many": "Aynı anda en fazla 5 aktif işin olabilir.", "job_err_bad_zip": "ZIP açılamadı.",
    "job_err_no_main": "main.py bulunamadı.", "job_err_bad_file": "Geçersiz dosya.",
    "jst_queued": "Kuyrukta", "jst_running": "Çalışıyor", "jst_done": "Tamamlandı", "jst_failed": "Hata", "jst_timeout": "Süre doldu",
    "jst_oom": "RAM aşıldı", "jst_cancelled": "İptal", "jst_pending_approval": "Onay bekliyor",
    # siteler
    "sites_help": "Statik site (HTML/CSS/JS) yayınla.\nSite: {n}/{c} • en fazla {mb} MB", "sites_no_url": "Yönetici henüz PUBLIC_URL / SITE_BASE_DOMAIN ayarlamadı; adresler kesinleşince çalışır.",
    "site_new": "Yeni site", "site_upload": "Dosya yükle", "site_domain": "Kendi alan adım",
    "site_ask_slug": "Site adı seç (a-z, 0-9, tire; 3-30 karakter). Adresin bu ada göre oluşur:",
    "site_created": "Site oluşturuldu. Adresi: <code>{url}</code>\nŞimdi .zip (index.html içeren) ya da tek .html yükle.",
    "site_ask_file": ".zip (kökte index.html) veya tek .html dosyası gönder:",
    "slug_invalid": "Geçersiz ad. 3-30 karakter, a-z 0-9 ve tire.", "slug_reserved": "Bu ad ayrılmış.", "slug_taken": "Bu ad alınmış.",
    "site_limit": "Site limitine ulaştın.", "site_bad_ext": "İzin verilmeyen dosya türü: {x}", "site_bad_zip": "ZIP geçersiz: {x}",
    "site_bad_file": "Sadece .zip veya .html.", "site_no_index": "index.html bulunamadı.", "site_too_big": "Site boyutu sınırı aşıldı ({x} MB).",
    "site_blocked": "Site güvenlik kontrolünden geçemedi.", "site_pending": "Site yönetici onayına gönderildi.",
    "site_live": "Site yayında: <code>{url}</code>", "site_approved": "Siten onaylandı ve yayında: <code>{url}</code>",
    "site_rejected": "Site yüklemen onaylanmadı.",
    "sst_empty": "Boş", "sst_pending": "Onay bekliyor", "sst_live": "Yayında", "sst_suspended": "Askıda",
    "dst_pending": "onay bekliyor", "dst_active": "aktif",
    "domain_ask": "Bağlamak istediğin alan adını yaz (örn: <code>benimsite.com</code>):",
    "domain_requested": "<b>{domain}</b> için istek yöneticiye gitti.", "domain_invalid": "Geçersiz alan adı.",
    "domain_reserved": "Bu alan adı sistem tarafından kullanılıyor.", "domain_taken": "Bu alan adı zaten kayıtlı.",
    "domain_approved": "<b>{domain}</b> onaylandı. DNS'te şu hedefe CNAME ekle:\n<code>{target}</code>\nDNS yayılınca site açılır.",
    "domain_rejected": "<b>{domain}</b> talebi onaylanmadı.",
}

EN = {
    "home": "Main Menu", "back": "Back", "cancel": "Cancel", "cancelled": "Cancelled.", "refresh": "Refresh",
    "download": "Download", "delete": "Delete", "deleted": "Deleted.", "yes_delete": "Yes, delete", "start": "Start",
    "stop": "Stop", "restart": "Restart", "logs": "Logs", "files": "Files", "backup": "Backup",
    "error_generic": "Something went wrong. Please try again; if it persists, open a support ticket.",
    "expect_text": "Please send plain text (cancel: /cancel).", "expect_file": "Please send a file (cancel: /cancel).",
    "expect_any": "Please send a message (cancel: /cancel).",
    "session_expired": "Session expired. Reopen from the menu.",
    "delete_confirm": "Delete <b>{name}</b>? This cannot be undone.",
    "pick_section": "Pick a section 👇",
    "my_bots": "My Bots", "upload_bot": "Upload Bot", "compute": "Compute (GPU)", "my_sites": "My Sites",
    "plan_features": "Plan & Features", "account": "My Account", "suggestions": "Suggestions", "support": "Support",
    "settings": "Settings", "help": "Help", "admin_panel": "Admin Panel", "language": "Language", "lang_saved": "Language saved.",
    "tos_title": "Terms of Use",
    "tos_text": ("Accept the rules to continue:\n\n"
                 "• No illegal or harmful content/bots (account takeover, SMS bombers, phishing, DDoS, spyware, mining, etc.).\n"
                 "• You are responsible for everything you upload; suspicious content may be reviewed or removed.\n"
                 "• Bots that stay unused for a long time are stopped after a warning, then deleted (a file backup goes to the admin).\n"
                 "• Processes exceeding resource limits (RAM/CPU/time) are stopped.\n"
                 "• Only the admin can restrict your account; you can appeal via Support."),
    "tos_accept": "I accept",
    "chan_title": "Required Channel",
    "chan_text": "You must join our channel to use the bot. Tap the button below after joining.",
    "chan_note_unv": "\n\n<i>Note: membership cannot be verified automatically right now; tapping the button is enough.</i>",
    "chan_join": "Join Channel", "chan_check": "I joined, check",
    "chan_not_yet": "You haven't joined the channel yet.", "chan_ok": "Verified!",
    "wait_title": "Awaiting Approval", "wait_text": "Your account was sent to the admin for approval. I'll notify you once approved.",
    "approved_msg": "Your account is approved! Continue with /start.", "rejected_msg": "Your account request was declined.",
    "banned_title": "Your account is restricted", "banned_short": "Your account is restricted.",
    "banned_appeal": "If you think this is a mistake, you can appeal below.", "appeal": "Appeal",
    "unbanned": "Your restriction was lifted. Continue with /start.",
    "muted_short": "You're going too fast, wait a moment.",
    "flood_muted": "You're acting too fast. I will ignore you for {s} seconds (temporary, not a ban).",
    "maintenance": "System maintenance, please try again shortly.", "no_perm": "You don't have permission for this.",
    "plan": "Plan", "expires": "Expires", "joined": "Joined", "features": "Features", "jobs": "Jobs",
    "strikes_24h": "Warnings (24h)",
    "plan_free": "Free", "plan_statu": "Status", "plan_premium": "Premium",
    "feat_hosting": "Bot hosting", "feat_files": "File manager", "feat_backups": "Backups",
    "feat_autorestart": "Auto-restart", "feat_envvars": "Environment variables",
    "feat_gpu": "Compute / GPU", "feat_sites": "Site hosting", "feat_domains": "Own domain (.com)",
    "feat_legend_user": "set specifically for you", "feat_legend_global": "temporarily disabled",
    "premium_pitch": "Unlock Compute/GPU, site hosting and your own domain with Premium.",
    "premium_request": "Request Premium", "premium_sent": "Your request was sent to the admin. I'll notify you once approved.",
    "premium_already": "You already have a pending request.", "pay_info": "Payment info",
    "premium_granted": "Your Premium plan is active for {d} days!", "premium_denied": "Your Premium request was not approved.",
    "plan_changed": "Your plan was updated: {plan}", "plan_expired": "Your plan expired; you're back on Free.",
    "feature_locked": "This feature is currently disabled on your account.",
    "locked_plan": "<b>{feat}</b> is not enabled on your plan. Request Premium or ask the admin.",
    "locked_global": "This feature was temporarily disabled by the admin.",
    "sug_text": "Recommended tools and community links:", "our_channel": "Our channel",
    "help_text": ("<b>How it works</b>\n\n🤖 <b>Upload Bot</b>: send your .py / .js / .zip file; dependencies are installed automatically.\n"
                  "▶️ Start/stop, view logs and manage files under My Bots.\n"
                  "⏱ You get a warning if a bot is unused for long; without a reply it is stopped, then deleted.\n"
                  "⚡ <b>Compute</b>: send a Python job, it runs with limited resources and the output comes back to you.\n"
                  "🌐 <b>Sites</b>: publish a static site and get your own address.\n\n"
                  "Commands: /start /lang /support /cancel /id\nDeveloper: {dev}"),
    "support_text": "Open a ticket for questions or complaints; the admin will reply.",
    "ticket_new": "Support ticket", "complaint": "Complaint",
    "ticket_ask_support": "Describe your issue:", "ticket_ask_complaint": "Write your complaint:", "ticket_ask_appeal": "Write your appeal:",
    "ticket_saved": "Your ticket was received (#{n}).",
    "no_bots": "No bots yet. Send a file to add one.", "proj_gone": "Project not found.", "not_yours": "This project isn't yours.",
    "st_running": "Running", "st_warned": "Running (inactivity warning)", "st_stopped": "Stopped",
    "st_idle_stopped": "Stopped for inactivity", "st_pending": "Awaiting approval",
    "uptime": "Uptime", "last_activity": "Last activity", "deps": "Dependencies", "autorestart": "Auto-restart",
    "deps_none": "—", "deps_installing": "installing…", "deps_ready": "ready", "deps_failed": "failed",
    "wd_pending_short": "Unused for a long time — waiting for your reply.", "wd_delete_in": "Will be deleted in {d} unless started.",
    "wd_exempt": "Inactivity exemption", "wd_keep": "I'm using it",
    "wd_warn": "<b>{name}</b> seems unused for {h} hours. It will be stopped if you don't reply within {r} hours.",
    "wd_kept": "<b>{name}</b> kept active. Thanks!",
    "wd_stopped": "<b>{name}</b> was stopped (no reply). If you don't start it within {d} hours it will be removed (backup goes to the admin).",
    "wd_deleted": "<b>{name}</b> was deleted for long inactivity. A file backup was sent to the admin.",
    "crash_stopped": "<b>{name}</b> crashed and was stopped.", "crash_restarted": "<b>{name}</b> crashed and was auto-restarted ({n}/{m}).",
    "mem_killed": "<b>{name}</b> exceeded its RAM limit ({used}/{lim} MB) and was stopped.",
    "starting": "Starting…", "started": "Started.", "stopped": "Stopped.", "still_pending": "This project isn't approved yet.",
    "crash_on_start": "Started but crashed immediately:", "startfail_already_running": "Already running.",
    "startfail_main_missing": "Main file not found.", "startfail_deps_installing": "Dependencies are still installing, wait a bit.",
    "startfail_node_missing": "Node.js is not available on this server.", "no_logs": "No logs yet.",
    "backup_too_big": "Backup exceeds the Telegram limit.", "update_code": "Update code",
    "update_ask": "Send the new file (.py / .js / .zip). It replaces the old files; environment variables are kept.",
    "update_ok": "Code updated.", "update_flagged": "The update was flagged for review. Contact the admin via Support.",
    "envvars": "Environment variables", "env_add": "Add variable",
    "env_help": "Put secrets (like BOT_TOKEN) here instead of in code; the bot sees them as environment variables.\n",
    "env_ask": "Send as <code>KEY=value</code> (the message is deleted for safety):", "env_bad": "Invalid format or forbidden key.",
    "env_saved": "<code>{k}</code> saved.", "env_limit": "At most 30 variables.",
    "upload_help": ("Send a <b>.py / .js / .zip</b> file (max {mb} MB).\n\nCapacity: {used}/{cap}\n"
                    "The ZIP needs a main file (main.py, bot.py, app.py, index.js…). requirements.txt is used if present, otherwise imports are detected.\n"
                    "Prefer the Environment variables section over hard-coding your bot token."),
    "uploading": "Processing file…", "upload_bad_ext": "Only .py, .js and .zip are accepted.",
    "upload_too_big": "File too large (max {mb} MB).", "capacity_full": "Your bot capacity is full. Upgrade your plan or delete a bot.",
    "upload_blocked": "Your uploads are temporarily disabled. Time left: {d}.",
    "upload_blocked_content": "The file failed the security check and was rejected. Warning: {n}/{lim}. If this is a mistake, write to Support.",
    "upload_suspended": "Because of repeated rejections your uploads are disabled for {h} hours (your account is NOT banned).",
    "zip_bad": "Could not open ZIP: {why}", "no_main": "Main file not found. Add main.py / bot.py / app.py / index.js.",
    "token_is_platform": "That token belongs to KEX SİSTEM's own bot; use your own bot token.",
    "upload_pending": "Your upload was sent to the admin for approval. I'll notify you.",
    "upload_ok": "Uploaded: <b>{name}</b> (bot: {ident})", "deps_installing_now": "Installing dependencies…",
    "deps_done": "Ready! Dependencies: {s}", "deps_failed": "Dependency issue: {s}\nYou can still try starting it.",
    "project_approved": "<b>{name}</b> approved.", "project_rejected": "Your upload was not approved and was removed.",
    "fm_empty": "Folder is empty.", "fm_up": "Up", "fm_put": "Upload file", "fm_view": "View",
    "fm_put_ask": "Send the file to save in this folder:", "fm_saved": "<b>{name}</b> saved.",
    "fm_no_preview": "This file can't be previewed, download it.", "fm_main_protected": "The main file can't be deleted.",
    "gpu_none": "none (CPU mode)", "compute_help": "Send a Python script (.py) or a .zip containing main.py. Write outputs to the <code>KEX_OUTPUT_DIR</code> folder; they come back zipped when the job ends.",
    "job_limits": "Time ≤ {m} min • RAM ≤ {r} MB • parallel {p}", "job_new": "New job", "job_list": "My jobs",
    "job_ask": "Paste Python code as a message, or send a .py / .zip:", "no_jobs": "No jobs yet.",
    "job_bad_file": "Only .py or .zip.", "job_queued": "Job queued (<code>{id}</code>).",
    "job_review": "Job sent for admin review.", "job_approved": "Your job was approved and queued.",
    "job_rejected": "Your job was not approved.", "job_out_big": "Output too large to send.",
    "job_result": "<b>{name}</b> — {status} ({sec} s)",
    "job_err_too_many": "You can have at most 5 active jobs.", "job_err_bad_zip": "Could not open ZIP.",
    "job_err_no_main": "main.py not found.", "job_err_bad_file": "Invalid file.",
    "jst_queued": "Queued", "jst_running": "Running", "jst_done": "Done", "jst_failed": "Failed", "jst_timeout": "Timed out",
    "jst_oom": "Out of memory", "jst_cancelled": "Cancelled", "jst_pending_approval": "Awaiting approval",
    "sites_help": "Publish a static site (HTML/CSS/JS).\nSites: {n}/{c} • max {mb} MB", "sites_no_url": "The admin hasn't set PUBLIC_URL / SITE_BASE_DOMAIN yet; addresses will work once they do.",
    "site_new": "New site", "site_upload": "Upload files", "site_domain": "My own domain",
    "site_ask_slug": "Pick a site name (a-z, 0-9, dash; 3-30 chars). Your address is built from it:",
    "site_created": "Site created. Address: <code>{url}</code>\nNow upload a .zip (with index.html) or a single .html.",
    "site_ask_file": "Send a .zip (index.html at root) or a single .html file:",
    "slug_invalid": "Invalid name. 3-30 chars, a-z 0-9 and dash.", "slug_reserved": "That name is reserved.", "slug_taken": "That name is taken.",
    "site_limit": "You reached your site limit.", "site_bad_ext": "File type not allowed: {x}", "site_bad_zip": "Invalid ZIP: {x}",
    "site_bad_file": "Only .zip or .html.", "site_no_index": "index.html not found.", "site_too_big": "Site size limit exceeded ({x} MB).",
    "site_blocked": "The site failed the security check.", "site_pending": "Site sent to the admin for approval.",
    "site_live": "Site is live: <code>{url}</code>", "site_approved": "Your site was approved and is live: <code>{url}</code>",
    "site_rejected": "Your site upload was not approved.",
    "sst_empty": "Empty", "sst_pending": "Awaiting approval", "sst_live": "Live", "sst_suspended": "Suspended",
    "dst_pending": "pending", "dst_active": "active",
    "domain_ask": "Type the domain you want to connect (e.g. <code>mysite.com</code>):",
    "domain_requested": "Request for <b>{domain}</b> sent to the admin.", "domain_invalid": "Invalid domain.",
    "domain_reserved": "This domain is used by the system.", "domain_taken": "This domain is already registered.",
    "domain_approved": "<b>{domain}</b> approved. Add a CNAME in your DNS pointing to:\n<code>{target}</code>\nThe site opens once DNS propagates.",
    "domain_rejected": "The request for <b>{domain}</b> was not approved.",
}

STR = {"tr": TR, "en": EN}

_PLAN_LBL = {"tr": "", "en": ""}
SET_PREFIX = {
    "cap": ("Bot kapasitesi", "Bot capacity"), "mem": ("Bot RAM (MB)", "Bot RAM (MB)"),
    "jobt": ("İş süresi (sn)", "Job time (s)"), "jobm": ("İş RAM (MB)", "Job RAM (MB)"),
    "sites": ("Site sayısı", "Site count"), "sitemb": ("Site boyutu (MB)", "Site size (MB)"),
}
SET_LABEL = {
    "premium_emoji": ("Premium emoji", "Premium emoji"), "icon_buttons": ("Buton ikonu (deneysel)", "Button icons (experimental)"),
    "require_approval": ("Yeni kullanıcı onayı", "New-user approval"), "approve_free_uploads": ("Free yüklemeleri onaylı", "Approve free uploads"),
    "approve_sites": ("Site yayını onaylı", "Approve sites"), "channel_enforce": ("Zorunlu kanal", "Required channel"),
    "channel_fail_open": ("Doğrulanamazsa geç", "Pass if unverifiable"), "maintenance": ("Bakım modu", "Maintenance mode"),
    "flood_limit": ("Flood limiti (işlem)", "Flood limit (actions)"), "flood_window": ("Flood penceresi (sn)", "Flood window (s)"),
    "flood_mute": ("Flood sessiz süresi (sn)", "Flood mute (s)"), "strike_limit": ("Strike limiti (24sa)", "Strike limit (24h)"),
    "strike_block_hours": ("Yükleme kilidi (saat)", "Upload lock (hours)"), "scan_enabled": ("İçerik tarayıcı", "Content scanner"),
    "wd_enabled": ("İnaktivite sistemi", "Inactivity system"), "wd_idle_hours": ("Uyarıya kadar boşta (saat)", "Idle before warning (h)"),
    "wd_reply_hours": ("Cevap süresi (saat)", "Reply window (h)"), "wd_delete_hours": ("Silmeye kadar (saat)", "Delete after (h)"),
    "wd_cpu_ms": ("Aktiflik CPU eşiği (ms/5dk)", "Activity CPU threshold (ms/5min)"), "wd_exempt_premium": ("Premium muaf", "Premium exempt"),
    "autorestart_max": ("Saatlik oto-restart limiti", "Auto-restart per hour"), "compute_workers": ("Compute işçi sayısı", "Compute workers"),
    "backup_hours": ("Yedek aralığı (saat)", "Backup interval (h)"), "report_hour": ("Günlük rapor saati", "Daily report hour"),
    "pay_info": ("Ödeme bilgisi metni", "Payment info text"),
    "watermark_enabled": ("Filigran aktif", "Watermark enabled"),
    "watermark_text": ("Filigran metni", "Watermark text"),
    "watermark_link": ("Filigran linki", "Watermark link"),
}
# yalnızca kod içinde dinamik kullanılan ek anahtarlar için
TR.update({})


def _lang(who) -> str:
    if isinstance(who, str):
        return who if who in STR else "tr"
    try:
        return db.user_lang(int(who))
    except Exception:
        return "tr"


def t(who, key: str, **kw) -> str:
    lang = _lang(who)
    s = STR[lang].get(key) or STR["tr"].get(key) or key
    if kw:
        try:
            return s.format_map(_Safe(kw))
        except Exception:
            return s
    return s


def set_label(who, key: str) -> str:
    i = 0 if _lang(who) == "tr" else 1
    if key in SET_LABEL:
        return SET_LABEL[key][i]
    pre, _, plan = key.partition("_")
    if pre in SET_PREFIX and plan in ("free", "statu", "premium"):
        return f"{SET_PREFIX[pre][i]} ({plan})"
    return key
