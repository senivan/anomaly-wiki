import { request } from "./client";
import type { AuthToken, CurrentUser } from "./types";

// Derives a deterministic 256-bit key from the password using PBKDF2-SHA-256
// with the email as the salt so the plaintext password never leaves the browser.
// The server then bcrypt's the resulting hex string before storing it.
async function hashPassword(password: string, email: string): Promise<string> {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey(
    "raw",
    enc.encode(password),
    "PBKDF2",
    false,
    ["deriveBits"],
  );
  const bits = await crypto.subtle.deriveBits(
    { name: "PBKDF2", salt: enc.encode(email), iterations: 100_000, hash: "SHA-256" },
    key,
    256,
  );
  return Array.from(new Uint8Array(bits))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export const authApi = {
  login: async (email: string, password: string) => {
    const hashed = await hashPassword(password, email);
    return request<AuthToken>("/auth/login", {
      method: "POST",
      body: new URLSearchParams({ username: email, password: hashed }).toString(),
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
    });
  },

  register: async (email: string, password: string) => {
    const hashed = await hashPassword(password, email);
    return request<CurrentUser>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password: hashed, role: "Researcher" }),
    });
  },

  logout: (token: string) =>
    request<void>("/auth/logout", { method: "POST", token }),
};
