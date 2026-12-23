// The sort key (server/api/sort_now.py): what a download client sends with the
// name of a download that is finished, and the command that does it.

import { api } from "./api";

export type Client = "qbittorrent" | "transmission" | "other";

/** When the key was made; null without one. */
export async function loadSortKey(): Promise<string | null> {
  return (await api<{ created: string | null }>("/api/sort-key")).created;
}

/** A new key, given this once; the one before no longer works. */
export function makeSortKey(): Promise<{ key: string; created: string }> {
  return api("/api/sort-key", { method: "POST" });
}

export async function removeSortKey(): Promise<void> {
  await api("/api/sort-key", { method: "DELETE" });
}

/** The command a client runs when a download ends. qBittorrent writes the
 * path in place of %F, Transmission gives the name to its script. */
export function sortCommand(client: Client, key: string, address: string, name = "NAME"): string {
  const given = { qbittorrent: "%F", transmission: "$TR_TORRENT_NAME", other: name }[client];
  const url = `${address.replace(/\/+$/, "")}/api/sort-now`;
  const command = `curl -H "X-Api-Key: ${key}" --data-urlencode "name=${given}" ${url}`;
  return client === "transmission" ? `#!/bin/sh\n${command}` : command;
}
