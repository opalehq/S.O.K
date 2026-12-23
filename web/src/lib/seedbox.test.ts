import { expect, test } from "vitest";

import { splitItems } from "./seedbox.svelte";

const items = ["Dune", "Album", "Alien"].map((name) => ({ name, files: 1, size: 1 }));

test("what is shown and not chosen is left", () => {
  expect(splitItems(items, ["Album"])).toEqual({ fetch: ["Album"], leave: ["Dune", "Alien"] });
  expect(splitItems(items, [])).toEqual({ fetch: [], leave: ["Dune", "Album", "Alien"] });
});

test("a name no longer in the list is not sent", () => {
  expect(splitItems(items, ["Dune", "Gone"]).fetch).toEqual(["Dune"]);
});
