/**
 * Returns the URL only if it is an absolute http(s) URL, otherwise undefined.
 * Use for every href built from data (user-submitted shares, RSS feeds, LLM
 * output): React does not block javascript: URLs.
 */
export function safeExternalUrl(url: string | null | undefined): string | undefined {
  if (!url) return undefined;
  try {
    const parsed = new URL(url.trim());
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.href : undefined;
  } catch {
    return undefined;
  }
}
