import { describe, expect, it } from "vitest";

import { previewJson, previewMessages, type LastSorting } from "./notifyPreview";
import type { NotifyPref } from "./settings.svelte";

const LAST: LastSorting = {
  tab: "Movies",
  auto: true,
  names: ["Dune (2021).mkv", "Heat (1995).mkv", "Alien (1979).mkv", "Arrival (2016).mkv"],
  at: "18:42",
};

const PREF: NotifyPref = {
  events: ["renamed", "seedbox"],
  media: ["movies"],
  detail: "long",
  delivery: "now",
  daily_at: "20:00",
  quiet: false,
  quiet_from: "23:00",
  quiet_to: "08:00",
  mention: "@here",
};

describe("notification preview", () => {
  it("shows the sorting, then a problem with its mention", () => {
    const [sorting, problem] = previewMessages(LAST, PREF, "https://sok.example/", true);

    expect(sorting.title).toBe("Files sorted automatically: 4");
    expect(sorting.names).toHaveLength(3);
    expect(sorting.more).toBe("…and 1 more");
    expect(sorting.link).toBe("https://sok.example/history");
    expect(problem.problem).toBe(true);
    expect(problem.mention).toBe("@here");
  });

  it("shows the summary a target waits for, and only its events", () => {
    const messages = previewMessages(
      LAST,
      { ...PREF, delivery: "daily", events: ["renamed"] },
      "",
      false,
    );

    expect(messages).toHaveLength(1);
    expect(messages[0].title).toBe("Today on S.O.K");
    expect(messages[0].at).toBe("20:00");
    expect(messages[0].link).toBe("");
  });

  it("gives the JSON of the webhook as the server sends it", () => {
    const json = JSON.parse(
      previewJson(LAST, "movies", [{ from: "dune.mkv", to: "Dune (2021).mkv" }], ""),
    );

    expect(json).toEqual({
      event: "renamed",
      media_type: "movies",
      auto: true,
      renamed: 4,
      files: [{ from: "dune.mkv", to: "Dune (2021).mkv" }],
    });
  });
});
