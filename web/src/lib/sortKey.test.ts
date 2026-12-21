import { expect, test } from "vitest";

import { sortCommand } from "./sortKey";

test("each client gives the name its own way", () => {
  expect(sortCommand("qbittorrent", "k", "http://nas:8080/")).toBe(
    'curl -H "X-Api-Key: k" --data-urlencode "name=%F" http://nas:8080/api/sort-now',
  );
  expect(sortCommand("transmission", "k", "http://nas:8080")).toBe(
    '#!/bin/sh\ncurl -H "X-Api-Key: k" --data-urlencode "name=$TR_TORRENT_NAME" http://nas:8080/api/sort-now',
  );
  expect(sortCommand("other", "k", "http://nas", "NOM")).toContain('"name=NOM"');
});
