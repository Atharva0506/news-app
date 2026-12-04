"""
Solana payment verification.

A payment intent stores, server-side: the price in lamports, a one-off
reference public key (Solana Pay style) and its creation time. A transaction
is accepted only if it contains a System Program transfer that

- is signed by the claimed sender (`sender_address`),
- pays the merchant wallet at least the stored amount,
- includes the intent's reference key in the instruction's accounts,
- succeeded on chain, at `confirmed` commitment or better,
- landed after the intent was created,

and the RPC endpoint is on the configured network (genesis hash check).
Signature reuse across intents is prevented by the database (unique column).
"""
import asyncio
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from solana.rpc.async_api import AsyncClient
from solana.rpc.commitment import Confirmed
from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.signature import Signature

from app.core.config import settings

logger = logging.getLogger("app.core.solana")

SYSTEM_PROGRAM_ID = Pubkey.from_string("11111111111111111111111111111111")
_SYSTEM_TRANSFER = 2  # SystemInstruction::Transfer

# getGenesisHash of each cluster: proves which network an RPC URL serves.
GENESIS_HASHES = {
    "mainnet-beta": "5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d",
    "devnet": "EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG",
    "testnet": "4uhcVJyU9pJkvQyS88uRDiswHXSCkY3zQawwpjk2NsNY",
}


@dataclass
class VerificationResult:
    status: Literal["verified", "pending", "rejected"]
    reason: str  # internal code for logs; never shown verbatim to clients
    signature: Optional[str] = None


def check_transfer(
    message,
    *,
    tx_failed: bool,
    block_time: Optional[int],
    merchant: Pubkey,
    sender: Pubkey,
    reference: Pubkey,
    min_lamports: int,
    not_before: datetime,
) -> Optional[str]:
    """
    Validate a transaction message against a payment intent.
    Returns None if it is a valid payment, otherwise a rejection reason code.
    """
    if tx_failed:
        return "tx_failed_on_chain"
    if block_time is None:
        return "missing_block_time"
    landed = datetime.fromtimestamp(block_time, tz=timezone.utc)
    if landed < not_before:
        return "tx_older_than_intent"

    keys = list(message.account_keys)
    num_signers = message.header.num_required_signatures
    reason = "no_matching_transfer"

    for ix in message.instructions:
        if ix.program_id_index >= len(keys) or keys[ix.program_id_index] != SYSTEM_PROGRAM_ID:
            continue
        data = bytes(ix.data)
        if len(data) != 12 or int.from_bytes(data[:4], "little") != _SYSTEM_TRANSFER:
            continue
        indexes = list(ix.accounts)
        # Accounts loaded from lookup tables aren't in the static key list; a
        # wallet-built transfer never uses them, so treat them as no match.
        if len(indexes) < 2 or any(i >= len(keys) for i in indexes):
            continue
        source, destination = keys[indexes[0]], keys[indexes[1]]
        if destination != merchant:
            continue
        if source != sender:
            reason = "sender_mismatch"
            continue
        if indexes[0] >= num_signers:
            reason = "sender_not_signer"
            continue
        if reference not in [keys[i] for i in indexes[2:]]:
            reason = "reference_missing"
            continue
        if int.from_bytes(data[4:12], "little") < min_lamports:
            reason = "amount_too_low"
            continue
        return None
    return reason


class SolanaService:
    def __init__(self):
        self.mode = settings.SOLANA_MODE
        self.network = settings.SOLANA_NETWORK
        self.merchant_wallet = settings.SOLANA_MERCHANT_WALLET
        self.rpc_client = AsyncClient(settings.SOLANA_RPC_URL, commitment=Confirmed)
        self._network_verified = False

    # ── Intents ────────────────────────────────────────────────────────────

    def new_reference(self) -> str:
        if self.mode == "TEST":
            return f"TEST-{uuid.uuid4().hex}"
        # Only the public key is needed; the secret is discarded.
        return str(Keypair().pubkey())

    def pay_to_address(self) -> str:
        return "TEST_WALLET_ADDRESS" if self.mode == "TEST" else self.merchant_wallet

    # ── Verification ───────────────────────────────────────────────────────

    async def verify_payment(
        self,
        *,
        signature: Optional[str],
        sender_address: Optional[str],
        reference: str,
        amount_lamports: int,
        intent_created_at: datetime,
    ) -> VerificationResult:
        if self.mode == "TEST":
            # Simulated flow: the "signature" must be the reference issued for this intent.
            if signature and signature == reference:
                return VerificationResult("verified", "test_mode", signature)
            return VerificationResult("rejected", "test_signature_mismatch")

        try:
            sender = Pubkey.from_string(sender_address or "")
            ref_key = Pubkey.from_string(reference)
            merchant = Pubkey.from_string(self.merchant_wallet or "")
            sig = Signature.from_string(signature) if signature else None
        except ValueError:
            return VerificationResult("rejected", "malformed_input")

        if not await self._rpc_is_on_configured_network():
            return VerificationResult("pending", "network_unverified")

        not_before = intent_created_at - timedelta(seconds=settings.PAYMENT_BLOCK_TIME_TOLERANCE_SECONDS)
        deadline = time.monotonic() + settings.PAYMENT_VERIFY_WAIT_SECONDS

        while True:
            try:
                candidates = [sig] if sig else await self._signatures_for_reference(ref_key)
                for candidate in candidates:
                    tx = await self._fetch_transaction(candidate)
                    if tx is None:
                        continue
                    message, tx_failed, block_time = tx
                    reason = check_transfer(
                        message,
                        tx_failed=tx_failed,
                        block_time=block_time,
                        merchant=merchant,
                        sender=sender,
                        reference=ref_key,
                        min_lamports=amount_lamports,
                        not_before=not_before,
                    )
                    if reason is None:
                        return VerificationResult("verified", "ok", str(candidate))
                    if sig:
                        return VerificationResult("rejected", reason)
                    logger.info("Reference candidate %s rejected: %s", candidate, reason)
            except Exception as e:
                # RPC hiccups mean "not confirmed yet", never "rejected".
                logger.warning("Solana RPC error during verification: %s", type(e).__name__)

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return VerificationResult("pending", "not_confirmed_yet")
            await asyncio.sleep(min(1.0, remaining))

    async def _fetch_transaction(self, sig: Signature):
        resp = await self.rpc_client.get_transaction(
            sig, encoding="base64", commitment=Confirmed, max_supported_transaction_version=0
        )
        if resp.value is None:
            return None
        wrapped = resp.value.transaction
        meta = wrapped.meta
        tx_failed = meta is None or meta.err is not None
        return wrapped.transaction.message, tx_failed, resp.value.block_time

    async def _signatures_for_reference(self, ref_key: Pubkey) -> list[Signature]:
        resp = await self.rpc_client.get_signatures_for_address(ref_key, limit=10, commitment=Confirmed)
        return [s.signature for s in (resp.value or []) if s.err is None]

    async def _rpc_is_on_configured_network(self) -> bool:
        if self._network_verified:
            return True
        try:
            resp = await self.rpc_client.get_genesis_hash()
        except Exception as e:
            logger.warning("Could not read genesis hash from RPC: %s", type(e).__name__)
            return False
        if str(resp.value) != GENESIS_HASHES[self.network]:
            logger.error(
                "SOLANA_RPC_URL serves a different cluster than SOLANA_NETWORK=%s; payments are refused",
                self.network,
            )
            return False
        self._network_verified = True
        return True


solana_service = SolanaService()
