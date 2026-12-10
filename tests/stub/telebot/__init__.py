"""Minimal telebot stub for offline tests (NOT shipped)."""
import types as _t
from . import types, apihelper, util  # noqa

class TeleBot:
    def __init__(self, token=None, parse_mode=None, threaded=True, num_threads=2, **kw):
        self.token = token; self.calls = []; self.msg_handlers = []; self.cb_handlers = []
        self._mid = 100
    def _rec(self, name, *a, **kw):
        self.calls.append((name, a, kw)); self._mid += 1
        return _t.SimpleNamespace(message_id=self._mid, chat=_t.SimpleNamespace(id=a[0] if a else 0))
    def message_handler(self, **kw):
        def deco(fn): self.msg_handlers.append((kw, fn)); return fn
        return deco
    def callback_query_handler(self, func=None, **kw):
        def deco(fn): self.cb_handlers.append((func, fn)); return fn
        return deco
    def send_message(self, chat_id, text, **kw): return self._rec("send_message", chat_id, text, **kw)
    def edit_message_text(self, text, chat_id=None, message_id=None, **kw): return self._rec("edit", chat_id, text, message_id=message_id, **kw)
    def answer_callback_query(self, cid, text=None, show_alert=False, **kw): return self._rec("answer", cid, text)
    def send_document(self, chat_id, doc, **kw): return self._rec("send_document", chat_id, **kw)
    def delete_message(self, *a, **kw): return self._rec("delete", *a)
    def get_me(self): return _t.SimpleNamespace(id=1, username="kexbot")
    def get_chat_member(self, chat_id, uid): return _t.SimpleNamespace(status="member")
    def get_chat(self, chat_id): return _t.SimpleNamespace(id=chat_id, title="T", pinned_message=None)
    def set_my_commands(self, *a, **kw): pass
    def pin_chat_message(self, *a, **kw): pass
    def get_file(self, fid): return _t.SimpleNamespace(file_path="x", file_size=1)
    def download_file(self, p): return b""
    def infinity_polling(self, **kw): pass
    def remove_webhook(self): pass
