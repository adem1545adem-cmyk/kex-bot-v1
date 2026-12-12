"""
================================================================================
 KEX SİSTEM V1  --  Telegram tabanlı bot barındırma / compute / site platformu
================================================================================
Geliştirici : @BY_SADRAZAM
Çalıştırma  : python KEX_BOT_V_1.py
Ayarlar     : Railway > Variables  (BOT_TOKEN, OWNER_ID, PUBLIC_URL, ... README.md)
================================================================================
"""
import os
import signal
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kex import config as C                     # noqa: E402
from kex.core import bot, log                   # noqa: E402  (BOT_TOKEN yoksa burada çıkar)
from kex import backup, db                      # noqa: E402

# 1) Konteyner sıfırlandıysa sabitlenmiş yedekten geri yükle, sonra DB'yi hazırla
try:
    backup.restore_if_needed()
except Exception as e:
    log.error("Geri yükleme hatası: %s", e)
db.init()

# 2) Handler'ları kaydet (import yan etkisiyle)
from kex import router, h_user, h_projects, h_features, h_admin    # noqa: E402,F401
from kex import compute, sites, watchdog                           # noqa: E402


def _commands():
    from telebot import types
    try:
        bot.set_my_commands([
            types.BotCommand("start", "Ana menü / Main menu"),
            types.BotCommand("lang", "Dil / Language"),
            types.BotCommand("support", "Destek / Support"),
            types.BotCommand("help", "Yardım / Help"),
            types.BotCommand("cancel", "İptal / Cancel"),
            types.BotCommand("id", "ID"),
        ])
    except Exception as e:
        log.warning("Komutlar ayarlanamadı: %s", e)


def _shutdown(*_):
    log.warning("Kapatma sinyali alındı; yedek alınıyor...")
    t = threading.Thread(target=lambda: backup.core_backup(force=True), daemon=True)
    t.start()
    t.join(timeout=8)
    os._exit(0)


def main():
    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    
    # OWNER_ID kontrolü: yoksa başlatılmaz
    if not C.OWNER_ID:
        log.critical("OWNER_ID tanımlı değil! Railway > Variables kısmına OWNER_ID ekle.")
        sys.exit(1)
    
    try:
        bot.remove_webhook()
    except Exception:
        pass
    try:
        me = bot.get_me()
    except Exception as e:
        log.critical("Telegram'a bağlanılamadı (BOT_TOKEN doğru mu?): %s", e)
        sys.exit(1)
    log.info("=" * 56)
    log.info("⚡ %s v%s — @%s", C.BRAND, C.VERSION, me.username)
    log.info("👑 Owner: %s | 📂 Veri: %s", C.OWNER_ID, C.DATA_DIR)
    log.info("=" * 56)
    
    # İzolasyon uyarısı: root değilse owner'a bildir
    from kex import procs
    if not procs._IS_ROOT:
        try:
            from kex.ui import send
            send(C.OWNER_ID, "⚠️ <b>İzolasyon yok</b>\nBot root olarak çalışmıyor. Proje süreçleri ayrı kullanıcıyla çalıştırılamıyor.")
        except Exception:
            pass
    
    db.ensure_user(C.OWNER_ID)
    _commands()
    sites.start_server()
    compute.start_background()
    watchdog.start_background()
    try:
        from kex.ui import send
        send(C.OWNER_ID, f"⚡ <b>{C.BRAND} v{C.VERSION}</b> devrede.\n/start ile aç.")
    except Exception:
        pass
    while True:
        try:
            bot.infinity_polling(timeout=30, long_polling_timeout=20, skip_pending=False,
                                 allowed_updates=["message", "callback_query"])
        except Exception as e:
            log.critical("polling hatası: %s", e)
            time.sleep(8)


if __name__ == "__main__":
    main()
