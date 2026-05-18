import { ApiError } from "./errors";
import { request } from "./client";
import type { AuthToken, CurrentUser } from "./types";

// Derives a 256-bit value from the password + a per-user random salt using
// PBKDF2-SHA-256. The plaintext password never leaves the browser; the server
// receives and bcrypt-stores the derived value instead.
// Note: the derived value is itself a valid credential (replay risk), so this
// does not replace TLS. The sole benefit is that a compromised server cannot
// harvest the user's reusable plaintext password for use on other services.
async function hashPassword(password: string, salt: string): Promise<string> {
  const enc = new TextEncoder();
  const key = await crypto.subtle.importKey(
    "raw",
    enc.encode(password),
    "PBKDF2",
    false,
    ["deriveBits"],
  );
  const bits = await crypto.subtle.deriveBits(
    { name: "PBKDF2", salt: enc.encode(salt), iterations: 100_000, hash: "SHA-256" },
    key,
    256,
  );
  return Array.from(new Uint8Array(bits))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

function randomSaltHex(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(32)))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export const authApi = {
  login: async (email: string, password: string) => {
    // Fetch the per-user salt that was stored at registration time.
    // Any failure (unknown user, legacy account without salt) is reported
    // as invalid credentials so callers cannot enumerate accounts.
    let clientSalt: string;
    try {
      const saltData = await request<{ client_salt: string }>(
        `/auth/password-salt?email=${encodeURIComponent(email)}`,
      );
      clientSalt = saltData.client_salt;
    } catch {
      throw new ApiError(401, "Invalid credentials.", {});
    }
    const hashed = await hashPassword(password, clientSalt);
    return request<AuthToken>("/auth/login", {
      method: "POST",
      body: new URLSearchParams({ username: email, password: hashed }).toString(),
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
    });
  },

  register: async (email: string, password: string) => {
    const clientSalt = randomSaltHex();
    const hashed = await hashPassword(password, clientSalt);
    return request<CurrentUser>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password: hashed, client_salt: clientSalt, role: "Researcher" }),
    });
  },

  logout: (token: string) =>
    request<void>("/auth/logout", { method: "POST", token }),
};
