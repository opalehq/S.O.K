<script lang="ts">
  import type { Snippet } from "svelte";
  import Line from "./Line.svelte";
  import OpenBox from "./OpenBox.svelte";
  import { t } from "../../lib/i18n.svelte";
  import { saveSettings, testNotification, type NotificationTest } from "../../lib/settings.svelte";

  // A target of the notifications, as a line of its block: on or off at the
  // right; the line opens on its fields, how it is told (children), Save,
  // Test and Remove. A secret never comes back from the server; an address
  // does.
  export interface NotifyField {
    key: string;
    secret: boolean;
    /** The value saved; nothing for a secret. */
    value?: string;
    set: boolean;
    example: string;
    /** What it holds: an address (the default), a word, an e-mail
     * address, a port, or one of choices. */
    kind?: "url" | "text" | "email" | "port" | "choice";
    choices?: { value: string; label: string }[];
    /** Its name, for a field that is not an address. */
    label?: string;
  }

  let {
    target,
    name,
    text,
    fields,
    set,
    status = "",
    open,
    ontoggle,
    onerror,
    after,
    children,
  }: {
    target: string;
    name: string;
    text: string;
    fields: NotifyField[];
    set: boolean;
    /** What the line says when it is on: "On · 3 events"… */
    status?: string;
    open: boolean;
    ontoggle: () => void;
    onerror: (error: unknown) => void;
    /** Under the fields, before the keys: a finder (Telegram), with a way
     * to fill a field and the values typed. */
    after?: Snippet<[(key: string, value: string) => void, Record<string, string>]>;
    /** Under the keys: how the target is told. */
    children?: Snippet;
  } = $props();

  let typed = $state<Record<string, string>>({});
  let test = $state<NotificationTest | "testing" | null>(null);
  let busy = $state(false);

  const changed = $derived(
    fields.some((field) => field.key in typed && typed[field.key].trim() !== (field.value ?? "")),
  );

  async function save(values: Record<string, string>) {
    busy = true;
    try {
      await saveSettings({ notifications: values });
      // The fields show the saved address again, or nothing for a secret.
      typed = {};
      test = null;
    } catch (error) {
      onerror(error);
    } finally {
      busy = false;
    }
  }

  function saveTyped() {
    const values = Object.fromEntries(
      fields
        .filter((field) => field.key in typed)
        .map((field) => [field.key, typed[field.key].trim()]),
    );
    save(values);
  }

  async function runTest() {
    test = "testing";
    try {
      test = await testNotification(target);
    } catch (error) {
      test = null;
      onerror(error);
    }
  }

  /** Put a value in a field, as if typed (a chat found…). */
  function fill(key: string, value: string) {
    typed[key] = value;
  }

  function inputType(field: NotifyField): string {
    if (field.secret) return "password";
    return { url: "url", text: "text", email: "text", port: "number", choice: "text" }[
      field.kind ?? "url"
    ];
  }

  function testText(result: NotificationTest): string {
    if (result.ok) return t("web_notify_ok", "Sent") + " ✓";
    if (result.error === "not_set") return t("web_notify_not_set", "Fill it in first.");
    return t("web_notify_failed", "Failed: {error}", { error: result.error ?? "" });
  }
</script>

<Line
  label={name}
  value={set ? status || t("web_notify_set", "On") : t("web_notify_off", "Off")}
  tone="muted"
  {open}
  onclick={ontoggle}
/>
{#if open}
  <OpenBox {text}>
    {#if fields.length}
      <form
        class="grid gap-2"
        onsubmit={(event) => {
          event.preventDefault();
          if (changed) saveTyped();
        }}
      >
        {#each fields as field (field.key)}
          {#if field.kind === "choice"}
            {@const chosen = typed[field.key] ?? field.value ?? ""}
            <div class="flex min-h-[32px] items-center gap-3 text-[13.5px] text-muted">
              <span class="w-[130px] shrink-0">{field.label}</span>
              <span class="flex gap-x-3.5" role="radiogroup" aria-label={field.label}>
                {#each field.choices ?? [] as choice (choice.value)}
                  <button
                    type="button"
                    role="radio"
                    aria-checked={choice.value === chosen}
                    class={[
                      "cursor-pointer",
                      choice.value === chosen
                        ? "font-medium text-ink"
                        : "text-faint hover:text-muted",
                    ]}
                    onclick={() => (typed[field.key] = choice.value)}
                  >
                    {choice.label}
                  </button>
                {/each}
              </span>
            </div>
          {:else}
            <input
              class="field h-[38px] font-mono text-[13px]"
              type={inputType(field)}
              autocomplete="off"
              value={typed[field.key] ?? field.value ?? ""}
              oninput={(event) => (typed[field.key] = event.currentTarget.value)}
              aria-label={field.label ? `${name} · ${field.label}` : `${name} ${field.key}`}
              placeholder={field.secret && field.set
                ? t("web_notify_replace", "Saved: type a new one to replace it…")
                : field.example}
            />
          {/if}
        {/each}
        <button type="submit" class="hidden" aria-hidden="true" tabindex="-1"></button>
      </form>
    {/if}
    {#if after}{@render after(fill, typed)}{/if}
    {#if children && set}{@render children()}{/if}
    {#if fields.length || set}
      <div class={["flex flex-wrap items-center gap-2", (fields.length || set) && "mt-2.5"]}>
        {#if fields.length}
          <button type="button" class="key key-sm" disabled={!changed || busy} onclick={saveTyped}>
            {t("web_save", "Save")}
          </button>
        {/if}
        {#if set}
          <button type="button" class="key key-sm" disabled={test === "testing"} onclick={runTest}>
            {test === "testing" ? t("testing", "Testing...") : t("test", "Test")}
          </button>
        {/if}
        {#if test && test !== "testing"}
          <span class={["ml-1.5 text-[13px]", test.ok ? "text-ink" : "text-caution"]} role="status"
            >{testText(test)}</span
          >
        {/if}
        {#if set && fields.length}
          <button
            type="button"
            class="ml-auto cursor-pointer text-[13px] text-muted hover:text-danger"
            disabled={busy}
            onclick={() => save(Object.fromEntries(fields.map((field) => [field.key, ""])))}
          >
            {t("web_remove", "Remove")}
          </button>
        {/if}
      </div>
    {/if}
  </OpenBox>
{/if}
