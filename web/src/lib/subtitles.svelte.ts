// The missing subtitles (GET /api/subtitles): the settings, never the
// password of the account, the languages that can be chosen, and the status,
// kept up to date by the "subtitles" events of the server.

import { api } from "./api";
import { settings } from "./settings.svelte";

export type SubtitlesPlace = "beside" | "mkv";

export interface SubtitlesSettings {
  enabled: boolean;
  /** Next to their video, or into its MKV: those that came with it too. */
  place: SubtitlesPlace;
  /** The languages wanted, in the order they were chosen. */
  languages: string[];
  username: string;
  password_set: boolean;
}

export interface SubtitlesStatus {
  /** Whether this S.O.K has its OpenSubtitles key. */
  available: boolean;
  working: boolean;
  /** The videos still to look at. */
  waiting: number;
  /** Why they wait: quota, wrong_account, account_needed, refused or
   * unreachable; null when nothing stops. */
  error: string | null;
  /** The downloads left today, and those of a day; null when not known. */
  remaining: number | null;
  allowed: number | null;
  /** When the downloads of the day come back. */
  reset: string | null;
}

export interface SubtitlesTest {
  ok: boolean;
  error: string | null;
  allowed: number | null;
  remaining: number | null;
}

/** What the settings send: a password given empty is removed, one left out
 * is kept. */
export type SubtitlesFields = Partial<
  Omit<SubtitlesSettings, "password_set"> & { password: string }
>;

export interface SubtitlesAnswer {
  settings: SubtitlesSettings;
  languages: string[];
  status: SubtitlesStatus;
}

const state = $state<{ answer: SubtitlesAnswer | null }>({ answer: null });

export const subtitles = {
  get settings() {
    return state.answer?.settings ?? null;
  },
  get languages() {
    return state.answer?.languages ?? [];
  },
  get status() {
    return state.answer?.status ?? null;
  },
};

/** Why no subtitle can go into an MKV: without mkvmerge, or with hard links
 * (the file of the torrent); null when they can. */
export function mkvImpossible(): "missing" | "link" | null {
  if (!settings.data?.mkvmerge) return "missing";
  return (settings.data.settings.file_mode ?? "link") === "link" ? "link" : null;
}

/** Where the next sort puts them, whatever the settings ask. */
export function subtitlesPlace(): SubtitlesPlace {
  return subtitles.settings?.place === "mkv" && !mkvImpossible() ? "mkv" : "beside";
}

export function setSubtitlesStatus(status: SubtitlesStatus): void {
  if (state.answer) state.answer.status = status;
}

export async function loadSubtitles(): Promise<void> {
  state.answer = await api<SubtitlesAnswer>("/api/subtitles");
}

/** Save fields; throws ApiError invalid_value with the item. */
export async function saveSubtitles(fields: SubtitlesFields): Promise<void> {
  state.answer = await api<SubtitlesAnswer>("/api/subtitles", {
    method: "PATCH",
    body: { fields },
  });
}

/** Open a session with these fields over the saved ones, not saved. */
export function testSubtitles(fields: SubtitlesFields): Promise<SubtitlesTest> {
  return api<SubtitlesTest>("/api/subtitles/test", { method: "POST", body: { fields } });
}
