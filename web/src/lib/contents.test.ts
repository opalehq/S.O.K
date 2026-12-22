import { describe, expect, it } from "vitest";

import { itemOf, listed, startContents } from "../demo/contents";
import {
  heldOf,
  markOf,
  missingOf,
  posterLine,
  qualityText,
  seasonsOf,
  shortQuality,
  sortItems,
} from "./contents.svelte";
import type { Finding, MissingEpisode } from "./library.svelte";

const items = startContents();
const get = (id: string) => items.find((one) => one.id === `item-${id}`)!;
const titles = (type: string, sort: Parameters<typeof sortItems>[1], words = "") =>
  sortItems(items.filter((one) => one.media_type === type).map(listed), sort, words).map(
    (one) => one.title,
  );

const finding = (rest: Partial<Finding>): Finding => ({
  id: "f",
  kind: "duplicate",
  media_type: "movies",
  title: "",
  folder: null,
  target: null,
  files: [],
  ready: false,
  details: {},
  left: false,
  ...rest,
});

const missing = finding({
  kind: "missing_episodes",
  media_type: "tv",
  details: {
    missing: [
      { season: 1, episode: 5, title: "Gray Matter" },
      { season: 6, episode: 1, title: "" },
    ] as MissingEpisode[],
  },
});

describe("the order and the search", () => {
  it("sorts by title, size and quality", () => {
    expect(titles("tv", "title")).toEqual(["Breaking Bad", "Dark", "Dark Matter", "The Office"]);
    expect(titles("tv", "size")[0]).toBe("Breaking Bad");
    expect(titles("music", "quality").slice(0, 2)).toEqual([
      "Random Access Memories",
      "The Dark Side of the Moon",
    ]);
    expect(titles("music", "quality").at(-1)).toBe("Moon Safari (Live)");
  });

  it("puts a book without an author last", () => {
    expect(titles("books", "by").slice(-2)).toEqual(["Akira", "Astérix"]);
  });

  it("finds without accents, by any word", () => {
    expect(titles("movies", "title", "amelie")).toEqual(["Amélie"]);
    expect(titles("music", "title", "punk disc")).toEqual(["Discovery"]);
    expect(titles("movies", "title", "nothing")).toEqual([]);
  });
});

describe("the texts of an item", () => {
  it("tells the quality", () => {
    expect(qualityText({ resolution: "2160p", hdr: "HDR", codec: "HEVC" })).toBe(
      "2160p · HDR · HEVC",
    );
    expect(shortQuality({ format: "FLAC", bits: 24, rate: 96000 })).toBe("FLAC 24/96");
    expect(shortQuality({ format: "MP3", bitrate: 320 })).toBe("MP3 320");
    expect(shortQuality({})).toBe("");
  });

  it("counts what a series lacks only when it is known", () => {
    const office = get("office");
    expect(heldOf(office, [])).toBeNull();
    expect(heldOf(get("dark"), [])).toBe("26 of 26");
    expect(missingOf([missing])).toBe(2);
    expect(heldOf(office, [missing])).toBe("26 of 28");
    const other = finding({ kind: "not_compared", details: { not_compared: [2] } });
    expect(heldOf(get("dark"), [other])).toBeNull();
    expect(posterLine(get("akira"), [])).toContain("CBZ");
  });

  it("marks what is to look at, not what was left", () => {
    expect(markOf([])).toBe("");
    expect(markOf([finding({})])).toBe("Duplicate");
    expect(markOf([finding({ left: true })])).toBe("");
    expect(markOf([finding({ kind: "formats" })])).toBe("");
    expect(markOf([finding({}), finding({ kind: "name_format" })])).toContain("2");
  });
});

describe("the seasons", () => {
  it("puts the missing episodes in their place", () => {
    const seasons = seasonsOf(get("breaking"), [missing]);
    expect(seasons.map((one) => one.season)).toEqual([1, 2, 3, 4, 5, 6]);
    expect(seasons[0].held).toBe(5);
    expect(seasons[0].missing).toBe(1);
    expect(seasons[0].entries.map((one) => one.number)).toEqual([1, 2, 3, 4, 5, 7]);
    expect(seasons[0].entries[4]).toMatchObject({ title: "Gray Matter", size: null });
    expect(seasons[5]).toMatchObject({ held: 0, missing: 1 });
  });

  it("makes one season of the tracks of one disc", () => {
    const lost = finding({
      kind: "missing_tracks",
      details: { missing: [{ disc: 1, number: 8, title: "Get Lucky" }] },
    });
    const seasons = seasonsOf(get("ram"), [lost]);
    expect(seasons).toHaveLength(1);
    expect(seasons[0].entries[7].title).toBe("Get Lucky");
  });

  it("ties a finding of the demo to its item", () => {
    const folder = finding({ folder: "/media/Books/Astérix" });
    expect(itemOf(folder, items)).toBe("item-asterix");
    expect(itemOf(finding({ folder: "/media/none" }), items)).toBeNull();
  });
});
