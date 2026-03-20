import os
from dataclasses import dataclass


@dataclass
class Settings:
    bot_token: str
    admin_id: int = 6801424999


def load_settings() -> Settings:
    bot_token = os.getenv("BOT_TOKEN")
    if not bot_token:
        raise RuntimeError(
            "BOT_TOKEN غير موجود.\n"
            'حطه في التيرمنال بهذا الشكل:\n'
            '$env:BOT_TOKEN="PUT_YOUR_BOT_TOKEN_HERE"'
        )

    admin_id = int(os.getenv("ADMIN_ID", "6801424999"))
    return Settings(
        bot_token=bot_token,
        admin_id=admin_id,
    )


settings = load_settings()