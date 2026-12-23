<script lang="ts">
  // The files of a movie or a series, renamed by hand: each name is a field
  // of the list, and the scene changes many at once (a text replaced,
  // numbers). Nothing changes on the disk before "Rename", which is one
  // operation of the history. The names written stay when the page is left.
  import { onMount, untrack } from "svelte";

  import Split from "../components/layout/Split.svelte";
  import { ApiError } from "../lib/api";
  import {
    draftsOf,
    filtered,
    isChanged,
    keepDrafts,
    loadNames,
    numbered,
    problemsOf,
    problemText,
    rename,
    replaced,
    rowsOf,
    seasonsOf,
    type NamedItem,
    type Row,
  } from "../lib/byHand";
  import { posterColor } from "../lib/color";
  import { openLater } from "../lib/contents.svelte";
  import { errorText } from "../lib/errors";
  import { t, tn } from "../lib/i18n.svelte";
  import { setLight } from "../lib/light.svelte";
  import { follow, href, navigate } from "../lib/router.svelte";
  import { bigPosterUrl } from "../lib/rows";

  let { id }: { id: string } = $props();

  let item = $state.raw<NamedItem | null>(null);
  let rows = $state<Row[]>([]);
  let season = $state<number | null>(null);
  let filter = $state("");
  let find = $state("");
  let by = $state("");
  let before = $state("");
  let first = $state("1");
  let toolsOpen = $state(false);
  let busy = $state(false);
  let error = $state("");
  // How many files the last "Rename" renamed, until a name changes again.
  let done = $state(0);
  // What the server refused, and the names it refused.
  let refused = $state<Record<string, { code: string; name: string }>>({});

  async function load() {
    try {
      const answer = await loadNames(id);
      item = answer;
      rows = rowsOf(answer.files, draftsOf(id));
      if (!seasons.includes(season)) showSeason(seasons[0] ?? null);
      const url = bigPosterUrl(answer.poster);
      if (url) posterColor(url).then((color) => setLight(color ?? "251, 96, 72"));
    } catch (exc) {
      // A movie renamed is another item once the library was read again.
      if (exc instanceof ApiError && exc.code === "unknown_item") navigate("/library");
      else error = errorText(exc);
    }
  }

  onMount(() => {
    untrack(load);
    return () => {
      keepDrafts(id, rows);
      setLight(null);
    };
  });

  const seasons = $derived(seasonsOf(rows));
  const inSeason = $derived(rows.filter((row) => row.season === season));
  const shown = $derived(filtered(inSeason, filter));
  const changed = $derived(rows.filter(isChanged));
  const problems = $derived.by(() => {
    const found = problemsOf(rows);
    for (const row of changed) {
      const no = refused[row.path];
      if (no && no.name === row.name) found[row.path] ??= no.code;
    }
    return found;
  });
  const wrong = $derived(Object.keys(problems).length);
  const matches = $derived(find ? shown.filter((row) => row.name.includes(find)).length : 0);
  const start = $derived(/^\d{1,5}$/.test(first.trim()) ? Number(first) : null);

  function showSeason(one: number | null) {
    season = one;
    before = one === null || item?.media_type !== "tv" ? "" : `S${String(one).padStart(2, "0")}E`;
  }

  function seasonName(one: number | null): string {
    if (one === null) return t("web_library_no_season", "Without a season");
    if (one === 0) return t("web_library_specials", "Specials");
    return t("web_library_season", "Season {n}", { n: one });
  }

  function replaceText(event: SubmitEvent) {
    event.preventDefault();
    if (!matches) return;
    for (const row of shown) row.name = replaced(row.name, find, by);
    done = 0;
    toolsOpen = false;
  }

  function number(event: SubmitEvent) {
    event.preventDefault();
    if (start === null) return;
    shown.forEach((row, i) => {
      row.name = `${numbered(before, start, i, shown.length)} ${row.name.trim()}`;
    });
    done = 0;
    toolsOpen = false;
  }

  function putBack() {
    for (const row of rows) row.name = row.old;
  }

  async function run() {
    if (!changed.length || wrong || busy) return;
    busy = true;
    error = "";
    const asked = [...changed];
    try {
      const answer = await rename(id, asked);
      refused = Object.fromEntries(
        asked
          .filter((row) => answer.problems[row.path])
          .map((row) => [row.path, { code: answer.problems[row.path], name: row.name }]),
      );
      if (answer.renamed) {
        // Those refused by the system keep what was written for them.
        keepDrafts(
          id,
          asked.filter((row) => refused[row.path]),
        );
        await load();
      }
      done = answer.renamed;
    } catch (exc) {
      error = errorText(exc);
    } finally {
      busy = false;
    }
  }

  // A name has one line: Enter goes to the next one.
  function keydown(event: KeyboardEvent) {
    if (event.key !== "Enter" || event.isComposing) return;
    event.preventDefault();
    if (event.metaKey || event.ctrlKey) {
      run();
      return;
    }
    const all = [...document.querySelectorAll<HTMLTextAreaElement>("textarea[data-name]")];
    all[all.indexOf(event.currentTarget as HTMLTextAreaElement) + 1]?.focus();
  }

  function typed(row: Row, event: Event) {
    // Pasted lines become one.
    row.name = (event.currentTarget as HTMLTextAreaElement).value.replace(/[\r\n]+/g, " ");
    done = 0;
  }

  const field = "field font-mono max-[699px]:text-[16px]";
  const line = "grid grid-cols-[96px_minmax(0,1fr)] items-center gap-3 text-[14px] text-muted";
</script>

{#snippet tools()}
  <div class="w-full">
    <p class="text-[30px] leading-[1.1] font-[650] tracking-[-0.035em]">
      {t("web_by_hand_several_1", "Several names")}
      <span class="text-muted">{t("web_by_hand_several_2", "at once.")}</span>
    </p>
    <p class="mt-2.5 text-[14px] leading-[1.5] text-muted">
      {tn(
        "web_by_hand_say",
        shown.length,
        "On the {n} file of the list. Nothing changes on the disk before “Rename”.",
        "On the {n} files of the list. Nothing changes on the disk before “Rename”.",
      )}
    </p>

    <form class="mt-8 grid gap-3" onsubmit={replaceText}>
      <p class="label">{t("web_by_hand_replace", "Replace a text")}</p>
      <label class={line}>
        {t("web_by_hand_find", "Find")}
        <input class={field} autocapitalize="off" autocomplete="off" bind:value={find} />
      </label>
      <label class={line}>
        {t("web_by_hand_with", "Put")}
        <input
          class={field}
          autocapitalize="off"
          autocomplete="off"
          placeholder={t("web_by_hand_nothing", "nothing")}
          bind:value={by}
        />
      </label>
      <div class="pl-[108px]">
        <button type="submit" class="key key-sm" disabled={!matches}>
          {t("web_by_hand_replace_do", "Replace")}{#if matches}<span class="legend">{matches}</span
            >{/if}
        </button>
      </div>
    </form>

    <form class="mt-8 grid gap-3 border-t border-line pt-7" onsubmit={number}>
      <p class="label">{t("web_by_hand_number", "Number")}</p>
      <label class={line}>
        {t("web_by_hand_before", "Before it")}
        <input class={field} autocapitalize="off" autocomplete="off" bind:value={before} />
      </label>
      <label class={line}>
        {t("web_by_hand_from", "Start at")}
        <input class={field} inputmode="numeric" autocomplete="off" bind:value={first} />
      </label>
      {#if start !== null && shown.length}
        <p class="pl-[108px] text-[13px] leading-[1.5] text-faint">
          {t("web_by_hand_order", "{first} to {last}, in the order of the list", {
            first: numbered(before, start, 0, shown.length),
            last: numbered(before, start, shown.length - 1, shown.length),
          })}
        </p>
      {/if}
      <div class="pl-[108px]">
        <button type="submit" class="key key-sm" disabled={!shown.length || start === null}>
          {t("web_by_hand_number", "Number")}<span class="legend">{shown.length}</span>
        </button>
      </div>
    </form>
  </div>
{/snippet}

{#snippet nameRow(row: Row)}
  <div class="border-t border-line py-2.5">
    <div class="flex items-baseline gap-2">
      <!-- The text behind gives the field its height: a long name wraps. -->
      <div
        class="relative min-w-0 flex-1 font-mono text-[14px] leading-[22px] [overflow-wrap:anywhere] max-[699px]:text-[16px]"
      >
        <span class="invisible block px-2 whitespace-pre-wrap" aria-hidden="true"
          >{row.name || " "}</span
        >
        <textarea
          data-name
          rows="1"
          spellcheck="false"
          autocapitalize="off"
          disabled={busy}
          aria-label={t("web_by_hand_label", "New name of {name}", { name: row.old })}
          aria-invalid={!!problems[row.path]}
          class={[
            "absolute inset-0 h-full w-full resize-none overflow-hidden rounded-md px-2 outline-none focus:bg-raised focus:shadow-[0_0_0_1px_var(--color-accent)] [@media(hover:hover)]:hover:bg-raised",
            isChanged(row) ? "text-ink" : "text-muted",
          ]}
          value={row.name}
          oninput={(event) => typed(row, event)}
          onkeydown={keydown}></textarea>
      </div>
      <span class="w-10 shrink-0 font-mono text-[13px] text-faint">{row.extension}</span>
    </div>
    {#if problems[row.path]}
      <p class="mt-0.5 px-2 text-[13px] text-caution">
        {problemText(problems[row.path], row.name)}
      </p>
    {/if}
    {#if isChanged(row)}
      <p class="mt-0.5 px-2 font-mono text-[12.5px] [overflow-wrap:anywhere] text-faint">
        {t("web_by_hand_was", "was {name}", { name: row.old })}
      </p>
    {/if}
    {#if row.follow}
      <p class="mt-0.5 px-2 text-[12.5px] text-faint">
        {tn(
          "web_by_hand_follow",
          row.follow,
          "{n} file of the same name follows it.",
          "{n} files of the same name follow it.",
        )}
      </p>
    {/if}
  </div>
{/snippet}

<Split open={toolsOpen} onclose={() => (toolsOpen = false)} scene={tools}>
  <a
    href={href("/library")}
    onclick={(event) => {
      if (item) openLater(item);
      follow(event);
    }}
    class="mb-2 max-w-full shrink-0 self-start truncate text-[14px] font-semibold text-muted hover:text-ink"
  >
    ← {item?.title ?? t("web_library", "Library")}
  </a>
  <h1 class="m-0 text-[50px] leading-[1.04] font-[650] tracking-[-0.04em]" aria-live="polite">
    {#if done}
      {tn("web_by_hand_n", done, "{n} name", "{n} names")}
      <span class="text-muted">{tn("web_by_hand_done", done, "changed.", "changed.")}</span>
    {:else if changed.length}
      {tn("web_by_hand_n", changed.length, "{n} name", "{n} names")}
      <span class="text-muted">{t("web_by_hand_to_change", "to change.")}</span>
    {:else}
      {t("web_by_hand_title_1", "Rename")}
      <span class="text-muted">{t("web_by_hand_title_2", "by hand.")}</span>
    {/if}
  </h1>
  {#if done}
    <p class="mt-3 text-[15px] text-muted">
      {t("web_by_hand_undo", "The History keeps the old names, to undo it.")}
      <a class="link ml-1" href={href("/history")} onclick={follow}>{t("history", "History")}</a>
    </p>
  {/if}
  {#if error}<p class="mt-3 text-[14px] text-danger" role="alert">{error}</p>{/if}

  {#if item}
    <div class="mt-5 flex flex-wrap items-center gap-x-6 gap-y-3">
      {#if seasons.length > 1}
        {#each seasons as one (one)}
          <button
            type="button"
            aria-pressed={season === one}
            class={[
              "cursor-pointer text-[15px] font-semibold",
              season === one ? "text-ink" : "text-faint hover:text-ink",
            ]}
            onclick={() => showSeason(one)}
          >
            {seasonName(one)}<sup class="ml-1 font-mono text-[11px] font-medium"
              >{rows.filter((row) => row.season === one).length}</sup
            >
          </button>
        {/each}
      {/if}
      {#if inSeason.length > 1}
        <input
          class="field ml-auto !w-[220px] max-[699px]:!w-full max-[699px]:text-[16px]"
          type="search"
          placeholder={t("web_by_hand_filter", "Filter the names")}
          aria-label={t("web_by_hand_filter", "Filter the names")}
          bind:value={filter}
        />
      {/if}
    </div>

    <div class="mt-4 flex-1">
      {#each shown as row (row.path)}
        {@render nameRow(row)}
      {:else}
        <p class="border-t border-line py-4 text-[14px] text-muted">
          {t("web_by_hand_none", "No name holds this text.")}
        </p>
      {/each}
    </div>

    <div
      class="dock sticky -bottom-6 z-[5] -mx-2 flex items-center gap-3 bg-[linear-gradient(180deg,transparent,var(--color-bg)_26%)] px-2 pt-7 pb-6"
    >
      <button
        type="button"
        class="key key-primary"
        disabled={!changed.length || wrong > 0 || busy}
        onclick={run}
      >
        {t("web_by_hand_title_1", "Rename")}{#if changed.length}<span class="legend"
            >{changed.length}</span
          >{/if}
      </button>
      <button type="button" class="key min-[1000px]:hidden" onclick={() => (toolsOpen = true)}>
        {t("web_by_hand_tools", "Tools")}
      </button>
      {#if wrong}
        <p class="text-[14px] text-caution max-[699px]:hidden">
          {tn(
            "web_by_hand_fix_first",
            wrong,
            "{n} name to correct first.",
            "{n} names to correct first.",
          )}
        </p>
      {:else if changed.length && !busy}
        <button
          type="button"
          class="cursor-pointer text-[14px] font-semibold text-muted hover:text-ink max-[699px]:hidden"
          onclick={putBack}
        >
          {t("web_by_hand_reset", "Put the current names back")}
        </button>
      {/if}
    </div>
  {/if}
</Split>
