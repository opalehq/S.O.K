// The files of a movie or a series renamed by hand
// (/api/library/items/{id}/names, sok/library/by_hand.py): the names as the
// user writes them, and what can be said of them before the server is asked.

import { api } from "./api";
import { i18n, t } from "./i18n.svelte";
import type { ItemType } from "./contents.svelte";

export interface NamedFile {
  path: string;
  season: number | null;
  /** How many files take its name with it: its subtitles, its .nfo. */
  follow: number;
}

export interface NamedItem {
  id: string;
  media_type: ItemType;
  title: string;
  poster: string | null;
  files: NamedFile[];
}

export interface NamesResult {
  renamed: number;
  /** Why a name cannot be given, by path; nothing was renamed then, but for
   * "failed". */
  problems: Record<string, string>;
  operation: string | null;
}

/** A file and the name being written for it, without its extension. */
export interface Row extends NamedFile {
  folder: string;
  old: string;
  extension: string;
  name: string;
}

const url = (item: string) => `/api/library/items/${encodeURIComponent(item)}/names`;

export const loadNames = (item: string) => api<NamedItem>(url(item));

export function rename(item: string, rows: Row[]): Promise<NamesResult> {
  const names = Object.fromEntries(rows.map((row) => [row.path, row.name.trim()]));
  return api<NamesResult>(url(item), { method: "POST", body: { names } });
}

/** The rows of files, "Day 2" before "Day 10". */
export function rowsOf(files: NamedFile[], drafts: Record<string, string> = {}): Row[] {
  const collator = new Intl.Collator(i18n.language, { numeric: true, sensitivity: "base" });
  return files
    .map((file) => {
      const cut = file.path.lastIndexOf("/") + 1;
      const whole = file.path.slice(cut);
      const dot = whole.lastIndexOf(".");
      const old = dot > 0 ? whole.slice(0, dot) : whole;
      return {
        ...file,
        folder: file.path.slice(0, cut),
        old,
        extension: dot > 0 ? whole.slice(dot) : "",
        name: drafts[file.path] ?? old,
      };
    })
    .sort((a, b) => collator.compare(a.old, b.old) || collator.compare(a.path, b.path));
}

export const isChanged = (row: Row) => row.name !== row.old && row.name.trim() !== row.old;

/** The seasons of the files, in order; those without one last. */
export function seasonsOf(rows: Row[]): (number | null)[] {
  return [...new Set(rows.map((row) => row.season))].sort(
    (a, b) => (a ?? Infinity) - (b ?? Infinity),
  );
}

const plain = (text: string) =>
  text
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase();

/** The rows whose name, written or old, holds a text. */
export function filtered(rows: Row[], text: string): Row[] {
  const wanted = plain(text.trim());
  return wanted
    ? rows.filter((row) => plain(row.name).includes(wanted) || plain(row.old).includes(wanted))
    : rows;
}

/** What Windows, or a disk shared with it, refuses in a name. */
const NOT_IN_NAMES = /[\\/:*?"<>|\u0000-\u001f\u007f]/;

/** The text of a problem told by the server, or found here. */
export function problemText(code: string, name = ""): string {
  switch (code) {
    case "empty":
      return t("web_by_hand_empty", "It needs a name.");
    case "forbidden": {
      const sign = name.match(NOT_IN_NAMES)?.[0];
      return sign && sign > " "
        ? t("web_by_hand_forbidden", "The sign {sign} is not allowed in a file name.", { sign })
        : t("web_by_hand_hidden", "A file name cannot start with a dot.");
    }
    case "too_long":
      return t("web_by_hand_too_long", "This name is too long.");
    case "same_name":
      return t("web_by_hand_same_name", "Two files would have this name.");
    case "taken":
      return t("web_by_hand_taken", "Another file already has this name.");
    case "gone":
      return t("web_by_hand_gone", "This file is no longer there.");
    default:
      return t("web_by_hand_failed", "The server could not rename this file.");
  }
}

/** Why the names written cannot be given, by path. The server looks again,
 * at what else the folders hold too. */
export function problemsOf(rows: Row[]): Record<string, string> {
  const key = (row: Row) =>
    `${row.folder}${(isChanged(row) ? row.name.trim() : row.old) + row.extension}`
      .normalize("NFC")
      .toLowerCase();
  const wanted = new Map<string, Row[]>();
  for (const row of rows) wanted.set(key(row), [...(wanted.get(key(row)) ?? []), row]);
  const found: Record<string, string> = {};
  for (const row of rows) {
    if (!isChanged(row)) continue;
    const name = row.name.trim();
    if (!name) found[row.path] = "empty";
    else if (NOT_IN_NAMES.test(name) || name.startsWith(".")) found[row.path] = "forbidden";
    else if ((wanted.get(key(row))?.length ?? 0) > 1) found[row.path] = "same_name";
  }
  return found;
}

// ------------------------------------------------------------- Many at once

/** A name once a text is replaced in it: no double space is left. */
export function replaced(name: string, find: string, by: string): string {
  if (!find || !name.includes(find)) return name;
  return name
    .replaceAll(find, () => by)
    .replace(/ {2,}/g, " ")
    .trim();
}

/** The number of the file at a place: "S08E01", as wide as the last one. */
export function numbered(before: string, first: number, place: number, count: number): string {
  const width = Math.max(2, String(first + count - 1).length);
  return before + String(first + place).padStart(width, "0");
}

// ------------------------------------------------------------- Drafts

// The names written and not given yet, by item: they are still there when
// the user comes back to the page.
const drafts = new Map<string, Record<string, string>>();

export const draftsOf = (item: string) => drafts.get(item) ?? {};

export function keepDrafts(item: string, rows: Row[]): void {
  const written = rows.filter(isChanged).map((row) => [row.path, row.name]);
  if (written.length) drafts.set(item, Object.fromEntries(written));
  else drafts.delete(item);
}
