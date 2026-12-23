import { describe, expect, it } from "vitest";

import {
  draftsOf,
  filtered,
  isChanged,
  keepDrafts,
  numbered,
  problemsOf,
  replaced,
  rowsOf,
  seasonsOf,
} from "./byHand";

const FOLDER = "/tv/Worlds/Saison 8 (2018)/";
const rows = (...names: string[]) =>
  rowsOf(names.map((name) => ({ path: FOLDER + name, season: 8, follow: 0 })));

describe("the rows", () => {
  it("cut the extension, and sort the numbers", () => {
    const found = rows("Day 10.mkv", "Day 2 - a.b.mp4", "none");
    expect(found.map((row) => [row.old, row.extension])).toEqual([
      ["Day 2 - a.b", ".mp4"],
      ["Day 10", ".mkv"],
      ["none", ""],
    ]);
    expect(found[0].folder).toBe(FOLDER);
  });

  it("are not changed by a space around", () => {
    const [row] = rows("A.mkv");
    row.name = " A ";
    expect(isChanged(row)).toBe(false);
    row.name = "";
    expect(isChanged(row)).toBe(true);
  });

  it("have their seasons in order, none last", () => {
    const files = [null, 8, 0, 7, 8].map((season, n) => ({
      path: `/a/${n}.mkv`,
      season,
      follow: 0,
    }));
    expect(seasonsOf(rowsOf(files))).toEqual([0, 7, 8, null]);
  });

  it("are found by their name or the one before, without accents", () => {
    const found = rows("Élan.mkv", "B.mkv");
    found.find((row) => row.old === "Élan")!.name = "New";
    expect(filtered(found, "elan")).toHaveLength(1);
    expect(filtered(found, "new")).toHaveLength(1);
    expect(filtered(found, " ")).toHaveLength(2);
  });

  it("keep what was written when the page is left", () => {
    const found = rows("A.mkv", "B.mkv");
    found[0].name = "New";
    keepDrafts("x", found);
    expect(draftsOf("x")).toEqual({ [`${FOLDER}A.mkv`]: "New" });
    found[0].name = "A";
    keepDrafts("x", found);
    expect(draftsOf("x")).toEqual({});
  });
});

describe("the problems", () => {
  const of = (names: Record<string, string>) => {
    const found = rows(...Object.keys(names));
    for (const row of found) row.name = names[row.old + row.extension];
    return Object.fromEntries(
      Object.entries(problemsOf(found)).map(([path, code]) => [path.slice(FOLDER.length), code]),
    );
  };

  it("are empty names, forbidden signs and hidden files", () => {
    expect(of({ "A.mkv": " ", "B.mkv": "a:b", "C.mkv": ".c", "D.mkv": "fine" })).toEqual({
      "A.mkv": "empty",
      "B.mkv": "forbidden",
      "C.mkv": "forbidden",
    });
  });

  it("are two files of one name, told on the one that changes", () => {
    expect(of({ "A.mkv": "b", "B.mkv": "B" })).toEqual({ "A.mkv": "same_name" });
    expect(of({ "A.mkv": "X", "B.mkv": "x" })).toEqual({
      "A.mkv": "same_name",
      "B.mkv": "same_name",
    });
  });

  it("are not names exchanged, nor another extension", () => {
    expect(of({ "A.mkv": "B", "B.mkv": "A" })).toEqual({});
    expect(of({ "A.mkv": "X", "B.mp4": "X" })).toEqual({});
  });

  it("are not those of files left as they are", () => {
    expect(of({ "what?.mkv": "what?" })).toEqual({});
  });
});

describe("many names at once", () => {
  it("replace a text as it is written", () => {
    expect(replaced("Worlds 2018 Day 1 - KT", "Worlds 2018", "")).toBe("Day 1 - KT");
    expect(replaced("a.b.c", ".", " ")).toBe("a b c");
    expect(replaced("price", "price", "$& $1")).toBe("$& $1");
    // A name without the text keeps its own double space.
    expect(replaced("a  b", "x", "y")).toBe("a  b");
  });

  it("number as wide as the last one", () => {
    expect(numbered("S08E", 1, 0, 24)).toBe("S08E01");
    expect(numbered("S08E", 1, 0, 122)).toBe("S08E001");
    expect(numbered("", 95, 9, 10)).toBe("104");
  });
});
