<script lang="ts">
  import Choice from "./Choice.svelte";
  import Line from "./Line.svelte";
  import OpenBox from "./OpenBox.svelte";
  import SeedboxAnswer from "./SeedboxAnswer.svelte";
  import Switch from "./Switch.svelte";
  import { errorText } from "../../lib/errors";
  import { t } from "../../lib/i18n.svelte";
  import { screen } from "../../lib/screen.svelte";
  import {
    choice,
    passNow,
    portOf,
    saveSeedbox,
    seedbox,
    testSeedbox,
    type SeedboxFields,
    type SeedboxProtocol,
    type SeedboxTest,
  } from "../../lib/seedbox.svelte";

  // The Seedbox block of the settings: a switch, then its fields on a panel
  // (protocol, address, login, folders, rate, pace), Test and Save. The
  // password and the key never come back: a field left empty keeps them.
  // The answer of Test shows on the scene (ontest), and under the keys where
  // the scene is closed (under 1000px).
  let {
    onbrowse,
    ontest,
  }: {
    /** Browse the folders of the server for the arrival; gives the path. */
    onbrowse: (pick: (path: string) => void) => void;
    ontest: (result: SeedboxTest | "testing" | null) => void;
  } = $props();

  const saved = $derived(seedbox.settings);
  // What is typed and not saved yet, by field.
  let typed = $state<SeedboxFields>({});
  let open = $state(false);
  let busy = $state(false);
  let error = $state("");
  let done = $state(false);
  // The answer of Test took the scene: the first choice needs its key again.
  let tested = $state(false);
  // The answer of Test, until a field changes.
  let answer = $state<SeedboxTest | "testing" | null>(null);

  const value = <K extends keyof SeedboxFields>(key: K): SeedboxFields[K] =>
    key in typed ? typed[key] : (saved?.[key as keyof typeof saved] as SeedboxFields[K]);

  const protocol = $derived((value("protocol") ?? "sftp") as SeedboxProtocol);
  const auth = $derived(protocol === "sftp" ? (value("auth") ?? "password") : "password");
  const changed = $derived(Object.keys(typed).length > 0);
  // The choice of what to fetch: the scene shows the first one by itself,
  // but it is over the list, closed, under 1000px.
  const waits = $derived(saved?.enabled ? (seedbox.status?.to_choose ?? null) : null);
  const shown = $derived(open || Boolean(saved?.enabled));

  function set<K extends keyof SeedboxFields>(key: K, input: SeedboxFields[K]) {
    typed = { ...typed, [key]: input };
    done = false;
    answer = null;
  }

  /** The typed fields as the server takes them: numbers for the numbers. */
  function fields(): SeedboxFields {
    const out: SeedboxFields = { ...typed };
    for (const key of ["port", "rate_mb"] as const) {
      if (key in out) {
        const text = String(out[key] ?? "").trim();
        out[key] = text === "" ? null : Number(text.replace(",", "."));
      }
    }
    if ("minutes" in out) out.minutes = Number(out.minutes);
    if (protocol !== "sftp") out.auth = "password";
    return out;
  }

  async function save(extra: SeedboxFields = {}) {
    busy = true;
    error = "";
    try {
      const place = ["host", "remote_folder"].some((key) => key in typed);
      const starts = Boolean(extra.enabled) && !saved?.enabled;
      await saveSeedbox({ ...fields(), ...extra });
      // Another place: look at once, it may have files to choose from.
      if ((place || starts) && seedbox.settings?.enabled) passNow().catch(() => {});
      typed = {};
      done = true;
    } catch (exc) {
      error = errorText(exc);
    } finally {
      busy = false;
    }
  }

  async function test() {
    error = "";
    choice.open = false;
    tested = true;
    answer = "testing";
    ontest(answer);
    try {
      const sent = typed;
      const said = await testSeedbox(fields());
      ontest(said);
      // A field changed meanwhile: the answer is not about what is typed.
      if (typed === sent) answer = said;
    } catch (exc) {
      answer = null;
      ontest(null);
      tested = false;
      error = errorText(exc);
    }
  }

  function toggle(on: boolean) {
    if (!on) {
      open = false;
      if (saved?.enabled) save({ enabled: false });
      return;
    }
    if (saved?.host && saved.arrival) save({ enabled: true });
    else open = true;
  }

  const PROTOCOLS: { value: SeedboxProtocol; label: string }[] = [
    { value: "sftp", label: "SFTP" },
    { value: "ftps", label: "FTPS" },
    { value: "ftp", label: "FTP" },
  ];
  const input =
    "field h-[34px] min-w-0 flex-1 font-mono text-[13px] max-[699px]:w-full max-[699px]:flex-none";
</script>

<Switch
  label={t("web_seedbox_switch", "Fetch from a seedbox")}
  checked={Boolean(saved?.enabled) || open}
  disabled={busy}
  onchange={toggle}
/>
<p class="mt-0.5 mb-2 max-w-[600px] text-[13px] leading-[1.5] text-faint">
  {t(
    "web_seedbox_hint",
    "The files stay on the seedbox: you can keep sharing them. What arrives is moved into your library.",
  )}
</p>

{#if shown && saved}
  <OpenBox>
    <form
      class="grid gap-2"
      onsubmit={(event) => {
        event.preventDefault();
        if (changed || !saved.enabled) save({ enabled: true });
      }}
    >
      <Line label={t("web_seedbox_protocol", "Protocol")}>
        <Choice
          label={t("web_seedbox_protocol", "Protocol")}
          options={PROTOCOLS}
          value={protocol}
          onchoose={(chosen) => set("protocol", chosen)}
        />
      </Line>
      {#if protocol === "ftp"}
        <p
          class="rounded-[10px] bg-[color-mix(in_srgb,var(--color-caution)_10%,transparent)] px-3.5 py-2.5 text-[13.5px] leading-[1.5] text-muted shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--color-caution)_30%,transparent)]"
          role="note"
        >
          <b class="font-semibold text-caution">
            {t("web_seedbox_ftp_warning", "In FTP, your password travels in clear on the network.")}
          </b>
          {t(
            "web_seedbox_ftp_advice",
            "If your seedbox offers FTPS, choose it: it is the same FTP, encrypted.",
          )}
        </p>
      {/if}
      <label class="flex items-center gap-3 text-[14px] text-muted max-[699px]:flex-wrap">
        <span class="w-[150px] shrink-0">{t("web_seedbox_host", "Address")}</span>
        <input
          class={input}
          autocomplete="off"
          spellcheck="false"
          placeholder="seedbox.example.net"
          value={value("host") ?? ""}
          oninput={(event) => set("host", event.currentTarget.value)}
        />
        <span class="shrink-0">{t("web_seedbox_port", "Port")}</span>
        <input
          class="field h-[34px] w-[74px] font-mono text-[13px]"
          inputmode="numeric"
          placeholder={String(portOf(protocol))}
          value={value("port") ?? ""}
          oninput={(event) => set("port", event.currentTarget.value as unknown as number)}
          aria-label={t("web_seedbox_port", "Port")}
        />
      </label>
      <label class="flex items-center gap-3 text-[14px] text-muted max-[699px]:flex-wrap">
        <span class="w-[150px] shrink-0">{t("web_seedbox_user", "User")}</span>
        <input
          class={input}
          autocomplete="off"
          spellcheck="false"
          value={value("username") ?? ""}
          oninput={(event) => set("username", event.currentTarget.value)}
        />
      </label>
      {#if protocol === "sftp"}
        <Line label={t("web_seedbox_login", "Login")}>
          <Choice
            label={t("web_seedbox_login", "Login")}
            options={[
              { value: "password", label: t("web_seedbox_password", "Password") },
              { value: "key", label: t("web_seedbox_key", "SSH key") },
            ]}
            value={auth}
            onchoose={(chosen) => set("auth", chosen)}
          />
        </Line>
      {/if}
      {#if auth === "key"}
        <textarea
          class="field min-h-[86px] py-2 font-mono text-[12px] leading-[1.4]"
          autocomplete="off"
          spellcheck="false"
          value={typed.key ?? ""}
          oninput={(event) => set("key", event.currentTarget.value)}
          aria-label={t("web_seedbox_key", "SSH key")}
          placeholder={saved.key_set
            ? t("web_seedbox_key_saved", "Key saved · {type}. Paste another one to replace it.", {
                type: saved.key_type,
              })
            : t(
                "web_seedbox_key_paste",
                "Paste your private key (-----BEGIN OPENSSH PRIVATE KEY-----…), without a passphrase.",
              )}></textarea>
      {:else}
        <label class="flex items-center gap-3 text-[14px] text-muted max-[699px]:flex-wrap">
          <span class="w-[150px] shrink-0">{t("web_seedbox_password", "Password")}</span>
          <input
            class={input}
            type="password"
            autocomplete="off"
            value={typed.password ?? ""}
            oninput={(event) => set("password", event.currentTarget.value)}
            placeholder={saved.password_set
              ? t("web_notify_replace", "Saved: type a new one to replace it…")
              : ""}
          />
        </label>
      {/if}
      <label class="flex items-center gap-3 text-[14px] text-muted max-[699px]:flex-wrap">
        <span class="w-[150px] shrink-0">{t("web_seedbox_remote", "Folder on the seedbox")}</span>
        <input
          class={input}
          autocomplete="off"
          spellcheck="false"
          placeholder="/home/you/downloads/complete"
          value={value("remote_folder") ?? ""}
          oninput={(event) => set("remote_folder", event.currentTarget.value)}
        />
      </label>
      <label class="flex items-center gap-3 text-[14px] text-muted max-[699px]:flex-wrap">
        <span class="w-[150px] shrink-0">{t("web_seedbox_arrival", "Arrival on the server")}</span>
        <input
          class={input}
          autocomplete="off"
          spellcheck="false"
          placeholder="/data/seedbox"
          value={value("arrival") ?? ""}
          oninput={(event) => set("arrival", event.currentTarget.value)}
        />
        <button
          type="button"
          class="key key-sm"
          onclick={() => onbrowse((path) => set("arrival", path))}
        >
          {t("web_browse", "Browse")}
        </button>
      </label>
      <p class="text-[13px] leading-[1.5] text-faint">
        {t(
          "web_seedbox_arrival_hint",
          "This folder becomes a source. Put it on the disk of your library: sorting is then a simple move.",
        )}
      </p>
      <label class="flex items-center gap-3 text-[14px] text-muted max-[699px]:flex-wrap">
        <span class="w-[150px] shrink-0">{t("web_seedbox_rate", "Maximum rate")}</span>
        <span class="flex h-[34px] items-center gap-1 font-mono text-[13px] text-ink">
          <input
            class="field h-[34px] w-[74px] text-right"
            inputmode="decimal"
            value={value("rate_mb") ?? ""}
            oninput={(event) => set("rate_mb", event.currentTarget.value as unknown as number)}
            aria-label={t("web_seedbox_rate", "Maximum rate")}
          />
          {t("web_seedbox_mb_s", "MB/s")}
        </span>
        <span class="text-[13px] text-faint">{t("web_seedbox_no_limit", "Empty: no limit.")}</span>
      </label>
      <label class="flex items-center gap-3 text-[14px] text-muted max-[699px]:flex-wrap">
        <span class="w-[150px] shrink-0">{t("web_seedbox_every", "Look every")}</span>
        <span class="flex h-[34px] items-center gap-1 font-mono text-[13px] text-ink">
          <input
            class="field h-[34px] w-[74px] text-right"
            type="number"
            min="1"
            max="1440"
            value={value("minutes") ?? 5}
            oninput={(event) => set("minutes", Number(event.currentTarget.value))}
            aria-label={t("web_seedbox_every", "Look every")}
          />
          min
        </span>
      </label>
      <button type="submit" class="hidden" aria-hidden="true" tabindex="-1"></button>
    </form>
    <div class="mt-3 flex flex-wrap items-center gap-2">
      <button type="button" class="key key-sm" disabled={busy} onclick={test}>
        {t("web_seedbox_test", "Test the connection")}
      </button>
      <button
        type="button"
        class="key key-sm key-primary"
        disabled={busy || (!changed && saved.enabled)}
        onclick={() => save({ enabled: true })}
      >
        {t("web_save", "Save")}
      </button>
      {#if done && !changed}
        <span class="ml-1.5 text-[13px] text-ink" role="status">{t("web_saved", "Saved")} ✓</span>
      {/if}
      {#if error}
        <span class="ml-1.5 text-[13px] text-caution" role="alert">{error}</span>
      {/if}
      {#if waits && (!waits.asking || screen.narrow || tested)}
        <button
          type="button"
          class="key key-sm ml-auto max-[699px]:ml-0"
          aria-pressed={choice.open}
          onclick={() => (choice.open = !choice.open)}
        >
          {waits.asking
            ? t("web_seedbox_choose", "Choose")
            : t("web_seedbox_choose_left", "Choose among the rest")}
          <span class="legend">{waits.items}</span>
        </button>
      {/if}
    </div>
    {#if screen.narrow && answer}
      <div class="mt-4 grid gap-2.5 text-[14px]" role="status">
        {#if answer === "testing"}
          <p class="text-muted">{t("testing", "Testing...")}</p>
        {:else}
          <SeedboxAnswer {answer} {protocol} />
        {/if}
      </div>
    {/if}
  </OpenBox>
{/if}
