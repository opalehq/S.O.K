<script lang="ts">
  import Line from "../settings/Line.svelte";
  import { subtitlesProblemText } from "../../lib/errors";
  import { languageName } from "../../lib/format";
  import { i18n, t, tn } from "../../lib/i18n.svelte";
  import { subtitles, subtitlesPlace, type SubtitlesTest } from "../../lib/subtitles.svelte";

  // The scene of the Subtitles block: a video with the subtitles it gets, as
  // files next to it or as tracks of its MKV, then the downloads left today, or what stops them.
  let { test }: { test: SubtitlesTest | "testing" | null } = $props();

  const VIDEO = "Interstellar (2014)";
  const status = $derived(subtitles.status);
  const tested = $derived(test !== "testing" ? test : null);
  const languages = $derived(
    subtitles.settings?.languages.length ? subtitles.settings.languages : [i18n.language],
  );
  const problem = $derived(tested ? tested.error : (status?.error ?? null));
  const left = $derived(tested ? tested.remaining : (status?.remaining ?? null));
  const allowed = $derived(tested ? tested.allowed : (status?.allowed ?? null));
</script>

<p class="label mb-[22px] self-stretch">
  {t("web_live_preview", "Live preview")} · {t("web_tracks_subtitles", "Subtitles")}
</p>
<div class="grid self-stretch font-mono text-[13px]">
  <p class="truncate py-2 text-ink">{VIDEO}.mkv</p>
  {#each languages as code (code)}
    <p class="truncate border-t border-line py-2 pl-4 text-muted">
      {#if subtitlesPlace() === "mkv"}
        <b class="font-medium text-ink">{languageName(code, i18n.language)}</b>
        · {t("web_subtitles_track", "track of the MKV")}
      {:else}
        {VIDEO}<b class="font-medium text-ink">.{code}</b>.srt
      {/if}
    </p>
  {/each}
</div>
{#if test || status?.error || status?.waiting || left !== null}
  <div
    class="mt-6 grid gap-1.5 self-stretch rounded-xl bg-surface px-[18px] py-4 text-[14px] shadow-[inset_0_1px_0_var(--color-hi),0_0_0_1px_var(--color-line),0_30px_60px_var(--drop)]"
    role="status"
  >
    {#if test === "testing"}
      <p class="text-muted">{t("testing", "Testing...")}</p>
    {:else}
      {#if problem}
        <p class="leading-[1.5] text-caution">
          {subtitlesProblemText(problem, status?.reset ?? null)}
        </p>
      {:else if tested}
        <p class="font-semibold">✓ {t("web_subtitles_account_ok", "Account connected")}</p>
      {/if}
      {#if left !== null}
        <Line
          label={t("web_subtitles_left", "Downloads left today")}
          value={allowed === null ? String(left) : `${left} / ${allowed}`}
        />
      {/if}
      {#if status?.waiting && !tested}
        <Line
          label={t("web_subtitles_waiting", "Waiting")}
          value={tn("web_videos", status.waiting, "{n} video", "{n} videos")}
        />
      {/if}
    {/if}
  </div>
{/if}
<p class="mt-[22px] self-stretch text-[13px] leading-[1.5] text-faint">
  {t(
    "web_subtitles_rule",
    "When the downloads of the day are used up, the other videos wait for the next day. If you undo a sort, the subtitle goes with its video.",
  )}
</p>
