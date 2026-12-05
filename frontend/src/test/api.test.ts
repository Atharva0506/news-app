import { describe, it, expect, vi, beforeEach } from "vitest";
import { ApiError, API_URL, apiErrorFrom, errorMessage } from "@/lib/api";

describe("ApiError", () => {
  it("should create an error with status and message", () => {
    const error = new ApiError(404, "Not Found");
    expect(error.status).toBe(404);
    expect(error.message).toBe("Not Found");
    expect(error.name).toBe("ApiError");
  });

  it("should be an instance of Error", () => {
    const error = new ApiError(500, "Internal Server Error");
    expect(error).toBeInstanceOf(Error);
    expect(error).toBeInstanceOf(ApiError);
  });

  it("should preserve different status codes correctly", () => {
    const cases = [
      { status: 400, message: "Bad Request" },
      { status: 401, message: "Unauthorized" },
      { status: 403, message: "Forbidden" },
      { status: 429, message: "Rate Limited" },
      { status: 500, message: "Server Error" },
    ];

    for (const { status, message } of cases) {
      const error = new ApiError(status, message);
      expect(error.status).toBe(status);
      expect(error.message).toBe(message);
    }
  });
});

describe("API_URL", () => {
  it("should have a default fallback URL", () => {
    // API_URL should be defined (either from env or default)
    expect(API_URL).toBeDefined();
    expect(typeof API_URL).toBe("string");
    expect(API_URL.length).toBeGreaterThan(0);
  });

  it("should contain a valid URL structure", () => {
    // The URL should start with http:// or https://
    expect(API_URL).toMatch(/^https?:\/\//);
  });
});

describe("apiErrorFrom", () => {
  it("uses the server's message from a structured detail", async () => {
    const res = new Response(
      JSON.stringify({ detail: { error_code: "AI_TOKEN_LIMIT", message: "You have used today's tokens." } }),
      { status: 429 },
    );
    const err = await apiErrorFrom(res, "fallback");
    expect(err.status).toBe(429);
    expect(errorMessage(err, "x")).toBe("You have used today's tokens.");
  });

  it("uses a plain string detail, or the fallback", async () => {
    expect((await apiErrorFrom(new Response(JSON.stringify({ detail: "Nope" }), { status: 403 }), "f")).message).toBe("Nope");
    expect((await apiErrorFrom(new Response("not json", { status: 500 }), "f")).message).toBe("f");
    expect(errorMessage(new Error("Failed to fetch"), "fallback")).toBe("fallback");
  });
});

describe("apiErrorFrom edge cases", () => {
  it("shows the first validation message of a 422", async () => {
    const body = { detail: [{ loc: ["body", "password"], msg: "String should have at least 8 characters" }] };
    const err = await apiErrorFrom(new Response(JSON.stringify(body), { status: 422 }), "f");
    expect(err.message).toBe("String should have at least 8 characters");
  });

  it("gives a readable message for a rate limit without detail", async () => {
    const res = new Response(JSON.stringify({ error: "Rate limit exceeded: 3 per 1 minute" }), { status: 429 });
    expect((await apiErrorFrom(res, "f")).message).toBe("Too many attempts. Please wait a minute and try again.");
  });

  it("is used by the auth calls that bypass fetchWithAuth", async () => {
    const { api } = await import("@/lib/api");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ error: "Rate limit exceeded" }), { status: 429 }),
    ));
    await expect(api.auth.forgotPassword("a@b.c")).rejects.toMatchObject({ status: 429, message: expect.stringContaining("Too many") });
    vi.unstubAllGlobals();
  });
});

describe("token refresh", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("sends the refresh token in the body, never in the URL", async () => {
    const { api } = await import("@/lib/api");
    localStorage.setItem("token", "expired-access");
    localStorage.setItem("refresh_token", "my-refresh-token");

    const json = (status: number, body: unknown) =>
      new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(json(401, { detail: "expired" }))
      .mockResolvedValueOnce(json(200, { access_token: "new-access", refresh_token: "new-refresh" }))
      .mockResolvedValueOnce(json(200, { email: "a@b.c" }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(api.auth.me()).resolves.toEqual({ email: "a@b.c" });

    const [refreshUrl, refreshInit] = fetchMock.mock.calls[1];
    expect(refreshUrl).toBe(`${API_URL}/auth/refresh`);
    expect(String(refreshUrl)).not.toContain("my-refresh-token");
    expect(JSON.parse(refreshInit.body)).toEqual({ refresh_token: "my-refresh-token" });
    expect(localStorage.getItem("token")).toBe("new-access");
    vi.unstubAllGlobals();
  });
});
