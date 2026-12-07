// The settings of the server: GET and PATCH /api/settings.

import { api } from "./api";

export type FileMode = "move" | "link" | "copy";

export interface KeyField {
  key: string;
  set: boolean;
  /** An environment variable gives it, and wins: it cannot be changed. */
  locked: boolean;
}

export interface ServiceKeys {
  service: string;
  name: string;
  media_type: string;
  url: string | null;
  keys: KeyField[];
}

export interface LinkCheck {
  source: string;
  destination: string;
  ok: boolean;
  problem: "different_drives" | "no_hard_links" | "missing_folder" | null;
  /** False when the source holds no file: only the drives were compared. */
  tested: boolean;
}

export interface SettingsData {
  settings: Record<string, string | boolean | number>;
  languages: string[];
  services: Record<string, { id: string; name: string }[]>;
  keys: ServiceKeys[];
  folders: Record<string, string[]>;
  link_checks: LinkCheck[];
  notifications: Notifications;
  /** How each target is told (see NotifyPref). */
  notify_prefs: Record<string, NotifyPref>;
  /** Whether mkvmerge is installed, for the convert_to_mkv setting. */
  mkvmerge: boolean;
  /** Whether mkvpropedit is installed, for the fill_track_languages setting. */
  mkvpropedit: boolean;
  /** The languages a track can be given by hand (codes). */
  track_languages?: string[];
  /** The version of the server, and the folder of its database. */
  about: { version: string; data: string };
}

/** The notification targets: addresses, and whether the secrets are set. */
export interface Notifications {
  discord: { set: boolean };
  webhook: { set: boolean };
  jellyfin: { url: string; set: boolean };
  plex: { url: string; set: boolean };
  ntfy: { url: string; topic: string; priority: string; token_set: boolean; set: boolean };
  gotify: { url: string; set: boolean };
  telegram: { chat: string; token_set: boolean; set: boolean };
  email: {
    host: string;
    port: string;
    security: string;
    user: string;
    from: string;
    to: string;
    password_set: boolean;
    set: boolean;
  };
  apprise: { set: boolean };
  /** Whether SOK_AFTER_RENAME is set. */
  script: boolean;
}

/** The events a target can be told of, in the order of the settings. */
export const NOTIFY_EVENTS = [
  "renamed",
  "blocked",
  "seedbox",
  "library_checked",
  "better_version",
  "low_disk",
] as const;

/** How a target is told: which events and media, how much, when. */
export interface NotifyPref {
  events: string[];
  media: string[];
  detail: "long" | "short";
  delivery: "now" | "hourly" | "daily";
  /** "20:00": when the daily summary goes. */
  daily_at: string;
  /** Between quiet_from and quiet_to, only the problems go at once. */
  quiet: boolean;
  quiet_from: string;
  quiet_to: string;
  /** Discord only: "@here" or "<@&role>", for the problems. */
  mention: string;
}

export interface SettingsChange {
  settings?: Record<string, string | boolean | number>;
  keys?: Record<string, string>;
  folders?: Record<string, string[]>;
  notifications?: Record<string, string>;
  notify_prefs?: Record<string, Partial<NotifyPref>>;
}

const state = $state<{ data: SettingsData | null }>({ data: null });

export const settings = {
  get data() {
    return state.data;
  },
};

export async function loadSettings(): Promise<void> {
  state.data = await api<SettingsData>("/api/settings");
}

/** Save a change: all of it or nothing; the answer is the new settings.
 * Throws the ApiError of a refused change ({"code", "item"}). */
export async function saveSettings(change: SettingsChange): Promise<void> {
  state.data = await api<SettingsData>("/api/settings", { method: "PATCH", body: change });
}

export interface KeyTest {
  service: string;
  status:
    | "ok"
    | "wrong_key"
    | "missing_key"
    | "rate_limited"
    | "service_error"
    | "unreachable"
    | "unsupported";
}

/** Test a key of a service: the one typed (and its secret), else the one
 * saved. */
export function testKey(service: string, key?: string, secret?: string): Promise<KeyTest> {
  return api<KeyTest>("/api/settings/test-key", {
    method: "POST",
    body: { service, key: key || undefined, secret: secret || undefined },
  });
}

export interface NotificationTest {
  ok: boolean;
  /** not_set, "HTTP 401", a network error, the exit code of the script. */
  error: string | null;
}

export interface TelegramChats {
  chats: { id: string; title: string }[];
  /** not_set, "HTTP 401", a network error. */
  error: string | null;
}

/** The chats that wrote to a Telegram bot: of the token typed, else of the
 * one saved. */
export function telegramChats(token?: string): Promise<TelegramChats> {
  return api<TelegramChats>("/api/settings/telegram-chats", {
    method: "POST",
    body: { token: token || undefined },
  });
}

/** Send a test to a target (discord, ntfy, gotify, telegram, email, apprise,
 * jellyfin, plex, webhook or script). */
export function testNotification(target: string): Promise<NotificationTest> {
  return api<NotificationTest>("/api/settings/test-notification", {
    method: "POST",
    body: { target },
  });
}
