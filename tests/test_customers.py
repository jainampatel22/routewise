"""Everything customer-specific lives in config. A second customer runs with no code change."""
import asyncio
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from routewise.config import Config, load_config
from routewise.gateway import Gateway, GatewayError

CUSTOMERS = Path(__file__).resolve().parents[1] / "config" / "customers"


def run(coro):
    return asyncio.run(coro)


def test_both_customer_configs_validate():
    names = {load_config(p).customer for p in CUSTOMERS.glob("*.yaml")}
    assert names == {"Tijori Pay (fictional)", "Ankur Credit (fictional)"}


def test_second_customer_runs_its_own_routes_and_rules():
    gw = Gateway(load_config(CUSTOMERS / "ankur-credit.yaml"), db_path=":memory:")
    msgs = [{"role": "user", "content": "A recovery agent is calling my family, I will send a legal notice"}]
    r = run(gw.handle({"model": "routewise/borrower-reply", "messages": msgs}, "rw-ankur-ops"))
    rw = r.body["routewise"]
    assert rw["route"] == "borrower-reply" and rw["tier"] == "strong" and rw["decision"]["reason"] == "predicted_hard"
    with pytest.raises(GatewayError) as err:  # Tijori's routes do not exist here
        run(gw.handle({"model": "routewise/reply", "messages": msgs}, "rw-ankur-ops"))
    assert err.value.code == "unknown_route"
    with pytest.raises(GatewayError):  # and Tijori's keys are not valid here
        run(gw.handle({"model": "routewise/borrower-reply", "messages": msgs}, "rw-demo-console"))


def test_second_customer_internal_terms_are_enforced(monkeypatch):
    from routewise.providers import mock

    monkeypatch.setattr(mock, "rule_answer", lambda m: "Our settlement floor for you is 60 percent.")
    gw = Gateway(load_config(CUSTOMERS / "ankur-credit.yaml"), db_path=":memory:")
    r = run(gw.handle({"model": "routewise/borrower-reply", "messages": [{"role": "user", "content": "settle?"}]},
                      "rw-ankur-ops"))
    assert r.body["routewise"]["status"] == "needs_review"
    assert "internal term: settlement floor" in r.body["routewise"]["failures"]


@pytest.mark.parametrize("mutate,message", [
    (lambda c: c["tiers"]["cheap"].update(demo=[]), "needs at least one demo model"),
    (lambda c: c["tiers"]["cheap"].update(live=["nope"]), "unknown model nope"),
    (lambda c: c["routes"].pop("default"), "default"),
    (lambda c: c["routes"]["reply"]["router"]["signals"].append({"type": "vibes", "weight": 1}), "signals"),
])
def test_bad_config_is_refused_at_startup(mutate, message):
    raw = yaml.safe_load((CUSTOMERS / "tijori-pay.yaml").read_text())
    mutate(raw)
    with pytest.raises(ValidationError) as err:
        Config.model_validate(raw)
    assert message in str(err.value)
