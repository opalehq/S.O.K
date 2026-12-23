// The check of the library in the demo of the website: a report of the
// demo folders (the movies, series, albums and books of data.json), and
// the routes of /api/library. Nothing moves on any disk: a fix only adds an
// operation to the history of the demo.

import { ApiError } from "../lib/api";
import type { ItemDetails, ItemType } from "../lib/contents.svelte";
import type { FoundSubtitles } from "../lib/addSubtitles";
import type { Operation } from "../lib/history";
import type { Candidate, Finding, LibrarySummary, Running } from "../lib/library.svelte";
import { itemOf, listed, startContents, summed } from "./contents";

/** What the demo server lends to the library. */
export interface DemoContext {
  publish(type: string, payload: object): void;
  history: Operation[];
  busy(): boolean;
  /** A date as the history writes it, and as the jobs write it. */
  local(date: Date): string;
  utc(date: Date): string;
  /** Where a subtitle goes, as the settings of the demo say. */
  place(): FoundSubtitles["place"];
}

const DAY = 86_400_000;

function finding(
  partial: Omit<Finding, "files" | "folder" | "target" | "ready" | "left"> & Partial<Finding>,
): Finding {
  return { files: [], folder: null, target: null, ready: false, left: false, ...partial };
}

const file = (path: string, size: number) => ({ path, size, mtime: 0 });
const GB = 1_000_000_000;

function startFindings(): Finding[] {
  return [
    finding({
      id: "matrix",
      kind: "duplicate",
      media_type: "movies",
      title: "The Matrix (1999)",
      files: [
        file("/media/Movies 4K/The Matrix (1999)/The Matrix (1999) 2160p.mkv", 58 * GB),
        file("/media/Movies/The Matrix (1999)/The.Matrix.1999.1080p.BluRay.x264.mkv", 12 * GB),
      ],
      details: {
        items: [
          ["/media/Movies 4K/The Matrix (1999)/The Matrix (1999) 2160p.mkv"],
          ["/media/Movies/The Matrix (1999)/The.Matrix.1999.1080p.BluRay.x264.mkv"],
        ],
        keep: 0,
        same_data: false,
        poster: "/dXNAPwY7VrqMAo51EKhhCJfaGb5.jpg",
      },
      ready: true,
    }),
    finding({
      id: "inception",
      kind: "name_format",
      media_type: "movies",
      title: "inception.2010.1080p.bluray.mkv",
      files: [file("/media/Movies/Inception (2010)/inception.2010.1080p.bluray.mkv", 9 * GB)],
      target: "/media/Movies/Inception (2010)/Inception (2010).mkv",
      details: { format: "{title} ({year})", poster: "/xlaY2zyzMfkhk0HSC5VUwzoZPU1.jpg" },
      ready: true,
    }),
    finding({
      id: "breaking",
      kind: "missing_episodes",
      media_type: "tv",
      title: "Breaking Bad (2008)",
      folder: "/media/TV Shows/Breaking Bad (2008)",
      details: {
        seasons: [{ season: 1, source: "tmdb", aired: 7, owned: [1, 2, 3, 4, 7] }],
        missing: [
          { season: 1, episode: 5, title: "Gray Matter", air_date: "2008-02-24" },
          { season: 1, episode: 6, title: "Crazy Handful of Nothin'", air_date: "2008-03-02" },
        ],
        poster: "/anFx9aTOOYqgS3v7x3R84Kz67ly.jpg",
      },
    }),
    finding({
      id: "dark",
      kind: "wrong_season_folder",
      media_type: "tv",
      title: "Dark S02E01 Beginnings and Endings.mkv",
      files: [
        file("/media/TV Shows/Dark (2017)/Season 1/Dark S02E01 Beginnings and Endings.mkv", 2 * GB),
      ],
      target: "/media/TV Shows/Dark (2017)/Season 2/Dark S02E01 Beginnings and Endings.mkv",
      details: { season: 2, folder_season: 1, poster: "/wiiyc3m6HKaQhFBYeuM7ySCNQsG.jpg" },
      ready: true,
    }),
    finding({
      id: "office",
      kind: "unidentified",
      media_type: "tv",
      title: "The Office",
      folder: "/media/TV Shows/The Office",
      details: {
        reason: "several",
        query: "The Office",
        candidates: [
          {
            id: "2316",
            name: "The Office",
            year: 2005,
            overview: "The everyday lives of office employees in Scranton, Pennsylvania.",
            poster: "/7DJKHzAi83BmQrWLrYYOqcoKfhR.jpg",
          },
          {
            id: "2996",
            name: "The Office",
            year: 2001,
            overview: "A mockumentary about life at a paper company in Slough.",
            poster: null,
          },
        ],
      },
    }),
    finding({
      id: "air",
      kind: "unidentified",
      media_type: "music",
      title: "Air - Moon Safari (Live)",
      folder: "/media/Music/Air - Moon Safari (Live)",
      details: {
        reason: "unknown",
        query: "Air - Moon Safari (Live)",
        candidates: [],
        artist: "Air",
        album: "Moon Safari (Live)",
      },
    }),
    finding({
      id: "lost",
      kind: "no_media_folder",
      media_type: "tv",
      title: "Season 1",
      folder: "/media/TV Shows/Lost/Season 1",
      files: [
        file("/media/TV Shows/Lost/Season 1/poster.jpg", 412_000),
        file("/media/TV Shows/Lost/Season 1/season.nfo", 2_000),
      ],
      ready: true,
      details: {},
    }),
    finding({
      id: "ram",
      kind: "missing_tracks",
      media_type: "music",
      title: "Daft Punk - Random Access Memories",
      folder: "/media/Music/Daft Punk - Random Access Memories",
      details: {
        total: 13,
        source: "deezer",
        missing: [
          { disc: 1, number: 8, title: "Get Lucky" },
          { disc: 1, number: 12, title: "Doin' It Right" },
        ],
        poster:
          "https://cdn-images.dzcdn.net/images/cover/311bba0fc112d15f72c8b5a65f0456c1/1000x1000-000000-80-0-0.jpg",
      },
    }),
    finding({
      id: "dune",
      kind: "formats",
      media_type: "books",
      title: "Frank Herbert - Dune",
      files: [
        file("/media/Books/Frank Herbert/Frank Herbert - Dune (1965).epub", 1_200_000),
        file("/media/Books/Frank Herbert/Frank Herbert - Dune (1965).pdf", 9_800_000),
      ],
      details: {
        formats: ["EPUB", "PDF"],
        poster: "https://covers.openlibrary.org/b/id/11481354-L.jpg",
      },
    }),
    finding({
      id: "asterix",
      kind: "missing_volumes",
      media_type: "books",
      title: "Astérix",
      folder: "/media/Books/Astérix",
      details: { owned: [1, 2, 5], missing: [3, 4] },
    }),
    finding({
      id: "children",
      kind: "empty_folder",
      media_type: "books",
      title: "Children of Dune",
      folder: "/media/Books/Frank Herbert/Children of Dune",
      ready: true,
      details: {},
    }),
  ];
}

export function createLibrary(context: DemoContext) {
  const checked = new Date(Date.now() - 2 * DAY);
  let findings = startFindings();
  let items = startContents();
  let running: Running | null = null;
  let last = { date: context.utc(checked), finished: context.utc(checked), auto: true };
  let weekly = true;

  const next = () => {
    if (!weekly) return null;
    const date = new Date(new Date(last.date).getTime() + 7 * DAY);
    date.setHours(4, 0, 0, 0);
    return context.local(date).slice(0, 16);
  };

  const of = (type: ItemType) => items.filter((one) => one.media_type === type);
  const files = (type: ItemType) => of(type).reduce((total, one) => total + one.files, 0);
  const COUNTS = {
    movies: files("movies"),
    series: of("tv").length,
    episodes: files("tv"),
    tracks: files("music"),
    books: files("books"),
    comics: 9,
    games: 54,
  };
  const totals = (type: ItemType) => ({
    items: of(type).length,
    size: of(type).reduce((total, one) => total + one.size, 0),
  });
  const status = () => ({
    running,
    error: null,
    last,
    next: next(),
    counts: { counts: COUNTS, unavailable: [], gone: [], date: last.finished },
  });

  function summary(): LibrarySummary {
    return {
      ...status(),
      contents: {
        movies: totals("movies"),
        tv: totals("tv"),
        music: totals("music"),
        books: totals("books"),
      },
      report: {
        roots: [
          "/media/Movies",
          "/media/Movies 4K",
          "/media/TV Shows",
          "/media/Music",
          "/media/Books",
          "/media/Games",
        ].map((path) => ({ path, media_types: [], available: true, unreadable: [] })),
        counts: COUNTS,
        findings: findings.map((one) => ({ ...one, item: itemOf(one, items) })),
        online: { tv: "done", music: "done" },
        complete: true,
      },
    };
  }

  async function check(): Promise<void> {
    const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));
    running = {
      started: context.utc(new Date()),
      auto: false,
      phase: "purge",
      folder: null,
      folders: 0,
      media_type: null,
      done: 0,
      total: 0,
    };
    context.publish("library", status());
    await wait(500);
    const folders = [
      "/media/Movies",
      "/media/TV Shows/Dark (2017)",
      "/media/Music",
      "/media/Books",
    ];
    for (const [i, folder] of folders.entries()) {
      running = { ...running, phase: "read", folder, folders: (i + 1) * 120 };
      context.publish("library", status());
      await wait(450);
    }
    for (let done = 1; done <= 6; done++) {
      running = { ...running, phase: "online", folder: null, media_type: "tv", done, total: 6 };
      context.publish("library", status());
      await wait(200);
    }
    running = null;
    last = { date: context.utc(new Date()), finished: context.utc(new Date()), auto: false };
    context.publish("library", status());
  }

  function fix(ids: string[], keep: Record<string, number>) {
    const fixed = findings.filter((f) => ids.includes(f.id) && f.ready && !f.left);
    const files = fixed.flatMap((f) => {
      if (f.kind === "duplicate") {
        const kept = keep[f.id] ?? f.details.keep ?? 0;
        return (f.details.items ?? [])
          .filter((_, i) => i !== kept)
          .flat()
          .map((path) => [path, path.replace(/^(\/media\/[^/]+)\//, "$1/.sok-trash/today/")]);
      }
      if (f.kind === "no_media_folder") {
        return f.files.map((one) => [
          one.path,
          one.path.replace(/^(\/media\/[^/]+)\//, "$1/.sok-trash/today/"),
        ]);
      }
      return f.target ? [[f.files[0].path, f.target]] : [];
    });
    const moved = new Map(files.map(([source, target]) => [source, target]));
    items = items.map((one) =>
      summed({
        ...one,
        held: one.held
          .map((held) => ({ ...held, path: moved.get(held.path) ?? held.path }))
          .filter((held) => !held.path.includes("/.sok-trash/")),
      }),
    );
    const operation: Operation = {
      id: `library-${Date.now()}`,
      date: context.local(new Date()),
      kind: "library",
      media_type: "",
      undone: false,
      partly_undone: false,
      auto: false,
      covers: [],
      files: files.map(([source, target], index) => ({
        index,
        source,
        target,
        mode: "move",
        undone: false,
        follows: null,
      })),
      removed_folders: fixed.filter((f) => f.kind === "empty_folder").map((f) => f.folder!),
      folders_back: false,
    };
    context.history.unshift(operation);
    findings = findings.filter((f) => !fixed.includes(f));
    context.publish("library", status());
    return { fixed: fixed.map((f) => f.id), left: {}, operation: operation.id };
  }

  function renameByHand(one: ItemDetails, names: Record<string, string>) {
    const renamed = new Map(
      Object.entries(names).map(([path, name]) => [
        path,
        path.replace(/[^/]+(\.[^./]+)$/, (_, extension) => name + extension),
      ]),
    );
    const id = `by-hand-${Date.now()}`;
    context.history.unshift({
      id,
      date: context.local(new Date()),
      kind: "by_hand",
      media_type: "",
      undone: false,
      partly_undone: false,
      auto: false,
      covers: [],
      files: [...renamed].map(([source, target], index) => ({
        index,
        source,
        target,
        mode: "move",
        undone: false,
        follows: null,
      })),
    });
    const held = one.held.map((file) => ({ ...file, path: renamed.get(file.path) ?? file.path }));
    items = items.map((other) => (other === one ? { ...one, held } : other));
    findings = findings.filter((f) => !f.files.some((file) => renamed.has(file.path)));
    context.publish("library", status());
    return { renamed: renamed.size, problems: {}, operation: id };
  }

  function choose(id: string, candidate: number | null, searched = false): string {
    const found = findings.find((f) => f.id === id);
    if (!found) throw new ApiError(404, "unknown_finding");
    if (found.kind !== "unidentified") throw new ApiError(422, "not_unidentified");
    const list = searched ? found.details.searched : found.details.candidates;
    const picked = candidate === null ? null : list?.[candidate];
    if (candidate !== null && !picked) throw new ApiError(422, "unknown_candidate");
    const about = itemOf(found, items);
    findings = findings.filter((f) => f !== found);
    if (picked) {
      items = items.map((one) =>
        one.id === about
          ? { ...one, poster: picked.poster ?? one.poster, known: one.media_type === "tv" }
          : one,
      );
    }
    if (picked && picked.year === 2005) {
      findings.push(
        finding({
          id: "office-missing",
          kind: "missing_episodes",
          media_type: "tv",
          title: "The Office",
          folder: found.folder,
          details: {
            seasons: [
              {
                season: 2,
                source: "tmdb",
                aired: 22,
                owned: Array.from({ length: 22 }, (_, i) => i + 1).filter(
                  (n) => n !== 2 && n !== 3,
                ),
              },
            ],
            missing: [
              { season: 2, episode: 2, title: "Sexual Harassment", air_date: "2005-09-27" },
              { season: 2, episode: 3, title: "Office Olympics", air_date: "2005-10-04" },
            ],
            poster: picked.poster ?? undefined,
          },
        }),
      );
      const order = ["movies", "tv", "music", "books", "games"];
      findings.sort((a, b) => order.indexOf(a.media_type) - order.indexOf(b.media_type));
    }
    return "done";
  }

  /** What the services of the demo find for a search by hand. */
  const CATALOG: Candidate[] = [
    {
      id: "2316",
      name: "The Office",
      year: 2005,
      overview: "The everyday lives of office employees in Scranton, Pennsylvania.",
      poster: "/7DJKHzAi83BmQrWLrYYOqcoKfhR.jpg",
    },
    {
      id: "2996",
      name: "The Office",
      year: 2001,
      overview: "A mockumentary about life at a paper company in Slough.",
      poster: null,
    },
    {
      id: "d-moon",
      title: "Moon Safari",
      artist: "Air",
      tracks: 10,
      source: "deezer",
      poster: null,
    },
    {
      id: "mb-moon-live",
      title: "Moon Safari Live",
      artist: "Air",
      tracks: 12,
      source: "musicbrainz",
      poster: null,
    },
  ];

  function search(id: string, words: Record<string, unknown>): string {
    const found = findings.find((f) => f.id === id);
    if (!found) throw new ApiError(404, "unknown_finding");
    if (found.kind !== "unidentified") throw new ApiError(422, "not_unidentified");
    const plain = (value: unknown) =>
      String(value ?? "")
        .trim()
        .toLowerCase();
    const music = found.media_type === "music";
    const wanted = music ? plain(words.album).replace(/\s*\(.*\)$/, "") : plain(words.title);
    if (!wanted || (music && !plain(words.artist))) throw new ApiError(422, "empty_search");
    found.details.searched = CATALOG.filter((c) =>
      music
        ? c.tracks && plain(c.artist) === plain(words.artist) && plain(c.title).includes(wanted)
        : !c.tracks && plain(c.name).includes(wanted),
    );
    return "done";
  }

  /** The subtitles of a video: a sure one in French and in English, others in
   * French only; none in the other languages. */
  function subtitlesOf(id: string, path: string, language: string): FoundSubtitles {
    const one = items.find((item) => item.id === id);
    const held = one?.held.find((file) => file.path === path);
    if (!one || !held) throw new ApiError(404, "unknown_file");
    const code = held.numbers.length
      ? `S${String(held.season).padStart(2, "0")}E${String(held.numbers[0]).padStart(2, "0")}`
      : String(one.year ?? "");
    const name = `${one.title} ${code}`.replace(/[^\p{L}\p{N}]+/gu, ".");
    const known = ["en", "fr"].includes(language);
    const all = [
      { release: `${name}.1080p.BluRay.x264-SPARKS`, downloads: 24310, sure: true },
      { release: `${name}.720p.BluRay.x264-REFiNED`, downloads: 18204, sure: false },
      { release: `${name}.BDRip.XviD-iMBT`, downloads: 9870, sure: false },
      { release: `${name}.1080p.WEB-DL.DD5.1.H264-FGT`, downloads: 3415, sure: false },
    ];
    // The old release of The Matrix is one nobody made subtitles for.
    const sure = !path.includes("2160p");
    return {
      subtitles: known
        ? all
            .filter((each) => sure || !each.sure)
            .map((each, i) => ({ ...each, file_id: i + 1, hearing_impaired: i === 2 }))
        : [],
      identified: true,
      languages: one.languages ?? { audio: ["en"], subtitles: [] },
      place: context.place(),
    };
  }

  function addSubtitle(id: string, path: string, language: string) {
    const place = subtitlesOf(id, path, language).place;
    const target = path.replace(/\.\w+$/, `.${language}.srt`);
    const operation: Operation = {
      id: `subtitle${Date.now()}`,
      date: context.local(new Date()),
      kind: "subtitle",
      media_type: "",
      undone: false,
      partly_undone: false,
      auto: false,
      covers: [],
      files: [
        {
          index: 0,
          source: target,
          target,
          mode: "copy",
          undone: false,
          downloaded: true,
          embedded: place === "mkv",
          follows: path,
        },
      ],
    };
    context.history.unshift(operation);
    items = items.map((one) =>
      one.id === id && one.languages
        ? {
            ...one,
            languages: {
              ...one.languages,
              subtitles: [...new Set([...one.languages.subtitles, language])],
            },
          }
        : one,
    );
    return { operation: operation.id, place };
  }

  /** The answer of a route of /api/library, or undefined for another route. */
  return function answer(
    method: string,
    path: string,
    body: Record<string, unknown>,
    query = new URLSearchParams(),
  ) {
    if (path === "/api/library/items") {
      const type = query.get("media_type") as ItemType;
      return { items: of(type).map(listed) };
    }
    const naming = path.match(/^\/api\/library\/items\/([^/]+)\/names$/);
    if (naming) {
      const one = items.find(({ id }) => id === naming[1]);
      if (!one) throw new ApiError(404, "unknown_item");
      if (method === "POST") return renameByHand(one, body.names as Record<string, string>);
      const { id, media_type, title, poster } = one;
      const files = one.held.map((held) => ({ path: held.path, season: held.season, follow: 0 }));
      return { id, media_type, title, poster, files };
    }
    const adding = path.match(/^\/api\/library\/items\/([^/]+)\/subtitles$/);
    if (adding && method === "GET") {
      return subtitlesOf(adding[1], query.get("path") ?? "", query.get("language") ?? "");
    }
    if (adding) return addSubtitle(adding[1], String(body.path), String(body.language));
    if (path.startsWith("/api/library/items/")) {
      const one = items.find(({ id }) => id === path.split("/").pop());
      if (!one) throw new ApiError(404, "unknown_item");
      return one;
    }
    switch (`${method} ${path}`) {
      case "GET /api/library":
        return summary();
      case "POST /api/library/check":
        if (running) throw new ApiError(409, "already_running");
        if (context.busy()) throw new ApiError(409, "scan_running");
        check();
        return status();
      case "POST /api/library/stop":
        if (!running) throw new ApiError(409, "not_running");
        return status();
      case "POST /api/library/fix":
        return fix(body.ids as string[], (body.keep as Record<string, number>) ?? {});
      case "POST /api/library/leave": {
        const ids = body.ids as string[];
        const some = findings.filter((f) => ids.includes(f.id));
        if (some.length !== ids.length) throw new ApiError(404, "unknown_finding");
        for (const one of some) one.left = body.left !== false;
        return summary();
      }
      case "POST /api/library/choose": {
        const lookup = choose(
          String(body.id),
          (body.candidate as number | null) ?? null,
          body.searched === true,
        );
        return { ...summary(), lookup };
      }
      case "POST /api/library/search": {
        return { ...summary(), search: search(String(body.id), body) };
      }
    }
    return undefined;
  };
}

/** The settings of the library in the demo. */
export const LIBRARY_SETTINGS = { library_weekly: true, library_trash_days: 30 };
