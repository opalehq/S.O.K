import { describe, expect, it } from "vitest";
import { lastRename, type Operation } from "./history";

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
