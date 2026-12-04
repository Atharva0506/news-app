"""
Payment security tests. Transactions are real signed Solana transactions built
with solders and served through a fake RPC client, so the same parsing path as
production runs, offline.
"""
import base64
import json
from datetime import datetime, timedelta, timezone

import pytest
from solders.hash import Hash
from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair
from solders.message import Message
from solders.pubkey import Pubkey
from solders.rpc.responses import GetGenesisHashResp, GetSignaturesForAddressResp, GetTransactionResp
from solders.system_program import TransferParams, transfer
from solders.transaction import Transaction

from app.core import solana as solana_module
from app.core.config import settings
from app.core.solana import GENESIS_HASHES, SYSTEM_PROGRAM_ID, check_transfer, solana_service
from app.models.payment import PaymentTransaction
from app.tests.conftest import API, register_and_login

PRICE = settings.PLAN_PRICES_LAMPORTS["pro"]
NOW = datetime.now(timezone.utc)


# ── Helpers ──────────────────────────────────────────────────────────────

def build_tx(payer: Keypair, to: Pubkey, lamports: int, reference: Pubkey | None) -> Transaction:
    ix = transfer(TransferParams(from_pubkey=payer.pubkey(), to_pubkey=to, lamports=lamports))
    if reference is not None:
        ix.accounts = ix.accounts + [AccountMeta(reference, is_signer=False, is_writable=False)]
    return Transaction([payer], Message.new_with_blockhash([ix], payer.pubkey(), Hash.default()), Hash.default())


def check(tx: Transaction, **overrides):
    payer_key = tx.message.account_keys[0]
    kwargs = dict(
        tx_failed=False,
        block_time=int(NOW.timestamp()),
        merchant=MERCHANT,
        sender=payer_key,
        reference=REFERENCE,
        min_lamports=PRICE,
        not_before=NOW - timedelta(minutes=1),
    )
    kwargs.update(overrides)
    return check_transfer(tx.message, **kwargs)


MERCHANT = Keypair().pubkey()
REFERENCE = Keypair().pubkey()


# ── check_transfer: the on-chain rules ───────────────────────────────────

def test_valid_transfer_is_accepted():
    assert check(build_tx(Keypair(), MERCHANT, PRICE, REFERENCE)) is None


def test_overpayment_is_accepted():
    assert check(build_tx(Keypair(), MERCHANT, PRICE + 1, REFERENCE)) is None


def test_underpayment_is_rejected():
    assert check(build_tx(Keypair(), MERCHANT, PRICE - 1, REFERENCE)) == "amount_too_low"


def test_tiny_payment_is_rejected():
    assert check(build_tx(Keypair(), MERCHANT, 1_000, REFERENCE)) == "amount_too_low"


def test_transfer_to_someone_else_is_rejected():
    assert check(build_tx(Keypair(), Keypair().pubkey(), PRICE, REFERENCE)) == "no_matching_transfer"


def test_transfer_without_reference_is_rejected():
    """An unrelated transfer to the merchant (old, or someone else's) can't be claimed."""
    assert check(build_tx(Keypair(), MERCHANT, PRICE, None)) == "reference_missing"


def test_other_intents_reference_is_rejected():
    assert check(build_tx(Keypair(), MERCHANT, PRICE, Keypair().pubkey())) == "reference_missing"


def test_sender_must_match_claimed_sender():
    tx = build_tx(Keypair(), MERCHANT, PRICE, REFERENCE)
    assert check(tx, sender=Keypair().pubkey()) == "sender_mismatch"


def test_source_must_be_a_signer():
    payer, source = Keypair(), Keypair().pubkey()
    data = (2).to_bytes(4, "little") + PRICE.to_bytes(8, "little")
    ix = Instruction(
        SYSTEM_PROGRAM_ID,
        data,
        [
            AccountMeta(source, is_signer=False, is_writable=True),
            AccountMeta(MERCHANT, is_signer=False, is_writable=True),
            AccountMeta(REFERENCE, is_signer=False, is_writable=False),
        ],
    )
    msg = Message.new_with_blockhash([ix], payer.pubkey(), Hash.default())
    assert check_transfer(
        msg, tx_failed=False, block_time=int(NOW.timestamp()), merchant=MERCHANT, sender=source,
        reference=REFERENCE, min_lamports=PRICE, not_before=NOW - timedelta(minutes=1),
    ) == "sender_not_signer"


def test_transaction_older_than_intent_is_rejected():
    tx = build_tx(Keypair(), MERCHANT, PRICE, REFERENCE)
    assert check(tx, block_time=int((NOW - timedelta(hours=1)).timestamp())) == "tx_older_than_intent"


def test_failed_transaction_is_rejected():
    assert check(build_tx(Keypair(), MERCHANT, PRICE, REFERENCE), tx_failed=True) == "tx_failed_on_chain"


# ── Fake RPC: exercises the real response parsing ────────────────────────

def rpc_tx_response(tx: Transaction, block_time: int, err=None) -> GetTransactionResp:
    body = {
        "jsonrpc": "2.0", "id": 1,
        "result": {
            "slot": 1, "blockTime": block_time, "version": "legacy",
            "transaction": [base64.b64encode(bytes(tx)).decode(), "base64"],
            "meta": {
                "err": err, "status": {"Ok": None} if err is None else {"Err": err}, "fee": 5000,
                "preBalances": [0, 0, 0, 0], "postBalances": [0, 0, 0, 0], "innerInstructions": [],
                "logMessages": [], "preTokenBalances": [], "postTokenBalances": [], "rewards": [],
                "loadedAddresses": {"writable": [], "readonly": []}, "computeUnitsConsumed": 150,
            },
        },
    }
    return GetTransactionResp.from_json(json.dumps(body))


class FakeRpc:
    def __init__(self, txs: dict, genesis: str = GENESIS_HASHES["devnet"]):
        self.txs = txs  # signature str -> GetTransactionResp
        self.genesis = genesis

    async def get_genesis_hash(self):
        return GetGenesisHashResp.from_json(json.dumps({"jsonrpc": "2.0", "id": 1, "result": self.genesis}))

    async def get_transaction(self, sig, **kwargs):
        resp = self.txs.get(str(sig))
        if resp is None:
            return GetTransactionResp.from_json(json.dumps({"jsonrpc": "2.0", "id": 1, "result": None}))
        return resp

    async def get_signatures_for_address(self, address, **kwargs):
        result = [
            {"signature": s, "slot": 1, "err": None, "memo": None, "blockTime": 1, "confirmationStatus": "confirmed"}
            for s in self.txs
        ]
        return GetSignaturesForAddressResp.from_json(json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}))


@pytest.fixture
def real_mode(monkeypatch):
    """Switch the service to REAL mode against a fake devnet RPC."""
    merchant = Keypair().pubkey()
    rpc = FakeRpc({})
    monkeypatch.setattr(solana_service, "mode", "REAL")
    monkeypatch.setattr(solana_service, "network", "devnet")
    monkeypatch.setattr(solana_service, "merchant_wallet", str(merchant))
    monkeypatch.setattr(solana_service, "rpc_client", rpc)
    monkeypatch.setattr(solana_service, "_network_verified", False)
    monkeypatch.setattr(settings, "PAYMENT_VERIFY_WAIT_SECONDS", 0.2)
    return merchant, rpc


# ── API: intents and verification ────────────────────────────────────────

async def test_price_comes_from_server_not_client(client):
    _, headers = await register_and_login(client)
    res = await client.post(f"{API}/payments/create", json={"plan": "pro", "amount": 0.000001}, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["amount_lamports"] == PRICE
    assert body["amount_sol"] == settings.PRO_PLAN_PRICE_SOL


async def test_unknown_plan_is_rejected(client):
    _, headers = await register_and_login(client)
    res = await client.post(f"{API}/payments/create", json={"plan": "enterprise"}, headers=headers)
    assert res.status_code == 422


async def test_test_mode_signature_must_match_the_intent(client):
    _, headers = await register_and_login(client)
    a = (await client.post(f"{API}/payments/create", json={"plan": "pro"}, headers=headers)).json()
    b = (await client.post(f"{API}/payments/create", json={"plan": "pro"}, headers=headers)).json()

    res = await client.post(f"{API}/payments/verify", json={"payment_id": a["payment_id"], "transaction_signature": "TEST-anything"}, headers=headers)
    assert res.status_code == 400
    res = await client.post(f"{API}/payments/verify", json={"payment_id": a["payment_id"], "transaction_signature": b["reference"]}, headers=headers)
    assert res.status_code == 400

    res = await client.post(f"{API}/payments/verify", json={"payment_id": a["payment_id"], "transaction_signature": a["reference"]}, headers=headers)
    assert res.status_code == 200
    assert res.json()["status"] == "completed"
    me = (await client.get(f"{API}/auth/me", headers=headers)).json()
    assert me["plan_type"] == "pro"


async def test_cannot_verify_another_users_intent(client):
    _, owner = await register_and_login(client)
    _, other = await register_and_login(client)
    intent = (await client.post(f"{API}/payments/create", json={"plan": "pro"}, headers=owner)).json()
    res = await client.post(
        f"{API}/payments/verify",
        json={"payment_id": intent["payment_id"], "transaction_signature": intent["reference"]},
        headers=other,
    )
    assert res.status_code == 404


async def test_real_mode_full_flow_and_replay(client, real_mode):
    merchant, rpc = real_mode
    _, headers = await register_and_login(client)
    intent = (await client.post(f"{API}/payments/create", json={"plan": "pro"}, headers=headers)).json()
    assert intent["address"] == str(merchant)

    payer = Keypair()
    tx = build_tx(payer, merchant, intent["amount_lamports"], Pubkey.from_string(intent["reference"]))
    sig = str(tx.signatures[0])
    body = {"payment_id": intent["payment_id"], "transaction_signature": sig, "sender_address": str(payer.pubkey())}

    # Not on chain yet: bounded wait, then 202 pending.
    res = await client.post(f"{API}/payments/verify", json=body, headers=headers)
    assert res.status_code == 202
    assert res.json()["status"] == "pending"

    rpc.txs[sig] = rpc_tx_response(tx, int(datetime.now(timezone.utc).timestamp()))
    res = await client.post(f"{API}/payments/verify", json=body, headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["transaction_signature"] == sig

    # The same signature can't pay for a second intent.
    _, other = await register_and_login(client)
    second = (await client.post(f"{API}/payments/create", json={"plan": "pro"}, headers=other)).json()
    res = await client.post(
        f"{API}/payments/verify",
        json={"payment_id": second["payment_id"], "transaction_signature": sig, "sender_address": str(payer.pubkey())},
        headers=other,
    )
    assert res.status_code == 409


async def test_real_mode_recovers_payment_by_reference_without_signature(client, real_mode):
    merchant, rpc = real_mode
    _, headers = await register_and_login(client)
    intent = (await client.post(f"{API}/payments/create", json={"plan": "pro"}, headers=headers)).json()
    payer = Keypair()
    tx = build_tx(payer, merchant, intent["amount_lamports"], Pubkey.from_string(intent["reference"]))
    rpc.txs[str(tx.signatures[0])] = rpc_tx_response(tx, int(datetime.now(timezone.utc).timestamp()))

    res = await client.post(
        f"{API}/payments/verify",
        json={"payment_id": intent["payment_id"], "sender_address": str(payer.pubkey())},
        headers=headers,
    )
    assert res.status_code == 200, res.text


async def test_real_mode_rejects_underpayment_and_failed_tx(client, real_mode):
    merchant, rpc = real_mode
    _, headers = await register_and_login(client)
    intent = (await client.post(f"{API}/payments/create", json={"plan": "pro"}, headers=headers)).json()
    ref = Pubkey.from_string(intent["reference"])
    now = int(datetime.now(timezone.utc).timestamp())
    payer = Keypair()

    cheap = build_tx(payer, merchant, 1_000, ref)
    rpc.txs[str(cheap.signatures[0])] = rpc_tx_response(cheap, now)
    failed = build_tx(payer, merchant, intent["amount_lamports"], ref)
    rpc.txs[str(failed.signatures[0])] = rpc_tx_response(failed, now, err={"InstructionError": [0, {"Custom": 1}]})

    for tx in (cheap, failed):
        res = await client.post(
            f"{API}/payments/verify",
            json={"payment_id": intent["payment_id"], "transaction_signature": str(tx.signatures[0]), "sender_address": str(payer.pubkey())},
            headers=headers,
        )
        assert res.status_code == 400
        assert "Error" not in res.text and "Traceback" not in res.text


async def test_rpc_on_wrong_network_never_verifies(client, real_mode):
    merchant, rpc = real_mode
    rpc.genesis = GENESIS_HASHES["mainnet-beta"]  # configured devnet, RPC serves mainnet
    _, headers = await register_and_login(client)
    intent = (await client.post(f"{API}/payments/create", json={"plan": "pro"}, headers=headers)).json()
    payer = Keypair()
    tx = build_tx(payer, merchant, intent["amount_lamports"], Pubkey.from_string(intent["reference"]))
    rpc.txs[str(tx.signatures[0])] = rpc_tx_response(tx, int(datetime.now(timezone.utc).timestamp()))
    res = await client.post(
        f"{API}/payments/verify",
        json={"payment_id": intent["payment_id"], "transaction_signature": str(tx.signatures[0]), "sender_address": str(payer.pubkey())},
        headers=headers,
    )
    assert res.status_code == 202


async def test_legacy_intent_without_reference_is_refused(client, db):
    email, headers = await register_and_login(client)
    from sqlalchemy import select
    from app.models.user import User

    user = (await db.execute(select(User).where(User.email == email))).scalars().first()
    legacy = PaymentTransaction(user_id=user.id, amount=0.000001, plan="pro")
    db.add(legacy)
    await db.commit()
    res = await client.post(
        f"{API}/payments/verify",
        json={"payment_id": str(legacy.id), "transaction_signature": "x", "amount": 0.000001},
        headers=headers,
    )
    assert res.status_code == 409
