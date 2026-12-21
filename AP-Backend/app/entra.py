from hmac import compare_digest
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import jwt
import msal

from .auth_settings import AuthSettings


class EntraProvider:
    def __init__(self, settings: AuthSettings) -> None:
        self.settings = settings
        self.authority = f"https://login.microsoftonline.com/{settings.tenant_id}"
        self.keys = jwt.PyJWKClient(f"{self.authority}/discovery/v2.0/keys", timeout=8)

    def client(self) -> msal.ConfidentialClientApplication:
        return msal.ConfidentialClientApplication(
            self.settings.client_id, authority=self.authority, client_credential=self.settings.client_secret,
            exclude_scopes=["offline_access"], timeout=8,
        )

    def start(self) -> dict:
        return self.client().initiate_auth_code_flow(
            [], redirect_uri=self.settings.redirect_uri, response_mode="query", prompt="select_account",
        )

    def finish(self, flow: dict, response: dict[str, str]) -> tuple[str, str]:
        # MSAL binds the returned code to the saved state, PKCE verifier and OIDC nonce.
        result = self.client().acquire_token_by_auth_code_flow(flow, response)
        token = result.get("id_token")
        if not isinstance(token, str) or not result.get("id_token_claims"):
            raise ValueError("Authentication did not return a validated identity")
        nonce = parse_qs(urlsplit(flow["auth_uri"]).query)["nonce"][0]
        return self.verify_identity(token, nonce)

    def verify_identity(self, token: str, nonce: str) -> tuple[str, str]:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
            raise ValueError("Unexpected ID token signing algorithm or key")
        issuer = f"{self.authority}/v2.0"
        published = self.keys.fetch_data()
        key = next((item for item in published["keys"] if item.get("kid") == header["kid"]), None)
        if key is None or key.get("issuer", issuer).replace("{tenantid}", self.settings.tenant_id) != issuer:
            raise ValueError("Unexpected signing key issuer")
        claims = jwt.decode(
            token, jwt.PyJWK.from_dict(key, algorithm="RS256"), algorithms=["RS256"], issuer=issuer,
            audience=self.settings.client_id, options={
                "require": ["iss", "aud", "exp", "iat", "nbf", "tid", "oid", "sub", "nonce"],
                "strict_aud": True,
            },
        )
        if claims["tid"] != self.settings.tenant_id or not isinstance(claims["nonce"], str) or not compare_digest(
            claims["nonce"].encode(), nonce.encode(),
        ):
            raise ValueError("Unexpected tenant or nonce")
        return claims["tid"], str(UUID(claims["oid"]))
