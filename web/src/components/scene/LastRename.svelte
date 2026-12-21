<script lang="ts">
  // The last rename on one line, with its undo: on the home and on the empty
  // screen of a media type. It goes once undone (onundone).
  import { errorText } from "../../lib/errors";
  import { undo, type Operation } from "../../lib/history";
  import { i18n, t, tn } from "../../lib/i18n.svelte";
  import { follow, href } from "../../lib/router.svelte";
  import { settings } from "../../lib/settings.svelte";

  let {
    operation,
    onundone,
    history = false,
  }: {
    operation: Operation;
    onundone: () => void;
    /** Also a link to the History. */
    history?: boolean;
  } = $props();

  let asking = $state(false);
  let undoing = $state(false);
  let error = $state("");

  const videos = $derived(operation.files.filter((file) => !file.follows && !file.undone).length);

  function time(value: string): string {
    return new Intl.DateTimeFormat(i18n.language, { timeStyle: "short" }).format(new Date(value));
  }

  /** "Aujourd'hui à 09:30", "Hier à 21:42", "19 nov. à 03:15". */
  function when(value: string): string {
    const date = new Date(value);
    const today = new Date();
    const days = Math.round(
      (new Date(today.toDateString()).getTime() - new Date(date.toDateString()).getTime()) /
        86400000,
    );
    if (days === 0) return t("web_today_at", "Today at {time}", { time: time(value) });
    if (days === 1) return t("web_yesterday_at", "Yesterday at {time}", { time: time(value) });
    const day = new Intl.DateTimeFormat(i18n.language, { day: "numeric", month: "short" }).format(
      date,
    );
    return t("web_day_at", "{day} at {time}", { day, time: time(value) });
  }

  /** The destination folder of an operation: the folder of its type. */
  const destination = $derived.by(() => {
    const target = operation.files.find((file) => !file.follows)?.target ?? "";
    const folders = settings.data?.folders[operation.media_type] ?? [];
    return (
      folders.find((folder) => target.startsWith(`${folder.replace(/\/$/, "")}/`)) ??
      target.split("/").slice(0, -1).join("/")
    );
  });

  async function undoIt() {
    undoing = true;
    error = "";
    try {
      await undo(operation.id);
      asking = false;
      onundone();
    } catch (exc) {
      error = errorText(exc);
    } finally {
      undoing = false;
    }
  }
</script>

<div
  class="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl bg-surface px-4 py-3.5 text-left text-[14px] text-muted shadow-[inset_0_1px_0_var(--color-hi),0_0_0_1px_var(--color-line)]"
>
  {#if asking}
    <span class="flex-1">
      {tn(
        "web_undo_ask",
        videos,
        "Put this file back where it was?",
        "Put these {n} files back where they were?",
      )}
    </span>
    <button type="button" class="key key-sm key-primary" disabled={undoing} onclick={undoIt}>
      {t("web_undo_yes", "Yes, undo")}
    </button>
    <button type="button" class="key key-sm" onclick={() => (asking = false)}>
      {t("web_keep", "Keep")}
    </button>
  {:else}
    <span class="flex-1">
      <b class="font-medium text-ink">
        {operation.auto
          ? tn(
              "web_last_auto",
              videos,
              "{when}, the automatic sorting put away {n} file",
              "{when}, the automatic sorting put away {n} files",
              { when: when(operation.date) },
            )
          : tn(
              "web_last_manual",
              videos,
              "{when}, you put away {n} file",
              "{when}, you put away {n} files",
              { when: when(operation.date) },
            )}
      </b>
      {t("web_last_to", "to")}
      <code class="font-mono text-[13px] [overflow-wrap:anywhere]">{destination}</code>.
    </span>
    <button type="button" class="key key-sm" onclick={() => (asking = true)}>
      {t("web_undo_this", "Undo this")}
    </button>
    {#if history}
      <a href={href("/history")} onclick={follow} class="key key-sm">
        {t("web_see_history_short", "See the history")}
      </a>
    {/if}
  {/if}
  {#if error}<p class="w-full text-[13px] text-danger" role="alert">{error}</p>{/if}
</div>
