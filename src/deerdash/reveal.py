"""Minimal client for the Tactacam Reveal web portal API (unofficial).

Signs in with the same Cognito user pool the Reveal web portal uses
(account.revealcellcam.com) and reads cameras and photos. Read-only.
Credentials come from env REVEAL_EMAIL / REVEAL_PASSWORD and are never logged.
"""
from __future__ import annotations

import os
import time

import requests

COGNITO_URL = "https://cognito-idp.us-east-1.amazonaws.com/"
CLIENT_ID = "6r9tpojvgvkci5trla0ip14mon"
API = "https://api.reveal.ishareit.net/v1"
BROWSER = {
    "Origin": "https://account.revealcellcam.com",
    "Referer": "https://account.revealcellcam.com/",
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
}
PAGE = 100
WINDOW = 10_000  # the API refuses page*size beyond this


class Reveal:
    def __init__(self, email: str | None = None, password: str | None = None):
        self.email = email or os.environ["REVEAL_EMAIL"]
        self.password = password or os.environ["REVEAL_PASSWORD"]
        self.s = requests.Session()
        self.token = None
        self.expires = 0.0

    def login(self) -> None:
        r = self.s.post(COGNITO_URL, timeout=30, headers={
            **BROWSER, "Content-Type": "application/x-amz-json-1.1",
            "X-Amz-Target": "AWSCognitoIdentityProviderService.InitiateAuth"},
            json={"AuthFlow": "USER_PASSWORD_AUTH", "ClientId": CLIENT_ID,
                  "AuthParameters": {"USERNAME": self.email, "PASSWORD": self.password}})
        if r.status_code != 200:
            raise RuntimeError(f"Reveal login failed: HTTP {r.status_code}")
        res = r.json()["AuthenticationResult"]
        self.token = res["AccessToken"]
        self.expires = time.time() + res.get("ExpiresIn", 3600) - 120

    def get(self, path: str, **params):
        if not self.token or time.time() > self.expires:
            self.login()
        for attempt in range(4):
            r = self.s.get(f"{API}/{path}", params=params, timeout=60, headers={
                **BROWSER, "reveal-user-agent": "RevealWeb/5.4.0", "Accept": "application/json",
                "Authorization": f"Bearer {self.token}"})
            if r.status_code in (429, 502, 503, 504):
                time.sleep(2 ** attempt)
                continue
            r.raise_for_status()
            return r.json()["response"]
        r.raise_for_status()

    def cameras(self) -> list[dict]:
        return self.get("cameras")["cameras"]

    def photos(self, camera_id: str | None = None, stop_at: set[str] | None = None):
        """Yield photos newest-first. Stops early when it reaches a known photoId."""
        page = 0
        while (page + 1) * PAGE <= WINDOW:
            p = {"size": PAGE, "page": page, "includeWeatherData": "true"}
            if camera_id:
                p["cameraId"] = camera_id
            batch = self.get("photos", **p).get("photos", [])
            if not batch:
                return
            for ph in batch:
                if stop_at and ph["photoId"] in stop_at:
                    return
                yield ph
            page += 1
