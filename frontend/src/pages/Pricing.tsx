import { useState, useEffect } from "react";
import { PublicKey, Transaction, SystemProgram } from "@solana/web3.js";
import { useWallet, useConnection } from "@solana/wallet-adapter-react";
import { WalletMultiButton } from "@solana/wallet-adapter-react-ui";
import { motion } from "framer-motion";
import { Check, Sparkles, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Navbar } from "@/components/landing/Navbar";
import { Footer } from "@/components/landing/Footer";
import { useAuth } from "@/context/AuthContext";
import { api, errorMessage } from "@/lib/api";
import { CLIENT_NETWORK, isMainnet, networkLabel, parseNetwork } from "@/lib/solana";
import { toast } from "sonner";
import { useNavigate } from "react-router-dom";
import { SEOHead } from "@/components/SEOHead";

const VERIFY_ATTEMPTS = 20; // ~1 minute of retries after the transfer is sent

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Ask the backend to verify until it confirms (200), rejects (error), or we give up. */
async function waitForVerification(data: { payment_id: string; transaction_signature?: string; sender_address?: string }) {
  for (let attempt = 0; attempt < VERIFY_ATTEMPTS; attempt++) {
    const result = await api.payments.verify(data);
    if (result?.status !== "pending") return true;
    await sleep((result.retry_after_seconds ?? 3) * 1000);
  }
  return false;
}

export default function Pricing() {
  const { user, refreshProfile } = useAuth();
  const [isProcessing, setIsProcessing] = useState<string | null>(null); // Plan Name
  const navigate = useNavigate();

  // Pricing and network come from the backend; the wallet's network from VITE_SOLANA_NETWORK.
  const [solPrice, setSolPrice] = useState<number | null>(null);
  const [solNetwork, setSolNetwork] = useState<string | null>(null);
  const [paymentMode, setPaymentMode] = useState<string | null>(null);

  useEffect(() => {
    api.payments.getConfig()
      .then(config => {
        setSolPrice(config.pro_plan_price);
        setSolNetwork(config.solana_network);
        setPaymentMode(config.mode ?? null);
      })
      .catch(err => {
        console.error("Failed to load payment config:", err);
        toast.error("Could not load pricing information");
      });
  }, []);

  // A wallet on one network can't pay an intent verified on another.
  const networkMismatch = paymentMode === "REAL" && solNetwork !== null && parseNetwork(solNetwork) !== CLIENT_NETWORK;

  const isProActive = user?.plan_type === 'pro' && user?.premium_expiry && new Date(user.premium_expiry) > new Date();

  const plans = [
    {
      name: "Free",
      id: "free",
      description: "Get started with NewsAI — includes a 3-day trial with Pro limits (1 deep analysis/day, no Save Chat).",
      monthlyPrice: 0,
      displayPrice: "0 SOL",
      features: [
        "AI usage: 1,000 tokens/day (briefing & support chat)",
        "1 news summary per day",
        "1 feed refresh per day",
        "🎉 3-day Pro trial on signup",
      ],
      cta: "Get Started Free",
      popular: false,
      missing_features: [
        "Ask AI about articles (locked)",
        "Deep analysis (locked)",
        "Save chat history",
      ]
    },
    {
      name: "Pro",
      id: "pro",
      description: "Unlock the full power of NewsAI with higher limits and advanced features.",
      monthlyPrice: solPrice!, // Can be null initially (handled in UI)
      displayPrice: solPrice !== null ? `${solPrice} SOL` : "Loading...",
      features: [
        "AI usage: 10,000 tokens/day",
        "Ask AI about articles and your feed",
        "3 deep analyses per day",
        "Unlimited news summary & feed refresh",
        "Save chat history",
        "Billing history",
      ],
      cta: "Pay with Solana",
      popular: true,
    },
  ];

  // Wallet Adapter Hooks
  const { connection } = useConnection();
  const { publicKey, sendTransaction } = useWallet();

  const finishUpgrade = async (planName: string, suffix = "") => {
    await refreshProfile();
    toast.success(`Subscribed to ${planName}${suffix}!`);
    navigate("/dashboard");
  };

  const handleSubscribe = async (plan: typeof plans[0]) => {
    if (!user) {
      toast.error("Please login first");
      navigate("/login");
      return;
    }
    if (plan.monthlyPrice === 0) {
      toast.info("You are already on the Free Plan");
      return;
    }
    if (isProActive && plan.id === 'pro') {
      toast.info("You already have an active Pro subscription. Wait until it expires to renew.");
      return;
    }
    if (networkMismatch) {
      toast.error(`Payments run on ${networkLabel(solNetwork)}, but this site's wallet is set to ${networkLabel(CLIENT_NETWORK)}.`);
      return;
    }
    if (!publicKey || !connection) {
      toast.error("Please connect your wallet to continue.");
      return;
    }

    setIsProcessing(plan.name);
    try {
      // The server prices the intent and issues a one-off reference key.
      const intent = await api.payments.createIntent(plan.id);

      if (intent.mode === "TEST") {
        toast.info("Test Mode: Simulating Signature...");
        await sleep(1000);
        await api.payments.verify({ payment_id: intent.payment_id, transaction_signature: intent.reference });
        await finishUpgrade(plan.name, " (Test Mode)");
        return;
      }

      // Transfer exactly the server's amount, tagged with the intent's reference key
      // (Solana Pay style) so the backend can tie this transfer to this intent.
      const instruction = SystemProgram.transfer({
        fromPubkey: publicKey,
        toPubkey: new PublicKey(intent.address),
        lamports: intent.amount_lamports,
      });
      instruction.keys.push({ pubkey: new PublicKey(intent.reference), isSigner: false, isWritable: false });

      const transaction = new Transaction().add(instruction);
      const { blockhash, lastValidBlockHeight } = await connection.getLatestBlockhash();
      transaction.recentBlockhash = blockhash;
      transaction.feePayer = publicKey;

      let signature: string;
      try {
        signature = await sendTransaction(transaction, connection);
      } catch (walletErr: unknown) {
        const walletError = walletErr as { message?: string; name?: string };
        if (
          walletError.message?.includes("User rejected") ||
          walletError.name === "WalletSignTransactionError" ||
          walletError.name === "WalletSendTransactionError" ||
          walletError.message?.includes("Plugin Closed")
        ) {
          toast.warning("Transaction cancelled by user");
          await api.payments.cancel(intent.payment_id);
          return;
        }
        throw walletErr;
      }

      toast.info("Transaction sent. Waiting for confirmation...");
      try {
        await connection.confirmTransaction({ signature, blockhash, lastValidBlockHeight }, "confirmed");
      } catch (confirmErr) {
        // The backend checks the chain itself; a flaky browser RPC shouldn't stop that.
        console.warn("Client-side confirmation failed; continuing with backend verification", confirmErr);
      }

      toast.info("Verifying payment...");
      const verified = await waitForVerification({
        payment_id: intent.payment_id,
        transaction_signature: signature,
        sender_address: publicKey.toBase58(),
      });
      if (!verified) {
        toast.warning("Payment sent but not confirmed yet. Check Billing History in a few minutes.");
        return;
      }
      await finishUpgrade(plan.name);
    } catch (error: unknown) {
      const err = error as { message?: string };
      console.error("Payment Flow Error:", error);
      if (err.message && err.message.includes("verify your email") && import.meta.env.VITE_ENABLE_EMAIL_VERIFICATION !== 'false') {
        toast.error("Email verification required", {
          action: {
            label: "Resend Email",
            onClick: () => api.auth.resendVerification()
              .then(() => toast.success("Verification email sent!"))
              .catch((e: unknown) => toast.error(errorMessage(e, "Failed to send email")))
          }
        });
      } else {
        toast.error(err.message || "Payment failed");
      }
    } finally {
      setIsProcessing(null);
    }
  };

  return (
    <div className="min-h-screen bg-background">
      <SEOHead
        title="Pricing — Free & Pro Plans"
        description="Start free with NewsAI or upgrade to Pro for 10,000 AI tokens/day, deep article analysis, unlimited feed refresh, and saved chat history. Pay with Solana."
        canonical="/pricing"
        keywords="NewsAI pricing, news AI plans, free news AI, pro news aggregator, Solana payment"
      />
      <Navbar />

      <section className="pt-28 pb-20">
        <div className="container mx-auto px-4 sm:px-6 lg:px-8">
          {/* Header */}
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.4 }}
            className="text-center mb-10"
          >
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-accent/8 border border-accent/15 mb-5">
              <Sparkles className="h-3 w-3 text-accent" />
              <span className="text-xs font-medium text-accent">Simple Pricing</span>
            </span>
            <h1 className="text-3xl sm:text-4xl font-bold mb-3">
              Choose your plan
            </h1>
            <p className="text-sm text-muted-foreground max-w-lg mx-auto mb-5">
              Start free. Pro is a one-time payment for 30 days, with no auto-renewal.
            </p>

            {/* Solana network notice */}
            {solNetwork && (
              <div className="flex flex-col items-center gap-2 mb-6">
                <div className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium ${isMainnet(solNetwork)
                  ? "bg-green-500/10 border border-green-500/20 text-green-600"
                  : "bg-yellow-500/10 border border-yellow-500/20 text-yellow-500"
                  }`}>
                  <span>
                    {isMainnet(solNetwork)
                      ? "✅ Payments are running on Mainnet (real payments)"
                      : `⚠️ Payments are running on ${networkLabel(solNetwork)} (testing mode)`}
                  </span>
                </div>
                {networkMismatch && (
                  <p className="text-sm text-destructive">
                    Payments are unavailable: the site's wallet network ({networkLabel(CLIENT_NETWORK)}) doesn't match the server ({networkLabel(solNetwork)}).
                  </p>
                )}
                <a href="/solana-guide" className="text-sm text-muted-foreground hover:text-accent underline">
                  New to Solana? Read our Payment Guide
                </a>
              </div>
            )}

            <div className="flex justify-center">
              <WalletMultiButton />
            </div>
          </motion.div>

          {/* Pricing Cards */}
          <div className="grid md:grid-cols-2 gap-6 max-w-3xl mx-auto">
            {plans.map((plan, index) => (
              <motion.div
                key={plan.name}
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.35, delay: 0.15 + index * 0.08 }}
                className={`relative p-6 rounded-lg border ${plan.popular
                  ? 'border-accent bg-card shadow-md'
                  : 'border-border bg-card'
                  }`}
              >
                {plan.popular && (
                  <div className="absolute -top-2.5 left-1/2 -translate-x-1/2">
                    <span className="px-2.5 py-0.5 rounded-full bg-accent text-accent-foreground text-xs font-medium">
                      Most Popular
                    </span>
                  </div>
                )}

                <div className="mb-4">
                  <h3 className="text-xl font-bold mb-1">{plan.name}</h3>
                  <p className="text-xs text-muted-foreground">{plan.description}</p>
                </div>

                <div className="mb-6">
                  <span className="text-4xl font-bold">
                    {plan.displayPrice}
                  </span>
                  <span className="text-sm text-muted-foreground ml-1">/30 days</span>
                </div>

                <Button
                  className={`w-full mb-6 h-10 text-sm ${plan.popular
                    ? 'bg-accent hover:bg-accent/90 text-accent-foreground'
                    : ''
                    }`}
                  variant={plan.popular ? "default" : "outline"}
                  onClick={() => handleSubscribe(plan)}
                  disabled={
                    isProcessing === plan.name ||
                    (plan.monthlyPrice > 0 && !publicKey) ||
                    (plan.id === "pro" && networkMismatch) ||
                    (plan.id === "pro" && solPrice === null) ||
                    (plan.id === "pro" && isProActive)
                  }
                >
                  {isProcessing === plan.name || (plan.id === "pro" && solPrice === null) ? (
                    <>
                      <Loader2 className="mr-2 h-5 w-5 animate-spin" />
                      {plan.id === "pro" && solPrice === null ? "Loading..." : "Processing..."}
                    </>
                  ) : plan.id === 'pro' && isProActive ? (
                    <>
                      <Check className="mr-1.5 h-4 w-4" />
                      Currently Subscribed
                    </>
                  ) : (
                    plan.cta
                  )}
                </Button>

                <ul className="space-y-2">
                  {plan.features.map((feature, i) => (
                    <li key={i} className="flex items-start gap-2">
                      <Check className="h-4 w-4 text-accent shrink-0 mt-0.5" />
                      <span className="text-[13px]">{feature}</span>
                    </li>
                  ))}
                  {/* @ts-expect-error -- missing_features only exists on the Free plan */}
                  {plan.missing_features?.map((feature: string, i: number) => (
                    <li key={`missing-${i}`} className="flex items-start gap-2 text-muted-foreground/50">
                      <div className="h-4 w-4 flex items-center justify-center shrink-0 mt-0.5">
                        <span className="block w-3 h-px bg-current rotate-45 absolute"></span>
                        <span className="block w-3 h-px bg-current -rotate-45 absolute"></span>
                      </div>
                      <span className="text-[13px] line-through">{feature}</span>
                    </li>
                  ))}
                </ul>
              </motion.div>
            ))}
          </div>

          {/* FAQ Teaser */}
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.4, delay: 0.3 }}
            className="text-center mt-12"
          >
            <p className="text-sm text-muted-foreground">
              Have questions?{" "}
              <a href="/faq" className="text-accent hover:underline">
                Check our FAQ
              </a>{" "}
              or{" "}
              <a href="#" className="text-accent hover:underline">
                contact support
              </a>
            </p>
          </motion.div>
        </div>
      </section>

      <Footer />
    </div>
  );
}
