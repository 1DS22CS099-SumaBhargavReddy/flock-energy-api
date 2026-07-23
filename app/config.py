import os

class Settings:
    URJA_BASE_URL: str = os.getenv("URJA_BASE_URL", "https://urja-ops.flockenergy.tech").rstrip("/")
    URJA_USERNAME: str = os.getenv("URJA_USERNAME", "operator@urja.local")
    URJA_PASSWORD: str = os.getenv("URJA_PASSWORD", "urja-ops-2026")
    
    # In-memory cache TTL (30 minutes by default)
    CACHE_TTL_SECONDS: int = int(os.getenv("CACHE_TTL_SECONDS", "1800"))

settings = Settings()
