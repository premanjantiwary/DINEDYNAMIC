"""Environment loading and path/runtime configuration for DineDynamic."""
import os
import secrets

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_FILE = os.path.join(BASE_DIR, "data_store.json")
PUBLIC_DIR = os.path.join(BASE_DIR, "public")


def load_env_file(env_path=None):
    """Load key=value pairs from .env into os.environ without overwriting existing vars."""
    path = env_path or os.path.join(BASE_DIR, ".env")
    if not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v
    except Exception as e:
        print(f"[ENV Warning] Could not read .env: {e}")


load_env_file()

PORT = int(os.environ.get("PORT", 3000))
LIVE_AUTH_MODE = os.environ.get("LIVE_AUTH_MODE", "true").lower() == "true"
DEV_ADMIN_KEY = os.environ.get("DINEDYNAMIC_DEV_KEY") or secrets.token_urlsafe(24)
SESSION_SECRET = os.environ.get("DINEDYNAMIC_SESSION_SECRET") or secrets.token_urlsafe(32)
