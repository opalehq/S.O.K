import { describe, expect, it } from "vitest";
import { countFacts } from "./library.svelte";

describe("countFacts", () => {
  const counts = { movies: 12, series: 2, episodes: 30, tracks: 0, books: 0, games: 0 };

  it("gives every media type without a filter", () => {
    expect(countFacts(counts)).toHaveLength(5);
  });

  it("keeps only the types shown, in the order of the menu", () => {
    const facts = countFacts(counts, [], ["tv", "movies"]);
    expect(facts.map((fact) => fact.value)).toEqual(["12", "2 · 30 episodes"]);
  });
});
