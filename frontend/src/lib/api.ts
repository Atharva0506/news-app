import { toast } from "sonner";

export const API_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api/v1";

export interface PaymentIntent {
  payment_id: string;
  address: string;
  reference: string;
  mode: "TEST" | "REAL";
  amount_sol: number;
  amount_lamports: number;
  network: string;
}

export class ApiError extends Error {
  constructor(public status: number, public message: string) {
    super(message);
    this.name = "ApiError";
  }
}

/**
 * Build an ApiError from a failed response, using the server's message when it
 * sent one: `detail` may be a string or `{ error_code, message }`.
 */
export async function apiErrorFrom(response: Response, fallback: string): Promise<ApiError> {
  const body = await response.json().catch(() => null);
  const detail = body?.detail;
  const message =
    typeof detail === "string" ? detail : typeof detail?.message === "string" ? detail.message : fallback;
  return new ApiError(response.status, message);
}

/** The message to show for an error caught around a fetch: server text, or the fallback. */
export function errorMessage(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback;
}

let isRefreshing = false;
let refreshSubscribers: ((token: string) => void)[] = [];

const subscribeTokenRefresh = (cb: (token: string) => void) => {
  refreshSubscribers.push(cb);
};

const onTokenRefreshed = (token: string) => {
  refreshSubscribers.forEach(cb => cb(token));
  refreshSubscribers = [];
};

async function fetchWithAuth(endpoint: string, options: RequestInit = {}) {
  const token = localStorage.getItem("token");
  const headers = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  };

  try {
    const response = await fetch(`${API_URL}${endpoint}`, {
      ...options,
      headers,
    });

    if (!response.ok) {
      if (response.status === 429) {

        const retryMsg = "";
        try {
          await response.clone().json();
        } catch (_e) {
          // Rate limit response may not be JSON — ignore parse error
        }

        toast.error("You’ve hit today’s free AI usage limit. Please try again later or upgrade to Pro.", {
          description: "AI Limit Reached"
        });

        throw new ApiError(429, "AI Usage Limit Reached");
      }
      const errorData = await response.json().catch(() => ({}));

      if (response.status >= 500) {
        api.support.reportError({
          error: errorData.detail || "Unknown 500 Error",
          url: endpoint,
          componentStack: "FetchWithAuth Automatic Report"
        });
      }

      throw new ApiError(
        response.status,
        errorData.detail || "An unexpected error occurred"
      );
    }

    if (response.status === 204) {
      return {};
    }

    return response.json();
  } catch (error) {
    if (error instanceof ApiError) {
      if (error.status === 401) {
        // Avoid multi-refresh loops by checking if we're hitting the refresh endpoint itself
        if (endpoint.includes("/refresh")) throw error;

        const refreshToken = localStorage.getItem("refresh_token");
        if (refreshToken) {
          if (isRefreshing) {
            // Queue this request, wait until refresh is done, then retry
            return new Promise((resolve) => {
              subscribeTokenRefresh(async (newToken) => {
                const newHeaders = {
                  ...headers,
                  Authorization: `Bearer ${newToken}`,
                };
                const retryResponse = await fetch(`${API_URL}${endpoint}`, { ...options, headers: newHeaders });
                resolve(retryResponse.status === 204 ? {} : await retryResponse.json());
              });
            });
          }

          isRefreshing = true;

          try {
            // In the body, not the URL: URLs end up in access logs.
            const refreshRes = await fetch(`${API_URL}/auth/refresh`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ refresh_token: refreshToken }),
            });

            if (refreshRes.ok) {
              const data = await refreshRes.json();
              localStorage.setItem("token", data.access_token);
              if (data.refresh_token) localStorage.setItem("refresh_token", data.refresh_token);

              // Notify any intercepted requests
              onTokenRefreshed(data.access_token);

              // Retry the original request
              const newHeaders = {
                ...headers,
                Authorization: `Bearer ${data.access_token}`
              };
              const retryResponse = await fetch(`${API_URL}${endpoint}`, { ...options, headers: newHeaders });

              if (!retryResponse.ok) {
                const errData = await retryResponse.json().catch(() => ({}));
                throw new ApiError(retryResponse.status, errData.detail || "Error after refresh");
              }
              return retryResponse.status === 204 ? {} : await retryResponse.json();
            } else {
              // Only fail logout if the refresh token itself is actually rejected
              localStorage.removeItem("token");
              localStorage.removeItem("refresh_token");
              localStorage.removeItem("has_onboarded");
              throw error;
            }
          } catch (refreshErr) {
            localStorage.removeItem("token");
            localStorage.removeItem("refresh_token");
            localStorage.removeItem("has_onboarded");
            throw refreshErr;
          } finally {
            isRefreshing = false;
          }
        } else {
          localStorage.removeItem("token");
          localStorage.removeItem("has_onboarded");
        }
      }
      throw error;
    }
    throw new ApiError(500, (error as Error).message || "Network Error");
  }
}

export const api = {
  auth: {
    login: (data: { username: string; password: string }) =>
      fetch(`${API_URL}/auth/login`, {
        method: "POST",
        body: new URLSearchParams(data), // OAuthFormRequest expects form data
        headers: { "Content-Type": "application/x-www-form-urlencoded" }
      }).then(async res => {
        if (!res.ok) throw new ApiError(res.status, (await res.json()).detail);
        return res.json();
      }),
    signup: (data: { email: string; password: string; full_name: string }) => fetchWithAuth("/auth/register", { method: "POST", body: JSON.stringify(data) }),
    me: () => fetchWithAuth("/auth/me"),
    updateProfile: (data: { full_name?: string; password?: string }) => fetchWithAuth("/auth/me", { method: "PUT", body: JSON.stringify(data) }),
    usage: () => fetchWithAuth("/auth/me/usage"),
    refresh: (token: string) => fetchWithAuth("/auth/refresh", { method: "POST", body: JSON.stringify({ refresh_token: token }) }),
    deleteAccount: () => fetchWithAuth("/auth/me", { method: "DELETE" }),
    verifyEmail: (token: string) => fetch(`${API_URL}/auth/verify-email`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token })
    }).then(async res => {
      if (!res.ok) throw new ApiError(res.status, (await res.json()).detail);
      return res.json();
    }),
    forgotPassword: (email: string) => fetch(`${API_URL}/auth/forgot-password`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email })
    }).then(async res => {
      if (!res.ok) throw new ApiError(res.status, (await res.json()).detail);
      return res.json();
    }),
    resetPassword: (token: string, new_password: string) => fetch(`${API_URL}/auth/reset-password`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token, new_password })
    }).then(async res => {
      if (!res.ok) throw new ApiError(res.status, (await res.json()).detail);
      return res.json();
    }),
    resendVerification: () => fetchWithAuth("/auth/resend-verification", { method: "POST" }),
    featureFlags: () => fetch(`${API_URL}/auth/feature-flags`).then(res => res.json()),
  },
  news: {
    getFeed: (filters?: { category?: string; sentiment?: string; search?: string; refresh?: boolean }) => {
      const params = new URLSearchParams();
      if (filters?.category) params.append("category", filters.category);
      if (filters?.sentiment) params.append("sentiment", filters.sentiment);
      if (filters?.search) params.append("search", filters.search);
      if (filters?.refresh) params.append("refresh", "true");

      return fetchWithAuth(`/news/feed?${params.toString()}`);
    },
    getArticle: (id: string) => fetchWithAuth(`/news/${id}`),
  },
  ai: {
    ask: (data: { question: string; article_id?: string; context?: string }) =>
      fetchWithAuth("/ai/ask", { method: "POST", body: JSON.stringify(data) }),
    summarizeFeed: (refresh: boolean = false) => fetchWithAuth("/ai/feed/summary", {
      method: "POST",
      body: JSON.stringify({ refresh })
    }),
  },
  preferences: {
    get: () => fetchWithAuth("/preferences/me"),
    update: (data: Record<string, unknown>) => fetchWithAuth("/preferences/me", { method: "PUT", body: JSON.stringify(data) }),
  },
  onboarding: {
    submit: (data: Record<string, unknown>) => fetchWithAuth("/onboarding/submit", { method: "POST", body: JSON.stringify(data) }),
  },
  payments: {
    // The server sets the price; the client only chooses the plan.
    createIntent: (plan: string = "pro"): Promise<PaymentIntent> => fetchWithAuth("/payments/create", {
      method: "POST",
      body: JSON.stringify({ plan })
    }),
    // Resolves to the transaction (200) or { status: "pending" } (202, retry later).
    verify: (data: { payment_id: string; transaction_signature?: string; sender_address?: string }) => fetchWithAuth("/payments/verify", {
      method: "POST",
      body: JSON.stringify(data)
    }),
    cancel: (payment_id: string) => fetchWithAuth("/payments/cancel", {
      method: "POST",
      body: JSON.stringify({ payment_id })
    }),
    history: () => fetchWithAuth("/payments/history"),
    getConfig: () => fetch(`${API_URL}/payments/config`).then(res => res.json()),
  },
  support: {
    chat: (message: string, history: { role: string; content: string }[]) => fetchWithAuth("/support/chat", {
      method: "POST",
      body: JSON.stringify({ message, history })
    }),
    reportError: (data: { error: string; componentStack?: string; url?: string }) =>
      fetch(`${API_URL}/support/report-error`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data)
      }).catch(err => console.error("Failed to report error:", err))
  },
  chat: {
    list: () => fetchWithAuth("/chat/"),
    get: (id: string) => fetchWithAuth(`/chat/${id}`),
    create: (title: string, messages: { role: string; content: string }[]) => fetchWithAuth("/chat/", {
      method: "POST",
      body: JSON.stringify({ title, messages })
    }),
    update: (id: string, title: string, messages: { role: string; content: string }[]) => fetchWithAuth(`/chat/${id}`, {
      method: "PUT",
      body: JSON.stringify({ title, messages })
    }),
    delete: (id: string) => fetchWithAuth(`/chat/${id}`, { method: "DELETE" })
  },
  explore: {
    feed: (category?: string, limit: number = 30) => {
      const params = new URLSearchParams();
      if (category) params.append("category", category);
      params.append("limit", String(limit));
      return fetch(`${API_URL}/explore/feed?${params.toString()}`).then(async res => {
        if (!res.ok) throw new ApiError(res.status, "Failed to load explore feed");
        return res.json();
      });
    },
    categories: () =>
      fetch(`${API_URL}/explore/categories`).then(async res => {
        if (!res.ok) throw new ApiError(res.status, "Failed to load categories");
        return res.json();
      }),
  },
  share: {
    create: (data: { article_title: string; article_url: string; analysis_json: Record<string, unknown> }) =>
      fetchWithAuth("/share/", { method: "POST", body: JSON.stringify(data) }),
    get: (id: string) =>
      fetch(`${API_URL}/share/${id}`).then(async res => {
        if (!res.ok) throw new ApiError(res.status, "Analysis not found");
        return res.json();
      }),
  },
};
