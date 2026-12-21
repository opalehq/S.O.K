<script lang="ts">
  import Facts, { type Fact } from "./Facts.svelte";
  import { sizeText } from "../../lib/disks";
  import { errorText } from "../../lib/errors";
  import { i18n, t, tn } from "../../lib/i18n.svelte";
  import {
    chooseItems,
    choice,
    loadSeedboxItems,
    seedbox,
    splitItems,
    type SeedboxItem,
  } from "../../lib/seedbox.svelte";

  // What to fetch of what is on the seedbox, on the scene of the settings:
  // at the first connection, all that is there; later, what was left. One
  // row per download (a movie, an album, a season), the most recent first.
  const waits = $derived(seedbox.status?.to_choose ?? null);
  const asking = $derived(Boolean(waits?.asking));

  let items = $state<SeedboxItem[]>([]);
  let chosen = $state<string[]>([]);
  let busy = $state(false);
  let error = $state("");

  // The list follows the seedbox: read again when its count changes.
  const mark = $derived(waits ? `${waits.items} ${waits.files} ${waits.size}` : "");
  $effect(() => {
    if (!mark) return;
    loadSeedboxItems()
      .then((found) => {
        items = found;
        const names = new Set(found.map((item) => item.name));
        chosen = chosen.filter((name) => names.has(name));
      })
      .catch((exc) => (error = errorText(exc)));
  });

  const size = (bytes: number) => sizeText(bytes, i18n.language);
  const total = $derived(items.reduce((sum, item) => sum + item.size, 0));
  const chosenSize = $derived(
    items.reduce((sum, item) => sum + (chosen.includes(item.name) ? item.size : 0), 0),
  );
  const free = $derived(waits?.free ?? null);

  const facts = $derived<Fact[]>([
    {
      label: t("web_seedbox_in_all", "In all"),
      value: `${tn(
        "web_n_files",
        items.reduce((sum, item) => sum + item.files, 0),
        "{n} file",
        "{n} files",
      )} · ${size(total)}`,
    },
    ...(free === null
      ? []
      : [
          {
            label: t("web_seedbox_free", "Free for the arrival"),
            value: size(free),
            tone: chosenSize > free ? ("caution" as const) : undefined,
          },
        ]),
  ]);

  function toggle(name: string) {
    chosen = chosen.includes(name) ? chosen.filter((n) => n !== name) : [...chosen, name];
  }

  async function answer(names: string[]) {
    busy = true;
    error = "";
    try {
      const { fetch, leave } = splitItems(items, names);
      await chooseItems(fetch, leave);
      choice.open = false;
    } catch (exc) {
      error = errorText(exc);
    } finally {
      busy = false;
    }
  }
</script>

<p class="label mb-3 self-stretch max-[699px]:mb-1.5">{t("web_seedbox", "Seedbox")}</p>
<h2
  class="m-0 self-stretch text-[28px] leading-[1.1] font-[650] tracking-[-0.03em] max-[699px]:text-[24px]"
>
  {tn("web_seedbox_items", items.length, "{n} download", "{n} downloads")}
  <span class="text-muted">
    {asking
      ? tn("web_seedbox_items_there", items.length, "is there already.", "are there already.")
      : tn("web_seedbox_items_left", items.length, "stayed there.", "stayed there.")}
  </span>
</h2>
<p class="mt-2.5 mb-4 self-stretch text-[14px] leading-[1.5] text-muted max-[699px]:mb-3">
  {asking
    ? t("web_seedbox_choose_hint", "Choose which to fetch. What arrives next always comes.")
    : t("web_seedbox_choose_left_hint", "Choose which to fetch.")}
</p>

<div
  class="-mx-3 grid max-h-[304px] w-[calc(100%+1.5rem)] shrink-0 grid-cols-[minmax(0,1fr)] gap-0.5 overflow-y-auto max-[699px]:max-h-[150px]"
  role="group"
  aria-label={t("web_seedbox_on_box", "On the seedbox")}
>
  {#each items as item (item.name)}
    {@const on = chosen.includes(item.name)}
    <button
      type="button"
      aria-pressed={on}
      class={[
        "group flex cursor-pointer items-center gap-3 rounded-[9px] px-3 py-[7px] text-left text-[14px] -outline-offset-2",
        on
          ? "bg-raised text-ink shadow-[inset_0_1px_0_var(--color-hi)]"
          : "text-muted hover:bg-raised/60",
      ]}
      onclick={() => toggle(item.name)}
    >
      <span
        class={[
          "size-3 shrink-0 rounded-full",
          on
            ? "bg-accent"
            : "shadow-[inset_0_0_0_1.5px_var(--color-line-strong)] group-hover:shadow-[inset_0_0_0_1.5px_var(--color-accent)]",
        ]}
      ></span>
      <span class="min-w-0 flex-1 truncate" title={item.name}>{item.name}</span>
      <span class="shrink-0 font-mono text-[13px] text-faint">{size(item.size)}</span>
    </button>
  {/each}
</div>

<div
  class="mt-4 mb-6 w-full border-t border-line pt-4 max-[699px]:mt-3 max-[699px]:mb-4 max-[699px]:pt-3"
>
  <Facts {facts} />
</div>

<div class="flex w-full flex-col gap-2">
  <button
    type="button"
    class="key key-primary"
    disabled={busy || !items.length || (!asking && !chosen.length)}
    onclick={() => answer(chosen)}
  >
    {#if chosen.length}
      {tn("web_seedbox_fetch_chosen", chosen.length, "Fetch this download", "Fetch the {n} chosen")}
      <span class="legend">{size(chosenSize)}</span>
    {:else if asking}
      {t("web_seedbox_only_next", "Only what arrives next")}
    {:else}
      {t("web_seedbox_fetch", "Fetch")}
    {/if}
  </button>
  <div class="flex gap-2">
    <button
      type="button"
      class="key min-w-0 flex-1"
      disabled={busy || !items.length}
      onclick={() => answer(items.map((item) => item.name))}
    >
      {t("web_seedbox_fetch_all", "Fetch everything")}
      <span class="legend">{size(total)}</span>
    </button>
    {#if !asking}
      <button type="button" class="key" onclick={() => (choice.open = false)}>
        {t("web_cancel", "Cancel")}
      </button>
    {/if}
  </div>
</div>
{#if error}
  <p class="mt-3 self-stretch text-[13px] text-caution" role="alert">{error}</p>
{/if}
