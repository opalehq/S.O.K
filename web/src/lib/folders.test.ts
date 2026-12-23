import { describe, expect, it } from "vitest";
import { foldersText, listText, sourcesOf } from "./folders";

const counted = (n: number) => `your ${n} source folders`;

describe("sourcesOf", () => {
  const sources = ["/dl/a", "/dl/b", "/dl/c/"];

  it("keeps the sources that hold a path, in the order of the settings", () => {
    expect(sourcesOf(["/dl/c/x.mkv", "/dl/a/sub/y.mkv"], sources)).toEqual(["/dl/a", "/dl/c/"]);
  });

  it("never takes a folder whose name only starts the same", () => {
    expect(sourcesOf(["/dl/ab/x.mkv"], sources)).toEqual([]);
  });

  it("gives a path in two nested sources to the deeper one", () => {
    expect(sourcesOf(["/dl/a/in/x.mkv"], ["/dl/a", "/dl/a/in"])).toEqual(["/dl/a/in"]);
  });

  it("reads Windows paths", () => {
    expect(sourcesOf(["D:\\dl\\x.mkv"], ["D:\\dl", "E:\\dl"])).toEqual(["D:\\dl"]);
  });
});

describe("foldersText", () => {
  it("lists one or two folders", () => {
    expect(foldersText(["/a"], "en", counted)).toBe("/a");
    expect(foldersText(["/a", "/b"], "en", counted)).toBe("/a and /b");
  });

  it("counts three folders and more", () => {
    expect(foldersText(["/a", "/b", "/c"], "en", counted)).toBe("your 3 source folders");
  });
});

describe("listText", () => {
  it("lists every folder", () => {
    expect(listText(["/a", "/b", "/c"], "fr")).toBe("/a, /b et /c");
  });
});
