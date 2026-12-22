<script lang="ts">
  // The posters of the library: a movie, a series, an album or a book each,
  // with its quality and, in amber, what to look at. A large library shows
  // as one scrolls.
  import { sizeText } from "../../lib/disks";
  import { i18n } from "../../lib/i18n.svelte";
  import { markOf, posterLine, type Item } from "../../lib/contents.svelte";
  import type { Finding } from "../../lib/library.svelte";
  import Cover from "./Cover.svelte";

  let {
    list,
    items,
    findings,
    openId,
    onopen,
  }: {
    /** Which list it is: another one starts from its top, not the same one
     * read again. */
    list: string;
    items: Item[];
    /** The findings of each item, by its id, those left too. */
    findings: Map<string, Finding[]>;
    openId: string | null;
    onopen: (item: Item) => void;
  } = $props();

  const STEP = 60;
  let limit = $state(STEP);
  let end = $state<HTMLElement | null>(null);

  $effect(() => {
    void list;
    limit = STEP;
  });

  $effect(() => {
    // Watched anew after each step: a wide screen may show the end still.
    void limit;
    if (!end) return;
    const watch = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) limit += STEP;
      },
      // The list of the page is what scrolls (Split).
      { root: end.closest("section"), rootMargin: "1200px" },
    );
    watch.observe(end);
    return () => watch.disconnect();
  });
</script>

<div
  class="grid grid-cols-[repeat(auto-fill,minmax(118px,1fr))] gap-x-4 gap-y-5 pt-1 max-[699px]:grid-cols-3 max-[699px]:gap-x-3"
>
  {#each items.slice(0, limit) as item (item.id)}
    {@const own = findings.get(item.id) ?? []}
    {@const mark = markOf(own)}
    {@const line = posterLine(item, own)}
    <button
      type="button"
      class="group block min-w-0 cursor-pointer self-start text-left"
      aria-current={item.id === openId ? "true" : undefined}
      onclick={() => onopen(item)}
    >
      <span
        class={[
          "block rounded-[9px]",
          item.id === openId && "shadow-[0_0_0_3px_var(--color-bg),0_0_0_4.5px_var(--color-ink)]",
        ]}
      >
        <Cover poster={item.poster} title={item.title} square={item.media_type === "music"} />
      </span>
      <span class="mt-2.5 block truncate text-[13.5px] font-semibold tracking-[-0.01em]">
        {item.title}
      </span>
      {#if item.by}<span class="block truncate text-[12.5px] text-muted">{item.by}</span>{/if}
      {#if line || item.media_type === "movies"}
        <span
          class={["block truncate font-mono text-[11.5px]", item.by ? "text-faint" : "text-muted"]}
        >
          {line}{#if item.media_type === "movies"}<span class={line ? "max-[699px]:hidden" : ""}
              >{line ? " · " : ""}{sizeText(item.size, i18n.language)}</span
            >{/if}
        </span>
      {/if}
      {#if mark}<span class="block truncate text-[12px] text-caution">{mark}</span>{/if}
    </button>
  {/each}
</div>
{#if limit < items.length}<div bind:this={end} class="h-px"></div>{/if}
