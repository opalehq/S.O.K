import { describe, expect, it } from "vitest";

import {
  blownUp,
  changeText,
  copiesLine,
  copiesStatus,
  filesToSort,
  qualityParts,
  rowVerdict,
  shortResolution,
  winner,
  type Copies,
  type Quality,
  type Verdict,
} from "./copies";
import type { Row } from "./rows";

function quality(part: Partial<Quality> = {}): Quality {
  return { resolution: 0, hdr: null, codec: 0, source: 0, read_from: "name", ...part };
}

function verdict(part: Partial<Verdict> = {}): Verdict {
  return {
    verdict: "better",
    reason: "resolution",
    new: quality({ resolution: 5, hdr: true, codec: 2, source: 4 }),
    old: quality({ resolution: 4, hdr: false, codec: 1, source: 5 }),
    old_path: "/movies/Dune (2021).mkv",
    trash: "/movies/.sok-trash/2026-12-04/Dune (2021).mkv",
    new_size: 10,
    old_size: 4,
    kept_subtitles: [],
    ...part,
  };
}

function row(files: (Verdict | null)[], copies: Partial<Copies> = {}): Row {
  return {
    id: 1,
    media_type: "movies",
    kind: "movie",
    title: null,
    query: "Dune",
    year: 2021,
    status: "ok",
    selected: 0,
    destination: 0,
    candidates: [],
    files: files.map((_, i) => ({
      path: `/dl/S01E0${i + 1}.mkv`,
      name: `S01E0${i + 1}.mkv`,
      new_name: null,
      error: null,
    })),
    episodes_found: null,
    copies: { state: "better", replace: false, answer: null, files, pack: {}, ...copies },
  };
}

describe("qualityParts", () => {
  it("writes what is known, nothing for what is not", () => {
    expect(qualityParts(verdict().new)).toEqual({
      resolution: "4K",
      image: "HDR",
      codec: "x265",
      source: "WEB-DL",
    });
    expect(qualityParts(quality())).toEqual({ resolution: "", image: "", codec: "", source: "" });
  });
});

describe("changeText", () => {
  it("gives the criterion that decided, old then new", () => {
    expect(changeText(verdict())).toBe("1080p → 4K");
    expect(changeText(verdict({ reason: "codec" }))).toBe("x264 → x265");
  });

  it("falls back to the resolution", () => {
    expect(changeText(verdict({ reason: "same" }))).toBe("1080p → 4K");
  });
});

describe("winner", () => {
  it("says which side is better on a criterion", () => {
    expect(winner(verdict(), "resolution")).toBe("new");
    expect(winner(verdict(), "source")).toBe("old");
    expect(winner(verdict({ new: quality({ resolution: 4 }) }), "resolution")).toBe("same");
    expect(winner(verdict({ old: quality() }), "image")).toBe("unknown");
  });
});

describe("copiesStatus and copiesLine", () => {
  it("say a better version waits for Replace", () => {
    const better = row([verdict()]);
    expect(copiesStatus(better)).toBe("replace");
    expect(copiesLine(better)).toEqual({ kind: "better", change: "1080p → 4K" });
  });

  it("say nothing once it is replaced", () => {
    expect(copiesStatus(row([verdict()], { replace: true }))).toBeNull();
  });

  it("say a copy already there, in its quality", () => {
    const left = row([verdict({ verdict: "not_better" })], { state: "left" });
    expect(copiesStatus(left)).toBe("left");
    expect(copiesLine(left)).toEqual({ kind: "in", quality: "1080p" });
    const same = row([verdict({ verdict: "not_better", reason: "same" })], { state: "left" });
    expect(copiesLine(same)).toEqual({ kind: "same" });
    const identical = row([verdict({ verdict: "not_better", reason: "identical" })], {
      state: "left",
    });
    expect(copiesStatus(identical)).toBe("left");
    expect(copiesLine(identical)).toEqual({ kind: "identical" });
  });

  it("say a copy whose old one is kept is left, whatever its verdict", () => {
    expect(copiesStatus(row([verdict()], { answer: false }))).toBe("left");
  });

  it("say an unknown quality is to pick", () => {
    const unsure = row([verdict({ verdict: "unsure" })], { state: "unsure" });
    expect(copiesStatus(unsure)).toBe("pick");
    expect(copiesLine(unsure)).toEqual({ kind: "unknown" });
  });
});

describe("filesToSort", () => {
  const pack = row([verdict(), null, verdict({ verdict: "not_better" })]);

  it("with Replace, takes the better and new files", () => {
    expect(filesToSort(pack, true).map((f) => f.name)).toEqual(["S01E01.mkv", "S01E02.mkv"]);
  });

  it("without, takes only the new ones of a partial pack", () => {
    expect(filesToSort(pack, false)).toEqual([]);
    const partial = row([null, verdict({ verdict: "not_better" })], { state: "partial" });
    expect(filesToSort(partial, false).map((f) => f.name)).toEqual(["S01E01.mkv"]);
  });

  it("Replace anyway takes every file of a row left", () => {
    const left = row([verdict({ verdict: "not_better" })], { state: "left" });
    expect(filesToSort(left, true)).toHaveLength(1);
  });
});

describe("a track", () => {
  const flac = (part: Partial<Verdict> = {}) =>
    verdict({
      reason: "format",
      new: quality({ format: "flac", lossless: true, read_from: "file" }),
      old: quality({ format: "mp3", lossless: false, read_from: "file" }),
      ...part,
    });

  it("tells its change by format", () => {
    expect(changeText(flac())).toBe("MP3 → FLAC");
  });

  it("says an album whose tracks are all better in one change", () => {
    expect(copiesLine(row([flac(), flac(), null]))).toEqual({
      kind: "better",
      change: "MP3 → FLAC",
    });
  });

  it("is a pack when its tracks differ", () => {
    const there = flac({ verdict: "not_better", reason: "same" });
    expect(copiesLine(row([flac(), there]))).toEqual({ kind: "pack" });
  });

  it("names the format the library has it in", () => {
    const left = flac({
      verdict: "not_better",
      new: quality({ format: "mp3", lossless: false }),
      old: quality({ format: "flac", lossless: true }),
    });
    expect(copiesLine(row([left], { state: "left" }))).toEqual({ kind: "in", quality: "FLAC" });
  });

  const lossless = (part: Partial<Quality>) => quality({ format: "flac", lossless: true, ...part });
  const cd = lossless({ bits: 16, sample_rate: 44100, real_bits: 16, real_rate: 44100 });

  it("tells the real resolution of two FLAC", () => {
    const hires = lossless({ bits: 24, sample_rate: 96000, real_bits: 24, real_rate: 96000 });
    const found = flac({ reason: "real", new: hires, old: cd });
    expect(changeText(found)).toBe("16/44.1 → 24/96");
    expect(changeText(found, "fr")).toBe("16/44,1 → 24/96");
    expect(blownUp(hires)).toBe(false);
  });

  it("knows a CD blown up, whose bits are not proven", () => {
    const fake = lossless({ bits: 24, sample_rate: 96000, real_bits: 0, real_rate: 44100 });
    expect(blownUp(fake)).toBe(true);
    expect(shortResolution(fake)).toBe("44.1 kHz");
  });

  it("says why two FLAC wait for the user", () => {
    for (const reason of ["old_suspect", "mixed"]) {
      const waiting = flac({ verdict: "unsure", reason, new: cd, old: cd });
      expect(copiesLine(row([waiting], { state: "unsure" }))).toEqual({ kind: reason });
    }
  });

  it("adds the sizes of an album for its before / after", () => {
    const shown = rowVerdict(row([flac({ old_size: 3 }), null, flac({ old_size: 5 })]));
    expect(shown?.old_size).toBe(8);
    expect(shown?.new_size).toBe(20);
  });
});
