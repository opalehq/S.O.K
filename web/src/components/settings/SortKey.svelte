<script lang="ts">
  import { onMount } from "svelte";

  import Choice from "./Choice.svelte";
  import Line from "./Line.svelte";
  import OpenBox from "./OpenBox.svelte";
  import { copyText } from "../../lib/copy";
  import { errorText } from "../../lib/errors";
  import { i18n, t } from "../../lib/i18n.svelte";
  import {
    loadSortKey,
    makeSortKey,
    removeSortKey,
    sortCommand,
    type Client,
  } from "../../lib/sortKey";

  // The sort key, a line of the Automatic sorting block: a download client
  // says that a download is finished, and it is sorted at once. The key shows
  // once, when it is made, with the command to paste in the client.
  let {
    open,
    ontoggle,
    address,
  }: {
    open: boolean;
    ontoggle: () => void;
    /** The address of the server, for the command. */
    address: string;
  } = $props();

  let created = $state<string | null>(null);
  let key = $state("");
  let client = $state<Client>("qbittorrent");
  let copied = $state<"key" | "command" | null>(null);
  let busy = $state(false);
  let error = $state("");

  onMount(() => {
    loadSortKey()
      .then((date) => (created = date))
      .catch(() => {});
  });

  // Closed, the key is gone from the screen too.
  $effect(() => {
    if (!open) key = "";
  });

  const day = $derived(
    created
      ? new Date(created).toLocaleDateString(i18n.language, { day: "numeric", month: "short" })
      : "",
  );
  const command = $derived(
    sortCommand(client, key, address, t("web_sort_key_name", "NAME").replaceAll('"', "")),
  );
  const CLIENTS = $derived<{ value: Client; label: string }[]>([
    { value: "qbittorrent", label: "qBittorrent" },
    { value: "transmission", label: "Transmission" },
    { value: "other", label: t("web_sort_key_other", "Other") },
  ]);
  const where = $derived(
    {
      qbittorrent: t(
        "web_sort_key_qbittorrent",
        "In qBittorrent: Options, Downloads, “Run external program on torrent finished”.",
      ),
      transmission: t(
        "web_sort_key_transmission",
        "In a script that can be run, given to Transmission as “script-torrent-done-filename”, with “script-torrent-done-enabled” set to true.",
      ),
      other: t(
        "web_sort_key_other_hint",
        "Put the name of the file or folder that is finished in place of {name}.",
        { name: t("web_sort_key_name", "NAME") },
      ),
    }[client],
  );

  async function run(action: () => Promise<void>) {
    busy = true;
    error = "";
    try {
      await action();
    } catch (exc) {
      error = errorText(exc);
    } finally {
      busy = false;
    }
  }

  const make = () =>
    run(async () => {
      const made = await makeSortKey();
      key = made.key;
      created = made.created;
    });

  const remove = () =>
    run(async () => {
      await removeSortKey();
      key = "";
      created = null;
    });

  async function copy(what: "key" | "command") {
    copied = null;
    if (!(await copyText(what === "key" ? key : command))) return;
    copied = what;
    setTimeout(() => {
      if (copied === what) copied = null;
    }, 2000);
  }
</script>

{#snippet copyKey(what: "key" | "command")}
  <button type="button" class="key key-sm shrink-0" onclick={() => copy(what)}>
    {copied === what ? t("web_copied", "Copied") : t("web_copy", "Copy")}
  </button>
{/snippet}

<Line
  label={t("web_sort_key", "Sort as soon as a torrent ends")}
  value={created
    ? t("web_sort_key_made", "key of {date}", { date: day })
    : t("web_sort_key_none", "no key")}
  tone="muted"
  {open}
  onclick={ontoggle}
/>
{#if open}
  <OpenBox
    text={key
      ? ""
      : created
        ? t(
            "web_sort_key_kept_hint",
            "Your torrent client tells S.O.K when a download is finished: it is sorted at once. A new key replaces the old one.",
          )
        : t(
            "web_sort_key_hint",
            "Your torrent client tells S.O.K when a download is finished: it is sorted at once. It needs a key, which allows nothing else. What comes from your seedbox is already sorted when it arrives.",
          )}
  >
    {#if key}
      <p class="mb-3 text-[13px] leading-[1.5] text-muted">
        <b class="font-semibold text-ink">{t("web_sort_key_copy_now", "Copy it now.")}</b>
        {t("web_sort_key_once", "It will not be shown again.")}
      </p>
      <div class="flex items-center gap-2">
        <code
          class="flex h-[34px] min-w-0 flex-1 items-center rounded-[10px] border border-line-strong bg-raised px-3 font-mono text-[13px] text-ink"
        >
          <span class="truncate select-all">{key}</span>
        </code>
        {@render copyKey("key")}
      </div>
      <div class="mt-3.5 mb-1.5">
        <Line label={t("web_sort_key_command", "The command for")}>
          <Choice
            label={t("web_sort_key_command", "The command for")}
            options={CLIENTS}
            value={client}
            onchoose={(chosen) => (client = chosen)}
          />
        </Line>
      </div>
      <div class="flex items-start gap-2">
        <code
          class="min-w-0 flex-1 rounded-[10px] border border-line-strong bg-raised px-3 py-2 font-mono text-[12.5px] leading-[1.55] [overflow-wrap:anywhere] break-words whitespace-pre-wrap text-ink select-all"
          >{command}</code
        >
        {@render copyKey("command")}
      </div>
      <p class="mt-2 text-[13px] leading-[1.5] text-faint">{where}</p>
    {:else}
      <div class="flex flex-wrap gap-2">
        <button type="button" class="key key-sm" disabled={busy} onclick={make}>
          {created ? t("web_sort_key_new", "New key") : t("web_sort_key_make", "Create the key")}
        </button>
        {#if created}
          <button type="button" class="key key-sm" disabled={busy} onclick={remove}>
            {t("web_sort_key_remove", "Remove the key")}
          </button>
        {/if}
      </div>
    {/if}
    {#if error}
      <p class="mt-2 text-[13px] text-caution" role="alert">{error}</p>
    {/if}
  </OpenBox>
{/if}
