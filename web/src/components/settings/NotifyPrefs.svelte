<script lang="ts">
  import Choice from "./Choice.svelte";
  import Switch from "./Switch.svelte";
  import { t } from "../../lib/i18n.svelte";
  import { MEDIA_PAGES } from "../../lib/pages";
  import { NOTIFY_EVENTS, saveSettings, type NotifyPref } from "../../lib/settings.svelte";

  // How a target is told, in its open line: the events to tell, then how
  // (detail, when, quiet hours, media, mention). Each change is saved at
  // once, like the switches of the settings.
  let {
    target,
    pref,
    mention = false,
    onerror,
  }: {
    target: string;
    pref: NotifyPref;
    /** Discord: who the problems mention. */
    mention?: boolean;
    onerror: (error: unknown) => void;
  } = $props();

  // A time or a mention while typed; null: the saved one.
  let typed = $state<Partial<Record<keyof NotifyPref, string>>>({});

  async function change(fields: Partial<NotifyPref>) {
    try {
      await saveSettings({ notify_prefs: { [target]: fields } });
    } catch (error) {
      onerror(error);
    }
  }

  async function saveTyped(key: "daily_at" | "quiet_from" | "quiet_to" | "mention") {
    const value = typed[key];
    if (value !== undefined && value.trim() !== pref[key]) await change({ [key]: value.trim() });
    // A refused value gives the field back its saved one.
    delete typed[key];
  }

  function toggleEvent(event: string, on: boolean) {
    const events = NOTIFY_EVENTS.filter((one) => (one === event ? on : pref.events.includes(one)));
    change({ events });
  }

  function toggleMedia(media: string) {
    const on = !pref.media.includes(media);
    const chosen = MEDIA_PAGES.map((page) => page.mediaType as string).filter((one) =>
      one === media ? on : pref.media.includes(one),
    );
    // At least one: with none, nothing would be told.
    if (chosen.length) change({ media: chosen });
  }

  const EVENTS: Record<string, [string, string, string, string]> = {
    renamed: [
      "web_notify_event_renamed",
      "Files sorted",
      "web_notify_event_renamed_hint",
      "after each sorting, by hand or automatic",
    ],
    blocked: [
      "web_notify_event_blocked",
      "Automatic sorting blocked",
      "web_notify_event_blocked_hint",
      "missing room, rename refused",
    ],
    seedbox: [
      "web_notify_event_seedbox",
      "Seedbox",
      "web_notify_event_seedbox_hint",
      "a problem, missing room, back to normal",
    ],
    library_checked: [
      "web_notify_event_library",
      "Check done",
      "web_notify_event_library_hint",
      "the check of the library",
    ],
    better_version: [
      "web_notify_event_better",
      "Better version",
      "web_notify_event_better_hint",
      "replaced, or waiting for your choice",
    ],
    low_disk: [
      "web_notify_event_low_disk",
      "Disk almost full",
      "web_notify_event_low_disk_hint",
      "under the threshold above",
    ],
  };
</script>

{#snippet clock(key: "daily_at" | "quiet_from" | "quiet_to", label: string)}
  <input
    type="time"
    class="field h-7 w-[108px] px-2 font-mono text-[13px]"
    value={typed[key] ?? pref[key]}
    oninput={(event) => (typed[key] = event.currentTarget.value)}
    onchange={() => saveTyped(key)}
    aria-label={label}
  />
{/snippet}

<p class="label mt-3.5 mb-1.5">{t("web_notify_tell_for", "Tell for")}</p>
<div class="grid grid-cols-2 gap-x-4 gap-y-1.5 max-[699px]:grid-cols-1">
  {#each NOTIFY_EVENTS as event (event)}
    {@const [key, english, hintKey, hint] = EVENTS[event]}
    <label class="flex cursor-pointer items-start gap-2 text-[13.5px] text-ink">
      <input
        type="checkbox"
        class="mt-[3px] accent-[var(--color-accent)]"
        checked={pref.events.includes(event)}
        onchange={(e) => toggleEvent(event, e.currentTarget.checked)}
      />
      <span>
        {t(key, english)}
        <small class="block text-[12px] text-faint">{t(hintKey, hint)}</small>
      </span>
    </label>
  {/each}
</div>

<p class="label mt-4 mb-1">{t("web_notify_how", "How to send")}</p>
<div class="grid">
  <div class="flex min-h-[32px] flex-wrap items-center gap-x-3 text-[13.5px] text-muted">
    <span class="w-[130px] shrink-0">{t("web_notify_detail", "Detail")}</span>
    <Choice
      label={t("web_notify_detail", "Detail")}
      options={[
        { value: "short", label: t("web_notify_short", "Short") },
        { value: "long", label: t("web_notify_long", "Detailed") },
      ]}
      value={pref.detail}
      onchoose={(detail) => change({ detail })}
    />
    <span class="text-[12.5px] text-faint">
      {pref.detail === "short"
        ? t("web_notify_short_hint", "one line")
        : t("web_notify_long_hint", "posters, fields and the list of the files")}
    </span>
  </div>
  <div class="flex min-h-[32px] flex-wrap items-center gap-x-3 text-[13.5px] text-muted">
    <span class="w-[130px] shrink-0">{t("web_notify_delivery", "Send")}</span>
    <Choice
      label={t("web_notify_delivery", "Send")}
      options={[
        { value: "now", label: t("web_notify_now", "Each time") },
        { value: "hourly", label: t("web_notify_hourly", "Every hour") },
        { value: "daily", label: t("web_notify_daily", "Daily summary") },
      ]}
      value={pref.delivery}
      onchoose={(delivery) => change({ delivery })}
    />
    {#if pref.delivery === "daily"}
      <span class="flex items-center gap-1.5">
        {t("web_notify_at", "at")}
        {@render clock("daily_at", t("web_notify_daily_at", "Time of the daily summary"))}
      </span>
    {/if}
  </div>
  <div class="flex min-h-[34px] flex-wrap items-center gap-x-3 text-[13.5px] text-muted">
    <span class="w-[130px] shrink-0">{t("web_notify_quiet", "Quiet hours")}</span>
    <span class="w-10">
      <Switch
        label=""
        ariaLabel={t("web_notify_quiet", "Quiet hours")}
        checked={pref.quiet}
        onchange={(quiet) => change({ quiet })}
      />
    </span>
    {#if pref.quiet}
      <span class="flex items-center gap-1.5">
        {t("web_notify_from", "from")}
        {@render clock("quiet_from", t("web_notify_quiet_from", "Start of the quiet hours"))}
        {t("web_notify_to", "to")}
        {@render clock("quiet_to", t("web_notify_quiet_to", "End of the quiet hours"))}
      </span>
    {/if}
  </div>
  <div class="flex min-h-[32px] flex-wrap items-center gap-x-3 text-[13.5px] text-muted">
    <span class="w-[130px] shrink-0">{t("web_notify_media", "Media")}</span>
    <span class="flex flex-wrap gap-1.5">
      {#each MEDIA_PAGES as page (page.mediaType)}
        {@const on = pref.media.includes(page.mediaType ?? "")}
        <button
          type="button"
          aria-pressed={on}
          class={[
            "h-[26px] cursor-pointer rounded-full px-2.5 text-[12.5px]",
            on
              ? "bg-key font-medium text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)]"
              : "text-faint shadow-[inset_0_0_0_1px_var(--color-line)] hover:text-muted",
          ]}
          onclick={() => toggleMedia(page.mediaType ?? "")}
        >
          {t(page.key, page.english)}
        </button>
      {/each}
    </span>
  </div>
  {#if mention}
    <div class="flex min-h-[34px] flex-wrap items-center gap-x-3 text-[13.5px] text-muted">
      <span class="w-[130px] shrink-0">{t("web_notify_mention", "Mention")}</span>
      <input
        type="text"
        class="field h-7 w-[130px] px-2 font-mono text-[13px]"
        value={typed.mention ?? pref.mention}
        placeholder="@here"
        oninput={(event) => (typed.mention = event.currentTarget.value)}
        onchange={() => saveTyped("mention")}
        aria-label={t("web_notify_mention", "Mention")}
      />
      <span class="text-[12.5px] text-faint">
        {t("web_notify_mention_hint", "for the problems only")}
      </span>
    </div>
  {/if}
</div>
<p class="mt-2 text-[12.5px] leading-[1.5] text-faint">
  {pref.delivery === "now" && !pref.quiet
    ? t("web_notify_now_note", "Each event goes at once.")
    : t(
        "web_notify_wait_note",
        "The problems always go at once, even in quiet hours. The rest waits for the summary, or for the end of the quiet hours.",
      )}
</p>
