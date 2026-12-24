"""Concrete offline platform packages; no implied account access or network transport."""

from datetime import datetime
from decimal import Decimal
from typing import Protocol
from urllib.parse import urlsplit

from app.capabilities import load_config
from app.errors import DomainError


class PlatformAdapter(Protocol):
    version: str

    def prepare(self, facts: dict, pricing: dict) -> dict: ...

    def accepts_receipt_url(self, url: str) -> bool: ...


def public_url_on(url, domains):
    try:
        parsed = urlsplit(url)
        if parsed.port not in {None, 443}:
            return False
    except ValueError:
        return False
    host = parsed.hostname or ""
    return (
        parsed.scheme == "https"
        and not parsed.username
        and not parsed.password
        and any(host == domain or host.endswith("." + domain) for domain in domains)
    )


def description(facts):
    files = ", ".join(item["name"] for item in facts["files"])
    return (
        facts["use_case"]
        + "\n\nDigital download. No physical item is supplied."
        + "\nIncluded files: "
        + files
        + "\n\n"
        + facts["license_text"]
        + "\n\nAI disclosure: "
        + facts["ai_disclosure"]
    )


class EtsyAdapter:
    version = "etsy-manual-v1"

    def prepare(self, facts, pricing):
        spec = load_config("commerce_platforms.json")["platforms"]["etsy"]
        limits = spec["limits"]
        blockers = ["shop_taxonomy_images_and_seller_fields_require_manual_review"]
        if len(facts["files"]) > limits["files"]:
            blockers.append("too_many_delivery_files")
        if any(item["size_bytes"] > limits["file_bytes"] for item in facts["files"]):
            blockers.append("delivery_file_exceeds_platform_limit")
        return {
            "version": self.version,
            "format": "manual_form_fields_not_api_request",
            "fields": {
                "title": facts["title"],
                "description": description(facts),
                "type": "download",
                "price": pricing["selected_price"],
                "currency": pricing["currency"],
                "tags": facts["keywords"],
                "taxonomy_id": None,
            },
            "blockers": blockers,
            "automatic_publication": False,
        }

    def accepts_receipt_url(self, url):
        return public_url_on(url, {"etsy.com"})


class GumroadAdapter:
    version = "gumroad-manual-v1"

    def prepare(self, facts, pricing):
        price = pricing["selected_price"]
        return {
            "version": self.version,
            "format": "manual_product_draft_not_api_request",
            "fields": {
                "name": facts["title"],
                "description": description(facts),
                "price_minor_units": int(Decimal(price) * 100) if price else None,
                "currency": pricing["currency"],
                "tags": facts["keywords"],
            },
            "blockers": ["account_channel_processor_and_delivery_settings_require_review"],
            "automatic_publication": False,
        }

    def accepts_receipt_url(self, url):
        return public_url_on(url, {"gumroad.com"})


class PayhipAdapter:
    version = "payhip-manual-v1"

    def prepare(self, facts, pricing):
        return {
            "version": self.version,
            "format": "manual_digital_product_form_not_api_request",
            "fields": {
                "title": facts["title"],
                "description": description(facts),
                "price": pricing["selected_price"],
                "currency": pricing["currency"],
                "product_type": "digital_product",
            },
            "blockers": ["account_processor_and_file_type_limits_require_manual_review"],
            "automatic_publication": False,
        }

    def accepts_receipt_url(self, url):
        return public_url_on(url, {"payhip.com"})


ADAPTERS: dict[str, PlatformAdapter] = {
    "etsy": EtsyAdapter(),
    "gumroad": GumroadAdapter(),
    "payhip": PayhipAdapter(),
}


def get_adapter(platform):
    if platform not in ADAPTERS:
        raise DomainError("commerce_adapter_unavailable", 422)
    return ADAPTERS[platform]


def catalog(now):
    config = load_config("commerce_platforms.json")
    fresh = datetime.fromisoformat(config["valid_until"]) > now
    return {
        "version": config["version"],
        "checked_on": config["checked_on"],
        "valid_until": config["valid_until"],
        "policy_reference_current": fresh,
        "platforms": [
            {
                "id": key,
                **spec,
                "draft_adapter_available": key in ADAPTERS,
                "connected": False,
                "automatic_publication": False,
                "publication_transport": "not_implemented",
                "sales_transport": "not_implemented",
                "account_authorization": "not_configured_not_probed",
                "sales_collection": "owner_attested_import_only",
            }
            for key, spec in config["platforms"].items()
        ],
        "authority": "Planning metadata only; no OAuth grants, remote writes or spending",
    }
