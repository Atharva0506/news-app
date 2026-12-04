import ReactMarkdown, { type Components } from "react-markdown";
import { safeExternalUrl } from "@/lib/safeUrl";

/**
 * Markdown for text we did not write: LLM answers, chat history and shared
 * analyses. A prompt-injected answer could carry HTML, script links or an
 * image whose URL leaks data the moment it loads, so:
 *  - raw HTML is dropped (skipHtml), never rendered;
 *  - images are not loaded; their alt text is shown instead;
 *  - links keep only http(s) URLs and open in a new tab without a referrer.
 */
const components: Components = {
  img: ({ alt }) => (alt ? <span>[image: {alt}]</span> : null),
  a: ({ href, children }) => {
    const url = safeExternalUrl(href);
    if (!url) return <span>{children}</span>;
    return (
      <a href={url} target="_blank" rel="noopener noreferrer nofollow">
        {children}
      </a>
    );
  },
};

export function SafeMarkdown({ children }: { children: string | null | undefined }) {
  return (
    <ReactMarkdown skipHtml components={components}>
      {children ?? ""}
    </ReactMarkdown>
  );
}
