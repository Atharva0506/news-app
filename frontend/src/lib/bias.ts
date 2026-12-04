/**
 * The backend's bias_score runs from 0.0 (neutral) to 1.0 (highly biased or
 * sensational). It says how slanted an article is, not which direction.
 * Articles that were never analysed have no score and get no label.
 */
export type BiasLevel = "low bias" | "some bias" | "high bias";

export function biasLevel(score: unknown): BiasLevel | null {
  if (typeof score !== "number" || Number.isNaN(score)) return null;
  if (score < 0.34) return "low bias";
  if (score < 0.67) return "some bias";
  return "high bias";
}
