import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, act } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const toastSuccess = vi.fn();
vi.mock("sonner", () => ({ toast: { success: (...a: unknown[]) => toastSuccess(...a), error: vi.fn() } }));

const signup = vi.fn();
vi.mock("@/lib/api", () => ({
  api: {
    auth: {
      signup: (...a: unknown[]) => signup(...a),
      login: vi.fn().mockResolvedValue({ access_token: "a", refresh_token: "r" }),
      me: vi.fn().mockResolvedValue({ email: "new@example.com", onboarding_completed: false }),
    },
  },
  ApiError: class extends Error {},
}));

import { AuthProvider, useAuth } from "@/context/AuthContext";

let register: (email: string, password: string, name: string) => Promise<void>;
function Grab() {
  register = useAuth().register;
  return null;
}

async function signUp() {
  render(
    <MemoryRouter>
      <AuthProvider>
        <Grab />
      </AuthProvider>
    </MemoryRouter>,
  );
  await act(async () => {
    await register("New@Example.com", "password123", "New User");
  });
}

describe("sign-up", () => {
  beforeEach(() => {
    toastSuccess.mockClear();
    localStorage.clear();
  });

  it("tells the user where the verification e-mail went", async () => {
    signup.mockResolvedValue({ email: "new@example.com", is_verified: false });
    await signUp();
    expect(toastSuccess).toHaveBeenCalledWith("Account created. We sent a verification link to new@example.com.");
  });

  it("says nothing about e-mail when verification is off", async () => {
    signup.mockResolvedValue({ email: "new@example.com", is_verified: true });
    await signUp();
    expect(toastSuccess.mock.calls.flat().join(" ")).not.toContain("verification link");
  });
});
