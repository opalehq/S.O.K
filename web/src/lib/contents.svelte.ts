// Everything the library holds (GET /api/library/items), for the posters of
// the Library page. The findings of the check stay in library.svelte.ts:
// each one names its item.

import { api } from "./api";
import { i18n, t, tn } from "./i18n.svelte";
import type { Finding, MissingEpisode, MissingTrack } from "./library.svelte";

export type ItemType = "movies" | "tv" | "music" | "books";
export const ITEM_TYPES: ItemType[] = ["movies", "tv", "music", "books"];

/** What is known of the quality of a file (sok/library/contents.py). */
export interface HeldQuality {
  /** A video. */
  resolution?: string;
  hdr?: string;
  codec?: string;
  /** A track or a book: "FLAC", "EPUB". */
  format?: string;
  bits?: number;
  /** In Hz. */
  rate?: number;
  /** In kbit/s. */
  bitrate?: number;
}

export interface Item {
  id: string;
  media_type: ItemType;
  title: string;
  year: number | null;
  /** The artist of an album, the author of a book. */
  by: string;
  folder: string | null;
  /** The folders of a series: two when it is on two disks. */
  folders?: string[];
  poster: string | null;
  /** A series whose episodes a service told, every season. */
  known: boolean;
  size: number;
  files: number;
  quality: HeldQuality;
  /** How many episodes, tracks or volumes, by season or disc. */
  seasons: Record<string, number>;
}

export interface HeldFile {
  path: string;
  size: number;
  title: string;
  season: number | null;
  numbers: number[];
  quality: HeldQuality;
}

export interface ItemDetails extends Item {
  held: HeldFile[];
  /** Of a movie, when it could be read. */
  languages: { audio: string[]; subtitles: string[] } | null;
}

const state = $state<{ items: Partial<Record<ItemType, Item[]>> }>({ items: {} });

export const contents = {
  of(type: ItemType): Item[] | null {
    return state.items[type] ?? null;
  },
};

/** Load the items of a media type again. */
export async function loadItems(type: ItemType): Promise<void> {
  const answer = await api<{ items: Item[] }>(`/api/library/items?media_type=${type}`);
  state.items = { ...state.items, [type]: answer.items };
}

export function loadItem(id: string): Promise<ItemDetails> {
  return api<ItemDetails>(`/api/library/items/${id}`);
}

let asked: { type: ItemType; id: string } | null = null;

/** The Library page opens on this item the next time it shows. */
export function openLater(item: { id: string; media_type: ItemType }): void {
  asked = { type: item.media_type, id: item.id };
}

/** The item of openLater(), once. */
export function askedItem(): { type: ItemType; id: string } | null {
  const found = asked;
  asked = null;
  return found;
}

// ------------------------------------------------------------- Order

export type SortKey = "title" | "by" | "year" | "size" | "quality";

/** A title as a shelf sorts it, and as a search reads it: without accents. */
function plain(text: string): string {
  return text
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase();
}

function qualityRank(quality: HeldQuality): number {
  const lines = parseInt(quality.resolution ?? "0", 10);
  if (lines) return lines * 10 + (quality.hdr ? 1 : 0);
  const lossless = ["FLAC", "ALAC", "WAV", "AIFF", "AIF", "APE", "WV", "DSF"];
  if (quality.format && lossless.includes(quality.format)) {
    return 1e6 + (quality.bits ?? 0) * 1000 + (quality.rate ?? 0) / 1000;
  }
  return quality.bitrate ?? 0;
}

/** The items whose title or artist holds every word, in order. */
export function sortItems(items: Item[], sort: SortKey, words = ""): Item[] {
  const wanted = plain(words).split(/\s+/).filter(Boolean);
  const kept = wanted.length
    ? items.filter((item) => {
        const text = plain(`${item.title} ${item.by} ${item.year ?? ""}`);
        return wanted.every((word) => text.includes(word));
      })
    : [...items];
  const collator = new Intl.Collator(i18n.language, { numeric: true, sensitivity: "base" });
  const byTitle = (a: Item, b: Item) =>
    collator.compare(a.title, b.title) || (a.year ?? 0) - (b.year ?? 0);
  const orders: Record<SortKey, (a: Item, b: Item) => number> = {
    title: byTitle,
    // Without an artist or an author: last.
    by: (a, b) => Number(!a.by) - Number(!b.by) || collator.compare(a.by, b.by),
    year: (a, b) => (b.year ?? 0) - (a.year ?? 0),
    size: (a, b) => b.size - a.size,
    quality: (a, b) => qualityRank(b.quality) - qualityRank(a.quality),
  };
  return kept.sort((a, b) => orders[sort](a, b) || byTitle(a, b));
}

// ------------------------------------------------------------- Texts

const sum = (numbers: number[]) => numbers.reduce((a, b) => a + b, 0);

/** The episodes, tracks or volumes an item lacks, told by its findings. */
export function missingOf(findings: Finding[]): number {
  return sum(
    findings
      .filter((f) => ["missing_episodes", "missing_tracks", "missing_volumes"].includes(f.kind))
      .map((f) => f.details.missing?.length ?? 0),
  );
}

/** "60 of 62" when what is missing is known, else "26 of 26" for a series a
 * service told, else null. */
export function heldOf(item: Item, findings: Finding[]): string | null {
  const held = sum(Object.values(item.seasons));
  const missing = missingOf(findings);
  // A season numbered otherwise was not compared: the total is not known.
  if (findings.some((f) => f.details.not_compared?.length)) return null;
  if (!held || !(missing || item.known)) return null;
  return t("web_library_x_of_y", "{n} of {total}", { n: held, total: held + missing });
}

/** "2160p · HDR · HEVC", "FLAC · 24 bit · 96 kHz", "MP3 · 320 kbit/s". */
export function qualityText(quality: HeldQuality): string {
  const parts: string[] = [];
  for (const word of [quality.resolution, quality.hdr, quality.codec, quality.format]) {
    if (word) parts.push(word);
  }
  const number = new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 1 });
  if (quality.bits) {
    parts.push(t("web_library_bits", "{n} bit", { n: quality.bits }));
    if (quality.rate) parts.push(`${number.format(quality.rate / 1000)} kHz`);
  } else if (quality.bitrate) {
    parts.push(`${number.format(quality.bitrate)} kbit/s`);
  }
  return parts.join(" · ");
}

/** The same in a few letters, under a poster: "2160p HDR", "FLAC 24/96". */
export function shortQuality(quality: HeldQuality): string {
  if (quality.resolution) return [quality.resolution, quality.hdr].filter(Boolean).join(" ");
  if (quality.bits && quality.rate) {
    return `${quality.format} ${quality.bits}/${Math.floor(quality.rate / 1000)}`;
  }
  if (quality.bitrate) return `${quality.format} ${quality.bitrate}`;
  return quality.format ?? "";
}

/** The line under a poster: what counts the most for its media type. */
export function posterLine(item: Item, findings: Finding[]): string {
  const held = sum(Object.values(item.seasons));
  if (item.media_type === "tv") {
    return (
      heldOf(item, findings) ??
      tn("web_library_n_episodes", held || item.files, "{n} episode", "{n} episodes")
    );
  }
  const quality = shortQuality(item.quality);
  if (item.media_type === "books" && held) {
    const volumes = tn("web_library_n_volumes", held, "{n} volume", "{n} volumes");
    return quality ? `${volumes} · ${quality}` : volumes;
  }
  return quality;
}

/** What to look at on an item, in a few words; "" for nothing. Two formats
 * of a book or a series numbered otherwise are no problem: no mark. */
export function markOf(findings: Finding[]): string {
  const real = findings.filter((f) => !f.left && !["formats", "not_compared"].includes(f.kind));
  if (!real.length) return "";
  const kinds = new Set(real.map((f) => f.kind));
  if (kinds.size > 1) {
    return tn("web_library_n_points", real.length, "{n} point", "{n} points");
  }
  const missing = missingOf(real);
  switch (real[0].kind) {
    case "duplicate":
      return t("web_library_mark_duplicate", "Duplicate");
    case "name_format":
      return tn("web_library_mark_names", real.length, "{n} name to fix", "{n} names to fix");
    case "wrong_season_folder":
      return tn("web_library_mark_moves", real.length, "{n} to move", "{n} to move");
    case "missing_episodes":
      return tn(
        "web_library_episodes_missing",
        missing,
        "{n} episode missing",
        "{n} episodes missing",
      );
    case "missing_tracks":
      return tn("web_library_tracks_missing", missing, "{n} track missing", "{n} tracks missing");
    case "missing_volumes":
      return tn(
        "web_library_volumes_missing",
        missing,
        "{n} volume missing",
        "{n} volumes missing",
      );
    case "suspect_flac":
      return t("web_library_mark_suspect", "Suspect FLAC");
    case "unidentified":
      return t("web_library_act_ident", "To identify");
    default:
      return tn("web_library_n_points", real.length, "{n} point", "{n} points");
  }
}

// ----------------------------------------------------------- Seasons

export interface Entry {
  number: number | null;
  title: string;
  /** null: missing. */
  size: number | null;
  path: string | null;
  quality: HeldQuality;
}

export interface Season {
  /** null: files whose name has no season. */
  season: number | null;
  held: number;
  missing: number;
  size: number;
  entries: Entry[];
}

/** The files of an item by season (or disc), with what is missing in its
 * place. The tracks of one disc and the volumes make one season, null. */
export function seasonsOf(item: ItemDetails, findings: Finding[]): Season[] {
  const discs = new Set(item.held.map((file) => file.season ?? 1));
  const flat = item.media_type === "books" || (item.media_type === "music" && discs.size < 2);
  const seasons = new Map<number | null, Season>();
  const at = (season: number | null): Season => {
    const key = flat ? null : season;
    if (!seasons.has(key)) {
      seasons.set(key, { season: key, held: 0, missing: 0, size: 0, entries: [] });
    }
    return seasons.get(key)!;
  };
  const numbers = new Map<Season, Set<number>>();
  for (const file of item.held) {
    const season = at(file.season);
    season.size += file.size;
    season.entries.push({
      number: file.numbers[0] ?? null,
      title: file.title,
      size: file.size,
      path: file.path,
      quality: file.quality,
    });
    const seen = numbers.get(season) ?? new Set<number>();
    file.numbers.forEach((n) => seen.add(n));
    numbers.set(season, seen);
  }
  for (const [season, seen] of numbers) season.held = seen.size;
  const lack = (season: number | null, number: number, title: string) => {
    const one = at(season);
    one.missing += 1;
    one.entries.push({ number, title, size: null, path: null, quality: {} });
  };
  for (const finding of findings) {
    const missing = finding.details.missing ?? [];
    if (finding.kind === "missing_episodes") {
      for (const m of missing as MissingEpisode[]) lack(m.season, m.episode, m.title);
    } else if (finding.kind === "missing_tracks") {
      for (const m of missing as MissingTrack[]) lack(m.disc, m.number, m.title);
    } else if (finding.kind === "missing_volumes") {
      for (const n of missing as number[]) lack(null, n, "");
    }
  }
  const last = Number.MAX_SAFE_INTEGER;
  const list = [...seasons.values()].sort((a, b) => (a.season ?? last) - (b.season ?? last));
  for (const season of list) {
    season.entries.sort((a, b) => (a.number ?? last) - (b.number ?? last));
  }
  return list;
}

/** The findings of the files of one season. */
export function findingsOf(season: Season, findings: Finding[]): Finding[] {
  const paths = new Set(season.entries.map((entry) => entry.path));
  return findings.filter((f) => f.files.some((file) => paths.has(file.path)));
}
