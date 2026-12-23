<script lang="ts">
  import Facts, { type Fact } from "./Facts.svelte";
  import { sizeText } from "../../lib/disks";
  import { errorText, seedboxProblemText } from "../../lib/errors";
  import { i18n, t, tn } from "../../lib/i18n.svelte";
  import { passNow, seedbox, trustNewKey } from "../../lib/seedbox.svelte";

  // The Seedbox of the scene of the Analysis page: the transfer running,
  // what waits (room, a file still moving there), the last problem, what
  // arrived today and the next pass. Nothing when the seedbox is off.
  const status = $derived(seedbox.status);
  const last = $derived(status?.last ?? null);
  let error = $state("");
  let busy = $state(false);

  const size = (bytes: number) => sizeText(bytes, i18n.language);
  const clock = (date: string) =>
    new Intl.DateTimeFormat(i18n.language, { hour: "2-digit", minute: "2-digit" }).format(
      new Date(date),
    );

  // The items that wait on the seedbox: their top folder, once each; never
  // the one on its way here. An item with only new files is being checked
  // (the next pass compares its size); one whose files changed still moves.
  const top = (path: string) => path.split("/")[0];
  const moving = $derived.by(() => {
    const checking = new Set((last?.checking ?? []).map(top));
    const here = status?.fetching ?? (status?.transfer ? top(status.transfer.path) : null);
    return [...new Set((last?.waiting ?? []).map(top))]
      .filter((name) => name !== here)
      .map((name) => ({ name, checking: checking.has(name) }));
  });

  const head = $derived.by(() => {
    if (!status) return "";
    if (status.transfer) {
      return t("web_seedbox_rate_now", "{rate}/s", { rate: size(status.transfer.speed) });
    }
    if (status.running) return t("web_seedbox_looking", "looking…");
    if (last?.error) return t("web_seedbox_stopped", "stopped");
    if (status.to_choose?.asking) return t("web_seedbox_asks", "waits for your choice");
    if (last?.no_room.length)
      return tn(
        "web_seedbox_wait_room",
        last.no_room.length,
        "{n} waits for room",
        "{n} wait for room",
      );
    if (last && last.to_fetch > 0)
      return tn("web_seedbox_left", last.to_fetch, "{n} to fetch", "{n} to fetch");
    return last ? t("web_seedbox_up_to_date", "up to date") : "";
  });

  const percent = $derived(
    status?.transfer?.size ? Math.floor((100 * status.transfer.done) / status.transfer.size) : 0,
  );
  const minutesLeft = $derived.by(() => {
    const transfer = status?.transfer;
    if (!transfer?.speed) return null;
    return Math.max(1, Math.round((transfer.size - transfer.done) / transfer.speed / 60));
  });

  const facts = $derived<Fact[]>(
    status
      ? [
          {
            label: t("web_seedbox_today", "Fetched today"),
            value: status.today.files
              ? `${status.today.files} · ${size(status.today.bytes)}`
              : t("web_seedbox_none", "none"),
            tone: "faint",
          },
          ...(status.next && !status.running
            ? [
                {
                  label: t("web_seedbox_next", "Next pass"),
                  value: clock(status.next),
                  tone: "faint" as const,
                },
              ]
            : []),
        ]
      : [],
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
</script>

{#if status?.enabled}
  <p class="label mt-[30px] mb-3">{t("web_seedbox", "Seedbox")}</p>
  <!-- minmax(0, 1fr): a long release name is cut ("…"), it never widens the
       column past the scene and pushes the percentage and totals out. -->
  <div class="grid w-full grid-cols-[minmax(0,1fr)] gap-3 text-[14px] text-muted">
    <div class="flex [align-items:last_baseline] gap-2">
      <span class="max-w-[60%] shrink-0 truncate"
        >{status.host} · {status.protocol.toUpperCase()}</span
      >
      <span class="min-w-4 flex-1 -translate-y-1 border-b border-dotted border-line-strong"></span>
      <span
        class={[
          "font-mono text-[13px]",
          last?.error || last?.no_room.length ? "text-caution" : "text-ink",
        ]}>{head}</span
      >
    </div>

    {#if status.transfer}
      <div>
        <div class="flex gap-2.5">
          <span class="min-w-0 flex-1 truncate text-ink">{status.transfer.path}</span>
          <span class="shrink-0 font-mono text-[13px]">{percent} %</span>
        </div>
        <div class="mt-1.5 h-1 overflow-hidden rounded-sm bg-line-strong">
          <div class="h-full rounded-sm bg-ink" style:width="{percent}%"></div>
        </div>
        <p class="mt-1.5 font-mono text-[12.5px] text-faint">
          {t("web_seedbox_done_of", "{done} of {size}", {
            done: size(status.transfer.done),
            size: size(status.transfer.size),
          })}{#if minutesLeft}{" · "}{t("web_seedbox_minutes_left", "{n} min left", {
              n: minutesLeft,
            })}{/if}{#if status.transfer.resumed_from}{" · "}{t(
              "web_seedbox_resumed",
              "resumed after a cut",
            )}{/if}
        </p>
      </div>
    {/if}

    {#if last?.error}
      <div
        class="rounded-[10px] bg-[color-mix(in_srgb,var(--color-caution)_10%,transparent)] px-3 py-2.5 text-[13.5px] leading-[1.5] shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--color-caution)_30%,transparent)]"
        role="status"
      >
        {seedboxProblemText(last.error, last.error === "refused" ? last.detail : "")}
        {#if last.error === "host_key_changed"}
          <button
            type="button"
            class="key key-sm mt-2"
            disabled={busy}
            onclick={() => run(trustNewKey)}
          >
            {t("web_seedbox_trust", "Trust the new key")}
          </button>
        {/if}
      </div>
    {/if}

    {#each last?.no_room ?? [] as wait (wait.path)}
      <div
        class="rounded-[10px] bg-[color-mix(in_srgb,var(--color-caution)_10%,transparent)] px-3 py-2.5 text-[13.5px] leading-[1.5] shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--color-caution)_30%,transparent)]"
        role="status"
      >
        <b class="font-semibold text-caution">{t("web_seedbox_no_room", "Not enough room.")}</b>
        {t(
          "web_seedbox_no_room_detail",
          "{name} needs {left}; {free} are left, the margin kept. It arrives once room is made.",
          { name: wait.path.split("/")[0], left: size(wait.left), free: size(wait.free) },
        )}
      </div>
    {/each}

    {#each moving.slice(0, 2) as item (item.name)}
      <div class="flex gap-2.5">
        <span class="min-w-0 flex-1 truncate">{item.name}</span>
        <span class="shrink-0 text-[13px] text-faint">
          {item.checking
            ? t("web_seedbox_checking", "being checked")
            : t("web_seedbox_still_there", "still downloading there")}
        </span>
      </div>
    {/each}

    <Facts {facts} />

    <div class="flex items-center gap-3">
      <button
        type="button"
        class="key key-sm"
        disabled={busy || status.running}
        onclick={() => run(passNow)}
      >
        {t("web_seedbox_pass_now", "Look now")}
      </button>
      {#if error}<span class="text-[13px] text-caution" role="alert">{error}</span>{/if}
    </div>
  </div>
{/if}
