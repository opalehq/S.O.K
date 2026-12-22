<script lang="ts">
  // The poster of an item of the library, read when it comes into view; its
  // title on a plain ground without one.
  import { bigPosterUrl } from "../../lib/rows";

  let {
    poster,
    title,
    square = false,
  }: { poster: string | null; title: string; square?: boolean } = $props();

  let broken = $state<string | null>(null);
  const url = $derived(bigPosterUrl(poster));
</script>

<span
  class={[
    "relative block w-full overflow-hidden rounded-[9px] bg-raised",
    square ? "aspect-square" : "aspect-[2/3]",
  ]}
>
  {#if url && url !== broken}
    <img
      src={url.replace("/t/p/w500/", "/t/p/w342/")}
      alt=""
      loading="lazy"
      decoding="async"
      class="absolute inset-0 h-full w-full object-cover"
      onerror={() => (broken = url)}
    />
  {:else}
    <span
      class="absolute inset-0 flex items-center justify-center p-3 text-center text-[13px] leading-[1.3] font-semibold tracking-[-0.01em] text-muted"
    >
      <span class="line-clamp-4 [overflow-wrap:anywhere]">{title}</span>
    </span>
  {/if}
  <span class="absolute inset-0 rounded-[9px] shadow-[inset_0_0_0_1px_var(--color-hi)]"></span>
</span>
