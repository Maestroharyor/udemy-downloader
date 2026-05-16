"""Diagnostic: replay the validate_session call with full response dump.

Run from the project root:
    .venv/bin/python tools/diagnose_403.py YOUR_ACCESS_TOKEN

Prints status, headers, and the first 800 bytes of the body so we can see
whether the 403 is from Cloudflare's edge (HTML challenge / "Just a moment")
or from Udemy's API itself (JSON error). Token is NOT logged or persisted.
"""

from __future__ import annotations

import asyncio
import sys

import httpx

from udemy_downloader.providers.udemy.auth import HONEST_USER_AGENT, headers_for
from udemy_downloader.dtos import SessionDTO

URL = "https://www.udemy.com/api-2.0/users/me/subscribed-courses/?page_size=1&fields[course]=id"


async def diagnose(token: str) -> None:
    session = SessionDTO(provider="udemy", access_token=token)
    headers = headers_for(session)

    print("=" * 60)
    print("Request:")
    print(f"  GET {URL}")
    print("  Headers:")
    for k, v in headers.items():
        # Mask the token in output
        masked = v
        if "access_token=" in v:
            masked = v.split("access_token=")[0] + "access_token=***"
        elif token in v:
            masked = v.replace(token, "***")
        print(f"    {k}: {masked}")
    print()
    print("=" * 60)

    async with httpx.AsyncClient(headers={"User-Agent": HONEST_USER_AGENT}) as client:
        response = await client.get(URL, headers=headers, timeout=30, follow_redirects=True)

    print("Response:")
    print(f"  Status: {response.status_code}")
    print(f"  Final URL: {response.url}")
    print("  Headers:")
    interesting = (
        "server",
        "cf-ray",
        "cf-cache-status",
        "x-udemy-cache",
        "content-type",
        "x-cache",
        "x-amz-cf-id",
        "set-cookie",
    )
    for k, v in response.headers.items():
        if k.lower() in interesting:
            print(f"    {k}: {v}")
    print()
    body = response.text[:800]
    print("  Body (first 800 chars):")
    print("  " + "-" * 56)
    for line in body.splitlines()[:30]:
        print(f"    {line}")
    print("  " + "-" * 56)
    print()
    print("Diagnosis:")
    if "cf-ray" in {k.lower() for k in response.headers}:
        print("  Response went through Cloudflare's edge (cf-ray header present).")
    if response.status_code == 403:
        ct = response.headers.get("content-type", "")
        if "html" in ct.lower():
            print("  403 + HTML body → Cloudflare WAF challenge (spec §11.6 risk #1).")
            print("  This is the locked-decision path: the tool reports the block plainly.")
            print("  Adding TLS impersonation would require rewriting §11.6 first.")
        elif "json" in ct.lower():
            print("  403 + JSON body → Udemy's API rejected the credentials.")
            print("  Most likely the token is expired or wrong cookie was copied.")
        else:
            print(f"  403 + content-type={ct!r} → ambiguous; check the body above.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python tools/diagnose_403.py <access_token>", file=sys.stderr)
        sys.exit(2)
    asyncio.run(diagnose(sys.argv[1]))
