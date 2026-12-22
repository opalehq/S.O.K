// The subtitles added by hand to a video of the library
// (/api/library/items/{id}/subtitles, server/added_subtitles.py).

import { api, ApiError } from "./api";
import { errorText, subtitlesProblemText } from "./errors";
import { t } from "./i18n.svelte";
import type { SubtitlesPlace } from "./subtitles.svelte";

export interface FoundSubtitle {
  file_id: number;
  /** The release it was made for, as its author wrote it; may be "". */
  release: string;
  downloads: number;
  hearing_impaired: boolean;
  /** Made for this very version of the video. */
  sure: boolean;
}

export interface FoundSubtitles {
  /** The sure ones first, then the most downloaded. */
  subtitles: FoundSubtitle[];
  /** Whether S.O.K knows which movie or series it is on TMDB. */
  identified: boolean;
  /** Those the video has; null when it cannot be read. */
  languages: { audio: string[]; subtitles: string[] } | null;
  /** Where a new one goes. */
  place: SubtitlesPlace;
}

export function findSubtitles(
  item: string,
  path: string,
  language: string,
): Promise<FoundSubtitles> {
  const query = new URLSearchParams({ path, language });
  return api<FoundSubtitles>(`/api/library/items/${item}/subtitles?${query}`);
}

export function addSubtitle(
  item: string,
  path: string,
  language: string,
  one: FoundSubtitle,
): Promise<{ operation: string; place: SubtitlesPlace }> {
  const { file_id, hearing_impaired } = one;
  return api(`/api/library/items/${item}/subtitles`, {
    method: "POST",
    body: { path, language, file_id, hearing_impaired },
  });
}

/** Why a subtitle could not be looked for or added. */
export function addProblemText(error: unknown, reset: string | null): string {
  switch (error instanceof ApiError ? error.code : "") {
    case "quota":
    case "wrong_account":
    case "account_needed":
      return subtitlesProblemText((error as ApiError).code, reset);
    case "unreachable":
      return t("web_addsub_unreachable", "OpenSubtitles or TMDB does not answer. Try again later.");
    case "refused":
      return t("web_addsub_refused", "OpenSubtitles refused the request. Try again later.");
    case "not_subtitle":
      return t(
        "web_addsub_not_subtitle",
        "This file is not a subtitle in this language. Choose another one.",
      );
    case "not_written":
      return t("web_addsub_not_written", "The server cannot write next to this video.");
    case "unknown_file":
    case "unknown_item":
      return t(
        "web_addsub_unknown_file",
        "This video is no longer there. Check the library again.",
      );
    default:
      return errorText(error);
  }
}
