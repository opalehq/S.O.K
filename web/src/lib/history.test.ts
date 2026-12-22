import { describe, expect, it } from "vitest";
import { lastRename, subtitleLanguages, suspectFiles, type Operation } from "./history";

function op(id: string, extra: Partial<Operation> = {}): Operation {
  return {
    id,
    kind: "movie",
    media_type: "movies",
    date: "2026-12-21T10:00:00+00:00",
    files: [],
    undone: false,
    ...extra,
  } as Operation;
}

describe("lastRename", () => {
  it("skips the undone ones, the library fixes and the copies sent to the trash", () => {
    const list = [
      op("a", { kind: "discard" }),
      op("b", { kind: "library" }),
      op("s", { kind: "subtitle" }),
      op("c", { undone: true }),
      op("d"),
    ];
    expect(lastRename(list)?.id).toBe("d");
  });

  it("keeps to a media type when one is given", () => {
    const list = [op("a", { kind: "episode", media_type: "tv" }), op("b")];
    expect(lastRename(list)?.id).toBe("a");
    expect(lastRename(list, "movies")?.id).toBe("b");
    expect(lastRename(list, "music")).toBeNull();
  });
});

describe("suspectFiles", () => {
  it("leaves out the tracks put back, clean or not read yet", () => {
    const files = [
      { index: 0, flac: { status: "suspect" }, undone: false },
      { index: 1, flac: { status: "suspect" }, undone: true },
      { index: 2, flac: { status: "ok" }, undone: false },
      { index: 3, flac: { status: "pending" }, undone: false },
      { index: 4, flac: null, undone: false },
    ] as Operation["files"];
    expect(suspectFiles(op("a", { files })).map((file) => file.index)).toEqual([0]);
  });
});

describe("subtitleLanguages", () => {
  it("gathers the languages, but for the videos put back", () => {
    const operation = {
      files: [
        { index: 0, subtitles: { fr: "downloaded", en: "waiting" }, undone: false },
        { index: 1, subtitles: { fr: "downloaded", de: "not_found" }, undone: false },
        { index: 2, subtitles: { es: "downloaded" }, undone: true },
        { index: 3, undone: false },
      ],
    } as unknown as Operation;
    expect(subtitleLanguages(operation)).toEqual({
      downloaded: ["fr"],
      waiting: ["en"],
      not_found: ["de"],
    });
  });
});
