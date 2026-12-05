import { useState, useRef, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { Sparkles, Send, Bookmark, Lock, Loader2, Share2, X, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useAuth } from "@/context/AuthContext";
import { api, API_URL, apiErrorFrom, errorMessage } from "@/lib/api";
import { toast } from "sonner";
import { SafeMarkdown } from "@/components/SafeMarkdown";
import { ShareModal } from "@/components/dashboard/ShareModal";

export interface Article {
  id: string;
  title: string;
  description?: string;
  content?: string;
  summary_short?: string;
  url: string;
  published_at?: string;
  author?: string;
  sentiment?: string;
  bias_score?: number;
  bias_explanation?: string;
  summary_detail?: string;
  tags?: string[];
}

interface ChatMessage {
  role: "user" | "ai";
  content: string;
}

interface AiChatPanelProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  selectedArticle: Article | null;
  onArticleChange: (article: Article | null) => void;
  onArticleUpdated?: (article: Article) => void;
}

export function AiChatPanel({
  open,
  onOpenChange,
  selectedArticle,
  onArticleChange,
  onArticleUpdated,
}: AiChatPanelProps) {
  const { user } = useAuth();
  const navigate = useNavigate();

  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [isAiLoading, setIsAiLoading] = useState(false);
  const [isSavingChat, setIsSavingChat] = useState(false);
  const [savedChatId, setSavedChatId] = useState<string | null>(null);
  const [shareModalOpen, setShareModalOpen] = useState(false);
  const [shareUrl, setShareUrl] = useState("");
  const [shareTitle, setShareTitle] = useState("");
  const [aiProcessStatus, setAiProcessStatus] = useState<{
    status: string;
    agent?: string;
    message: string;
  } | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const isAutoScrollEnabled = useRef(true);

  const [usageStats, setUsageStats] = useState<{ deep_analysis_count: number; deep_analysis_limit: number } | null>(null);

  useEffect(() => {
    if (open && user) {
      api.auth.usage().then(stats => setUsageStats({
        deep_analysis_count: stats.deep_analysis_count,
        deep_analysis_limit: stats.deep_analysis_limit
      })).catch(console.error);
    }
  }, [open, user]);

  // Reset savedChatId when article changes (new conversation context)
  useEffect(() => {
    setSavedChatId(null);
  }, [selectedArticle?.id]);

  const handleScroll = () => {
    if (!scrollRef.current) return;
    const { scrollTop, scrollHeight, clientHeight } = scrollRef.current;
    const isNearBottom = scrollHeight - scrollTop <= clientHeight + 100;
    isAutoScrollEnabled.current = isNearBottom;
  };

  useEffect(() => {
    if (scrollRef.current && isAutoScrollEnabled.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [chatMessages]);

  const handleAskAi = async () => {
    if (!chatInput.trim()) return;
    if (!user?.is_premium) {
      toast.error("Ask AI is a Premium feature. Upgrade to Pro!");
      return;
    }

    const question = chatInput;
    setChatMessages((prev) => [...prev, { role: "user", content: question }]);
    setChatInput("");
    setIsAiLoading(true);

    try {
      const context = selectedArticle
        ? `Title: ${selectedArticle.title}\nDescription: ${selectedArticle.description || ""}\nContent: ${selectedArticle.content || ""}`
        : "";

      // Add temporary empty message for streaming
      setChatMessages((prev) => [...prev, { role: "ai", content: "" }]);

      const token = localStorage.getItem("token");
      const response = await fetch(`${API_URL}/ai/ask`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          question: question,
          article_id: selectedArticle?.id,
          context: context,
        }),
      });

      if (!response.ok || !response.body) throw await apiErrorFrom(response, "Processing failed");

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let fullMessage = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          const trimmed = line.trim();
          if (trimmed.startsWith("data: ")) {
            try {
              const data = JSON.parse(trimmed.substring(6));

              if (data.status === "done") {
                // Complete
                break;
              } else if (data.status === "error") {
                toast.error(data.message);
              } else if (data.text) {
                fullMessage += data.text;
                setChatMessages((prev) => {
                  const newMsgs = [...prev];
                  newMsgs[newMsgs.length - 1].content = fullMessage;
                  return newMsgs;
                });
              }
            } catch (e) {
              // Ignore parse errors on partial chunks
            }
          }
        }
      }
    } catch (err) {
      toast.error(errorMessage(err, "Failed to get answer from AI"));
    } finally {
      setIsAiLoading(false);
      window.dispatchEvent(new Event('usage-updated'));
    }
  };

  const handleProcessArticle = async () => {
    if (!selectedArticle) return;

    const isLimitReached = usageStats && usageStats.deep_analysis_limit > 0 && usageStats.deep_analysis_count >= usageStats.deep_analysis_limit;
    const isLocked = usageStats && usageStats.deep_analysis_limit === 0;

    if (isLimitReached || isLocked) {
      toast.error(isLocked ? "Deep Analysis is a Premium feature. Upgrade to Pro!" : "Daily Deep Analysis limit reached. Upgrade to Pro for unlimited access!");
      return;
    }
    setIsAiLoading(true);
    setAiProcessStatus({ status: "starting", message: "Running deep analysis..." });

    try {
      const token = localStorage.getItem("token");
      const response = await fetch(`${API_URL}/ai/process`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          id: selectedArticle.id,
          title: selectedArticle.title,
          description: selectedArticle.description,
          content: selectedArticle.content || selectedArticle.description,
          url: selectedArticle.url,
          published_at: selectedArticle.published_at,
          author: selectedArticle.author,
        }),
      });

      if (!response.ok || !response.body) throw await apiErrorFrom(response, "Processing failed");

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let fullMessage = "";
      let isStreamingText = false;

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          const trimmed = line.trim();
          if (trimmed.startsWith("data: ")) {
            try {
              const data = JSON.parse(trimmed.substring(6));
              if (data.status === "progress") {
                setAiProcessStatus(data);
              } else if (data.status === "complete") {
                setAiProcessStatus(null);
                if (data.article?.degraded) {
                  toast.warning("Partial analysis", {
                    description: "Some steps could not run. Try again later for a full report.",
                  });
                } else {
                  toast.success("Analysis Complete!");
                }

                const updatedArticle = {
                  ...selectedArticle,
                  ...data.article,
                  summary_short:
                    data.article.summary_short || selectedArticle.summary_short,
                  sentiment: data.article.sentiment || "Neutral",
                };
                onArticleChange(updatedArticle);
                onArticleUpdated?.(updatedArticle);

              } else if (data.status === "error") {
                toast.error(data.message);
                setAiProcessStatus(null);
              } else if (data.text) {
                if (!isStreamingText) {
                  isStreamingText = true;
                  setChatMessages((prev) => [...prev, { role: "ai", content: "" }]);
                }
                fullMessage += data.text;
                setChatMessages((prev) => {
                  const newMsgs = [...prev];
                  newMsgs[newMsgs.length - 1].content = fullMessage;
                  return newMsgs;
                });
              }
            } catch {
              // JSON parse error — skip
            }
          }
        }
      }
    } catch (err) {
      toast.error(errorMessage(err, "AI Processing failed"));
      setAiProcessStatus(null);
    } finally {
      setIsAiLoading(false);
      setAiProcessStatus(null);
      // Fetch usage stats to immediately reflect the new count after analysis is finished
      api.auth.usage().then(stats => {
        setUsageStats({
          deep_analysis_count: stats.deep_analysis_count,
          deep_analysis_limit: stats.deep_analysis_limit
        });
        window.dispatchEvent(new Event('usage-updated'));
      }).catch(console.error);
    }
  };

  const handleSaveChat = async () => {
    if (!user?.is_premium) {
      toast.error("Upgrade to Pro to save chats", {
        action: { label: "Upgrade", onClick: () => navigate("/pricing") },
      });
      return;
    }
    if (chatMessages.length === 0 || isSavingChat) return;
    setIsSavingChat(true);
    try {
      const firstUserMsg = chatMessages.find((m) => m.role === "user");
      const title = firstUserMsg
        ? firstUserMsg.content.slice(0, 60) +
        (firstUserMsg.content.length > 60 ? "..." : "")
        : "AI Chat";

      if (savedChatId) {
        // Update existing saved chat
        await api.chat.update(savedChatId, title, chatMessages);
        toast.success("Chat updated!");
      } else {
        // Create new saved chat
        const res = await api.chat.create(title, chatMessages);
        setSavedChatId(res.id);
        toast.success("Chat saved!");
      }
    } catch (error: unknown) {
      const msg =
        error instanceof Error ? error.message : "Failed to save chat";
      toast.error(msg);
    } finally {
      setIsSavingChat(false);
    }
  };

  const handleClearChat = () => {
    setChatMessages([]);
    setSavedChatId(null);
  };

  const handleShareAnalysis = async () => {
    if (chatMessages.length === 0) return;
    try {
      const analysis = chatMessages
        .filter((m) => m.role === "ai")
        .map((m) => m.content)
        .join("\n\n");
      const articleTitle = selectedArticle?.title || "AI Chat";
      const articleUrl = selectedArticle?.url || window.location.origin;
      const res = await api.share.create({
        article_title: articleTitle,
        article_url: articleUrl,
        analysis_json: { messages: chatMessages, summary: analysis },
      });
      const url = `${window.location.origin}/share/${res.id}`;
      setShareUrl(url);
      setShareTitle(articleTitle);
      setShareModalOpen(true);
    } catch {
      toast.error("Failed to create share link");
    }
  };

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent hideClose className="w-full sm:max-w-lg p-0 flex flex-col border-l border-border">
        <SheetTitle className="sr-only">AI Assistant</SheetTitle>

        {/* Header */}
        <div className="px-4 py-3 border-b border-border bg-background">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="h-7 w-7 rounded-lg bg-accent/10 flex items-center justify-center">
                <Sparkles className="h-3.5 w-3.5 text-accent" />
              </div>
              <div>
                <h3 className="font-semibold text-[13px] leading-tight">AI Assistant</h3>
                <p className="text-2xs text-muted-foreground">
                  Ask anything about the news
                </p>
              </div>
            </div>
            <div className="flex items-center gap-0.5">
              {chatMessages.length > 0 && (
                <>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-7 w-7 text-muted-foreground hover:text-destructive"
                    onClick={handleClearChat}
                    title="Clear chat"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-7 w-7"
                    onClick={handleShareAnalysis}
                    title="Share analysis"
                  >
                    <Share2 className="h-3.5 w-3.5" />
                  </Button>
                </>
              )}
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                disabled={chatMessages.length === 0 || isSavingChat}
                title={
                  user?.is_premium
                    ? savedChatId ? "Update saved chat" : "Save chat"
                    : "Pro feature — Upgrade to save chats"
                }
                onClick={handleSaveChat}
              >
                {isSavingChat ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : user?.is_premium ? (
                  <Bookmark className={`h-3.5 w-3.5 ${savedChatId ? "fill-current" : ""}`} />
                ) : (
                  <Lock className="h-3 w-3 text-muted-foreground" />
                )}
              </Button>
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                onClick={() => onOpenChange(false)}
                title="Close"
              >
                <X className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>
        </div>

        {/* Selected article context */}
        {selectedArticle && (
          <div className="px-4 py-3 border-b border-border bg-secondary/30">
            <div className="flex justify-between items-start gap-2">
              <div className="min-w-0">
                <p className="text-2xs text-muted-foreground mb-0.5 font-medium uppercase tracking-wider">
                  Discussing
                </p>
                <p className="text-[13px] font-medium line-clamp-1">
                  {selectedArticle.title}
                </p>
              </div>
              <Button
                variant="ghost"
                size="sm"
                className="text-xs h-6 px-2 shrink-0"
                onClick={() => onArticleChange(null)}
              >
                Clear
              </Button>
            </div>
            <Button
              variant="outline"
              size="sm"
              className="w-full gap-1.5 text-xs h-7 mt-2"
              onClick={handleProcessArticle}
              disabled={isAiLoading || (usageStats ? (usageStats.deep_analysis_limit === 0 || (usageStats.deep_analysis_limit > 0 && usageStats.deep_analysis_count >= usageStats.deep_analysis_limit)) : false)}
            >
              <Sparkles className="h-3 w-3 text-accent" />
              {usageStats?.deep_analysis_limit === 0
                ? "Deep Analysis (Premium)"
                : usageStats && usageStats.deep_analysis_limit > 0 && usageStats.deep_analysis_count >= usageStats.deep_analysis_limit
                  ? "Daily Limit Reached"
                  : "Deep Analysis"}
            </Button>
          </div>
        )}

        {/* Progress indicator */}
        {aiProcessStatus && (
          <div className="px-4 py-2 bg-accent/5 border-b border-accent/10">
            <div className="flex items-center gap-2 text-xs font-medium text-accent">
              <span className="relative flex h-2 w-2">
                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-accent opacity-75" />
                <span className="relative inline-flex rounded-full h-2 w-2 bg-accent" />
              </span>
              {aiProcessStatus.message}
            </div>
            <div className="mt-1 h-1 w-full bg-secondary rounded-full overflow-hidden">
              <div
                className="h-full bg-accent transition-transform duration-500 ease-out"
                style={{
                  transform: `scaleX(${aiProcessStatus.agent === "collector"
                    ? 0.2
                    : aiProcessStatus.agent === "classifier"
                      ? 0.4
                      : aiProcessStatus.agent === "summarizer"
                        ? 0.7
                        : aiProcessStatus.agent === "bias"
                          ? 0.9
                          : 1
                    })`,
                  transformOrigin: "left",
                }}
              />
            </div>
          </div>
        )}

        {/* Messages */}
        <ScrollArea className="flex-1 px-4 py-3" ref={scrollRef} onScroll={handleScroll}>
          <div className="space-y-3">
            {chatMessages.length === 0 ? (
              <div className="text-center text-muted-foreground mt-12">
                <div className="h-10 w-10 rounded-xl bg-accent/10 flex items-center justify-center mx-auto mb-3">
                  <Sparkles className="h-5 w-5 text-accent/40" />
                </div>
                <p className="text-sm font-medium mb-1">
                  Ask about your feed
                </p>
                <p className="text-xs text-muted-foreground/70">
                  Select an article or ask a general question.
                </p>
                {!user?.is_premium && (
                  <p className="text-xs mt-3 text-accent font-medium">
                    Upgrade to Pro to chat
                  </p>
                )}
              </div>
            ) : (
              chatMessages.map((msg, i) => (
                <div
                  key={i}
                  className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"
                    }`}
                >
                  <div
                    className={`max-w-[85%] rounded-lg px-3 py-2 text-[13px] leading-relaxed ${msg.role === "user"
                      ? "bg-accent text-accent-foreground"
                      : "bg-secondary/80"
                      }`}
                  >
                    <div className="prose prose-sm dark:prose-invert max-w-none [&>*:first-child]:mt-0 [&>*:last-child]:mb-0">
                      <SafeMarkdown>{msg.content}</SafeMarkdown>
                    </div>
                  </div>
                </div>
              ))
            )}
            {isAiLoading && (
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <div className="h-3.5 w-3.5 rounded-full border-2 border-accent border-t-transparent animate-spin" />
                Thinking...
              </div>
            )}
          </div>
        </ScrollArea>

        {/* Input */}
        <div className="p-3 border-t border-border mt-auto bg-background">
          <div className="flex gap-2">
            <Input
              placeholder={
                user?.is_premium ? "Ask a question..." : "Premium feature"
              }
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleAskAi()}
              disabled={!user?.is_premium || isAiLoading}
              className="flex-1 h-8 text-sm bg-secondary/50 border-0"
            />
            <Button
              onClick={handleAskAi}
              disabled={!user?.is_premium || isAiLoading}
              size="sm"
              className="bg-accent hover:bg-accent/90 text-accent-foreground h-8 px-3"
            >
              <Send className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      </SheetContent>

      <ShareModal
        open={shareModalOpen}
        onOpenChange={setShareModalOpen}
        shareUrl={shareUrl}
        title={shareTitle}
        messages={chatMessages}
      />
    </Sheet>
  );
}
