<script lang="ts">
  import { onDestroy, onMount } from "svelte";
  import { encode } from "uqr";

  import Line from "./Line.svelte";
  import OpenBox from "./OpenBox.svelte";
  import { errorText } from "../../lib/errors";
  import { i18n, t } from "../../lib/i18n.svelte";
  import {
    cleanAddress,
    forgetPhoneCode,
    loadPhones,
    makePhoneCode,
    phoneLink,
    phones,
    reachable,
    removePhone,
    renamePhone,
    spacedCode,
    type Phone,
    type PhoneCode,
  } from "../../lib/phones.svelte";

  // The phones that use the app: a line for each, opened to rename or remove
  // it, and the code that links another one. A code links one phone, once.
  let {
    openLine,
    ontoggle,
    address,
  }: {
    openLine: string | null;
    ontoggle: (line: string) => void;
    /** The address of the server, for the phone. */
    address: string;
  } = $props();

  const ADD = "phone:add";

  let code = $state<PhoneCode | null>(null);
  let left = $state(0);
  let ends = 0;
  let typed = $state<string | null>(null);
  let known: number[] = [];
  let name = $state("");
  let busy = $state(false);
  let error = $state("");

  const adding = $derived(openLine === ADD);
  // On the computer of the server, its own address says nothing to a phone.
  const asks = $derived(!reachable(address));
  const given = $derived(cleanAddress(asks ? (typed ?? "") : address));
  const qr = $derived(
    code && left > 0 && reachable(given)
      ? encode(phoneLink(given, code.code), { border: 0 })
      : null,
  );
  const path = $derived(
    qr
      ? qr.data
          .flatMap((row, y) => row.map((dark, x) => (dark ? `M${x} ${y}h1v1h-1z` : "")))
          .join("")
      : "",
  );
  const minutes = $derived(`${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`);

  onMount(() => {
    loadPhones().catch(() => {});
    const timer = setInterval(tick, 1000);
    return () => clearInterval(timer);
  });
  onDestroy(forget);

  function tick() {
    if (code) left = Math.max(0, Math.ceil((ends - Date.now()) / 1000));
  }

  /** The code is off the screen: it links nothing any more. */
  function forget() {
    if (!code) return;
    code = null;
    forgetPhoneCode().catch(() => {});
  }

  // Another line opened: the code goes with its panel.
  $effect(() => {
    if (!adding) forget();
  });

  // The phone is linked: its line is there, the code has done its work.
  $effect(() => {
    if (code && phones.list.some((phone) => !known.includes(phone.id))) {
      code = null;
      ontoggle(ADD);
    }
  });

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
      known = phones.list.map((phone) => phone.id);
      const made = await makePhoneCode();
      ends = Date.now() + made.seconds * 1000;
      left = made.seconds;
      code = made;
    });

  function add() {
    ontoggle(ADD);
    make();
  }

  function open(phone: Phone) {
    error = "";
    name = phone.name;
    ontoggle(`phone:${phone.id}`);
  }

  const save = (phone: Phone) =>
    run(async () => {
      if (name.trim() !== phone.name) await renamePhone(phone.id, name);
      ontoggle(`phone:${phone.id}`);
    });

  const remove = (phone: Phone) =>
    run(async () => {
      await removePhone(phone.id);
      ontoggle(`phone:${phone.id}`);
    });

  function day(date: string): string {
    return new Date(date).toLocaleDateString(i18n.language, { day: "numeric", month: "long" });
  }

  function seen(date: string): string {
    const when = new Date(date);
    if (when.toDateString() !== new Date().toDateString()) return day(date);
    return t("web_today_at", "Today at {time}", {
      time: when.toLocaleTimeString(i18n.language, { hour: "2-digit", minute: "2-digit" }),
    });
  }
</script>

{#snippet problem()}
  {#if error}
    <p class="mt-2 text-[13px] text-caution" role="alert">{error}</p>
  {/if}
{/snippet}

{#each phones.list as phone (phone.id)}
  {@const line = `phone:${phone.id}`}
  <Line
    label={phone.name}
    value={seen(phone.last_seen)}
    tone="muted"
    open={openLine === line}
    onclick={() => open(phone)}
  />
  {#if openLine === line}
    <OpenBox
      text={t(
        "web_phone_linked_on",
        "Linked on {date}. Once removed, it can no longer open S.O.K.",
        {
          date: day(phone.created),
        },
      )}
    >
      <form
        onsubmit={(event) => {
          event.preventDefault();
          save(phone);
        }}
      >
        <input
          class="field h-[34px]"
          maxlength="60"
          autocomplete="off"
          bind:value={name}
          aria-label={t("web_phone_name", "Name of the phone")}
        />
        <div class="mt-3 flex flex-wrap gap-2">
          <button type="submit" class="key key-sm" disabled={busy || !name.trim()}>
            {t("web_save", "Save")}
          </button>
          <button type="button" class="key key-sm" disabled={busy} onclick={() => remove(phone)}>
            {t("web_phone_remove", "Remove this phone")}
          </button>
        </div>
      </form>
      {@render problem()}
    </OpenBox>
  {/if}
{/each}

{#if adding}
  <div class={phones.list.length ? "mt-3" : ""}>
    <OpenBox>
      {#if asks}
        <label class="block">
          <span class="mb-2 block text-[13px] leading-[1.5] text-faint">
            {t(
              "web_phone_address_hint",
              "This page is open on the computer of the server. Give the address your phone will open, for example http://192.168.1.20:8080.",
            )}
          </span>
          <input
            type="url"
            class="field h-[34px] font-mono text-[13px]"
            placeholder="http://192.168.1.20:8080"
            autocomplete="off"
            value={typed ?? ""}
            oninput={(event) => (typed = event.currentTarget.value)}
            aria-label={t("web_public_url", "Address of S.O.K Server")}
          />
        </label>
      {/if}
      {#if qr && code}
        <div
          class={[
            "flex items-center gap-5 max-[699px]:flex-col max-[699px]:items-start",
            asks ? "mt-3.5" : "",
          ]}
        >
          <!-- Dark on white in every theme: cameras do not all read the reverse. -->
          <svg
            class="h-[168px] w-[168px] shrink-0 rounded-xl bg-white p-3"
            viewBox={`0 0 ${qr.size} ${qr.size}`}
            shape-rendering="crispEdges"
            role="img"
            aria-label={t("web_phone_qr", "Code to scan with the app")}
          >
            <path d={path} fill="#000" />
          </svg>
          <div class="min-w-0">
            <p class="text-[13px] leading-[1.5] text-muted">
              {t("web_phone_scan", "Scan this code in the app, or type it with the address.")}
            </p>
            <p class="mt-2.5 font-mono text-[22px] leading-7 tracking-[0.04em] text-ink select-all">
              {spacedCode(code.code)}
            </p>
            <p class="mt-1 font-mono text-[13px] [overflow-wrap:anywhere] text-muted select-all">
              {given}
            </p>
            <p class="mt-2.5 text-[13px] leading-[1.5] text-faint tabular-nums">
              {t("web_phone_once", "It works once, for {time} more.", { time: minutes })}
            </p>
          </div>
        </div>
      {:else if code && left === 0}
        <p class={["text-[13px] leading-[1.5] text-muted", asks ? "mt-3.5" : ""]}>
          {t("web_phone_expired", "This code has expired.")}
        </p>
      {/if}
      <div class={["flex flex-wrap gap-2", code || asks ? "mt-3.5" : ""]}>
        {#if !busy && (!code || left === 0)}
          <button type="button" class="key key-sm" onclick={make}>
            {t("web_phone_new_code", "New code")}
          </button>
        {/if}
        <button type="button" class="key key-sm" onclick={() => ontoggle(ADD)}>
          {t("web_cancel", "Cancel")}
        </button>
      </div>
      {@render problem()}
    </OpenBox>
  </div>
{:else}
  {#if !phones.list.length}
    <p class="mb-3 max-w-[600px] text-[13px] leading-[1.5] text-faint">
      {t(
        "web_phones_hint",
        "With the S.O.K app, see what has arrived, check it and sort it from your phone. Each phone has its own access.",
      )}
    </p>
  {/if}
  <div class={phones.list.length ? "mt-2.5" : ""}>
    <button type="button" class="key key-sm" onclick={add}>
      {t("web_phone_add", "Add a phone")}
    </button>
  </div>
{/if}
