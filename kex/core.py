"""Ortak nesneler: logger, bot."""
import logging
import sys
from logging.handlers import RotatingFileHandler

import telebot

from . import config as C

log = logging.getLogger("kex")
log.setLevel(logging.INFO)
_fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", "%Y-%m-%d %H:%M:%S")
_fh = RotatingFileHandler(C.LOGS_DIR / "kex.log", maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
_ch = logging.StreamHandler(sys.stdout)
for _h in (_fh, _ch):
    _h.setFormatter(_fmt)
    log.addHandler(_h)

if not C.BOT_TOKEN:
    log.critical("BOT_TOKEN tanımlı değil! Railway > Variables kısmına BOT_TOKEN ekle.")
    sys.exit(1)

bot = telebot.TeleBot(C.BOT_TOKEN, parse_mode="HTML", threaded=True, num_threads=8)
