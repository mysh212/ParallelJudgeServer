import base64
import hashlib
import logging
import re
import secrets
import time
from urllib.parse import urlencode, urlsplit

import requests
from django.db import IntegrityError, transaction

from options.options import SysOptions
from utils.cache import cache
from .models import User, UserProfile

logger = logging.getLogger(__name__)

OIDC_SESSION_KEY = "oidc_auth"
STATE_TTL = 600
HTTP_TIMEOUT = 10
DISCOVERY_CACHE_TTL = 300
ID_TOKEN_LEEWAY = 30
ALLOWED_ID_TOKEN_ALGORITHMS = (
    "RS256", "RS384", "RS512", "PS256", "PS384", "PS512",
    "ES256", "ES384", "ES512", "EdDSA",
)

DEFAULT_CONFIG = {
    "enabled": False,
    "client_id": "",
    "client_secret": "",
    "issuer": "",
    "authorization_endpoint": "",
    "token_endpoint": "",
    "userinfo_endpoint": "",
    "jwks_uri": "",
    "scope": "openid profile email",
    "subject_claim": "sub",
    "username_claim": "preferred_username",
    "email_claim": "email",
    "unknown_user_action": "reject",
}

ENDPOINT_KEYS = ("authorization_endpoint", "token_endpoint", "userinfo_endpoint", "jwks_uri")


class OIDCError(Exception):
    pass


def get_config():
    stored = SysOptions.oidc_config
    if not isinstance(stored, dict):
        return dict(DEFAULT_CONFIG)
    config = dict(DEFAULT_CONFIG)
    for key, default in DEFAULT_CONFIG.items():
        value = stored.get(key)
        if value is not None:
            config[key] = value
    return config


def is_enabled():
    config = get_config()
    return bool(config["enabled"] and config["client_id"] and config["client_secret"])


def _validate_url(url, name):
    parsed = urlsplit(url)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise OIDCError(f"Invalid {name}")
    if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise OIDCError(f"{name} must use HTTPS")
    return url


def discover(issuer):
    _validate_url(issuer, "issuer")
    url = issuer.rstrip("/") + "/.well-known/openid-configuration"
    try:
        resp = requests.get(url, timeout=HTTP_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError):
        logger.warning("OIDC discovery failed for %s", issuer, exc_info=True)
        raise OIDCError("Failed to discover OIDC configuration")
    if not isinstance(data, dict):
        raise OIDCError("Invalid OIDC discovery document")
    return data


def get_endpoints(config):
    endpoints = {key: (config.get(key) or "") for key in ENDPOINT_KEYS}
    issuer = (config.get("issuer") or "").strip()
    if issuer and not all(endpoints.values()):
        cache_key = "oidc_discovery:" + hashlib.sha256(issuer.encode("utf-8")).hexdigest()
        document = cache.get(cache_key)
        if document is None:
            document = discover(issuer)
            cache.set(cache_key, document, DISCOVERY_CACHE_TTL)
        for key in ENDPOINT_KEYS:
            if not endpoints[key]:
                endpoints[key] = document.get(key) or ""
    for key in ENDPOINT_KEYS:
        if endpoints[key]:
            _validate_url(endpoints[key], key)
    return endpoints


def get_redirect_uri():
    return f"{SysOptions.website_base_url.rstrip('/')}/api/oidc/callback/"


def _b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def build_authorization_url(request, config, link_user_id=None):
    endpoints = get_endpoints(config)
    if not endpoints["authorization_endpoint"]:
        raise OIDCError("OIDC authorization endpoint is not configured")

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    request.session[OIDC_SESSION_KEY] = {
        "state": state,
        "nonce": nonce,
        "verifier": verifier,
        "created_at": time.time(),
        "link_user_id": link_user_id,
        # Keep the claim and policy settings stable for the whole login flow
        "config": {key: config.get(key, "") for key in
                   ("issuer", "subject_claim", "username_claim", "email_claim", "unknown_user_action")},
    }
    params = {
        "response_type": "code",
        "client_id": config["client_id"],
        "redirect_uri": get_redirect_uri(),
        "scope": config["scope"] or "openid profile email",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    separator = "&" if "?" in endpoints["authorization_endpoint"] else "?"
    return endpoints["authorization_endpoint"] + separator + urlencode(params)


def exchange_code(config, code, verifier, endpoints):
    try:
        resp = requests.post(endpoints["token_endpoint"], data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": get_redirect_uri(),
            "client_id": config["client_id"],
            "client_secret": config["client_secret"],
            "code_verifier": verifier,
        }, headers={"Accept": "application/json"}, timeout=HTTP_TIMEOUT)
        resp.raise_for_status()
        token_data = resp.json()
    except (requests.RequestException, ValueError):
        logger.warning("OIDC token exchange failed", exc_info=True)
        raise OIDCError("Failed to exchange authorization code")
    if not isinstance(token_data, dict) or not token_data.get("access_token"):
        raise OIDCError("OIDC provider did not return an access token")
    return token_data


def _get_signing_key(jwks_uri, kid):
    from jwt import PyJWKSet
    try:
        resp = requests.get(jwks_uri, headers={
            "Accept": "application/json",
            "User-Agent": "OnlineJudge-OIDC/1.0",
        }, timeout=HTTP_TIMEOUT)
        resp.raise_for_status()
        jwk_set = PyJWKSet.from_dict(resp.json())
    except Exception as e:
        logger.warning("OIDC JWKS fetch failed from %s: %s", jwks_uri, e)
        raise OIDCError("Failed to fetch OIDC JWKS")
    keys = [k for k in jwk_set.keys
            if getattr(k, "key_type", None) in ("RSA", "EC", "OKP")
            and k.public_key_use in ("sig", None)]
    if kid:
        matches = [k for k in keys if k.key_id == kid]
        if not matches:
            raise OIDCError("No matching OIDC signing key")
        return matches[0].key
    if len(keys) == 1:
        return keys[0].key
    raise OIDCError("Ambiguous OIDC signing key")


def _verify_id_token(id_token, config, endpoints, nonce, issuer):
    try:
        import jwt
    except ImportError:
        raise OIDCError("PyJWT[crypto] is required to verify OIDC ID tokens")

    jwks_uri = endpoints.get("jwks_uri")
    if not jwks_uri or not issuer:
        raise OIDCError("OIDC issuer and jwks_uri are required to verify ID tokens")
    try:
        header = jwt.get_unverified_header(id_token)
        if header.get("alg") not in ALLOWED_ID_TOKEN_ALGORITHMS:
            raise OIDCError("Unsupported OIDC ID token signing algorithm")
        unverified = jwt.decode(id_token, options={"verify_signature": False})
        token_issuer = str(unverified.get("iss") or "")
        # Providers such as Authentik publish an issuer ending in '/', while admins often enter the
        # same URL without it. Only tolerate trailing-slash differences; any other issuer is rejected.
        if not token_issuer or token_issuer.rstrip("/") != issuer.rstrip("/"):
            raise OIDCError("OIDC ID token issuer mismatch")
        audience = config["client_id"]
        token_aud = unverified.get("aud")
        audiences = token_aud if isinstance(token_aud, list) else [token_aud]
        if audience not in audiences:
            raise OIDCError("OIDC ID token audience mismatch")
        if len(audiences) > 1 and unverified.get("azp") != audience:
            raise OIDCError("OIDC ID token authorized party mismatch")
        signing_key = _get_signing_key(jwks_uri, header.get("kid"))
        claims = jwt.decode(id_token, signing_key, algorithms=ALLOWED_ID_TOKEN_ALGORITHMS,
                            audience=audience, issuer=token_issuer, leeway=ID_TOKEN_LEEWAY,
                            options={"require": ["exp", "iss", "aud", "sub"]})
    except OIDCError:
        raise
    except Exception:
        logger.warning("OIDC ID token verification failed", exc_info=True)
        raise OIDCError("Invalid OIDC ID token")
    if nonce and claims.get("nonce") != nonce:
        raise OIDCError("Invalid OIDC nonce")
    return claims


def fetch_claims(config, token_data, endpoints, nonce, issuer):
    claims = {}
    if endpoints["userinfo_endpoint"]:
        try:
            resp = requests.get(endpoints["userinfo_endpoint"],
                                headers={"Authorization": "Bearer " + token_data["access_token"],
                                         "Accept": "application/json"}, timeout=HTTP_TIMEOUT)
            resp.raise_for_status()
            info = resp.json()
        except (requests.RequestException, ValueError):
            logger.warning("OIDC userinfo request failed", exc_info=True)
            raise OIDCError("Failed to fetch OIDC user info")
        if not isinstance(info, dict):
            raise OIDCError("Invalid OIDC user info response")
        claims.update(info)
    if token_data.get("id_token"):
        # Verified ID token claims must take precedence over userinfo, especially for sub/email_verified.
        id_claims = _verify_id_token(token_data["id_token"], config, endpoints, nonce, issuer)
        if claims.get("sub") and str(claims["sub"]) != str(id_claims["sub"]):
            raise OIDCError("OIDC subject mismatch between ID token and user info")
        claims.update(id_claims)
    subject = str(claims.get(config["subject_claim"] or "sub") or "")
    if not subject or len(subject) > 512:
        raise OIDCError("OIDC provider did not return a valid subject identifier")
    return claims


def _sanitize_username(value):
    username = re.sub(r"[^a-zA-Z0-9_.-]", "_", str(value).strip().lower())
    return username[:32].strip("._-")


def _email_verified(claims):
    value = claims.get("email_verified")
    return value is True or (isinstance(value, str) and value.lower() == "true")


def get_subject(config, claims):
    subject_claim = config.get("subject_claim") or "sub"
    return str(claims.get(subject_claim) or "")


def link_user(config, claims, user_id):
    subject = get_subject(config, claims)
    owner = User.objects.filter(oidc_sub=subject).first()
    if owner is not None and owner.id != user_id:
        raise OIDCError("This SSO account is already linked to another user")
    try:
        with transaction.atomic():
            user = User.objects.select_for_update().get(id=user_id)
            # Re-check inside the transaction so two users cannot link the same subject.
            owner = User.objects.filter(oidc_sub=subject).exclude(id=user_id).first()
            if owner is not None:
                raise OIDCError("This SSO account is already linked to another user")
            user.oidc_sub = subject
            user.save(update_fields=["oidc_sub"])
            return user
    except User.DoesNotExist:
        raise OIDCError("User does not exist")


def _find_or_create_user(config, claims):
    username_claim = config.get("username_claim") or "preferred_username"
    email_claim = config.get("email_claim") or "email"
    subject = get_subject(config, claims)
    claim_username = claims.get(username_claim)
    claim_email = claims.get(email_claim)

    # The IdP subject is the only stable identity. Never authenticate by an unverified username claim,
    # otherwise a user with a chosen preferred_username could take over an existing OJ account.
    user = User.objects.filter(oidc_sub=subject).first()
    if user is not None:
        return user

    if claim_email and _email_verified(claims):
        # Link an existing account only through a provider-verified email, and only if it is not
        # already bound to another OIDC identity.
        candidate = User.objects.filter(email__iexact=str(claim_email), oidc_sub__isnull=True).first()
        if candidate is not None:
            candidate.oidc_sub = subject
            candidate.save(update_fields=["oidc_sub"])
            return candidate

    if config.get("unknown_user_action") != "auto_create":
        raise OIDCError("Account does not exist; please contact an administrator")

    base_username = _sanitize_username(claim_username or subject)
    if not base_username:
        raise OIDCError("OIDC provider did not return a usable username")

    for attempt in range(5):
        username = base_username
        suffix = 1
        while User.objects.filter(username__iexact=username).exists():
            suffix += 1
            tail = f"_{suffix}"
            username = base_username[:32 - len(tail)] + tail
        email = None
        if claim_email and "@" in str(claim_email) and not User.objects.filter(email__iexact=str(claim_email)).exists():
            email = str(claim_email).lower()
        try:
            with transaction.atomic():
                user = User.objects.create(username=username, email=email, oidc_sub=subject)
                user.set_unusable_password()
                user.save(update_fields=["password"])
                UserProfile.objects.create(user=user)
            return user
        except IntegrityError:
            logger.warning("OIDC user creation collided, retrying", exc_info=True)
    raise OIDCError("Could not create an account, please try again")


def _complete_auth(code, auth):
    config = get_config()
    snapshot = auth.get("config") or {}
    if snapshot and snapshot.get("issuer", "") != (config.get("issuer") or "").strip():
        raise OIDCError("OIDC configuration changed during login")
    endpoints = get_endpoints(config)
    if not endpoints["token_endpoint"]:
        raise OIDCError("OIDC token endpoint is not configured")
    token_data = exchange_code(config, code, auth["verifier"], endpoints)
    claims = fetch_claims(config, token_data, endpoints, auth["nonce"], snapshot.get("issuer", ""))
    return snapshot or config, claims


def complete_login(request, code, auth):
    config, claims = _complete_auth(code, auth)
    return _find_or_create_user(config, claims)


def complete_link(request, code, auth):
    config, claims = _complete_auth(code, auth)
    return link_user(config, claims, auth["link_user_id"])
