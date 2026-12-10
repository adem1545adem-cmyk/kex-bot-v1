class ApiTelegramException(Exception):
    def __init__(self, description="", error_code=400):
        super().__init__(description); self.description = description; self.error_code = error_code
