"""Server-owned provider profiles. Public metadata never includes credentials."""

import ipaddress
import json
import os
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import httpx

from app.usage import call_context, reserve, settle


class ProviderError(Exception):
    code = "provider_error"


class ProviderConfigurationError(ProviderError):
    code = "provider_configuration"


class ProviderAuthenticationError(ProviderError):
    code = "provider_authentication"


class ProviderResponseError(ProviderError):
    code = "provider_response"


class TransientProviderError(ConnectionError):
    code = "provider_transient"


@dataclass(frozen=True)
class Profile:
    name: str
    url: str
    model: str
    thinking: str = ""
    input_price: str = ""
    output_price: str = ""

    def snapshot(self):
        return asdict(self)


PREFIXES = {
    "default": "MODEL",
    "deepseek": "DEEPSEEK",
    "qwen": "QWEN",
    "chatglm": "CHATGLM",
    "custom": "CUSTOM",
}


def key_for(name):
    prefix = PREFIXES.get(name)
    if not prefix:
        raise ProviderConfigurationError("Unknown provider")
    return os.getenv("MODEL_KEY" if name == "default" else prefix + "_API_KEY", "").strip()


def validate(profile, require_key=True):
    parsed = urlsplit(profile.url)
    host = parsed.hostname or ""
    if (
        parsed.scheme != "https"
        or not host
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ProviderConfigurationError("Provider URL must be a clean HTTPS endpoint")
    if parsed.port not in (None, 443) or host in {"localhost", "metadata.google.internal"}:
        raise ProviderConfigurationError("Unsafe provider endpoint")
    try:
        if not ipaddress.ip_address(host).is_global:
            raise ProviderConfigurationError("Private provider endpoint refused")
    except ValueError:
        pass
    allowed = {v.strip() for v in os.getenv("MODEL_ALLOWED_HOSTS", "").split(",") if v.strip()}
    if os.getenv("APP_ENV") == "production" and host not in allowed:
        raise ProviderConfigurationError("Provider host must be explicitly allowed in production")
    if not profile.model or profile.thinking not in {"", "enabled", "disabled"}:
        raise ProviderConfigurationError("Invalid model configuration")
    for price in (profile.input_price, profile.output_price):
        if price:
            try:
                value = Decimal(price)
                if not value.is_finite() or value < 0:
                    raise InvalidOperation()
            except InvalidOperation:
                raise ProviderConfigurationError("Invalid USD per-million-token price") from None
    if require_key and not key_for(profile.name):
        raise ProviderConfigurationError("Provider credential missing")
    return profile


def profile_for(name):
    prefix = PREFIXES.get(name)
    if not prefix:
        raise ProviderConfigurationError("Unknown provider")
    legacy = name == "default"
    return validate(
        Profile(
            name=name,
            url=os.getenv("MODEL_URL" if legacy else prefix + "_MODEL_URL", ""),
            model=os.getenv("MODEL_NAME" if legacy else prefix + "_MODEL_NAME", ""),
            thinking=os.getenv("MODEL_THINKING" if legacy else prefix + "_MODEL_THINKING", ""),
            input_price=os.getenv(prefix + "_INPUT_USD_PER_MILLION", ""),
            output_price=os.getenv(prefix + "_OUTPUT_USD_PER_MILLION", ""),
        )
    )


def routing_snapshot(override=None):
    default = override or os.getenv("MODEL_PROVIDER", "default")
    return {
        stage: profile_for(
            default if override else (os.getenv(stage.upper() + "_PROVIDER") or default)
        ).snapshot()
        for stage in ("planner", "retrieve", "writer", "reviewer")
    }


def public_profiles():
    result = []
    for name in PREFIXES:
        try:
            profile = profile_for(name)
            result.append(
                {
                    "name": name,
                    "model": profile.model,
                    "configured": True,
                    "pricing_configured": bool(profile.input_price and profile.output_price),
                }
            )
        except ProviderConfigurationError:
            result.append({"name": name, "configured": False, "pricing_configured": False})
    return result


def completion(payload):
    context = call_context.get()
    stage = context.get("stage", "planner")
    snapshot = context.get("routing", {}).get(context.get("routing_stage", stage))
    profile = (
        validate(Profile(**snapshot)) if snapshot else profile_for(os.getenv("MODEL_PROVIDER", "default"))
    )
    # Non-thinking is required for forced named tool calls on DeepSeek/Qwen/GLM.
    body = {**payload, "model": profile.model}
    if profile.thinking:
        if profile.name == "qwen" or "dashscope" in profile.url:
            body["enable_thinking"] = profile.thinking == "enabled"
        else:
            body["thinking"] = {"type": profile.thinking}
    reservation = reserve(context, profile, body)
    try:
        with httpx.Client(
            timeout=httpx.Timeout(60, connect=10), follow_redirects=False, trust_env=False
        ) as client:
            response = client.post(
                profile.url, headers={"Authorization": "Bearer " + key_for(profile.name)}, json=body
            )
        if response.status_code in {401, 403}:
            settle(reservation, status="failed", error="provider_authentication")
            raise ProviderAuthenticationError("Provider authentication failed")
        if response.status_code == 429 or response.status_code >= 500:
            settle(reservation, status="uncertain", error="provider_transient")
            raise TransientProviderError("Provider temporarily unavailable")
        if response.status_code >= 300:
            settle(reservation, status="failed", error="provider_configuration")
            raise ProviderConfigurationError("Provider rejected request parameters")
        if len(response.content) > 2_000_000:
            settle(reservation, status="uncertain", error="response_too_large")
            raise ProviderResponseError("Provider response too large")
        data = response.json()
        usage = data.get("usage", {})
        settle(reservation, status="succeeded", usage=usage)
        if not data.get("choices") or data["choices"][0].get("finish_reason") == "length":
            raise ProviderResponseError("Provider output is missing or truncated")
        return data
    except (httpx.TimeoutException, httpx.TransportError):
        settle(reservation, status="uncertain", error="transport_timeout")
        raise TransientProviderError("Provider transport failed") from None
    except (json.JSONDecodeError, KeyError, TypeError):
        settle(reservation, status="uncertain", error="invalid_json")
        raise ProviderResponseError("Invalid provider response") from None
