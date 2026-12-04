import { describe, it, expect } from "vitest";
import { explorerTxUrl, isMainnet, networkLabel, parseNetwork, rpcEndpoint } from "@/lib/solana";

describe("Solana network helpers", () => {
  it("normalises network names", () => {
    expect(parseNetwork("mainnet-beta")).toBe("mainnet-beta");
    expect(parseNetwork("mainnet")).toBe("mainnet-beta");
    expect(parseNetwork("DEVNET")).toBe("devnet");
    expect(parseNetwork(undefined)).toBe("devnet");
    expect(parseNetwork("localnet")).toBe("devnet");
  });

  it("labels mainnet-beta as Mainnet (backend sends mainnet-beta, not mainnet)", () => {
    expect(networkLabel("mainnet-beta")).toBe("Mainnet");
    expect(isMainnet("mainnet-beta")).toBe(true);
    expect(networkLabel("devnet")).toBe("Devnet");
  });

  it("links mainnet signatures without a cluster parameter", () => {
    expect(explorerTxUrl("abc", "mainnet-beta")).toBe("https://explorer.solana.com/tx/abc");
    expect(explorerTxUrl("abc", "devnet")).toBe("https://explorer.solana.com/tx/abc?cluster=devnet");
  });

  it("treats legacy transactions without a network as devnet", () => {
    expect(explorerTxUrl("abc", null)).toBe("https://explorer.solana.com/tx/abc?cluster=devnet");
  });

  it("has no link for missing or simulated signatures", () => {
    expect(explorerTxUrl(null, "devnet")).toBeNull();
    expect(explorerTxUrl("TEST-123", "devnet")).toBeNull();
  });

  it("prefers a configured RPC URL", () => {
    expect(rpcEndpoint("mainnet-beta", "https://rpc.example.com")).toBe("https://rpc.example.com");
    expect(rpcEndpoint("mainnet-beta", "")).toBe("https://api.mainnet-beta.solana.com");
  });
});
