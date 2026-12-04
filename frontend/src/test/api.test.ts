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
