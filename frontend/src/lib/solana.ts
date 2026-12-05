/**
 * Solana network configuration for the browser.
 *
 * The network comes from VITE_SOLANA_NETWORK and must match the backend's
 * SOLANA_NETWORK (served by /payments/config). VITE_SOLANA_RPC_URL is bundled
 * into public JavaScript: use a separate, domain-restricted provider key here,
 * never the backend's RPC key.
 */
export type SolanaNetwork = "devnet" | "testnet" | "mainnet-beta";

const NETWORKS: readonly SolanaNetwork[] = ["devnet", "testnet", "mainnet-beta"];

const PUBLIC_RPC: Record<SolanaNetwork, string> = {
  devnet: "https://api.devnet.solana.com",
  testnet: "https://api.testnet.solana.com",
  "mainnet-beta": "https://api.mainnet-beta.solana.com",
};

/** Normalise a network name; unknown or missing values fall back to devnet. */
export function parseNetwork(value: string | null | undefined): SolanaNetwork {
  const v = (value || "").trim().toLowerCase();
  if (v === "mainnet") return "mainnet-beta";
  return (NETWORKS as readonly string[]).includes(v) ? (v as SolanaNetwork) : "devnet";
}

export const CLIENT_NETWORK: SolanaNetwork = parseNetwork(import.meta.env.VITE_SOLANA_NETWORK);

export function rpcEndpoint(network: SolanaNetwork = CLIENT_NETWORK, override = import.meta.env.VITE_SOLANA_RPC_URL): string {
  return override || PUBLIC_RPC[network];
}

export function isMainnet(network: string | null | undefined): boolean {
  return parseNetwork(network) === "mainnet-beta";
}

export function networkLabel(network: string | null | undefined): string {
  const n = parseNetwork(network);
  return n === "mainnet-beta" ? "Mainnet" : n === "testnet" ? "Testnet" : "Devnet";
}

/** Explorer link for a signature; null when there is nothing to link to. */
export function explorerTxUrl(signature: string | null | undefined, network: string | null | undefined): string | null {
  if (!signature || signature.startsWith("TEST-")) return null;
  const n = parseNetwork(network);
  const cluster = n === "mainnet-beta" ? "" : `?cluster=${n}`;
  return `https://explorer.solana.com/tx/${encodeURIComponent(signature)}${cluster}`;
}
