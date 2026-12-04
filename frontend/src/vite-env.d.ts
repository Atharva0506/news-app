/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  /** devnet | testnet | mainnet-beta; must match the backend's SOLANA_NETWORK. */
  readonly VITE_SOLANA_NETWORK?: string;
  /** Browser RPC endpoint. Public: use a domain-restricted key. */
  readonly VITE_SOLANA_RPC_URL?: string;
  readonly VITE_ENABLE_EMAIL_VERIFICATION?: string;
  readonly VITE_ENABLE_FORGOT_PASSWORD?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
