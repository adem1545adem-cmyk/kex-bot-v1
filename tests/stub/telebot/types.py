class InlineKeyboardButton:
    def __init__(self, text, url=None, callback_data=None, **kw):
        self.text, self.url, self.callback_data = text, url, callback_data
        self.icon_custom_emoji_id = kw.get("icon_custom_emoji_id")
class InlineKeyboardMarkup:
    def __init__(self, row_width=3): self.keyboard = []; self.row_width = row_width
    def add(self, *btns, row_width=None):
        w = row_width or self.row_width
        for i in range(0, len(btns), w): self.keyboard.append(list(btns[i:i+w]))
        return self
    def row(self, *btns): self.keyboard.append(list(btns)); return self
class BotCommand:
    def __init__(self, command, description): self.command, self.description = command, description
class ReplyKeyboardRemove: pass
