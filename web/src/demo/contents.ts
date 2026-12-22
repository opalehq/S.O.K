// What the library of the demo holds, item by item, for the posters of the
// Library page. The files are made up from a few words per item.

import type { HeldFile, HeldQuality, Item, ItemDetails, ItemType } from "../lib/contents.svelte";
import type { Finding } from "../lib/library.svelte";

const GB = 1_000_000_000;
const MB = 1_000_000;
const DEEZER = (id: string) =>
  `https://cdn-images.dzcdn.net/images/cover/${id}/500x500-000000-80-0-0.jpg`;
const OPENLIBRARY = (id: number) => `https://covers.openlibrary.org/b/id/${id}-L.jpg`;

const file = (
  path: string,
  size: number,
  quality: HeldQuality,
  rest: Partial<HeldFile> = {},
): HeldFile => ({ path, size, quality, title: "", season: null, numbers: [], ...rest });

function item(
  media_type: ItemType,
  id: string,
  title: string,
  held: HeldFile[],
  rest: Partial<ItemDetails> = {},
): ItemDetails {
  return {
    id: `item-${id}`,
    media_type,
    title,
    year: null,
    by: "",
    folder: null,
    poster: null,
    known: false,
    size: 0,
    files: 0,
    seasons: {},
    languages: null,
    quality: held[0]?.quality ?? {},
    ...rest,
    held,
  };
}

const uhd = (hdr: string): HeldQuality => ({ resolution: "2160p", hdr, codec: "HEVC" });
const hd = (codec: string): HeldQuality => ({ resolution: "1080p", codec });

function movie(
  id: string,
  title: string,
  year: number,
  poster: string,
  quality: HeldQuality,
  gb: number,
): ItemDetails {
  const folder = quality.resolution === "2160p" ? "Movies 4K" : "Movies";
  const name = `${title} (${year})`;
  return item(
    "movies",
    id,
    title,
    [file(`/media/${folder}/${name}/${name}.mkv`, gb * GB, quality)],
    { year, poster, languages: { audio: ["en", "fr"], subtitles: ["fr"] } },
  );
}

/** A series: how many episodes in each season, and those it lacks. */
function series(
  id: string,
  title: string,
  year: number,
  poster: string | null,
  quality: HeldQuality,
  gb: number,
  seasons: number[],
  lacks: Record<number, number[]> = {},
  titles: string[] = [],
  known = true,
): ItemDetails {
  const folder = `/media/TV Shows/${title} (${year})`;
  const held = seasons.flatMap((count, s) =>
    Array.from({ length: count }, (_, e) => e + 1)
      .filter((n) => !lacks[s + 1]?.includes(n))
      .map((n) => {
        const code = `S${String(s + 1).padStart(2, "0")}E${String(n).padStart(2, "0")}`;
        return file(`${folder}/Season ${s + 1}/${title} ${code}.mkv`, gb * GB, quality, {
          season: s + 1,
          numbers: [n],
          title: s === 0 ? (titles[n - 1] ?? "") : "",
        });
      }),
  );
  return item("tv", id, title, held, { year, poster, folder, known });
}

function album(
  id: string,
  by: string,
  title: string,
  year: number,
  poster: string | null,
  quality: HeldQuality,
  tracks: number,
  lacks: number[] = [],
  titles: string[] = [],
): ItemDetails {
  const folder = `/media/Music/${by} - ${title}`;
  const held = Array.from({ length: tracks }, (_, i) => i + 1)
    .filter((n) => !lacks.includes(n))
    .map((n) => {
      const code = String(n).padStart(2, "0");
      const name = titles[n - 1] ?? `Track ${n}`;
      const size = (quality.format === "FLAC" ? 34 : 9) * MB;
      return file(
        `${folder}/${code} - ${name}.${quality.format!.toLowerCase()}`,
        size + n * MB,
        quality,
        { numbers: [n], title: name },
      );
    });
  return item("music", id, title, held, { by, year, poster, folder });
}

const book = (id: string, by: string, title: string, year: number, cover: number) =>
  item(
    "books",
    id,
    title,
    [file(`/media/Books/${by}/${by} - ${title} (${year}).epub`, 1.4 * MB, { format: "EPUB" })],
    { by, year, poster: OPENLIBRARY(cover) },
  );

function volumes(id: string, title: string, cover: number | null, numbers: number[]) {
  const folder = `/media/Books/${title}`;
  const held = numbers.map((n) =>
    file(
      `${folder}/${title} T${String(n).padStart(2, "0")}.cbz`,
      (60 + n) * MB,
      { format: "CBZ" },
      { numbers: [n] },
    ),
  );
  return item("books", id, title, held, { folder, poster: cover ? OPENLIBRARY(cover) : null });
}

const cd: HeldQuality = { format: "FLAC", bits: 16, rate: 44100 };
const hires: HeldQuality = { format: "FLAC", bits: 24, rate: 96000 };

export function startContents(): ItemDetails[] {
  const matrix = movie(
    "matrix",
    "The Matrix",
    1999,
    "/dXNAPwY7VrqMAo51EKhhCJfaGb5.jpg",
    uhd("HDR"),
    58,
  );
  matrix.held = [
    file("/media/Movies 4K/The Matrix (1999)/The Matrix (1999) 2160p.mkv", 58 * GB, uhd("HDR")),
    file(
      "/media/Movies/The Matrix (1999)/The.Matrix.1999.1080p.BluRay.x264.mkv",
      12 * GB,
      hd("H.264"),
    ),
  ];
  const inception = movie(
    "inception",
    "Inception",
    2010,
    "/xlaY2zyzMfkhk0HSC5VUwzoZPU1.jpg",
    hd("H.264"),
    9,
  );
  inception.held[0].path = "/media/Movies/Inception (2010)/inception.2010.1080p.bluray.mkv";
  const dark = series(
    "dark",
    "Dark",
    2017,
    "/wiiyc3m6HKaQhFBYeuM7ySCNQsG.jpg",
    uhd("HDR"),
    4.4,
    [10, 8, 8],
    {},
    ["Secrets", "Lies", "Past and Present"],
  );
  dark.held[10].path =
    "/media/TV Shows/Dark (2017)/Season 1/Dark S02E01 Beginnings and Endings.mkv";
  dark.held[10].title = "Beginnings and Endings";
  const office = series(
    "office",
    "The Office",
    2005,
    null,
    hd("HEVC"),
    0.9,
    [6, 20],
    {},
    [],
    false,
  );
  office.folder = "/media/TV Shows/The Office";
  const dune = book("dune", "Frank Herbert", "Dune", 1965, 11481354);
  dune.held.push(
    file("/media/Books/Frank Herbert/Frank Herbert - Dune (1965).pdf", 9.8 * MB, {
      format: "PDF",
    }),
  );
  dune.quality = { format: "EPUB · PDF" };

  return [
    movie("alien", "Alien", 1979, "/vfrQk5IPloGg1v9Rzbh2Eg3VGyM.jpg", uhd("HDR"), 52.1),
    movie("covenant", "Alien: Covenant", 2017, "/zecMELPbU5YMQpC81Z8ImaaXuf9.jpg", hd("H.264"), 11),
    movie("romulus", "Alien: Romulus", 2024, "/2uSWRTtCG336nuBiG8jOTEUKSy8.jpg", uhd("DV"), 24.8),
    movie("alien3", "Alien³", 1992, "/xh5wI0UoW7DfS1IyLy3d2CgrCEP.jpg", hd("H.264"), 9.7),
    movie("amelie", "Amélie", 2001, "/nSxDa3M9aMvGVLoItzWTepQ5h5d.jpg", hd("HEVC"), 8.2),
    movie("runner", "Blade Runner 2049", 2017, "/gajva2L0rPYkEWjzgFlBXCAVBE5.jpg", uhd("HDR"), 61),
    movie("dune2", "Dune: Part Two", 2024, "/6izwz7rsy95ARzTR3poZ8H6c5pp.jpg", uhd("DV"), 28.9),
    inception,
    matrix,
    movie(
      "reloaded",
      "The Matrix Reloaded",
      2003,
      "/8xEVAe84zlL9rkfYT6dZXero4KK.jpg",
      hd("H.264"),
      13,
    ),
    movie(
      "resurrections",
      "The Matrix Resurrections",
      2021,
      "/8c4a8kE7PizaGQQnditMmI1xbRp.jpg",
      hd("AV1"),
      7.1,
    ),
    movie(
      "revolutions",
      "The Matrix Revolutions",
      2003,
      "/qEWiBXJGXK28jGBAm8oFKKTB0WD.jpg",
      hd("H.264"),
      12,
    ),
    movie("spirited", "Spirited Away", 2001, "/jUo8cNmU400WtZiJss45HNXlQ2e.jpg", hd("HEVC"), 10),
    series(
      "breaking",
      "Breaking Bad",
      2008,
      "/anFx9aTOOYqgS3v7x3R84Kz67ly.jpg",
      hd("H.264"),
      2.3,
      [7, 13, 13, 13, 16],
      { 1: [5, 6] },
      [
        "Pilot",
        "Cat's in the Bag...",
        "...And the Bag's in the River",
        "Cancer Man",
        "",
        "",
        "A No-Rough-Stuff-Type Deal",
      ],
    ),
    dark,
    series("matter", "Dark Matter", 2024, "/2DPmTlv8F0V1TQBPmlsGOVOhtWk.jpg", uhd("DV"), 7.2, [9]),
    office,
    album(
      "ram",
      "Daft Punk",
      "Random Access Memories",
      2013,
      DEEZER("311bba0fc112d15f72c8b5a65f0456c1"),
      hires,
      13,
      [8, 12],
      [
        "Give Life Back to Music",
        "The Game of Love",
        "Giorgio by Moroder",
        "Within",
        "Instant Crush",
        "Lose Yourself to Dance",
        "Touch",
        "",
        "Beyond",
        "Motherboard",
        "Fragments of Time",
        "",
        "Contact",
      ],
    ),
    album(
      "discovery",
      "Daft Punk",
      "Discovery",
      2001,
      DEEZER("5718f7c81c27e0b2417e2a4c45224f8a"),
      cd,
      14,
    ),
    album("air", "Air", "Moon Safari (Live)", 1998, null, { format: "MP3", bitrate: 320 }, 10),
    album(
      "mezzanine",
      "Massive Attack",
      "Mezzanine",
      1998,
      DEEZER("85abbdc3ed4a7b94ace97f868fe70f63"),
      cd,
      11,
    ),
    album(
      "moon",
      "Pink Floyd",
      "The Dark Side of the Moon",
      1973,
      DEEZER("e635a8510c1a74bc089b3566ebbb9cb8"),
      hires,
      10,
    ),
    album("dummy", "Portishead", "Dummy", 1994, DEEZER("5942b88996f33c82790023d5d99395d3"), cd, 11),
    album(
      "computer",
      "Radiohead",
      "OK Computer",
      1997,
      DEEZER("05a186e0a859a36f9cd51cdae2158fe1"),
      cd,
      12,
    ),
    volumes("akira", "Akira", 814967, [1, 2, 3, 4, 5, 6]),
    volumes("asterix", "Astérix", null, [1, 2, 5]),
    dune,
    book("foundation", "Isaac Asimov", "Foundation", 1951, 14612610),
    book("neuromancer", "William Gibson", "Neuromancer", 1984, 283860),
    book("mary", "Andy Weir", "Project Hail Mary", 2021, 11200092),
    book("hobbit", "J.R.R. Tolkien", "The Hobbit", 1937, 14627509),
  ].map(summed);
}

/** The numbers of an item, from its files. */
export function summed(one: ItemDetails): ItemDetails {
  const seasons: Record<string, number> = {};
  for (const held of one.held) {
    if (held.numbers.length) {
      const key = String(held.season ?? 0);
      seasons[key] = (seasons[key] ?? 0) + 1;
    }
  }
  const size = one.held.reduce((total, held) => total + held.size, 0);
  return { ...one, seasons, size, files: one.held.length };
}

/** An item as the list of the server gives it. */
export function listed(one: ItemDetails): Item {
  const { held: _held, languages: _languages, ...rest } = one;
  return rest;
}

/** The item a finding of the demo is about: by its files, else its folder. */
export function itemOf(finding: Finding, items: ItemDetails[]): string | null {
  const paths = new Set(finding.files.map((one) => one.path));
  const found = items.find((one) =>
    paths.size ? one.held.some((held) => paths.has(held.path)) : one.folder === finding.folder,
  );
  return found?.id ?? null;
}
