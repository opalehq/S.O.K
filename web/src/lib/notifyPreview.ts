// The messages a target would get, for the preview of the settings: the
// usual one (the last sorting, or the summary it waits for) and a problem,
// worded as notify_render.py words them, in the language of the page.

import { t } from "./i18n.svelte";
import type { NotifyPref } from "./settings.svelte";

export interface PreviewMessage {
  title: string;
  text: string;
  names: string[];
  more: string;
  problem: boolean;
  /** The link to S.O.K, when the address of the server is set. */
  link: string;
  linkLabel: string;
  /** Discord: who the problem mentions. */
  mention: string;
  /** "20:00": when it goes. */
  at: string;
  /** Whether its names are files (a sorting), not lines (a summary). */
  files: boolean;
}

export interface LastSorting {
  /** The name of its tab: Movies, TV Shows… */
  tab: string;
  auto: boolean;
  names: string[];
  /** "18:42", or nothing for the example. */
  at: string;
}

/** The kinds of preview: a chat, a phone, an e-mail, data or none. */
export type PreviewKind = "chat" | "phone" | "mail" | "data" | "refresh";

export const PREVIEW_KINDS: Record<string, PreviewKind> = {
  discord: "chat",
  telegram: "chat",
  ntfy: "phone",
  gotify: "phone",
  apprise: "phone",
  email: "mail",
  webhook: "data",
  script: "data",
  jellyfin: "refresh",
  plex: "refresh",
};

const LISTED = 3;

/** The usual message, then a problem of the seedbox, as `pref` sends them. */
export function previewMessages(
  last: LastSorting,
  pref: NotifyPref | undefined,
  publicUrl: string,
  mention: boolean,
): PreviewMessage[] {
  const link = publicUrl.replace(/\/$/, "");
  const shown = (names: string[]) => ({
    names: names.slice(0, LISTED),
    more:
      names.length > LISTED ? t("notify_more", "…and {n} more", { n: names.length - LISTED }) : "",
  });
  const sorting: PreviewMessage = {
    title: last.auto
      ? t("notify_auto_renamed", "Files sorted automatically: {n}", { n: last.names.length })
      : t("notify_renamed", "Files renamed: {n}", { n: last.names.length }),
    text: last.tab,
    ...shown(last.names),
    problem: false,
    link: link && `${link}/history`,
    linkLabel: t("notify_link_history", "Open the history"),
    mention: "",
    at: last.at,
    files: true,
  };
  const delivery = pref?.delivery ?? "now";
  let usual = sorting;
  if (delivery !== "now") {
    const line = `${sorting.title} · ${sorting.text}`;
    usual = {
      title:
        delivery === "daily"
          ? t("notify_title_summary_day", "Today on S.O.K")
          : t("notify_title_summary_hour", "This hour on S.O.K"),
      text: t("notify_body_summary", "Events: {n}", { n: 1 }),
      ...shown([line]),
      problem: false,
      link: link && `${link}/`,
      linkLabel: t("notify_link_sok", "Open S.O.K"),
      mention: "",
      at: delivery === "daily" ? (pref?.daily_at ?? "20:00") : "",
      files: false,
    };
  }
  const host = "seedbox.example.net";
  const problem: PreviewMessage = {
    title: t("notify_title_seedbox_problem", "Seedbox stopped"),
    text: `${t("notify_seedbox_error_unreachable", "Nothing answers at {host}.", { host })} ${t(
      "notify_seedbox_retry",
      "S.O.K tries again and tells you when it is back.",
    )}`,
    names: [],
    more: "",
    problem: true,
    link: link && `${link}/settings`,
    linkLabel: t("notify_link_seedbox", "Open the seedbox settings"),
    mention: mention ? (pref?.mention ?? "") : "",
    at: "",
    files: false,
  };
  const messages = [usual, problem].filter(
    (message) => !pref || pref.events.includes(message.problem ? "seedbox" : "renamed"),
  );
  return messages;
}

/** The JSON a webhook or a script gets after a sorting (the first two
 * files), as notify.py sends it. */
export function previewJson(
  last: LastSorting,
  mediaType: string,
  files: { from: string; to: string }[],
  publicUrl: string,
): string {
  const link = publicUrl.replace(/\/$/, "");
  return JSON.stringify(
    {
      event: "renamed",
      media_type: mediaType,
      auto: last.auto,
      renamed: last.names.length,
      files: files.slice(0, 2),
      ...(link ? { url: `${link}/history` } : {}),
    },
    null,
    2,
  );
}
