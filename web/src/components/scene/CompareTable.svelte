<script lang="ts">
  // The before / after of a movie or an album the library already has, as on
  // the scene of the desktop app: each criterion with the old copy then the
  // new one, the better side in ink, an unknown old quality in the caution
  // color, the size for information, and where each quality was read. A
  // track: its format (the family decides), then its quality.
  import {
    blownUp,
    trackFormat,
    isTrack,
    qualityParts,
    winner,
    type Criterion,
    type Quality,
    type Verdict,
  } from "../../lib/copies";
  import { clueText, type FlacVerdict } from "../../lib/flac";
  import { i18n, t } from "../../lib/i18n.svelte";
  import { sizeText } from "../../lib/disks";

  let { verdict }: { verdict: Verdict } = $props();

  const criteria: [Criterion, () => string][] = [
    ["resolution", () => t("copies_resolution", "Resolution")],
    ["image", () => t("copies_image", "Image")],
    ["codec", () => t("copies_codec", "Codec")],
    ["source", () => t("copies_source", "Source")],
  ];

  const old = $derived(qualityParts(verdict.old));
  const now = $derived(qualityParts(verdict.new));
  const track = $derived(isTrack(verdict));
  // A track: the side the family of its format puts first.
  const trackWinner = $derived(
    verdict.reason === "format" || verdict.reason === "real"
      ? verdict.verdict === "better"
        ? "new"
        : "old"
      : "",
  );
  // Two lossless tracks: their format says nothing, their quality decides.
  const formatWinner = $derived(verdict.reason === "real" ? "" : trackWinner);

  /** "16 bits · 44.1 kHz" of a lossless track, "320 kbit/s" of a lossy one. */
  function audioQuality(quality: Quality): string {
    if (quality.lossless && quality.bits && quality.sample_rate) {
      const rate = new Intl.NumberFormat(i18n.language).format(quality.sample_rate / 1000);
      return t("copies_bits_rate", "{bits} bits · {rate} kHz", { bits: quality.bits, rate });
    }
    return quality.bitrate ? t("copies_bitrate", "{n} kbit/s", { n: quality.bitrate }) : "";
  }

  /** "16 bits · 44.1 kHz": what the sound of a track really has; "" when
   * it was not read. */
  function realQuality(quality: Quality): string {
    if (!quality.real_rate) return "";
    if (quality.real_bits) {
      return audioQuality({ ...quality, bits: quality.real_bits, sample_rate: quality.real_rate });
    }
    const rate = new Intl.NumberFormat(i18n.language).format(quality.real_rate / 1000);
    return t("copies_rate", "{rate} kHz", { rate });
  }

  /** What the fake FLAC check said of a track; "" when it was not read. */
  function checkedText(flac: FlacVerdict | null | undefined): string {
    if (flac?.status === "ok") return t("copies_flac_ok", "nothing suspect");
    if (flac?.status === "suspect") return clueText(flac);
    return "";
  }

  const blown = $derived(blownUp(verdict.old) || blownUp(verdict.new));
  const checking = $derived(verdict.reason === "checking");
  /** The "Checked" line of a track, old then new; null when none was read.
   * A lossy track is never read. */
  const checked = $derived.by<[string, string] | null>(() => {
    if (!track || !(verdict.flac || verdict.old_flac || checking)) return null;
    const waiting = checking ? t("copies_flac_checking", "reading…") : "";
    return [
      checkedText(verdict.old_flac) || (verdict.old.lossless ? waiting : ""),
      checkedText(verdict.flac) || waiting,
    ];
  });

  function size(bytes: number | null): string {
    return bytes ? sizeText(bytes, i18n.language) : "—";
  }

  function readFrom(where: string): string {
    const names: Record<string, string> = {
      name: t("copies_from_name", "file name"),
      history: t("copies_from_history", "original name"),
      file: t("copies_from_file", "the file"),
    };
    return names[where] ?? "";
  }
</script>

{#snippet line(label: string, before: string, after: string, side: string)}
  <tr>
    <td class="truncate text-[14px] text-muted">{label}</td>
    <td
      class={[
        "truncate font-mono text-[13px] max-sm:text-[12px] max-sm:tracking-[-0.04em]",
        side === "old" ? "text-ink" : "text-faint",
      ]}
    >
      {before || "—"}
    </td>
    <td
      class={[
        "truncate font-mono text-[13px] max-sm:text-[12px] max-sm:tracking-[-0.04em]",
        side === "new" ? "text-ink" : "text-faint",
      ]}
    >
      {after || "—"}
    </td>
  </tr>
{/snippet}

<table class="w-full table-fixed border-collapse text-left">
  <thead>
    <tr
      class="text-[11px] font-semibold tracking-[0.08em] text-faint uppercase max-sm:text-[10px] max-sm:tracking-normal [&>th]:pb-2 [&>th]:font-semibold"
    >
      <th class="w-[26%]"></th>
      <th class="truncate">{t("copies_in_library", "In your library")}</th>
      <th class="truncate">{t("copies_arrives", "Arrives")}</th>
    </tr>
  </thead>
  <tbody class="[&_td]:py-[5px] [&>tr]:border-t [&>tr]:border-line">
    {#if track}
      {@render line(
        t("copies_format", "Format"),
        trackFormat(verdict.old),
        trackFormat(verdict.new),
        formatWinner,
      )}
      {@render line(
        t("copies_quality", "Quality"),
        audioQuality(verdict.old),
        audioQuality(verdict.new),
        blown ? "" : trackWinner,
      )}
      {#if blown}
        <!-- A CD blown up: what counts is what the sound really has. -->
        {@render line(
          t("copies_really", "In reality"),
          realQuality(verdict.old),
          realQuality(verdict.new),
          trackWinner,
        )}
      {/if}
      {#if checked !== null}
        <tr>
          <td class="truncate align-top text-[14px] text-muted"
            >{t("copies_flac_checked", "Checked")}</td
          >
          <!-- Sentences, not values: the text font, on two lines if needed. -->
          {#each [[checked[0], verdict.old_flac, "old"], [checked[1], verdict.flac, "new"]] as const as [said, flac, side] (side)}
            <td
              class={[
                "pr-2 align-top text-[13px] leading-[21px]",
                flac?.status === "suspect"
                  ? "text-caution"
                  : trackWinner === side && said
                    ? "text-ink"
                    : "text-faint",
              ]}
            >
              {said || "—"}
            </td>
          {/each}
        </tr>
      {/if}
    {/if}
    {#each track ? [] : criteria as [criterion, label] (criterion)}
      {@const side = winner(verdict, criterion)}
      <tr>
        <td class="truncate text-[14px] text-muted">{label()}</td>
        <td
          class={[
            "truncate font-mono text-[13px]",
            !old[criterion] ? "text-caution" : side === "old" ? "text-ink" : "text-faint",
          ]}
        >
          {old[criterion] || t("copies_unknown", "unknown")}
        </td>
        <td class={["truncate font-mono text-[13px]", side === "new" ? "text-ink" : "text-faint"]}>
          {now[criterion] || "—"}
        </td>
      </tr>
    {/each}
    <tr>
      <td class="truncate text-[14px] text-muted">{t("copies_size", "Size")}</td>
      <td class="truncate font-mono text-[13px] text-faint">{size(verdict.old_size)}</td>
      <td class="truncate font-mono text-[13px] text-faint">{size(verdict.new_size)}</td>
    </tr>
    <tr class="text-[12px] text-faint">
      <td class="truncate">{t("copies_read_in", "Read in")}</td>
      <td class="truncate">
        {verdict.old.resolution || verdict.old.format
          ? readFrom(verdict.old.read_from)
          : t("copies_from_nothing", "nothing sure")}
      </td>
      <td class="truncate">{readFrom(verdict.new.read_from)}</td>
    </tr>
  </tbody>
</table>
