// The seedbox (GET /api/seedbox): its settings, never its password or key,
// and its status, kept up to date by the "seedbox" events of the server.

import { api } from "./api";

export type SeedboxProtocol = "sftp" | "ftps" | "ftp";

export interface SeedboxSettings {
  enabled: boolean;
  protocol: SeedboxProtocol;
  host: string;
  /** null: 22 in SFTP, 21 in FTP and FTPS. */
  port: number | null;
  username: string;
  /** "key" in SFTP only. */
  auth: "password" | "key";
  password_set: boolean;
  key_set: boolean;
  /** The type of the key saved: ssh-ed25519, ssh-rsa… */
  key_type: string;
  remote_folder: string;
  arrival: string;
  /** MB/s; null for no limit. */
  rate_mb: number | null;
  minutes: number;
}

export interface SeedboxTransfer {
  path: string;
  size: number;
  done: number;
  /** Bytes a second. */
  speed: number;
  /** The bytes there before: a transfer resumed after a cut. */
  resumed_from: number;
}

export interface SeedboxPass {
  date: string;
  /** Why the pass stopped (unreachable, refused, host_key_changed,
   * no_folder, certificate, arrival, cut), or null. */
  error: string | null;
  detail: string;
  fetched: string[];
  /** Files of the items that wait: still moving there, or new. */
  waiting: string[];
  /** Those of waiting whose item only has new files: the next pass checks
   * their size, nothing shows they still move. */
  checking: string[];
  no_room: { path: string; left: number; free: number }[];
  remote_count: number;
  to_fetch: number;
  to_fetch_bytes: number;
}

export interface SeedboxStatus {
  enabled: boolean;
  host: string;
  protocol: SeedboxProtocol;
  running: boolean;
  transfer: SeedboxTransfer | null;
  /** The top folder of the item being fetched, between its files too. */
  fetching: string | null;
  last: SeedboxPass | null;
  next: string | null;
  today: { files: number; bytes: number };
}

export interface SeedboxTest {
  ok: boolean;
  error: string | null;
  detail: string;
  remote_count: number;
  to_fetch: number;
  to_fetch_bytes: number;
  /** Bytes free on the disk of the arrival, the margin kept; null when it
   * is not there yet. */
  free: number | null;
}

/** What the settings send: any field, a password or key given empty is
 * removed, one left out is kept. */
export type SeedboxFields = Partial<
  Omit<SeedboxSettings, "password_set" | "key_set" | "key_type"> & {
    password: string;
    key: string;
  }
>;

interface SeedboxAnswer {
  settings: SeedboxSettings;
  status: SeedboxStatus;
}

const state = $state<{ settings: SeedboxSettings | null; status: SeedboxStatus | null }>({
  settings: null,
  status: null,
});

export const seedbox = {
  get settings() {
    return state.settings;
  },
  get status() {
    return state.status;
  },
};

function keep(answer: SeedboxAnswer): void {
  state.settings = answer.settings;
  state.status = answer.status;
}

export function setSeedboxStatus(status: SeedboxStatus): void {
  state.status = status;
}

export async function loadSeedbox(): Promise<void> {
  keep(await api<SeedboxAnswer>("/api/seedbox"));
}

/** Save fields; throws ApiError invalid_value, invalid_key… with the item. */
export async function saveSeedbox(fields: SeedboxFields): Promise<void> {
  keep(await api<SeedboxAnswer>("/api/seedbox", { method: "PATCH", body: { fields } }));
}

/** Connect with these fields over the saved ones, without saving them. */
export function testSeedbox(fields: SeedboxFields): Promise<SeedboxTest> {
  return api<SeedboxTest>("/api/seedbox/test", { method: "POST", body: { fields } });
}

export async function passNow(): Promise<void> {
  setSeedboxStatus(await api<SeedboxStatus>("/api/seedbox/pass", { method: "POST" }));
}

export async function trustNewKey(): Promise<void> {
  keep(await api<SeedboxAnswer>("/api/seedbox/trust-key", { method: "POST" }));
}

/** The default port of a protocol. */
export const portOf = (protocol: SeedboxProtocol): number => (protocol === "sftp" ? 22 : 21);
