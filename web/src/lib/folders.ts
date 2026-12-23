/** How the texts name the source folders: the ones that hold given files,
 * or all of them, listed while there are one or two, counted beyond. */

/** True when `path` is `folder` or inside it, with / or \ (a Windows server). */
function inside(path: string, folder: string): boolean {
  const base = folder.replace(/[/\\]+$/, "");
  return path === base || path.startsWith(`${base}/`) || path.startsWith(`${base}\\`);
}

/** The source folders that hold at least one of `paths`, in the order of the
 * settings. A path in two nested sources counts for the deeper one. */
export function sourcesOf(paths: string[], sources: string[]): string[] {
  const used = new Set<string>();
  for (const path of paths) {
    const holders = sources.filter((source) => inside(path, source));
    if (holders.length) {
      used.add(holders.reduce((a, b) => (b.length > a.length ? b : a)));
    }
  }
  return sources.filter((source) => used.has(source));
}

/** "/a", "/a and /b"; from three folders on, `counted(n)` ("your 6 source
 * folders"), so a sentence never turns into a list of paths. */
export function foldersText(
  folders: string[],
  language: string,
  counted: (n: number) => string,
): string {
  if (folders.length > 2) return counted(folders.length);
  return new Intl.ListFormat(language, { type: "conjunction" }).format(folders);
}

/** Every folder, listed: for a sentence about given files, which must say
 * where each one is. */
export function listText(folders: string[], language: string): string {
  return new Intl.ListFormat(language, { type: "conjunction" }).format(folders);
}
