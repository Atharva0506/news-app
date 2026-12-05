"""Startup validation of payment settings."""
import pytest
from solders.keypair import Keypair

from app.core.config import Settings

VALID_WALLET = str(Keypair().pubkey())


def make_settings(**overrides):
    base = dict(
        _env_file=None, SECRET_KEY="x", GOOGLE_API_KEY="x", APP_ENV="development",
        SOLANA_MODE="REAL", SOLANA_NETWORK="devnet", SOLANA_RPC_URL="https://api.devnet.solana.com",
        SOLANA_MERCHANT_WALLET=VALID_WALLET,
    )
    base.update(overrides)
    return Settings(**base)


def test_test_mode_refused_in_production():
    with pytest.raises(ValueError, match="refused when APP_ENV=production"):
        make_settings(APP_ENV="production", SOLANA_MODE="TEST")


def test_rpc_url_must_match_network():
    with pytest.raises(ValueError, match="SOLANA_RPC_URL"):
        make_settings(SOLANA_NETWORK="mainnet-beta", SOLANA_RPC_URL="https://api.devnet.solana.com")
    with pytest.raises(ValueError, match="SOLANA_RPC_URL"):
        make_settings(SOLANA_NETWORK="devnet", SOLANA_RPC_URL="https://mainnet.helius-rpc.com/?api-key=k")
    s = make_settings(SOLANA_NETWORK="mainnet-beta", SOLANA_RPC_URL="https://mainnet.helius-rpc.com/?api-key=k")
    assert s.SOLANA_NETWORK == "mainnet-beta"


def test_real_mode_needs_a_valid_merchant_wallet():
    with pytest.raises(ValueError, match="SOLANA_MERCHANT_WALLET"):
        make_settings(SOLANA_MERCHANT_WALLET=None)
    with pytest.raises(ValueError, match="not a valid Solana address"):
        make_settings(SOLANA_MERCHANT_WALLET="not-a-wallet")


def test_legacy_devnet_mode_means_real():
    assert make_settings(SOLANA_MODE="DEVNET").SOLANA_MODE == "REAL"


def test_unknown_network_rejected():
    with pytest.raises(ValueError, match="SOLANA_NETWORK"):
        make_settings(SOLANA_NETWORK="localnet")


def test_price_conversion_is_exact():
    assert make_settings(PRO_PLAN_PRICE_SOL=0.07).PLAN_PRICES_LAMPORTS["pro"] == 70_000_000
