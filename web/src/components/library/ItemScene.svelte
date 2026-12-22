<script lang="ts">
  // The scene of an item of the library: its quality, its size, where its
  // files are, its seasons with what is missing in its place, and what the
  // check found about it. The files are asked when it opens.
  import type { Snippet } from "svelte";

  import {
    findingsOf,
    heldOf,
    loadItem,
    qualityText,
    seasonsOf,
    type Entry,
    type Item,
    type ItemDetails,
    type Season,
  } from "../../lib/contents.svelte";
  import { sizeText } from "../../lib/disks";
  import { errorText } from "../../lib/errors";
  import { languageNames } from "../../lib/format";
  import { i18n, t } from "../../lib/i18n.svelte";
  import type { Finding } from "../../lib/library.svelte";
  import Facts, { type Fact } from "../scene/Facts.svelte";
  import Cover from "./Cover.svelte";

  let {
    item,
    findings: all,
    version,
    busy,
    body,
    row,
    isReady,
    onfix,
    onleave,
  }: {
    item: Item;
    /** What the check found about it, what was left too. */
    findings: Finding[];
    /** Changes when the library was read again: the files are asked again. */
    version: number;
    busy: boolean;
    /** A finding whole, and a finding as a row. */
    body: Snippet<[Finding]>;
    row: Snippet<[Finding]>;
    isReady: (finding: Finding) => boolean;
    onfix: (findings: Finding[]) => void;
    onleave: (findings: Finding[]) => void;
  } = $props();

  let details = $state.raw<ItemDetails | null>(null);
  let failed = $state("");
  // The seasons opened or closed by hand, by number; the first one with
  // something missing opens by itself.
  let toggled = $state<Record<string, boolean>>({});

  // What was left is no problem any more, but is still missing.
  const findings = $derived(all.filter((f) => !f.left));
  const calm = $derived(!findings.some((f) => f.kind.startsWith("missing_")));

  const id = $derived(item.id);

  $effect(() => {
    void version;
    const asked = id;
    failed = "";
    loadItem(asked)
      .then((answer) => {
        if (asked === id) details = answer;
      })
      .catch((exc) => {
        if (asked === id) failed = errorText(exc);
      });
  });

  $effect(() => {
    void id;
    toggled = {};
  });

  const read = $derived(details?.id === id ? details : null);
  const seasons = $derived(read ? seasonsOf(read, all) : []);
  const first = $derived(
    seasons.length === 1 ? seasons[0] : (seasons.find((s) => s.missing > 0) ?? null),
  );
  const isOpen = (season: Season) => toggled[String(season.season)] ?? season === first;

  const music = $derived(item.media_type === "music");
  const listed = $derived(
    item.media_type === "tv" || music || seasons.some((s) => s.entries.some((e) => e.number)),
  );
  // The missing ones are in the seasons; a lone finding shows whole.
  const others = $derived(findings.filter((f) => !f.kind.startsWith("missing_")));
  const whole = $derived(item.media_type !== "tv" && others.length === 1 ? others[0] : null);
  const ready = $derived(findings.filter(isReady));

  const facts = $derived.by<Fact[]>(() => {
    const list: Fact[] = [];
    const held = heldOf(item, all);
    const count = Object.values(item.seasons).reduce((a, b) => a + b, 0);
    if (listed && count) {
      const label =
        item.media_type === "tv"
          ? t("web_library_episodes", "Episodes")
          : music
            ? t("tracks", "Tracks")
            : t("web_library_volumes", "Volumes");
      list.push({ label, value: held ?? new Intl.NumberFormat(i18n.language).format(count) });
    }
    const quality = qualityText(item.quality);
    if (quality) {
      list.push({
        label: music
          ? t("web_library_sound", "Sound")
          : item.media_type === "books"
            ? t("web_library_format", "Format")
            : t("copies_image", "Picture"),
        value: quality,
      });
    }
    const languages = read?.languages;
    if (languages?.audio.length) {
      list.push({
        label: t("web_tracks_audio", "Audio"),
        value: languageNames(languages.audio, i18n.language),
      });
    }
    if (languages?.subtitles.length) {
      list.push({
        label: t("web_tracks_subtitles", "Subtitles"),
        value: languageNames(languages.subtitles, i18n.language),
      });
    }
    list.push({
      label: t("web_library_size", "Size"),
      value: sizeText(item.size, i18n.language),
    });
    return list;
  });

  // Every path of a movie or a book; the folder of what has one. A
  // duplicate shows its paths itself.
  const paths = $derived(
    whole?.kind === "duplicate" || whole?.kind === "formats"
      ? []
      : item.folder
        ? item.folders?.length
          ? item.folders
          : [item.folder]
        : (read?.held.map((file) => file.path) ?? []),
  );

  function seasonName(season: number | null): string {
    if (season === null) return t("web_library_no_season", "Without a season");
    if (music) return t("web_library_disc", "Disc {n}", { n: season });
    if (season === 0) return t("web_library_specials", "Specials");
    return t("web_library_season", "Season {n}", { n: season });
  }

  function entryName(entry: Entry): string {
    if (entry.title) return entry.title;
    if (item.media_type === "books" && entry.number !== null) {
      return t("web_library_volume", "Volume {n}", { n: entry.number });
    }
    return entry.path?.split("/").pop() ?? "";
  }

  function entryCode(entry: Entry): string {
    if (entry.number === null) return "";
    const two = String(entry.number).padStart(2, "0");
    return item.media_type === "tv" ? `E${two}` : two;
  }

  function fixText(): string {
    if (item.media_type === "tv") return t("web_library_fix_series", "Fix this series");
    if (music) return t("web_library_fix_album", "Fix this album");
    return t("web_library_fix", "Fix");
  }

  function leaveText(): string {
    if (item.media_type === "tv") return t("web_library_leave_series", "Leave this series");
    if (music) return t("web_library_leave_album", "Leave this album");
    return t("web_library_leave", "Leave as is");
  }
</script>

{#snippet entries(season: Season)}
  {#each season.entries as entry, i (entry.path ?? `missing-${entry.number}-${i}`)}
    <div
      class="flex items-baseline gap-3 py-[5px] text-[13px] [contain-intrinsic-size:auto_30px] [content-visibility:auto]"
      title={entry.path ?? undefined}
    >
      {#if entryCode(entry)}
        <span class="min-w-[1.6em] shrink-0 font-mono text-[12.5px] text-faint">
          {entryCode(entry)}
        </span>
      {/if}
      <span class={["min-w-0 flex-1 truncate", entry.size === null && "text-muted"]}>
        {entryName(entry)}
      </span>
      {#if entry.size === null}
        <span class={["text-[12.5px]", calm ? "text-faint" : "text-caution"]}
          >{t("web_library_is_missing", "missing")}</span
        >
      {:else}
        <span class="font-mono text-[12.5px] whitespace-nowrap text-faint">
          {sizeText(entry.size, i18n.language)}
        </span>
      {/if}
    </div>
  {/each}
{/snippet}

<div
  class={[
    "shrink-0 rounded-xl shadow-[0_30px_60px_var(--drop)]",
    music ? "w-[200px]" : "w-[150px]",
  ]}
>
  <Cover poster={item.poster} title={item.title} square={music} />
</div>
<p
  class="mt-6 text-center text-[30px] leading-[1.1] font-[650] tracking-[-0.035em] [overflow-wrap:anywhere]"
>
  {item.title}
</p>
{#if item.by}<p class="mt-1.5 text-center text-[15px] text-muted">{item.by}</p>{/if}
{#if item.year}<p class="mt-1.5 font-mono text-[13px] text-muted">{item.year}</p>{/if}
<div class="mt-[18px] w-full"><Facts {facts} /></div>

{#if paths.length}
  <div class="mt-4 grid w-full gap-1.5">
    {#each paths as path (path)}
      <p class="font-mono text-[12.5px] leading-[1.5] [overflow-wrap:anywhere] text-muted">
        {path}
      </p>
    {/each}
  </div>
{/if}
{#if failed}<p class="mt-4 w-full text-[14px] text-danger" role="alert">{failed}</p>{/if}

{#if whole}
  {@render body(whole)}
{:else if others.length}
  <div class="mt-5 w-full">
    <p class="label mb-1">{t("web_library_look", "To look at")}</p>
    {#each others as finding (finding.id)}{@render row(finding)}{/each}
  </div>
{/if}

{#if listed && seasons.length}
  <div class="mt-5 w-full">
    {#if seasons.length === 1 && item.media_type !== "tv"}
      <div class="border-t border-line pt-2">{@render entries(seasons[0])}</div>
    {:else}
      {#each seasons as season (season.season)}
        {@const own = findingsOf(season, others)}
        {@const fixable = own.filter(isReady)}
        <button
          type="button"
          class="flex w-full cursor-pointer items-baseline gap-3 border-t border-line py-2.5 text-left text-[14px]"
          aria-expanded={isOpen(season)}
          onclick={() => (toggled = { ...toggled, [String(season.season)]: !isOpen(season) })}
        >
          <b class="flex-1 font-semibold">{seasonName(season.season)}</b>
          <span
            class={[
              "font-mono text-[12.5px]",
              (season.missing && !calm) || own.length ? "text-caution" : "text-muted",
            ]}
          >
            {season.missing || (item.known && season.season)
              ? t("web_library_x_of_y", "{n} of {total}", {
                  n: season.held,
                  total: season.held + season.missing,
                })
              : season.held || season.entries.length}
          </span>
          <span class="w-[66px] text-right font-mono text-[12.5px] text-faint">
            {sizeText(season.size, i18n.language)}
          </span>
        </button>
        {#if isOpen(season)}
          <div class="pb-2 pl-3.5">
            {@render entries(season)}
            {#if own.length && seasons.length > 1}
              <div class="flex gap-4 pt-1.5 text-[13px]">
                {#if fixable.length}
                  <button type="button" class="link" disabled={busy} onclick={() => onfix(fixable)}>
                    {t("web_library_fix_season", "Fix this season")}
                  </button>
                {/if}
                <button type="button" class="link" onclick={() => onleave(own)}>
                  {t("web_library_leave_season", "Leave this season")}
                </button>
              </div>
            {/if}
          </div>
        {/if}
      {/each}
    {/if}
  </div>
{/if}

{#if findings.length}
  <div class="mt-6 flex flex-wrap justify-center gap-2.5">
    {#if ready.length}
      <button type="button" class="key key-sm" disabled={busy} onclick={() => onfix(ready)}>
        {fixText()}<span class="legend">{ready.length}</span>
      </button>
    {/if}
    <button type="button" class="key key-sm" onclick={() => onleave(findings)}>
      {leaveText()}
    </button>
  </div>
{/if}
