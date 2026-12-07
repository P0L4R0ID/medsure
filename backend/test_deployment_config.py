"""Deployment settings must preserve local access without broad CORS origins."""

from main import cors_origins_from_env, health


def test_health_is_lightweight():
    assert health() == {"status": "ok"}


def test_cors_accepts_explicit_vercel_origins_and_localhost():
    origins = cors_origins_from_env(
        " https://medsure.vercel.app/, https://preview.medsure.vercel.app, "
    )
    assert origins == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://medsure.vercel.app",
        "https://preview.medsure.vercel.app",
    ]
    assert "*" not in origins
