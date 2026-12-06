"""Load and sanity-check config.yaml.

The config is edited by hand by people who don't write Python, so a typo
there should produce a message they can act on, not a KeyError three
functions deep.
"""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml


class ConfigError(Exception):
    """Raised when config.yaml is missing, unreadable or has a bad value."""


@dataclass
class Rules:
    total_tolerance: Decimal
    vat_rates: list
    vat_rate_tolerance: Decimal
    allowed_currencies: list
    approval_threshold: Decimal
    po_overrun_tolerance_pct: Decimal
    max_invoice_age_days: int


@dataclass
class Config:
    invoices: Path
    suppliers: Path
    purchase_orders: Path
    history: Path
    output_dir: Path
    log_dir: Path
    rules: Rules
    results_prefix: str = "invoice_check"
    source: Path = field(default=None)


def _decimal(value, name):
    # str() first: Decimal(0.1) gives 0.1000000000000000055511151231257827...,
    # which would make the tolerance checks subtly wrong.
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ConfigError(f"'{name}' in config.yaml should be a number, got {value!r}")


def _require(section, key, section_name):
    if not isinstance(section, dict) or key not in section:
        raise ConfigError(f"config.yaml is missing '{section_name}.{key}'")
    return section[key]


def load_config(path="config.yaml"):
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"Config file not found: {path}")

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"config.yaml is not valid YAML: {exc}")

    # Paths in the config are relative to the config file, not to wherever
    # the user happened to open their terminal.
    base = path.resolve().parent
    paths = raw.get("paths", {})
    rules_raw = raw.get("rules", {})

    def p(key):
        return base / _require(paths, key, "paths")

    vat_rates = _require(rules_raw, "vat_rates", "rules")
    if not isinstance(vat_rates, list) or not vat_rates:
        raise ConfigError("'rules.vat_rates' should be a list like [0.20, 0.05, 0.0]")

    currencies = _require(rules_raw, "allowed_currencies", "rules")
    if not isinstance(currencies, list) or not currencies:
        raise ConfigError("'rules.allowed_currencies' should be a list like [GBP]")

    try:
        max_age = int(_require(rules_raw, "max_invoice_age_days", "rules"))
    except (TypeError, ValueError):
        raise ConfigError("'rules.max_invoice_age_days' should be a whole number of days")

    rules = Rules(
        total_tolerance=_decimal(_require(rules_raw, "total_tolerance", "rules"), "total_tolerance"),
        vat_rates=[_decimal(r, "vat_rates") for r in vat_rates],
        vat_rate_tolerance=_decimal(_require(rules_raw, "vat_rate_tolerance", "rules"), "vat_rate_tolerance"),
        allowed_currencies=[str(c).strip().upper() for c in currencies],
        approval_threshold=_decimal(_require(rules_raw, "approval_threshold", "rules"), "approval_threshold"),
        po_overrun_tolerance_pct=_decimal(
            _require(rules_raw, "po_overrun_tolerance_pct", "rules"), "po_overrun_tolerance_pct"
        ),
        max_invoice_age_days=max_age,
    )

    for name in ("total_tolerance", "vat_rate_tolerance", "approval_threshold", "po_overrun_tolerance_pct"):
        if getattr(rules, name) < 0:
            raise ConfigError(f"'rules.{name}' can't be negative")

    return Config(
        invoices=p("invoices"),
        suppliers=p("suppliers"),
        purchase_orders=p("purchase_orders"),
        history=p("history"),
        output_dir=p("output_dir"),
        log_dir=p("log_dir"),
        rules=rules,
        results_prefix=(raw.get("output") or {}).get("results_prefix", "invoice_check"),
        source=path.resolve(),
    )
