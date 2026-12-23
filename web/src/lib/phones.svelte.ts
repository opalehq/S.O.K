// The phones linked to S.O.K Server (server/phones.py), and the code that
// links one: shown as a QR code for the camera, and as text to type.

import { api } from "./api";

export type Phone = { id: number; name: string; created: string; last_seen: string };
export type PhoneCode = { code: string; expires: string; seconds: number };

// Shared: the "phones" event keeps the list up to date (lib/scan.svelte.ts).
export const phones = $state<{ list: Phone[] }>({ list: [] });

export function setPhones(answer: { phones: Phone[] }): void {
  phones.list = answer.phones;
}

export async function loadPhones(): Promise<void> {
  setPhones(await api("/api/phones"));
}

/** A new code; the one before no longer works. */
export function makePhoneCode(): Promise<PhoneCode> {
  return api("/api/phones/code", { method: "POST" });
}

export async function forgetPhoneCode(): Promise<void> {
  await api("/api/phones/code", { method: "DELETE" });
}

export async function renamePhone(id: number, name: string): Promise<void> {
  setPhones(await api(`/api/phones/${id}`, { method: "PATCH", body: { name } }));
}

export async function removePhone(id: number): Promise<void> {
  setPhones(await api(`/api/phones/${id}`, { method: "DELETE" }));
}

/** What the QR code holds: the format is a contract with the app
 * (docs/server/phones.md). */
export function phoneLink(address: string, code: string): string {
  return `sok://link?address=${encodeURIComponent(cleanAddress(address))}&code=${code}`;
}

/** The code as it is read and typed: two groups of four. */
export function spacedCode(code: string): string {
  return `${code.slice(0, 4)}-${code.slice(4)}`;
}

export function cleanAddress(address: string): string {
  return address.trim().replace(/\/+$/, "");
}

/** Whether a phone can open this address: http or https, and not the address
 * a computer gives to itself. */
export function reachable(address: string): boolean {
  let url: URL;
  try {
    url = new URL(cleanAddress(address));
  } catch {
    return false;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return false;
  const host = url.hostname;
  return !(
    host === "localhost" ||
    host.endsWith(".localhost") ||
    host === "[::1]" ||
    host === "0.0.0.0" ||
    /^127\./.test(host)
  );
}
