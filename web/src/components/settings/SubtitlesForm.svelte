<script lang="ts">
  import { untrack } from "svelte";
  import Choice from "./Choice.svelte";
  import Line from "./Line.svelte";
  import OpenBox from "./OpenBox.svelte";
  import Switch from "./Switch.svelte";
  import { errorText } from "../../lib/errors";
  import { languageName } from "../../lib/format";
  import { i18n, t } from "../../lib/i18n.svelte";
  import {
    mkvImpossible,
    saveSubtitles,
    subtitles,
    subtitlesPlace,
    testSubtitles,
    type SubtitlesFields,
    type SubtitlesPlace,
    type SubtitlesTest,
  } from "../../lib/subtitles.svelte";

  // The Subtitles block of the settings: a switch, then on a panel the
  // languages wanted (saved at once) and the OpenSubtitles account, with Test
  // and Save. The password never comes back: left empty, it is kept. The
  // answer of Test shows on the scene (ontest). Last, where the subtitles go:
  // with the downloads on or off, as it is also for those that came with the
  // videos.
  let { ontest }: { ontest: (result: SubtitlesTest | "testing" | null) => void } = $props();

  const saved = $derived(subtitles.settings);
  const available = $derived(Boolean(subtitles.status?.available));
  let typed = $state<SubtitlesFields>({});
  let busy = $state(false);
  let error = $state("");
  let done = $state(false);
  let all = $state(false);
  const changed = $derived(Object.keys(typed).length > 0);

  const name = (code: string) => languageName(code, i18n.language);
  // The words shown first stay in place when one is chosen.
  const first = untrack(() => [
    ...new Set([i18n.language, "en", ...(subtitles.settings?.languages ?? [])]),
  ]);
  const chosen = $derived(saved?.languages ?? []);
  const words = $derived([
    ...first,
    ...chosen.filter((code) => !first.includes(code)),
    ...(all
      ? subtitles.languages
          .filter((code) => !first.includes(code) && !chosen.includes(code))
          .sort((a, b) => name(a).localeCompare(name(b), i18n.language))
      : []),
  ]);

  async function save(fields: SubtitlesFields): Promise<boolean> {
    busy = true;
    error = "";
    try {
      await saveSubtitles(fields);
      return true;
    } catch (exc) {
      error = errorText(exc);
      return false;
    } finally {
      busy = false;
    }
  }

  function toggle(on: boolean) {
    const languages = chosen.length ? chosen : [i18n.language];
    save(on ? { enabled: true, languages } : { enabled: false });
  }

  function choose(code: string) {
    const languages = chosen.includes(code)
      ? chosen.filter((one) => one !== code)
      : [...chosen, code];
    // One language at least: without any, the switch turns it off.
    if (languages.length) save({ languages });
  }

  function set(key: "username" | "password", value: string) {
    typed = { ...typed, [key]: value };
    done = false;
  }

  async function saveAccount() {
    if (!changed) return;
    if (await save(typed)) {
      typed = {};
      done = true;
      ontest(null);
    }
  }

  async function test() {
    error = "";
    ontest("testing");
    try {
      ontest(await testSubtitles(typed));
    } catch (exc) {
      ontest(null);
      error = errorText(exc);
    }
  }

  const PLACES: SubtitlesPlace[] = ["beside", "mkv"];
  const placeName = (place: SubtitlesPlace) =>
    place === "mkv"
      ? t("web_subtitles_place_mkv", "In the MKV")
      : t("web_subtitles_place_beside", "Next to the video");
  const impossible = $derived(mkvImpossible());
  const placeText = $derived(
    impossible === "missing"
      ? t(
          "web_convert_mkv_missing",
          "mkvmerge (MKVToolNix) is not installed on this server. The Docker image has it.",
        )
      : impossible === "link"
        ? t(
            "web_subtitles_place_link",
            "Not in the MKV with hard links: it would be a new file and the torrent would keep the old one. Choose Copy or Move.",
          )
        : subtitlesPlace() === "mkv"
          ? t(
              "web_subtitles_place_mkv_hint",
              "The subtitles that came with the video go in too. S.O.K writes the MKV again after the sort, in about the time of a copy, and checks it before it replaces the old one. A video that is not an MKV keeps its subtitles next to it.",
            )
          : t(
              "web_subtitles_place_beside_hint",
              "Each subtitle is a file with the name of its video. In the MKV, the video and its subtitles are a single file.",
            ),
  );

  const input =
    "field h-[34px] min-w-0 flex-1 text-[13px] max-[699px]:w-full max-[699px]:flex-none";
</script>

<Switch
  label={t("web_subtitles_switch", "Download missing subtitles")}
  checked={available && Boolean(saved?.enabled)}
  disabled={busy || !available}
  onchange={toggle}
/>
<p class="mt-0.5 mb-2 max-w-[600px] text-[13px] leading-[1.5] text-faint">
  {available || !saved
    ? t(
        "web_subtitles_hint",
        "After each sort, from OpenSubtitles.com. Only a subtitle made for your version of the video is taken, and none in the language of its sound.",
      )
    : t(
        "web_subtitles_no_key",
        "This copy of S.O.K was built without its OpenSubtitles key: it cannot download subtitles.",
      )}
</p>

{#snippet languages()}
  <span
    class={["flex flex-wrap gap-x-3.5 gap-y-1.5 text-[13.5px]", !all && "justify-end"]}
    role="group"
    aria-label={t("web_subtitles_languages", "Languages")}
  >
    {#each words as code (code)}
      <button
        type="button"
        aria-pressed={chosen.includes(code)}
        disabled={busy}
        class={[
          "cursor-pointer",
          chosen.includes(code) ? "font-medium text-ink" : "text-faint hover:text-muted",
        ]}
        onclick={() => choose(code)}
      >
        {name(code)}
      </button>
    {/each}
  </span>
{/snippet}

{#if available && saved?.enabled}
  <OpenBox>
    <Line label={t("web_subtitles_languages", "Languages")}>
      {#if !all}{@render languages()}{/if}
      <button
        type="button"
        class="cursor-pointer text-[13.5px] text-muted underline decoration-line-strong underline-offset-4 hover:text-ink"
        aria-expanded={all}
        onclick={() => (all = !all)}
      >
        {all
          ? t("web_subtitles_fewer", "Fewer languages")
          : t("web_subtitles_more", "More languages")}
      </button>
    </Line>
    {#if all}<div class="mt-1.5">{@render languages()}</div>{/if}
    <form
      class="mt-3 grid gap-2 border-t border-line pt-3"
      onsubmit={(event) => {
        event.preventDefault();
        saveAccount();
      }}
    >
      <p class="text-[13px] leading-[1.5] text-faint">
        {t(
          "web_subtitles_account_hint",
          "Your OpenSubtitles.com account gives you more downloads a day than without one.",
        )}
        <a
          class="text-muted underline decoration-line-strong underline-offset-4 hover:text-ink"
          href="https://www.opensubtitles.com/"
          target="_blank"
          rel="noreferrer">{t("web_subtitles_create", "Create an account")}</a
        >
      </p>
      <label class="flex items-center gap-3 text-[14px] text-muted max-[699px]:flex-wrap">
        <span class="w-[150px] shrink-0">{t("web_seedbox_user", "User")}</span>
        <input
          class={input}
          autocomplete="off"
          autocapitalize="none"
          spellcheck="false"
          value={typed.username ?? saved.username}
          oninput={(event) => set("username", event.currentTarget.value)}
        />
      </label>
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
      <button type="submit" class="hidden" aria-hidden="true" tabindex="-1"></button>
    </form>
    <div class="mt-3 flex flex-wrap items-center gap-2">
      <button type="button" class="key key-sm" disabled={busy} onclick={test}>
        {t("web_subtitles_test", "Test the account")}
      </button>
      <button
        type="button"
        class="key key-sm key-primary"
        disabled={busy || !changed}
        onclick={saveAccount}
      >
        {t("web_save", "Save")}
      </button>
      {#if done && !changed}
        <span class="ml-1.5 text-[13px] text-ink" role="status">{t("web_saved", "Saved")} ✓</span>
      {/if}
    </div>
  </OpenBox>
{/if}
<Line label={t("web_subtitles_place", "Where to put them")}>
  {#if impossible}
    <span class="text-[13.5px] text-ink">{placeName("beside")}</span>
  {:else}
    <Choice
      label={t("web_subtitles_place", "Where to put them")}
      options={PLACES.map((value) => ({ value, label: placeName(value) }))}
      value={subtitlesPlace()}
      onchoose={(place) => save({ place })}
    />
  {/if}
</Line>
<p class="mt-0.5 mb-2 max-w-[600px] text-[13px] leading-[1.5] text-faint">{placeText}</p>
{#if error}
  <p class="text-[13px] text-caution" role="alert">{error}</p>
{/if}
