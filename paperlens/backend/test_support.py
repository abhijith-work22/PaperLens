"""Disposable accounts on an isolated test server."""
import secrets
import httpx

base = "http://127.0.0.1:8011/api/v1/"
headers = {"X-PaperLens": "1"}


def account():
    client = httpx.Client(base_url=base, headers=headers, timeout=240)
    response = client.post(
        "auth/register",
        json=dict(
            name="Researcher",
            email=secrets.token_hex(10) + "@example.com",
            password=secrets.token_hex(),
        ),
    )
    response.raise_for_status()
    return client


