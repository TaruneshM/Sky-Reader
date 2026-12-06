"""Settings shared by the ASGI and persistence boundaries."""
import os
from pathlib import Path
from urllib.parse import urlsplit


def is_hosted():
    return (os.getenv("VERCEL") == "1" or bool(os.getenv("VERCEL_ENV"))
            or bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME")) or os.getenv("RENDER") == "true")


def load_local_environment():
    if not is_hosted():
        from dotenv import load_dotenv
        backend = Path(__file__).resolve().parent
        load_dotenv(backend / ".env")
        load_dotenv(backend.parent / ".env")


def positive_int_setting(name, default):
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        value = 0
    if value < 1:
        raise ValueError(f"{name} requires a positive integer.")
    return value


def cors_origins():
    origins = [] if is_hosted() else [
        f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 5174)
    ]
    for entry in os.getenv("SKYREADER_CORS_ORIGINS", "").split(","):
        origin = entry.strip().rstrip("/")
        if not origin:
            continue
        try:
            parts = urlsplit(origin)
            port = parts.port  # Validate port syntax and range.
            valid = (parts.scheme in ("http", "https") and parts.hostname and port != 0
                     and parts.username is None and parts.password is None
                     and not (parts.path or parts.query or parts.fragment)
                     and not any(c.isspace() or c in "*\\" for c in origin))
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("SKYREADER_CORS_ORIGINS requires exact HTTP(S) origins.") from None
        origins.append(origin)
    return origins
