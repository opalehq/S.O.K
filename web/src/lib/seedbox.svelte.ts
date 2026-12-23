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

/** A download on the seedbox: its top folder, or a file on its own. */
export interface SeedboxItem {
  name: string;
  files: number;
  size: number;
}

/** What waits for a choice: all that is there at the first connection
 * (asking: nothing is fetched before the answer), then what was left. */
export interface SeedboxToChoose {
  asking: boolean;
  items: number;
  files: number;
  size: number;
  /** Bytes free for the arrival, the margin kept; null when unknown. */
  free: number | null;
}

export interface SeedboxStatus {
  enabled: boolean;
  host: string;
  protocol: SeedboxProtocol;
  running: boolean;
  transfer: SeedboxTransfer | null;
  /** The top folder of the item being fetched, between its files too. */
  fetching: string | null;
  to_choose: SeedboxToChoose | null;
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

// Whether the list to choose from is asked for, on the scene of the settings:
// by the Analysis page, or by a key of the Seedbox block.
export const choice = $state({ open: false });

/** What can be chosen, the most recent first. */
export async function loadSeedboxItems(): Promise<SeedboxItem[]> {
  return (await api<{ items: SeedboxItem[] }>("/api/seedbox/items")).items;
}

/** The items chosen, and those shown that are not: one that arrived after
 * the list was read is in neither, so the server fetches it. */
export function splitItems(
  items: SeedboxItem[],
  chosen: string[],
): { fetch: string[]; leave: string[] } {
  const names = items.map((item) => item.name);
  return {
    fetch: names.filter((name) => chosen.includes(name)),
    leave: names.filter((name) => !chosen.includes(name)),
  };
}

/** Fetch these items, leave those; a pass starts. */
export async function chooseItems(fetch: string[], leave: string[]): Promise<void> {
  keep(await api<SeedboxAnswer>("/api/seedbox/choice", { method: "POST", body: { fetch, leave } }));
}

export async function passNow(): Promise<void> {
  setSeedboxStatus(await api<SeedboxStatus>("/api/seedbox/pass", { method: "POST" }));
}

export async function trustNewKey(): Promise<void> {
  keep(await api<SeedboxAnswer>("/api/seedbox/trust-key", { method: "POST" }));
}

/** The default port of a protocol. */
export const portOf = (protocol: SeedboxProtocol): number => (protocol === "sftp" ? 22 : 21);
