<script lang="ts">
  // Adding a subtitle to a movie or an episode, in the scene of its item: a
  // language, the subtitles OpenSubtitles has, those made for this version
  // first, and "Add". Only a sure one is chosen at first.
  import {
    addProblemText,
    addSubtitle,
    findSubtitles,
    type FoundSubtitle,
    type FoundSubtitles,
  } from "../../lib/addSubtitles";
  import { languageNames } from "../../lib/format";
  import { i18n, t, tn } from "../../lib/i18n.svelte";
  import { subtitles, type SubtitlesPlace } from "../../lib/subtitles.svelte";
  import Facts, { type Fact } from "../scene/Facts.svelte";

  let {
    item,
    title,
    paths,
    onback,
  }: {
    /** The id of the item. */
    item: string;
    /** What "back" goes to. */
    title: string;
    /** The video, or the copies of a movie, the best one first. */
    paths: string[];
    onback: () => void;
  } = $props();

  // The languages of the settings, else the one of the interface.
  const wanted = $derived(
    subtitles.settings?.languages.length ? subtitles.settings.languages : [i18n.language],
  );
  const name = (code: string) => {
    const word = languageNames([code], i18n.language);
    return word.charAt(0).toLocaleUpperCase(i18n.language) + word.slice(1);
  };
  const others = $derived(
    subtitles.languages
      .filter((code) => !wanted.includes(code))
      .sort((a, b) => name(a).localeCompare(name(b), i18n.language)),
  );

  let pickedPath = $state("");
  let pickedLanguage = $state("");
  const path = $derived(paths.includes(pickedPath) ? pickedPath : (paths[0] ?? ""));
  const language = $derived(pickedLanguage || wanted[0]);

  let found = $state.raw<FoundSubtitles | null>(null);
  let chosen = $state<number | null>(null);
  let busy = $state(false);
  let problem = $state("");
  let added = $state<SubtitlesPlace | null>(null);

  $effect(() => {
    const asked = [item, path, language] as const;
    let current = true;
    found = null;
    chosen = null;
    problem = "";
    added = null;
    findSubtitles(...asked)
      .then((answer) => {
        if (!current) return;
        found = answer;
        chosen = answer.subtitles[0]?.sure ? answer.subtitles[0].file_id : null;
      })
      .catch((exc) => {
        if (current) problem = addProblemText(exc, subtitles.status?.reset ?? null);
      });
    return () => (current = false);
  });

  const sure = $derived(found?.subtitles.filter((one) => one.sure) ?? []);
  const unsure = $derived(found?.subtitles.filter((one) => !one.sure) ?? []);
  const picked = $derived(found?.subtitles.find((one) => one.file_id === chosen) ?? null);
  const left = $derived(subtitles.status?.remaining ?? null);

  const facts = $derived.by<Fact[]>(() => {
    const has = found?.languages;
    const list: Fact[] = [];
    if (has?.audio.length) {
      list.push({
        label: t("web_tracks_audio", "Audio"),
        value: languageNames(has.audio, i18n.language),
      });
    }
    if (has?.subtitles.length) {
      list.push({
        label: t("web_tracks_subtitles", "Subtitles"),
        value: languageNames(has.subtitles, i18n.language),
      });
    }
    return list;
  });

  async function add() {
    if (!picked || !found) return;
    const asked = `${path} ${language}`;
    busy = true;
    problem = "";
    try {
      const { place } = await addSubtitle(item, path, language, picked);
      if (asked !== `${path} ${language}`) return;
      added = place;
      chosen = null;
      const has = found.languages ?? { audio: [], subtitles: [] };
      const known = [...new Set([...has.subtitles, language])];
      found = { ...found, languages: { ...has, subtitles: known } };
    } catch (exc) {
      if (asked === `${path} ${language}`) {
        problem = addProblemText(exc, subtitles.status?.reset ?? null);
      }
    } finally {
      busy = false;
    }
  }

  function pick(one: FoundSubtitle) {
    chosen = one.file_id;
    added = null;
    problem = "";
  }

  function about(one: FoundSubtitle): string {
    const count = tn("web_addsub_downloads", one.downloads, "{n} download", "{n} downloads", {
      n: new Intl.NumberFormat(i18n.language).format(one.downloads),
    });
    return one.hearing_impaired
      ? `${count} · ${t("web_addsub_sdh", "for the hearing impaired")}`
      : count;
  }

  const word = (on: boolean) => [
    "cursor-pointer text-[14px] font-semibold max-[699px]:text-[16px]",
    on ? "text-ink" : "text-faint hover:text-ink",
  ];
</script>

{#snippet row(one: FoundSubtitle)}
  {@const on = one.file_id === chosen}
  <button
    type="button"
    role="radio"
    aria-checked={on}
    disabled={busy}
    class={[
      "-mx-3 grid w-[calc(100%+1.5rem)] cursor-pointer grid-cols-[16px_minmax(0,1fr)] items-start gap-3 rounded-[10px] px-3 py-2.5 text-left",
      on ? "bg-raised/70" : "hover:bg-raised/60",
    ]}
    onclick={() => pick(one)}
  >
    <span
      class={[
        "mt-[3px] size-4 rounded-full",
        on
          ? "shadow-[inset_0_0_0_5px_var(--color-accent)]"
          : "shadow-[inset_0_0_0_1.5px_var(--color-line-strong)]",
      ]}
    ></span>
    <span class="min-w-0">
      <span class="block font-mono text-[12.5px] leading-[1.5] [overflow-wrap:anywhere]">
        {one.release || t("web_addsub_no_release", "Release not given")}
      </span>
      <span class="mt-0.5 block text-[12.5px] text-muted">{about(one)}</span>
    </span>
  </button>
{/snippet}

<div class="flex w-full flex-col items-center">
  <button
    type="button"
    class="mb-5 max-w-full cursor-pointer self-start truncate text-[14px] font-semibold text-muted hover:text-ink"
    onclick={onback}
  >
    ← {title}
  </button>
  <p class="text-center text-[30px] leading-[1.1] font-[650] tracking-[-0.035em]">
    {t("web_add_subtitles", "Add subtitles")}
  </p>
  <div class="mt-2 grid gap-1 text-center font-mono text-[12.5px] leading-[1.5]">
    {#each paths as one (one)}
      {#if paths.length > 1}
        <button
          type="button"
          aria-pressed={one === path}
          disabled={busy}
          class={[
            "cursor-pointer [overflow-wrap:anywhere]",
            one === path ? "text-ink" : "text-faint hover:text-ink",
          ]}
          title={one}
          onclick={() => (pickedPath = one)}>{one.split("/").pop()}</button
        >
      {:else}
        <p class="[overflow-wrap:anywhere] text-muted" title={one}>{one.split("/").pop()}</p>
      {/if}
    {/each}
  </div>
  {#if facts.length}<div class="mt-5 w-full"><Facts {facts} /></div>{/if}

  <div class="mt-6 flex w-full flex-wrap items-baseline gap-x-5 gap-y-2">
    {#each wanted as code (code)}
      <button
        type="button"
        class={word(code === language)}
        aria-pressed={code === language}
        disabled={busy}
        onclick={() => (pickedLanguage = code)}>{name(code)}</button
      >
    {/each}
    {#if others.length}
      <select
        class={[
          ...word(others.includes(language)),
          "max-w-full appearance-none bg-transparent outline-offset-4",
        ]}
        aria-label={t("web_addsub_other", "Other language")}
        disabled={busy}
        value={others.includes(language) ? language : ""}
        onchange={(event) => (pickedLanguage = event.currentTarget.value)}
      >
        <option value="" disabled hidden>{t("web_addsub_other", "Other language")} ⌄</option>
        {#each others as code (code)}<option value={code}>{name(code)}</option>{/each}
      </select>
    {/if}
  </div>

  <div class="mt-4 w-full" aria-live="polite">
    {#if found}
      {#if found.subtitles.length}
        {#if !sure.length}
          <p class="mb-3.5 text-[14px] leading-[1.5] text-muted">
            {t(
              "web_addsub_unsure",
              "None is sure to be made for this version. If it is out of step, undo it in the History.",
            )}
          </p>
        {/if}
        <div role="radiogroup" aria-label={t("web_tracks_subtitles", "Subtitles")}>
          {#if sure.length}
            <p class="label mb-1">{t("web_addsub_sure", "For this version")}</p>
            {#each sure as one (one.file_id)}{@render row(one)}{/each}
          {/if}
          {#if unsure.length}
            <p class={["label mb-1", sure.length && "mt-4"]}>
              {t("web_addsub_others", "Other versions")}
            </p>
            {#each unsure as one (one.file_id)}{@render row(one)}{/each}
          {/if}
        </div>
      {:else}
        <p class="text-[14px] leading-[1.5] text-muted">
          {found.identified
            ? t("web_addsub_none", "OpenSubtitles has no subtitle in this language.")
            : t(
                "web_addsub_unidentified",
                "S.O.K is not sure which title this is on TMDB: it suggests nothing at random. Check its name and its year.",
              )}
        </p>
      {/if}
    {:else if !problem}
      <p class="text-[14px] text-muted">{t("web_addsub_searching", "Searching…")}</p>
    {/if}
  </div>

  {#if problem}
    <p class="mt-4 w-full text-[14px] leading-[1.5] text-danger" role="alert">{problem}</p>
  {/if}
  {#if found?.subtitles.length}
    <div class="mt-6 flex w-full flex-col items-center gap-3">
      <button type="button" class="key" disabled={!picked || busy} onclick={add}>
        {t("web_addsub_add", "Add")}
      </button>
      <p class={["text-center text-[12.5px]", added ? "text-ink" : "text-faint"]} role="status">
        {#if added}
          {added === "mkv"
            ? t("web_addsub_done_mkv", "Downloaded. S.O.K is putting it in the MKV.")
            : t("web_addsub_done_beside", "Added next to the video.")}
        {:else}
          {found.place === "mkv"
            ? t("web_subtitles_place_mkv", "In the MKV")
            : t("web_subtitles_place_beside", "Next to the video")}.
          {#if left !== null}
            {tn("web_addsub_left", left, "{n} download left today.", "{n} downloads left today.")}
          {/if}
        {/if}
      </p>
    </div>
  {/if}
</div>
