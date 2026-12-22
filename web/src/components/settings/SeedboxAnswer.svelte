<script lang="ts">
  import Line from "./Line.svelte";
  import { sizeText } from "../../lib/disks";
  import { seedboxProblemText } from "../../lib/errors";
  import { i18n, t, tn } from "../../lib/i18n.svelte";
  import { seedbox, type SeedboxProtocol } from "../../lib/seedbox.svelte";

  // What the seedbox answered to Test or to the last pass: why it failed, or
  // what is there. On the scene of the settings, and under the Test key where
  // the scene is closed (under 1000px).
  let {
    answer,
    protocol,
  }: {
    answer: {
      error: string | null;
      detail: string;
      remote_count: number;
      to_fetch: number;
      to_fetch_bytes: number;
      free?: number | null;
    };
    protocol: SeedboxProtocol;
  } = $props();

  const waits = $derived(seedbox.status?.enabled ? (seedbox.status.to_choose ?? null) : null);
</script>

{#if answer.error}
  <p class="font-semibold text-caution">
    {t("web_seedbox_refused_title", "Connection failed")}
  </p>
  <p class="leading-[1.5] text-muted">{seedboxProblemText(answer.error, answer.detail)}</p>
{:else}
  <p class="flex items-center gap-2 font-semibold">
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="2.4"
      aria-hidden="true"><path d="m5 12 5 5 9-10" /></svg
    >
    {t("web_seedbox_connected", "Connected in {protocol}", { protocol: protocol.toUpperCase() })}
  </p>
  <Line
    label={t("web_seedbox_on_box", "On the seedbox")}
    value={tn("web_n_files", answer.remote_count, "{n} file", "{n} files")}
  />
  <Line
    label={t("web_seedbox_not_fetched", "Not fetched yet")}
    value={`${answer.to_fetch} · ${sizeText(answer.to_fetch_bytes, i18n.language)}`}
  />
  {#if waits && !waits.asking}
    <Line
      label={t("web_seedbox_left_there", "Left on the seedbox")}
      value={`${waits.files} · ${sizeText(waits.size, i18n.language)}`}
    />
  {/if}
  {#if answer.free !== null && answer.free !== undefined}
    <Line
      label={t("web_seedbox_free", "Free for the arrival")}
      value={sizeText(answer.free, i18n.language)}
    />
  {/if}
{/if}
