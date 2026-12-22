import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Operation } from "../lib/history";
import type { Rename } from "../lib/renames.svelte";
import type { Row } from "../lib/rows";
import type { Summary } from "../lib/scan.svelte";

type Server = typeof import("./server");

let server: Server;

/** Each test starts a new visit: a new state, as when the page is loaded. */
beforeEach(async () => {
  vi.useFakeTimers();
  vi.resetModules();
  server = await import("./server");
});

afterEach(() => {
  vi.useRealTimers();
});

/** Call a route, letting the time of the demo pass. */
async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const answer = server.demoApi<T>(path, { method, body });
  await vi.advanceTimersByTimeAsync(1000);
  return answer;
}

/** Let the analysis or the rename that runs end. */
async function finish(): Promise<void> {
  await vi.advanceTimersByTimeAsync(10_000);
}

const rows = async (type: string) => (await call<{ rows: Row[] }>(`/api/rows?type=${type}`)).rows;
const summary = () => call<Summary>("/api/scans/current");

describe("demo server", () => {
  it("renames the Ready rows, then an undo and an analysis bring them back", async () => {
    const before = await rows("movies");
    const ready = before.filter((row) => row.status === "ok");
    expect(ready.length).toBeGreaterThan(0);

    await call("/api/renames", "POST", { type: "movies" });
    await finish();
    const { rename } = await call<{ rename: Rename }>("/api/renames/current");
    expect(rename.status).toBe("done");
    expect(rename.result?.renamed).toBe(ready.length);
    expect(rename.result?.subtitles).toBe(1);
    expect(await rows("movies")).toHaveLength(before.length - ready.length);

    const [operation] = (await call<{ operations: Operation[] }>("/api/history")).operations;
    expect(operation.media_type).toBe("movies");
    expect(operation.files[0].target).toMatch(/^\/media\/Movies\//);
    await call(`/api/history/${operation.id}/undo`, "POST", {});
    await call("/api/scans", "POST");
    await finish();
    expect(await rows("movies")).toHaveLength(before.length);
  });

  it("gives a row the names of the candidate picked", async () => {
    const office = (await rows("tv")).find((row) => row.title === "The Office")!;
    expect(office.status).toBe("ambiguous");
    const picked = await call<Row>(`/api/rows/${office.id}`, "PATCH", { selected: 1 });
    expect(picked.status).toBe("ok");
    expect(picked.selected).toBe(1);
    expect(picked.files[0].new_name).not.toBe(office.files[0].new_name);
  });

  it("finds the searches of the recording, and nothing else", async () => {
    const book = (await rows("books")).find((row) => row.status === "missing")!;
    const found = await call<Row>(`/api/rows/${book.id}/search`, "POST", {
      query: "le petit prince",
    });
    expect(found.candidates.length).toBeGreaterThan(0);
    const nothing = await call<Row>(`/api/rows/${book.id}/search`, "POST", { query: "xyz" });
    expect(nothing.status).toBe("missing");
    expect(nothing.candidates).toHaveLength(0);
  });

  it("keeps the type given to a file to check", async () => {
    const [item] = (await summary()).to_check;
    const games = (await rows("games")).length;
    await call("/api/to-check", "POST", { path: item.path, kind: item.kind });
    expect(await rows("games")).toHaveLength(games + 1);
    await call("/api/scans", "POST");
    await finish();
    expect((await summary()).to_check).toHaveLength(0);
    expect(await rows("games")).toHaveLength(games + 1);
  });

  it("sorts the file that arrives during the visit", async () => {
    await vi.advanceTimersByTimeAsync(40_000);
    await finish();
    const [operation] = (await call<{ operations: Operation[] }>("/api/history")).operations;
    expect(operation.auto).toBe(true);
    expect(operation.files[0].source).toMatch(/Oppenheimer/);
    const watch = await call<{ last_run: { renamed: number } }>("/api/watch");
    expect(watch.last_run.renamed).toBe(1);
  });

  it("refuses a folder that is not a path", async () => {
    const refused = expect(
      server.demoApi("/api/settings", {
        method: "PATCH",
        body: { folders: { movies: ["movies"] } },
      }),
    ).rejects.toMatchObject({ code: "invalid_folder" });
    await vi.advanceTimersByTimeAsync(1000);
    await refused;
  });

  it("keeps the notification settings of the visit", async () => {
    type Settings = import("../lib/settings.svelte").SettingsData;
    const saved = await call<Settings>("/api/settings", "PATCH", {
      notifications: { ntfy_topic: "sok-7f3k", telegram_token: "1:abc" },
      notify_prefs: { ntfy: { delivery: "daily", daily_at: "21:00" } },
    });

    expect(saved.notifications.ntfy).toMatchObject({ topic: "sok-7f3k", set: true });
    expect(saved.notifications.telegram).toMatchObject({ token_set: true, set: false });
    expect(saved.notify_prefs.ntfy).toMatchObject({ delivery: "daily", daily_at: "21:00" });
    expect(saved.notify_prefs.discord.delivery).toBe("now");
    const chats = await call<{ chats: unknown[]; error: string | null }>(
      "/api/settings/telegram-chats",
      "POST",
      {},
    );
    expect(chats).toEqual({ chats: [], error: null });
  });

  it("adds a subtitle to a movie of the library, then removes it", async () => {
    type Found = import("../lib/addSubtitles").FoundSubtitles;
    type Items = { items: import("../lib/contents.svelte").Item[] };
    const { items } = await call<Items>("/api/library/items?media_type=movies");
    const { id } = items.find((one) => one.title === "Amélie")!;
    const { held } = await call<import("../lib/contents.svelte").ItemDetails>(
      `/api/library/items/${id}`,
    );
    const query = new URLSearchParams({ path: held[0].path, language: "fr" });
    const found = await call<Found>(`/api/library/items/${id}/subtitles?${query}`);
    expect(found.subtitles.map((one) => one.sure)).toEqual([true, false, false, false]);

    const added = await call<{ operation: string; place: string }>(
      `/api/library/items/${id}/subtitles`,
      "POST",
      { path: held[0].path, language: "fr", file_id: 1 },
    );

    expect(added.place).toBe("beside");
    type History = { operations: import("../lib/history").Operation[] };
    const last = async () => (await call<History>("/api/history")).operations[0];
    expect(await last()).toMatchObject({ id: added.operation, kind: "subtitle", undone: false });
    await call(`/api/history/${added.operation}/undo`, "POST", {});
    expect((await last()).undone).toBe(true);
  });

  it("finds by hand the album of a point to identify", async () => {
    type Summary = import("../lib/library.svelte").LibrarySummary;
    const findings = async () => (await call<Summary>("/api/library")).report!.findings;
    const air = (await findings()).find((f) => f.id === "air")!;
    expect(air.details.candidates).toEqual([]);

    const answer = await call<Summary & { search: string }>("/api/library/search", "POST", {
      id: "air",
      artist: "Air",
      album: "Moon Safari (Live)",
    });

    expect(answer.search).toBe("done");
    const searched = answer.report!.findings.find((f) => f.id === "air")!.details.searched!;
    expect(searched.map((c) => c.source)).toEqual(["deezer", "musicbrainz"]);
    await call("/api/library/choose", "POST", { id: "air", candidate: 1, searched: true });
    expect((await findings()).some((f) => f.id === "air")).toBe(false);
  });
});
