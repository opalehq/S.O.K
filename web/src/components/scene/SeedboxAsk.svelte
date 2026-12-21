<script lang="ts">
  import { sizeText } from "../../lib/disks";
  import { i18n, t, tn } from "../../lib/i18n.svelte";
  import { follow, href } from "../../lib/router.svelte";
  import { choice, seedbox } from "../../lib/seedbox.svelte";

  // On the Analysis page, while the seedbox waits for the first choice: in
  // the list, since a phone never shows the scene of this page.
  const waits = $derived(seedbox.status?.to_choose ?? null);
  const size = (bytes: number) => sizeText(bytes, i18n.language);
</script>

{#if waits?.asking}
  <div class="mt-[26px] border-t border-line pt-4">
    <p class="m-0 text-[19px] leading-[1.25] font-semibold tracking-[-0.02em]">
      {tn("web_seedbox_items", waits.items, "{n} download", "{n} downloads")}
      <span class="text-muted">
        {tn(
          "web_seedbox_items_on",
          waits.items,
          "is already on your seedbox.",
          "are already on your seedbox.",
        )}
      </span>
    </p>
    <p class="mt-[3px] mb-3.5 text-[13.5px] leading-[1.5] text-muted">
      {waits.free === null
        ? t("web_seedbox_ask_size", "{size} in all.", { size: size(waits.size) })
        : t("web_seedbox_ask_room", "{size} in all, {free} free for the arrival.", {
            size: size(waits.size),
            free: size(waits.free),
          })}
      {t("web_seedbox_ask_wait", "Nothing is fetched before your answer.")}
    </p>
    <a
      class="key key-sm"
      href={href("/settings/seedbox")}
      onclick={(event) => {
        choice.open = true;
        follow(event);
      }}>{t("web_seedbox_choose", "Choose")}</a
    >
  </div>
{/if}
