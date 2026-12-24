<script lang="ts">
  // The Settings: one page that scrolls, as the Settings of the desktop app.
  // A block per part (Folders, Behavior, Automatic sorting, Notifications,
  // File names, Sources, Appearance, Account, About), its title at the left,
  // dotted lines at the right; a line of a service opens in place. The scene
  // is a live preview that follows the block read: the name of an example
  // file, the rhythm of the automatic sorting, the message sent, the account.
  // Each block has its address (/settings/auto…), which the page follows.
  import { onMount, tick, untrack } from "svelte";

  import Split from "../components/layout/Split.svelte";
  import Choice from "../components/settings/Choice.svelte";
  import FolderPicker from "../components/settings/FolderPicker.svelte";
  import FolderRole from "../components/settings/FolderRole.svelte";
  import NamePreview from "../components/settings/NamePreview.svelte";
  import KeyLine from "../components/settings/KeyLine.svelte";
  import Line from "../components/settings/Line.svelte";
  import NotifyLine, { type NotifyField } from "../components/settings/NotifyLine.svelte";
  import NotifyPrefs from "../components/settings/NotifyPrefs.svelte";
  import {
    PREVIEW_KINDS,
    previewJson,
    previewMessages,
    type LastSorting,
  } from "../lib/notifyPreview";
  import OpenBox from "../components/settings/OpenBox.svelte";
  import SeedboxAnswer from "../components/settings/SeedboxAnswer.svelte";
  import SeedboxForm from "../components/settings/SeedboxForm.svelte";
  import SubtitlesForm from "../components/settings/SubtitlesForm.svelte";
  import SubtitlesPreview from "../components/scene/SubtitlesPreview.svelte";
  import { loadSubtitles, subtitles, type SubtitlesTest } from "../lib/subtitles.svelte";
  import SortDial from "../components/settings/SortDial.svelte";
  import Switch from "../components/settings/Switch.svelte";
  import { errorText, linkFixText, linkProblemText } from "../lib/errors";
  import { parentFolder, splitName } from "../lib/format";
  import { loadHistory, type Operation } from "../lib/history";
  import { i18n, loadTexts, t, tn } from "../lib/i18n.svelte";
  import { library, loadLibrary } from "../lib/library.svelte";
  import { setLight } from "../lib/light.svelte";
  import {
    BOOK_LAYOUTS,
    bookLayout,
    EXAMPLE_COLORS,
    EXAMPLE_LIGHTS,
    EXAMPLES,
    FORMAT_KEYS,
    previewPath,
    type BookLayout,
  } from "../lib/namePreview";
  import { MEDIA_PAGES } from "../lib/pages";
  import { follow as followLink, href, replace, router } from "../lib/router.svelte";
  import { logOut, session } from "../lib/session.svelte";
  import {
    loadSettings,
    saveSettings,
    settings,
    telegramChats,
    type FileMode,
    type TelegramChats,
    type LinkCheck,
    type SettingsChange,
  } from "../lib/settings.svelte";
  import { chooseTheme, theme, THEME_CHOICES, type ThemeChoice } from "../lib/theme.svelte";
  import { loadWatch, watch } from "../lib/watch.svelte";
  import { choice, loadSeedbox, seedbox, type SeedboxTest } from "../lib/seedbox.svelte";
  import Phones from "../components/settings/Phones.svelte";
  import SortKey from "../components/settings/SortKey.svelte";
  import SeedboxChoice from "../components/scene/SeedboxChoice.svelte";
  import { screen } from "../lib/screen.svelte";

  const DOCS_URL = "https://opalehq.github.io/S.O.K/";

  let error = $state("");
  let folderErrors = $state<Record<string, string>>({});
  // The one line open: "key:tmdb", "notify:discord", "format:movies"…
  let openLine = $state<string | null>(null);
  // The role whose folder is picked in the scene: "sources", "movies"…
  let browsing = $state<string | null>(null);
  // The models being typed, saved with their key.
  let models = $state<Record<string, string>>({});
  // Turning the automatic sorting on asks first, in place.
  let askAuto = $state(false);
  let minutes = $state<string | null>(null);
  // The hard link problems read with "Got it": a new one shows again.
  let dismissed = $state<string[]>([]);
  let operations = $state<Operation[]>([]);
  let now = $state(new Date());
  let pane = $state<HTMLElement>();
  // The answer of Test in the Seedbox block, for the scene.
  let seedboxTest = $state<SeedboxTest | "testing" | null>(null);

  // And in the Subtitles block.
  let subtitlesTest = $state<SubtitlesTest | "testing" | null>(null);

  const data = $derived(settings.data);

  onMount(() => {
    loadSettings().catch((exc) => (error = errorText(exc)));
    if (!watch.status) loadWatch().catch(() => {});
    if (!subtitles.settings) loadSubtitles().catch(() => {});
    if (!seedbox.settings) loadSeedbox().catch(() => {});
    if (!library.summary) loadLibrary().catch(() => {});
    loadHistory()
      .then((found) => (operations = found))
      .catch(() => {});
    const clock = setInterval(() => (now = new Date()), 20_000);
    return () => {
      clearInterval(clock);
      setLight(null);
      choice.open = false;
    };
  });

  async function save(change: SettingsChange): Promise<boolean> {
    error = "";
    try {
      await saveSettings(change);
      return true;
    } catch (exc) {
      error = errorText(exc);
      return false;
    }
  }

  const onerror = (exc: unknown) => (error = errorText(exc));

  function toggle(line: string) {
    openLine = openLine === line ? null : line;
  }

  // ------------------------------------------------------------ Blocks

  type Block =
    | "folders"
    | "behavior"
    | "subtitles"
    | "music"
    | "books"
    | "seedbox"
    | "auto"
    | "library"
    | "notifications"
    | "names"
    | "sources"
    | "appearance"
    | "phones"
    | "account"
    | "about";

  const BLOCKS: Block[] = [
    "folders",
    "behavior",
    "subtitles",
    "music",
    "books",
    "seedbox",
    "auto",
    "library",
    "notifications",
    "names",
    "sources",
    "appearance",
    "phones",
    "account",
    "about",
  ];
  // The addresses of the tabs of before 1.6.
  const OLD: Record<string, Block> = { rename: "behavior", keys: "sources", look: "appearance" };

  function blockOf(path: string): Block {
    const name = path.replace(/^\/settings\/?/, "");
    return OLD[name] ?? (BLOCKS.includes(name as Block) ? (name as Block) : "folders");
  }

  const addressOf = (block: Block) => (block === "folders" ? "/settings" : `/settings/${block}`);

  let block = $state<Block>(untrack(() => blockOf(router.path)));
  // The address the page set itself while scrolling: not a move to make.
  let followed = "";
  // The block asked for by an address: at the end of the page several blocks
  // fit on the screen, so the one asked for stays the block read.
  let aimed: Block | null = null;

  /** The block read: the last one whose top is above the reading line. */
  function follow() {
    if (!pane) return;
    const top = pane.getBoundingClientRect().top;
    // The last blocks never reach the top: over the last half screen of
    // scrolling, the reading line slides down so each one gets its turn.
    const remaining = pane.scrollHeight - pane.clientHeight - pane.scrollTop;
    const atEnd = remaining <= 2;
    const reach = pane.clientHeight / 2;
    const slide = remaining >= reach ? 0 : 1 - remaining / reach;
    const line = top + 110 + slide * (pane.clientHeight - 190);
    let found: Block = "folders";
    for (const element of pane.querySelectorAll<HTMLElement>("[data-block]")) {
      if (element.getBoundingClientRect().top <= line) found = element.dataset.block as Block;
    }
    if (!atEnd) aimed = null;
    else if (aimed) found = aimed;
    if (found !== block) {
      block = found;
      followed = addressOf(found);
      replace(followed);
    }
  }

  async function scrollTo(target: Block) {
    await tick();
    const element = pane?.querySelector<HTMLElement>(`[data-block="${target}"]`);
    if (!pane || !element) return;
    pane.scrollTop =
      target === "folders"
        ? 0
        : element.getBoundingClientRect().top -
          pane.getBoundingClientRect().top +
          pane.scrollTop -
          20;
    block = target;
    aimed = target;
  }

  // An address given (a link, the start): go to its block once it is there.
  $effect(() => {
    const path = router.path;
    const ready = Boolean(data);
    untrack(() => {
      if (!ready || path === followed) return;
      followed = path;
      scrollTo(blockOf(path));
    });
  });

  // ------------------------------------------------------------ Folders

  // The types of the File names block and of the destinations: the pages,
  // and the comics of the Books page right after the books.
  const TYPES = $derived(
    MEDIA_PAGES.flatMap((page) => {
      const own = { type: page.mediaType!, label: t(page.key, page.english) };
      return own.type === "books" ? [own, { type: "comics", label: t("comics", "Comics") }] : [own];
    }),
  );

  const ROLES = $derived([
    { role: "sources", label: t("web_watched", "Watched") },
    ...TYPES.map(({ type, label }) => ({ role: type, label })),
  ]);

  /** The first destination of a type: comics without one go with the books. */
  const destinationOf = (type: string): string =>
    data?.folders[type]?.[0] ?? (type === "comics" ? (data?.folders.books?.[0] ?? "") : "");

  async function saveFolders(role: string, paths: string[]) {
    folderErrors[role] = "";
    try {
      await saveSettings({ folders: { [role]: paths } });
    } catch (exc) {
      folderErrors[role] = errorText(exc);
    }
  }

  /** Where the browser opens: next to the last folder of the role. */
  function startOf(role: string): string | undefined {
    const paths = data?.folders[role] ?? [];
    if (paths.length) return parentFolder(paths[paths.length - 1]);
    const sources = data?.folders.sources ?? [];
    return sources.length ? parentFolder(sources[0]) : undefined;
  }

  // The folder browser opened by the Seedbox block: where the path goes.
  let pickArrival: ((path: string) => void) | null = null;

  function pickFolder(path: string) {
    const role = browsing;
    browsing = null;
    if (role === "seedbox") {
      pickArrival?.(path);
      pickArrival = null;
      return;
    }
    if (!role || !data) return;
    const paths = data.folders[role];
    if (!paths.includes(path)) saveFolders(role, [...paths, path]);
  }

  // ------------------------------------------------------------ Behavior

  const FILE_MODES: FileMode[] = ["link", "copy", "move"];

  function modeName(mode: FileMode): string {
    switch (mode) {
      case "link":
        return t("file_mode_link", "Hard link");
      case "copy":
        return t("file_mode_copy", "Copy");
      case "move":
        return t("file_mode_move", "Move");
    }
  }

  function modeText(mode: FileMode): string {
    switch (mode) {
      case "link":
        return t(
          "file_mode_hint",
          "A hard link leaves the original in place, so torrents keep seeding, without using more space. The destination must be on the same drive.",
        );
      case "copy":
        return t(
          "web_file_mode_copy_hint",
          "The original stays in place and a copy is renamed: it takes the space twice.",
        );
      case "move":
        return t(
          "web_file_mode_move_hint",
          "The file leaves the downloads: a torrent of it stops seeding.",
        );
    }
  }

  const mode = $derived((data?.settings.file_mode ?? "link") as FileMode);

  const keyOf = (check: LinkCheck) => `${check.source}|${check.destination}|${check.problem}`;
  const problems = $derived(
    mode === "link" ? (data?.link_checks ?? []).filter((check) => !check.ok) : [],
  );
  const shownProblems = $derived(problems.filter((check) => !dismissed.includes(keyOf(check))));

  const BEHAVIOR = [
    ["create_folders", () => t("create_missing_folders", "Create missing folders")],
    ["download_posters", () => t("download_posters", "Download posters")],
    ["backup_before_rename", () => t("backup_before_rename", "Backup before rename")],
    ["subtitles_follow_video", () => t("subtitles_follow_video", "Move subtitles with videos")],
  ] as const;

  // The conversion to MKV makes new files: copy or move only, with mkvmerge.
  const mkvPossible = $derived(Boolean(data?.mkvmerge) && mode !== "link");
  const mkvText = $derived(
    !data?.mkvmerge
      ? t(
          "web_convert_mkv_missing",
          "mkvmerge (MKVToolNix) is not installed on this server. The Docker image has it.",
        )
      : mode === "link"
        ? t(
            "web_convert_mkv_link",
            "Not with hard links: the MKV would be a new file and the torrent would keep the old one. Choose Copy or Move.",
          )
        : t(
            "web_convert_mkv_hint",
            "MP4, M4V, MOV, TS and AVI videos get an MKV file, without losing quality. When moving, the original is deleted only once the MKV is checked. An AVI whose sound could go out of sync stays an AVI.",
          ),
  );

  // The track languages are written into the files: copy or move only, with
  // mkvpropedit.
  const languagesPossible = $derived(Boolean(data?.mkvpropedit) && mode !== "link");
  const languagesText = $derived(
    !data?.mkvpropedit
      ? t(
          "web_fill_languages_missing",
          "mkvpropedit (MKVToolNix) is not installed on this server. The Docker image has it.",
        )
      : mode === "link"
        ? t(
            "web_fill_languages_link",
            "Not with hard links: the file is the torrent's, it must not change. Choose Copy or Move.",
          )
        : t(
            "web_fill_languages_hint",
            "Audio and subtitle tracks without a language get the one S.O.K is sure of: from the track name, the subtitle text or the file name. MKV only: an MP4 gets them once converted.",
          ),
  );

  // The information of the movie or episode is written into the files: copy
  // or move only. An MKV needs mkvpropedit, an MP4 nothing.
  const metadataPossible = $derived(mode !== "link");
  const metadataText = $derived(
    mode === "link"
      ? t(
          "web_fill_languages_link",
          "Not with hard links: the file is the torrent's, it must not change. Choose Copy or Move.",
        )
      : !data?.mkvpropedit
        ? t(
            "web_write_metadata_missing",
            "MP4 only: mkvpropedit (MKVToolNix), which writes into the MKV files, is not installed on this server. The Docker image has it.",
          )
        : t(
            "web_write_metadata_hint",
            "A movie gets its title, year, director, genres, summary and poster; an episode its series, season, number and title. MKV and MP4 only.",
          ),
  );

  // The tags of the music tracks: copy or move only.
  const tagsPossible = $derived(mode !== "link");
  const tagsText = $derived(
    mode === "link"
      ? t(
          "music_write_tags_link",
          "Not with hard links: the track is the one of the torrent, it must not change. Choose Copy or Move.",
        )
      : t(
          "music_write_tags_hint",
          "Artist, album, title, track and disc numbers, year, genre, cover, and the MusicBrainz identifiers. With Replace off, only the empty fields are filled. A field the service does not know is never erased. MP3, FLAC, M4A, OGG and Opus.",
        ),
  );

  // The series written into the books and comics: copy or move only.
  const seriesText = $derived(
    mode === "link"
      ? t(
          "book_write_series_link",
          "Not with hard links: the file is the one of the torrent, it must not change. Choose Copy or Move.",
        )
      : t(
          "book_write_series_hint",
          "The series and the number of the volume, so that Komga, Kavita or your reader file them in order; in a CBZ also the title, the author and the year. With Replace off, only the empty fields are filled. CBZ and EPUB; a CBR, a CB7 or a PDF is sorted without them.",
        ),
  );

  // A track without a sure language: sort anyway, or the row waits.
  const UNSURE = ["sort", "wait_audio", "wait_all"] as const;
  type Unsure = (typeof UNSURE)[number];
  function unsureName(value: Unsure): string {
    switch (value) {
      case "wait_audio":
        return t("web_unsure_wait_audio", "Wait for audio");
      case "wait_all":
        return t("web_unsure_wait_all", "Wait for all");
      default:
        return t("web_unsure_sort", "Sort anyway");
    }
  }
  function unsureText(value: Unsure): string {
    switch (value) {
      case "wait_audio":
        return t(
          "web_unsure_wait_audio_hint",
          "A video with an audio track whose language is not sure waits for your choice: neither the automatic sorting nor “Sort” put it away until then.",
        );
      case "wait_all":
        return t(
          "web_unsure_wait_all_hint",
          "A video with an audio or subtitle track whose language is not sure waits for your choice. A text subtitle, read when renaming, never makes it wait.",
        );
      default:
        return t(
          "web_unsure_sort_hint",
          "The videos are put away even when a track keeps no language.",
        );
    }
  }

  // ------------------------------------------------------------ Automatic sorting

  async function saveAuto(on: boolean) {
    askAuto = false;
    if (await save({ settings: { auto_sort: on } })) loadWatch().catch(() => {});
  }

  // The free room kept on each disk, while typed.
  let margin = $state<string | null>(null);

  async function saveMargin() {
    const value = Number(margin);
    if (
      margin !== null &&
      Number.isInteger(value) &&
      value !== data?.settings.free_space_margin_gb
    ) {
      await save({ settings: { free_space_margin_gb: value } });
    }
    // A refused value gives the field back its saved one.
    margin = null;
  }

  async function saveMinutes() {
    const value = Number(minutes);
    if (minutes !== null && Number.isInteger(value) && value !== data?.settings.auto_sort_minutes) {
      if (await save({ settings: { auto_sort_minutes: value } })) loadWatch().catch(() => {});
    }
    // A refused value gives the field back its saved one.
    minutes = null;
  }

  // ------------------------------------------------------------ Notifications

  // The public address and the threshold of the disks, while typed.
  let publicUrl = $state<string | null>(null);
  let lowDisk = $state<string | null>(null);

  async function savePublicUrl() {
    if (publicUrl !== null && publicUrl.trim() !== data?.settings.public_url) {
      await save({ settings: { public_url: publicUrl.trim() } });
    }
    publicUrl = null;
  }

  // The relay of the notifications of the phones, while typed.
  let pushRelay = $state<string | null>(null);

  async function savePushRelay() {
    if (pushRelay !== null && pushRelay.trim() !== data?.settings.push_relay_url) {
      await save({ settings: { push_relay_url: pushRelay.trim() } });
    }
    pushRelay = null;
  }

  async function saveLowDisk() {
    const value = Number(lowDisk);
    if (lowDisk !== null && Number.isInteger(value) && value !== data?.settings.low_disk_gb) {
      await save({ settings: { low_disk_gb: value } });
    }
    // A refused value gives the field back its saved one.
    lowDisk = null;
  }

  /** The targets that only refresh their libraries after a sorting. */
  const REFRESH = ["jellyfin", "plex"];

  // The targets, in the order of the settings: the apps of messages first.
  const notifyTargets = $derived.by(() => {
    const notify = data?.notifications;
    if (!notify) return [];
    const secret = (key: string, set: boolean, example: string, label = ""): NotifyField => ({
      key,
      secret: true,
      set,
      example,
      label,
    });
    const plain = (
      key: string,
      value: string,
      example: string,
      label: string,
      kind: NotifyField["kind"] = "url",
    ): NotifyField => ({ key, secret: false, value, set: Boolean(value), example, label, kind });
    return [
      {
        target: "discord",
        name: "Discord",
        text: t(
          "web_notify_discord_text",
          "A message in a channel. Webhook address: settings of the channel → Integrations → Webhooks.",
        ),
        set: notify.discord.set,
        fields: [secret("discord_url", notify.discord.set, "https://discord.com/api/webhooks/…")],
      },
      {
        target: "ntfy",
        name: "ntfy",
        text: t(
          "web_notify_ntfy_text",
          "A notification on your phone, through ntfy.sh or your own server. Pick a topic hard to guess: anyone who knows it can read it.",
        ),
        set: notify.ntfy.set,
        fields: [
          plain("ntfy_url", notify.ntfy.url, "https://ntfy.sh", t("web_notify_server", "Server")),
          plain(
            "ntfy_topic",
            notify.ntfy.topic,
            "sok-7f3k9q",
            t("web_notify_topic", "Topic"),
            "text",
          ),
          secret(
            "ntfy_token",
            notify.ntfy.token_set,
            t("web_notify_token_optional", "Access token (optional)"),
          ),
          {
            key: "ntfy_priority",
            secret: false,
            value: notify.ntfy.priority,
            set: true,
            example: "",
            kind: "choice",
            label: t("web_notify_problems", "Problems"),
            choices: [
              { value: "high", label: t("web_notify_priority_high", "High priority") },
              { value: "urgent", label: t("web_notify_priority_urgent", "Urgent") },
            ],
          },
        ] as NotifyField[],
      },
      {
        target: "gotify",
        name: "Gotify",
        text: t(
          "web_notify_gotify_text",
          "A notification from your Gotify server. Token: Apps → Create application.",
        ),
        set: notify.gotify.set,
        fields: [
          plain("gotify_url", notify.gotify.url, "https://gotify.example.com", "Gotify"),
          secret("gotify_token", notify.gotify.set, t("web_notify_app_token", "Token of the app…")),
        ],
      },
      {
        target: "telegram",
        name: "Telegram",
        text: t(
          "web_notify_telegram_text",
          "A message from your bot. Create it with @BotFather, write to it once, then find your chat.",
        ),
        set: notify.telegram.set,
        fields: [
          secret(
            "telegram_token",
            notify.telegram.token_set,
            t("web_notify_bot_token", "Token of the bot (123456:ABC…)"),
          ),
          plain(
            "telegram_chat",
            notify.telegram.chat,
            t("web_notify_chat", "Chat (-1001234567890 or @channel)"),
            t("web_notify_chat_label", "Chat"),
            "text",
          ),
        ],
      },
      {
        target: "email",
        name: t("web_notify_email", "E-mail"),
        text: t(
          "web_notify_email_text",
          "An e-mail through your SMTP server: of your provider, or of your own mail server.",
        ),
        set: notify.email.set,
        fields: [
          plain("smtp_host", notify.email.host, "smtp.example.com", "SMTP", "text"),
          plain(
            "smtp_port",
            notify.email.port,
            t("web_notify_port", "Port (empty: the usual one)"),
            t("web_notify_port_label", "Port"),
            "port",
          ),
          {
            key: "smtp_security",
            secret: false,
            value: notify.email.security,
            set: true,
            example: "",
            kind: "choice",
            label: t("web_notify_security", "Security"),
            choices: [
              { value: "ssl", label: "SSL" },
              { value: "starttls", label: "STARTTLS" },
              { value: "none", label: t("web_notify_security_none", "None") },
            ],
          },
          plain(
            "smtp_user",
            notify.email.user,
            t("web_notify_user", "User"),
            t("web_notify_user", "User"),
            "text",
          ),
          secret("smtp_password", notify.email.password_set, t("web_notify_password", "Password")),
          plain(
            "smtp_from",
            notify.email.from,
            t("web_notify_from_example", "From (empty: the user)"),
            t("web_notify_from_label", "From"),
            "email",
          ),
          plain(
            "smtp_to",
            notify.email.to,
            t("web_notify_to_example", "To (commas between several)"),
            t("web_notify_to_label", "To"),
            "email",
          ),
        ] as NotifyField[],
      },
      {
        target: "apprise",
        name: "Apprise",
        text: t(
          "web_notify_apprise_text",
          "Over a hundred other services (Pushover, Slack, Matrix, Signal…) with one Apprise address.",
        ),
        set: notify.apprise.set,
        fields: [secret("apprise_url", notify.apprise.set, "pover://user@token")],
      },
      {
        target: "jellyfin",
        name: "Jellyfin",
        text: t(
          "web_notify_jellyfin_text",
          "Refreshes the libraries. API key: Dashboard → API Keys.",
        ),
        set: Boolean(notify.jellyfin.url) && notify.jellyfin.set,
        fields: [
          plain("jellyfin_url", notify.jellyfin.url, "http://jellyfin:8096", "Jellyfin"),
          secret("jellyfin_key", notify.jellyfin.set, t("web_your_key", "Your API key…")),
        ],
      },
      {
        target: "plex",
        name: "Plex",
        text: t("web_notify_plex_text", "Refreshes the libraries, with your Plex token."),
        set: Boolean(notify.plex.url) && notify.plex.set,
        fields: [
          plain("plex_url", notify.plex.url, "http://plex:32400", "Plex"),
          secret("plex_token", notify.plex.set, "X-Plex-Token"),
        ],
      },
      {
        target: "webhook",
        name: t("web_notify_webhook", "Webhook"),
        text: t(
          "web_notify_webhook_text",
          "The rename as JSON, for Home Assistant, n8n and other tools.",
        ),
        set: notify.webhook.set,
        fields: [secret("webhook_url", notify.webhook.set, "https://…")],
      },
      {
        target: "script",
        name: t("web_notify_script", "Script"),
        text: notify.script
          ? t(
              "web_notify_script_set",
              "Set by the SOK_AFTER_RENAME variable: it runs after each rename, with the rename as JSON on its input.",
            )
          : t(
              "web_notify_script_text",
              "A command run after each rename, with the rename as JSON on its input. For safety, only the SOK_AFTER_RENAME variable of the container sets it.",
            ),
        set: notify.script,
        fields: [] as NotifyField[],
      },
    ];
  });

  /** What the line of a target says when it is on. */
  function notifyState(target: string): string {
    if (REFRESH.includes(target)) {
      return t("web_notify_on_refresh", "On · after each sorting");
    }
    const pref = data?.notify_prefs?.[target];
    if (!pref) return "";
    if (!pref.events.length) return t("web_notify_on_nothing", "On · nothing chosen");
    if (pref.delivery === "daily") {
      return t("web_notify_on_daily", "On · summary at {time}", { time: pref.daily_at });
    }
    if (pref.delivery === "hourly") return t("web_notify_on_hourly", "On · every hour");
    return tn("web_notify_on_events", pref.events.length, "On · {n} event", "On · {n} events");
  }

  // The chats that wrote to the Telegram bot, once looked for.
  let chats = $state<TelegramChats | "looking" | null>(null);

  async function findChats(token: string) {
    chats = "looking";
    try {
      chats = await telegramChats(token.trim());
    } catch (exc) {
      chats = null;
      onerror(exc);
    }
  }

  // ------------------------------------------------------------ Library

  // The days of the trash, while typed.
  let trashDays = $state<string | null>(null);

  async function saveTrashDays() {
    const value = Number(trashDays);
    if (
      trashDays !== null &&
      Number.isInteger(value) &&
      value !== data?.settings.library_trash_days
    ) {
      await save({ settings: { library_trash_days: value } });
      loadLibrary().catch(() => {});
    }
    // A refused value gives the field back its saved one.
    trashDays = null;
  }

  async function saveWeekly(on: boolean) {
    if (await save({ settings: { library_weekly: on } })) loadLibrary().catch(() => {});
  }

  // ------------------------------------------------------------ Names

  const VARIABLES: Record<string, string> = {
    movies: "{title} {year} {quality}",
    tv: "{title} {season} {episode} {episode_title} {season_num} {episode_num}",
    music: "{artist} {album} {track} {title} {year} /",
    books: "{author} {title} {year} {series} {series_number} /",
    comics: "{series} {volume} {title} {author} {year} /",
    games: "{title} {year} {platform} {tags}",
  };

  const modelOf = (type: string) => models[type] ?? String(data?.settings[FORMAT_KEYS[type]] ?? "");

  const layout = $derived(bookLayout(modelOf("books")));

  async function chooseLayout(value: BookLayout) {
    if (await save({ settings: { book_format: BOOK_LAYOUTS[value] } })) delete models.books;
  }

  async function saveModel(type: string) {
    const value = models[type];
    if (value === undefined) return;
    // A refused model (empty) gives the field back its saved one.
    if (await save({ settings: { [FORMAT_KEYS[type]]: value } })) {
      delete models[type];
      openLine = null;
    }
  }

  // ------------------------------------------------------------ Sources

  const CATEGORIES = [
    ["video", "preferred_api_video", () => t("web_sources_video", "Movies and TV shows")],
    ["music", "preferred_api_music", () => t("music", "Music")],
    ["books", "preferred_api_books", () => t("books", "Books")],
    ["comics", null, () => t("category_comics", "Comics and manga")],
    ["games", "preferred_api_games", () => t("games", "Games")],
    ["images", null, () => t("web_sources_images", "Posters and covers")],
  ] as const;

  /** The services of a category, those with a key and the free ones. */
  function servicesOf(mediaType: string) {
    const listed = data?.services[mediaType] ?? [];
    const keyed = (data?.keys ?? []).filter((service) => service.media_type === mediaType);
    const ids = [...listed.map((s) => s.id), ...keyed.map((s) => s.service)];
    return [...new Set(ids)].map((id) => ({
      id,
      name: listed.find((s) => s.id === id)?.name ?? keyed.find((s) => s.service === id)!.name,
      keys: keyed.find((s) => s.service === id) ?? null,
    }));
  }

  // ------------------------------------------------------------ Appearance

  function themeName(choice: ThemeChoice): string {
    switch (choice) {
      case "system":
        return t("web_theme_system", "System");
      case "light":
        return t("web_theme_light", "Light");
      case "dark":
        return t("web_theme_dark", "Dark");
    }
  }

  /** The name of a language in that language: "fr" → "Français". */
  function languageName(code: string): string {
    const name = new Intl.DisplayNames([code], { type: "language" }).of(code) ?? code;
    return name.charAt(0).toLocaleUpperCase(code) + name.slice(1);
  }

  async function changeLanguage(language: string) {
    if (await save({ settings: { language } })) await loadTexts(language);
  }

  // ------------------------------------------------------------ The scene

  type Scene =
    | "browse"
    | "choice"
    | "file"
    | "subtitles"
    | "seedbox"
    | "auto"
    | "library"
    | "notify"
    | "account";
  const SCENES: Partial<Record<Block, Scene>> = {
    subtitles: "subtitles",
    seedbox: "seedbox",
    auto: "auto",
    library: "library",
    notifications: "notify",
    phones: "account",
    account: "account",
    about: "account",
  };
  // What to fetch from the seedbox: when asked for, and by itself beside its
  // block at the first connection.
  const waits = $derived(seedbox.status?.enabled ? seedbox.status.to_choose : null);
  const choosing = $derived(
    Boolean(waits) &&
      (screen.narrow
        ? choice.open
        : block === "seedbox" && (choice.open || (Boolean(waits?.asking) && !seedboxTest))),
  );
  const view = $derived<Scene>(
    browsing ? "browse" : choosing ? "choice" : (SCENES[block] ?? "file"),
  );

  // The question comes while the settings are open (the seedbox was just
  // saved): the sheet rises by itself.
  let asked = false;
  let sawStatus = false;
  $effect(() => {
    if (!seedbox.status) return;
    const asks = Boolean(waits?.asking);
    if (asks && !asked && sawStatus) choice.open = true;
    asked = asks;
    sawStatus = true;
  });

  // The example of the preview: the type whose model or folders are open.
  const example = $derived.by(() => {
    const open = openLine?.startsWith("format:") ? openLine.slice(7) : null;
    if (open) return open;
    return block === "folders" && browsing && browsing !== "sources" ? browsing : "movies";
  });

  // The preview of the File names block, under 1000px.
  const small = $derived(
    data
      ? previewPath(example, modelOf(example), destinationOf(example), t("season", "Season"))
      : null,
  );
  $effect(() => {
    if (view === "file") setLight(EXAMPLE_LIGHTS[example]);
    else if (view === "auto") setLight(data?.settings.auto_sort ? "251, 96, 72" : null);
    else if (view === "notify") setLight("88, 101, 242");
    else setLight(null);
  });

  const clock = (date: string | Date) =>
    new Date(date).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });

  /** What a rename was about: a series, an album, or the file renamed. */
  function titleOf(op: Operation): string {
    const target = op.files.find((file) => !file.follows)?.target ?? "";
    const parts = target.split("/").filter(Boolean);
    if (op.media_type === "tv") return parts[parts.length - 3] ?? "";
    if (op.media_type === "music") return parts[parts.length - 2] ?? "";
    return splitName(target).name.replace(/\.[^.]+$/, "");
  }

  const videos = (op: Operation) => op.files.filter((file) => !file.follows);

  // The last automatic renames, for the rhythm.
  const runs = $derived(operations.filter((op) => op.auto).slice(0, 3));

  const pageName = (mediaType: string) => {
    const page = MEDIA_PAGES.find((p) => p.mediaType === mediaType);
    return page ? t(page.key, page.english) : mediaType;
  };

  // The last sorting, or the example movie: what the preview tells.
  const last = $derived.by(
    (): LastSorting & { mediaType: string; files: { from: string; to: string }[] } => {
      const op = operations[0];
      if (!op) {
        const name = `${EXAMPLES.movies.title} (${EXAMPLES.movies.year}).mkv`;
        return {
          tab: pageName("movies"),
          auto: false,
          names: [name],
          at: "",
          mediaType: "movies",
          files: [{ from: "dune.part.two.2024.2160p.mkv", to: name }],
        };
      }
      return {
        tab: pageName(op.media_type),
        auto: op.auto,
        names: op.files.map((file) => splitName(file.target).name),
        at: clock(op.date),
        mediaType: op.media_type,
        files: op.files.map((file) => ({ from: file.source, to: file.target })),
      };
    },
  );

  // The target the preview shows: the one open, else the first on, else
  // Discord.
  const previewTarget = $derived.by(() => {
    if (openLine?.startsWith("notify:")) return openLine.slice("notify:".length);
    return notifyTargets.find((target) => target.set)?.target ?? "discord";
  });

  const preview = $derived.by(() => {
    const target = notifyTargets.find((one) => one.target === previewTarget);
    const pref = data?.notify_prefs?.[previewTarget];
    const publicUrl = String(data?.settings.public_url ?? "");
    return {
      name: target?.name ?? "Discord",
      kind: PREVIEW_KINDS[previewTarget] ?? "chat",
      short: pref?.detail === "short",
      pref,
      messages: previewMessages(last, pref, publicUrl, previewTarget === "discord"),
      json: previewJson(last, last.mediaType, last.files, publicUrl),
      publicUrl,
    };
  });

  /** When the target of the preview gets its messages, and its problems. */
  const previewNote = $derived.by(() => {
    const pref = preview.pref;
    if (preview.kind === "refresh" || !pref) return "";
    const when =
      pref.delivery === "daily"
        ? t("web_preview_daily", "{name} gets a summary at {time}.", {
            name: preview.name,
            time: pref.daily_at,
          })
        : pref.delivery === "hourly"
          ? t("web_preview_hourly", "{name} gets a summary every hour.", { name: preview.name })
          : t("web_preview_now", "{name} gets each event at once.", { name: preview.name });
    const mention = previewTarget === "discord" ? pref.mention : "";
    if (pref.delivery === "now" && !pref.quiet && !mention) return when;
    const problems = mention
      ? t("web_preview_problems_mention", "The problems go at once, with {mention}.", {
          mention,
        })
      : t("web_preview_problems", "The problems go at once.");
    return `${when} ${problems}`;
  });

  // The targets on, and what the line of each says.
  const told = $derived(
    notifyTargets
      .filter((target) => target.set)
      .map((target) => [target.name, notifyState(target.target)] as [string, string]),
  );
</script>

{#snippet head(title: string, text?: string)}
  <h2 class="m-0 text-[18px] leading-6 font-[650] tracking-[-0.025em]">
    {title}
    {#if text}
      <small
        class="mt-1.5 block max-w-[180px] text-[13px] leading-[1.45] font-normal tracking-normal text-faint"
      >
        {text}
      </small>
    {/if}
  </h2>
{/snippet}

{#snippet group(title: string)}
  <p class="mt-[18px] mb-1 text-[14px] font-semibold text-muted first:mt-0">{title}</p>
{/snippet}

{#snippet telegramFinder(fill: (key: string, value: string) => void, typed: Record<string, string>)}
  <div class="mt-2 flex flex-wrap items-center gap-2 text-[13px]">
    <button
      type="button"
      class="key key-sm"
      disabled={chats === "looking"}
      onclick={() => findChats(typed.telegram_token ?? "")}
    >
      {chats === "looking"
        ? t("web_notify_looking", "Looking…")
        : t("web_notify_find_chat", "Find my chat")}
    </button>
    {#if chats && chats !== "looking"}
      {#each chats.chats as chat (chat.id)}
        <button
          type="button"
          class="cursor-pointer rounded-full px-2.5 py-0.5 text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)] hover:bg-key"
          onclick={() => {
            fill("telegram_chat", chat.id);
            chats = null;
          }}
        >
          {chat.title} <span class="font-mono text-faint">{chat.id}</span>
        </button>
      {:else}
        <span class="text-caution" role="status">
          {chats.error === "not_set"
            ? t("web_notify_bot_first", "Type the token of the bot first.")
            : chats.error
              ? t("web_notify_failed", "Failed: {error}", { error: chats.error })
              : t("web_notify_no_chat", "No chat yet: write to your bot, then try again.")}
        </span>
      {/each}
    {/if}
  </div>
{/snippet}

{#snippet hint(text: string)}
  <p class="mt-0.5 mb-2 max-w-[600px] text-[13px] leading-[1.5] text-faint">{text}</p>
{/snippet}

<Split
  bind:pane
  onscroll={follow}
  open={browsing !== null || choosing}
  onclose={() => {
    browsing = null;
    choice.open = false;
  }}
  sheet
>
  <h1 class="m-0 mb-[18px] text-[50px] leading-[1.04] font-[650] tracking-[-0.04em]">
    {t("settings", "Settings")}<span class="text-muted">.</span>
  </h1>

  {#if error}
    <p
      class="sticky top-0 z-10 mb-2 rounded-[10px] bg-surface px-4 py-2.5 text-[14px] text-danger shadow-[inset_0_1px_0_var(--color-hi),0_0_0_1px_var(--color-line)]"
      role="alert"
    >
      {error}
    </p>
  {/if}

  {#if data}
    <div class="pb-12">
      <!-- Folders -->
      <section
        data-block="folders"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(
          t("web_folders", "Folders"),
          t(
            "web_folders_text",
            "The paths as the server sees them: in Docker, the folders mounted in the container.",
          ),
        )}
        <div>
          {@render group(t("web_sources_group", "Sources"))}
          {#each ROLES as { role, label }, index (role)}
            {#if index === 1}{@render group(t("web_destinations", "Destinations"))}{/if}
            <FolderRole
              {label}
              paths={data.folders[role]}
              browsing={browsing === role}
              error={folderErrors[role]}
              onbrowse={() => (browsing = browsing === role ? null : role)}
              onremove={(path) =>
                saveFolders(
                  role,
                  data.folders[role].filter((p) => p !== path),
                )}
            />
            {#if role === "comics"}
              {@render hint(
                t(
                  "settings_comics_hint",
                  "Empty, comics and manga go with the books. Kavita and Jellyfin read them best in a folder of their own.",
                ),
              )}
            {/if}
          {/each}
        </div>
      </section>

      <!-- Behavior -->
      <section
        data-block="behavior"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(t("behavior", "Behavior"))}
        <div>
          <Line label={t("file_mode", "File mode")}>
            <Choice
              label={t("file_mode", "File mode")}
              options={FILE_MODES.map((value) => ({ value, label: modeName(value) }))}
              value={mode}
              onchoose={(value) => save({ settings: { file_mode: value } })}
            />
          </Line>
          {@render hint(modeText(mode))}
          {#each shownProblems as problem (keyOf(problem))}
            <div
              class="mt-2 mb-1 rounded-[10px] bg-[color-mix(in_srgb,var(--color-caution)_10%,transparent)] px-3.5 py-3 text-[13.5px] leading-[1.5] text-muted shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--color-caution)_30%,transparent)]"
              role="alert"
            >
              <b class="font-semibold text-caution">
                {t("web_links_fail_to", "Hard links will not work to {folder}.", {
                  folder: problem.destination,
                })}
              </b>
              {linkProblemText(problem.problem ?? "", problem.source, problem.destination)}
              {t("web_link_fix", "To fix it:")}
              {linkFixText(problem.problem ?? "")}
              <div class="mt-2.5 flex gap-2">
                <button
                  type="button"
                  class="key key-sm"
                  onclick={() => save({ settings: { file_mode: "copy" } })}
                >
                  {t("web_use_copy", "Use Copy")}
                </button>
                <button
                  type="button"
                  class="key key-sm"
                  onclick={() => (dismissed = [...dismissed, keyOf(problem)])}
                >
                  {t("web_understood", "Got it")}
                </button>
              </div>
            </div>
          {/each}
          {#if mode === "link" && !problems.length && data.link_checks.length}
            <p class="mb-2 text-[13px] text-muted">
              ✓ {t("web_links_ok", "Hard links work between your folders.")}
            </p>
          {/if}
          <div class="mt-1">
            {#each BEHAVIOR as [key, label] (key)}
              <Switch
                label={label()}
                checked={Boolean(data.settings[key])}
                onchange={(checked) => save({ settings: { [key]: checked } })}
              />
            {/each}
            <!-- A new file: never with hard links, and only with mkvmerge. -->
            <Switch
              label={t("web_convert_mkv", "Convert videos to MKV")}
              checked={mkvPossible && Boolean(data.settings.convert_to_mkv)}
              disabled={!mkvPossible}
              onchange={(checked) => save({ settings: { convert_to_mkv: checked } })}
            />
            {@render hint(mkvText)}
            <!-- Written into the file: never with hard links, and only with mkvpropedit. -->
            <Switch
              label={t("web_fill_languages", "Fill in track languages")}
              checked={languagesPossible && Boolean(data.settings.fill_track_languages)}
              disabled={!languagesPossible}
              onchange={(checked) => save({ settings: { fill_track_languages: checked } })}
            />
            {@render hint(languagesText)}
            <!-- Written into the file: never with hard links. -->
            <Switch
              label={t("web_write_metadata", "Write the information into the files")}
              checked={metadataPossible && Boolean(data.settings.write_metadata)}
              disabled={!metadataPossible}
              onchange={(checked) => save({ settings: { write_metadata: checked } })}
            />
            {@render hint(metadataText)}
          </div>
          <!-- When a track has no sure language: sort anyway, or wait for a choice. -->
          <Line label={t("web_unsure_languages", "Unsure language")}>
            <Choice
              label={t("web_unsure_languages", "Unsure language")}
              options={UNSURE.map((value) => ({ value, label: unsureName(value) }))}
              value={(data.settings.unsure_languages as Unsure) ?? "sort"}
              onchoose={(value) => save({ settings: { unsure_languages: value } })}
            />
          </Line>
          {@render hint(unsureText((data.settings.unsure_languages as Unsure) ?? "sort"))}
          <Line label={t("web_free_space_keep", "Keep free on each disk")}>
            <label
              class="flex h-7 items-center gap-1 rounded-[7px] bg-raised px-2.5 font-mono text-[13px] text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)] focus-within:shadow-[inset_0_0_0_1px_var(--color-accent)]"
            >
              <input
                type="number"
                min="0"
                max="10000"
                class="w-12 [appearance:textfield] bg-transparent text-right outline-none [&::-webkit-inner-spin-button]:appearance-none"
                value={margin ?? data.settings.free_space_margin_gb ?? 1}
                oninput={(event) => (margin = event.currentTarget.value)}
                onchange={saveMargin}
                aria-label={t("web_free_space_keep_gb", "Keep free on each disk (GB)")}
              />
              {t("web_gb", "GB")}
            </label>
          </Line>
          {@render hint(
            t(
              "web_free_space_hint",
              "Before sorting, the server checks that the disks receiving copies keep this room. A hard link, or a move on the same disk, takes none. A video converted to MKV is a new file: it takes its size.",
            ),
          )}
        </div>
      </section>

      <!-- Subtitles -->
      <section
        data-block="subtitles"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(t("web_tracks_subtitles", "Subtitles"))}
        <div>
          {#if subtitles.settings}
            <SubtitlesForm ontest={(result) => (subtitlesTest = result)} />
          {/if}
        </div>
      </section>

      <!-- Music -->
      <section
        data-block="music"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(
          t("music", "Music"),
          t("web_music_short", "The albums: their format and their information."),
        )}
        <div>
          <!-- A FLAC replaces the same track in MP3, or in a lesser FLAC. -->
          <Switch
            label={t("music_better_version", "Replace with a better version")}
            checked={Boolean(data.settings.music_better_version)}
            onchange={(checked) => save({ settings: { music_better_version: checked } })}
          />
          {@render hint(
            t(
              "web_music_better_version_hint",
              "An album in FLAC replaces the same tracks in MP3 in your library, or in FLAC of a lower real quality; the old ones go to the S.O.K trash. Off: both stay.",
            ),
          )}
          <!-- trueflac reads the sound of the FLAC at the library check. -->
          <Switch
            label={t("find_suspect_flac", "Find suspect FLAC")}
            checked={data.settings.find_suspect_flac !== false}
            onchange={(checked) => save({ settings: { find_suspect_flac: checked } })}
          />
          {@render hint(
            t(
              "find_suspect_flac_hint",
              "S.O.K reads the sound of each FLAC, WAV and AIFF, at the analysis and at the library check. The first time takes a while, about a second per track; then only new tracks are read. A suspect FLAC never replaces anything on its own.",
            ),
          )}
          <!-- Written into the tracks: never with hard links. -->
          <Switch
            label={t("music_write_tags", "Write the information into the tracks")}
            checked={tagsPossible && Boolean(data.settings.music_write_tags)}
            disabled={!tagsPossible}
            onchange={(checked) => save({ settings: { music_write_tags: checked } })}
          />
          <div class="pl-4">
            <Switch
              label={t("music_replace_tags", "Replace the information already there")}
              checked={tagsPossible &&
                Boolean(data.settings.music_write_tags) &&
                Boolean(data.settings.music_replace_tags)}
              disabled={!tagsPossible || !data.settings.music_write_tags}
              onchange={(checked) => save({ settings: { music_replace_tags: checked } })}
            />
          </div>
          {@render hint(tagsText)}
        </div>
      </section>

      <!-- Books: the series written into the files. -->
      <section
        data-block="books"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(
          t("books", "Books"),
          t("web_books_short", "The books, comics and manga: their series in the files."),
        )}
        <div>
          <!-- Written into the files: never with hard links. -->
          <Switch
            label={t("book_write_series", "Write the series into the files")}
            checked={tagsPossible && Boolean(data.settings.book_write_series)}
            disabled={!tagsPossible}
            onchange={(checked) => save({ settings: { book_write_series: checked } })}
          />
          <div class="pl-4">
            <Switch
              label={t("book_replace_series", "Replace the information already there")}
              checked={tagsPossible &&
                Boolean(data.settings.book_write_series) &&
                Boolean(data.settings.book_replace_series)}
              disabled={!tagsPossible || !data.settings.book_write_series}
              onchange={(checked) => save({ settings: { book_replace_series: checked } })}
            />
          </div>
          {@render hint(seriesText)}
        </div>
      </section>

      <!-- Seedbox -->
      <section
        data-block="seedbox"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(
          t("web_seedbox", "Seedbox"),
          t(
            "web_seedbox_short",
            "The server fetches what is finished on your seedbox, then sorts it like the rest.",
          ),
        )}
        <div>
          <SeedboxForm
            onbrowse={(pick) => {
              pickArrival = pick;
              browsing = "seedbox";
            }}
            ontest={(result) => (seedboxTest = result)}
          />
        </div>
      </section>

      <!-- Automatic sorting -->
      <section
        data-block="auto"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(
          t("web_auto_sort", "Automatic sorting"),
          t("web_auto_sort_short", "The server looks at the source folders on its own."),
        )}
        <div>
          <Switch
            label={t("web_auto_sort_switch", "Sort the new files automatically")}
            checked={Boolean(data.settings.auto_sort) || askAuto}
            onchange={(checked) => (checked ? (askAuto = true) : saveAuto(false))}
          />
          {#if askAuto}
            <OpenBox
              text={t(
                "web_auto_sort_confirm_detail",
                "Every ready file will be sorted on its own, those already waiting on their screens too, with the file mode “{mode}”. The history can undo it.",
                { mode: modeName(mode) },
              )}
            >
              <div class="flex gap-2">
                <button type="button" class="key key-sm" onclick={() => saveAuto(true)}>
                  {t("web_turn_on", "Turn on")}
                </button>
                <button type="button" class="key key-sm" onclick={() => (askAuto = false)}>
                  {t("web_cancel", "Cancel")}
                </button>
              </div>
            </OpenBox>
          {/if}
          {@render hint(
            t(
              "web_auto_sort_hint",
              "Once downloaded, the new files are analyzed and those that are ready are sorted. The others wait on their screen.",
            ),
          )}
          <Line label={t("web_auto_sort_look_every", "Look at the folders every")}>
            <label
              class="flex h-7 items-center gap-1 rounded-[7px] bg-raised px-2.5 font-mono text-[13px] text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)] focus-within:shadow-[inset_0_0_0_1px_var(--color-accent)]"
            >
              <input
                type="number"
                min="1"
                max="1440"
                class="w-10 [appearance:textfield] bg-transparent text-right outline-none [&::-webkit-inner-spin-button]:appearance-none"
                value={minutes ?? data.settings.auto_sort_minutes}
                oninput={(event) => (minutes = event.currentTarget.value)}
                onchange={saveMinutes}
                aria-label={t("web_auto_sort_minutes", "Check the folders every (minutes)")}
              />
              min
            </label>
          </Line>
          <SortKey
            open={openLine === "sortkey"}
            ontoggle={() => toggle("sortkey")}
            address={String(data.settings.public_url || location.origin)}
          />
          <!-- A better version for sure: no Replace to wait for. -->
          <div class="mt-3">
            <Switch
              label={t("web_auto_replace", "Replace a better version without asking")}
              checked={Boolean(data.settings.auto_replace)}
              onchange={(checked) => save({ settings: { auto_replace: checked } })}
            />
            {@render hint(
              t(
                "web_auto_replace_hint",
                "When a movie or an episode arrives in a better quality, and that is sure, it replaces the one in your library; the old one goes to the S.O.K trash. When in doubt, it waits for Replace.",
              ),
            )}
          </div>
        </div>
      </section>

      <!-- Library -->
      <section
        data-block="library"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(
          t("web_library", "Library"),
          t("web_library_settings_short", "The check of the destination folders."),
        )}
        <div>
          <Switch
            label={t("web_library_weekly", "Check the library each week")}
            checked={Boolean(data.settings.library_weekly)}
            onchange={(checked) => saveWeekly(checked)}
          />
          {@render hint(
            t(
              "web_library_weekly_hint",
              "At night, a week after the last check, when nothing else runs. It only reports: nothing moves before you fix.",
            ),
          )}
          <Line label={t("web_library_trash_keep", "Empty the trash after")}>
            <label
              class="flex h-7 items-center gap-1 rounded-[7px] bg-raised px-2.5 font-mono text-[13px] text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)] focus-within:shadow-[inset_0_0_0_1px_var(--color-accent)]"
            >
              <input
                type="number"
                min="1"
                max="365"
                class="w-10 [appearance:textfield] bg-transparent text-right outline-none [&::-webkit-inner-spin-button]:appearance-none"
                value={trashDays ?? data.settings.library_trash_days}
                oninput={(event) => (trashDays = event.currentTarget.value)}
                onchange={saveTrashDays}
                aria-label={t("web_library_trash_days", "Days a file stays in the trash")}
              />
              {t("web_library_days", "days")}
            </label>
          </Line>
          {@render hint(
            t(
              "web_library_trash_hint",
              "A duplicate or a folder without media goes to the S.O.K trash of its destination folder, on the same disk. Until it is emptied, the History puts it back.",
            ),
          )}
        </div>
      </section>

      <!-- Notifications -->
      <section
        data-block="notifications"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(
          t("web_notifications", "Notifications"),
          t(
            "web_notifications_intro",
            "S.O.K Server tells you, and your other apps, what happens.",
          ),
        )}
        <div>
          <Line label={t("web_public_url", "Address of S.O.K Server")}>
            <input
              type="url"
              class="field h-7 w-[230px] max-w-full px-2.5 font-mono text-[13px]"
              value={publicUrl ?? data.settings.public_url ?? ""}
              placeholder="https://sok.example.com"
              oninput={(event) => (publicUrl = event.currentTarget.value)}
              onchange={savePublicUrl}
              aria-label={t("web_public_url", "Address of S.O.K Server")}
            />
          </Line>
          {@render hint(
            t(
              "web_public_url_hint",
              "As it opens from outside. Without it, the messages have no links.",
            ),
          )}
          <div class="mt-2">
            <Line label={t("web_low_disk", "Disk almost full")}>
              <span class="flex items-center gap-1.5 text-[13.5px] text-muted">
                {t("web_low_disk_under", "tell under")}
                <label
                  class="flex h-7 items-center gap-1 rounded-[7px] bg-raised px-2.5 font-mono text-[13px] text-ink shadow-[inset_0_0_0_1px_var(--color-line-strong)] focus-within:shadow-[inset_0_0_0_1px_var(--color-accent)]"
                >
                  <input
                    type="number"
                    min="0"
                    max="100000"
                    class="w-12 [appearance:textfield] bg-transparent text-right outline-none [&::-webkit-inner-spin-button]:appearance-none"
                    value={lowDisk ?? data.settings.low_disk_gb}
                    oninput={(event) => (lowDisk = event.currentTarget.value)}
                    onchange={saveLowDisk}
                    aria-label={t("web_low_disk_gb", "Tell when a disk has less free (GB)")}
                  />
                  {t("web_gb", "GB")}
                </label>
                {t("web_low_disk_free", "free")}
              </span>
            </Line>
            {@render hint(
              t(
                "web_low_disk_hint",
                "Checked every hour on each disk of your folders. One message when it goes under; 0 turns it off.",
              ),
            )}
          </div>
          <div class="mt-3">
            {#each notifyTargets as target (target.target)}
              <NotifyLine
                target={target.target}
                name={target.name}
                text={target.text}
                set={target.set}
                status={notifyState(target.target)}
                fields={target.fields}
                open={openLine === `notify:${target.target}`}
                ontoggle={() => toggle(`notify:${target.target}`)}
                after={target.target === "telegram" ? telegramFinder : undefined}
                {onerror}
              >
                {#if data.notify_prefs?.[target.target] && !REFRESH.includes(target.target)}
                  <NotifyPrefs
                    target={target.target}
                    pref={data.notify_prefs[target.target]}
                    mention={target.target === "discord"}
                    {onerror}
                  />
                {/if}
              </NotifyLine>
            {/each}
          </div>
        </div>
      </section>

      <!-- File names -->
      <section
        data-block="names"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(t("web_file_names", "File names"))}
        <div>
          <!-- Under 1000px the scene is gone: the preview is a card here. -->
          <div
            class="mb-3 grid grid-cols-[54px_minmax(0,1fr)] items-center gap-3 rounded-xl bg-surface p-2.5 shadow-[inset_0_1px_0_var(--color-hi),0_0_0_1px_var(--color-line)] min-[1000px]:hidden"
          >
            <div
              class="h-20 w-[54px] rounded-md"
              style:background={`linear-gradient(170deg, ${EXAMPLE_COLORS[example][0]}, ${EXAMPLE_COLORS[example][1]})`}
              aria-hidden="true"
            ></div>
            <div class="min-w-0 font-mono text-[11.5px] leading-[1.4] break-all">
              <p class="text-faint">{EXAMPLES[example].before}</p>
              <p class="mt-1.5 text-ink">
                {#if small}{#each small as piece, i (i)}<span
                      class={piece.filled ? "text-accent-text" : ""}
                    >
                      {piece.text}
                    </span>{/each}{:else}<span class="font-sans text-faint">
                    {t("web_preview_none", "No name with this model.")}
                  </span>{/if}
              </p>
            </div>
          </div>
          {#each TYPES as { type, label } (type)}
            {@const line = `format:${type}`}
            <Line
              {label}
              value={String(data.settings[FORMAT_KEYS[type]])}
              open={openLine === line}
              onclick={() => toggle(line)}
            />
            {#if openLine === line}
              <OpenBox>
                <form
                  onsubmit={(event) => {
                    event.preventDefault();
                    saveModel(type);
                  }}
                >
                  <!-- svelte-ignore a11y_autofocus -->
                  <input
                    class="field h-[38px] font-mono text-[13px]"
                    value={modelOf(type)}
                    oninput={(event) => (models[type] = event.currentTarget.value)}
                    aria-label={label}
                    spellcheck="false"
                    autocomplete="off"
                    autofocus
                  />
                </form>
                <p class="mt-2 text-[12px] leading-[1.5] text-faint">
                  <code class="font-mono">{VARIABLES[type]}</code>
                  {#if VARIABLES[type].endsWith("/")}· {t(
                      "web_slash_folder",
                      "a / makes a folder",
                    )}{/if}
                </p>
                <div class="mt-2.5 flex gap-2">
                  <button
                    type="button"
                    class="key key-sm"
                    disabled={models[type] === undefined ||
                      models[type] === data.settings[FORMAT_KEYS[type]]}
                    onclick={() => saveModel(type)}
                  >
                    {t("web_save", "Save")}
                  </button>
                  <button
                    type="button"
                    class="key key-sm"
                    onclick={() => {
                      delete models[type];
                      openLine = null;
                    }}
                  >
                    {t("web_cancel", "Cancel")}
                  </button>
                </div>
              </OpenBox>
            {/if}
            {#if type === "books"}
              <Line label={t("settings_book_layout", "Book layout")}>
                <Choice
                  label={t("settings_book_layout", "Book layout")}
                  options={[
                    { value: "author", label: t("settings_by_author", "By author") },
                    { value: "series", label: t("settings_by_series", "By series") },
                  ]}
                  value={layout}
                  onchoose={chooseLayout}
                />
              </Line>
              {@render hint(
                layout === "series"
                  ? t(
                      "settings_by_series_hint",
                      "A folder per author, then one per series. A book without a series: Author/Title.",
                    )
                  : t("settings_by_author_hint", "A folder per author, then one per book."),
              )}
            {/if}
          {/each}
        </div>
      </section>

      <!-- Sources -->
      <section
        data-block="sources"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(
          t("web_sources", "Sources"),
          t("web_sources_text", "The services where S.O.K looks for the titles."),
        )}
        <div>
          {#each CATEGORIES as [mediaType, setting, label] (mediaType)}
            {@const services = servicesOf(mediaType)}
            {#if services.length}
              {@render group(label())}
              {#if setting && (data.services[mediaType]?.length ?? 0) > 1}
                <Line label={t("web_searched_first", "Searched first")}>
                  <Choice
                    label={t("web_searched_first", "Searched first")}
                    options={data.services[mediaType].map((s) => ({ value: s.id, label: s.name }))}
                    value={String(data.settings[setting])}
                    onchoose={(value) => save({ settings: { [setting]: value } })}
                  />
                </Line>
              {/if}
              {#each services as service (service.id)}
                {#if service.keys}
                  <KeyLine
                    service={service.keys}
                    open={openLine === `key:${service.id}`}
                    ontoggle={() => toggle(`key:${service.id}`)}
                    onerror={(exc) => (error = errorText(exc))}
                  />
                {:else if service.id === "anilist"}
                  <Line
                    label={service.name}
                    value={t("settings_src_always_on", "No key, always on")}
                    tone="muted"
                  />
                {:else}
                  <Line label={service.name} value={t("web_free", "Free")} tone="muted" />
                {/if}
              {/each}
              {#if mediaType === "comics" && !services.some( (s) => s.keys?.keys.every((k) => k.set) )}
                {@render hint(
                  t(
                    "settings_comics_without_key",
                    "Without a Comic Vine key, comics are sorted with ComicInfo.xml and the file name.",
                  ),
                )}
              {/if}
            {/if}
          {/each}
          <p class="mt-2.5 text-[13px] leading-[1.5] text-faint">
            {t(
              "web_sources_private",
              "Only the names searched are sent. Your files stay on your server.",
            )}
          </p>
        </div>
      </section>

      <!-- Appearance -->
      <section
        data-block="appearance"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(t("appearance", "Appearance"))}
        <div>
          <Line label={t("web_theme", "Theme")}>
            <Choice
              label={t("web_theme", "Theme")}
              options={THEME_CHOICES.map((value) => ({ value, label: themeName(value) }))}
              value={theme.choice}
              onchoose={chooseTheme}
            />
          </Line>
          {@render hint(t("web_theme_here", "Kept in this browser."))}
          <Line label={t("language", "Language")}>
            <select
              class="cursor-pointer appearance-none bg-transparent pr-4 text-right text-[13.5px] text-ink outline-none [background:linear-gradient(45deg,transparent_50%,currentColor_50%)_right_4px_center/5px_5px_no-repeat,linear-gradient(-45deg,transparent_50%,currentColor_50%)_right_0_center/5px_5px_no-repeat]"
              value={data.settings.language}
              onchange={(event) => changeLanguage(event.currentTarget.value)}
              aria-label={t("language", "Language")}
            >
              {#each data.languages as code (code)}
                <option value={code}>{languageName(code)}</option>
              {/each}
            </select>
          </Line>
          {@render hint(
            t("web_language_text", "The interface and the names of the folders (“Season”)."),
          )}
        </div>
      </section>

      <!-- Phones -->
      <section
        data-block="phones"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(t("web_phones", "Phones"))}
        <div>
          <Phones
            {openLine}
            ontoggle={toggle}
            address={String(data.settings.public_url || location.origin)}
          />
          <div class="mt-4">
            <Line label={t("web_push_relay", "Notification relay")}>
              <input
                type="url"
                class="field h-7 w-[230px] min-w-0 px-2.5 font-mono text-[13px]"
                value={pushRelay ?? data.settings.push_relay_url ?? ""}
                placeholder="https://relay.example.com"
                oninput={(event) => (pushRelay = event.currentTarget.value)}
                onchange={savePushRelay}
                aria-label={t("web_push_relay", "Notification relay")}
              />
            </Line>
            {@render hint(
              t(
                "web_push_relay_hint",
                "It passes notifications on to the app: what happened and how many, never a title or a file name. Empty, the phones get none.",
              ),
            )}
          </div>
        </div>
      </section>

      <!-- Account -->
      <section
        data-block="account"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(t("web_account", "Account"))}
        <div>
          {#if session.current?.auth === "none"}
            <Line
              label={t("web_login", "Login")}
              value={t("web_login_off", "Turned off (SOK_AUTH=none)")}
              tone="caution"
            />
          {:else}
            <Line
              label={t("web_logged_in_as", "Logged in as")}
              value={session.current?.username ?? ""}
              tone="ui"
            />
            <div class="mt-2.5">
              <button type="button" class="key key-sm" onclick={logOut}>
                {t("web_log_out", "Log out")}
              </button>
            </div>
          {/if}
        </div>
      </section>

      <!-- About -->
      <section
        data-block="about"
        class="grid grid-cols-[200px_minmax(0,1fr)] gap-x-6 border-t border-line py-6 max-[699px]:grid-cols-1 max-[699px]:gap-y-3 max-[699px]:py-[18px]"
      >
        {@render head(t("about", "About"))}
        <div>
          <Line label={t("version", "Version")} value={data.about.version} />
          <Line label={t("web_data", "Data")} value={data.about.data} />
          <!-- Comic Vine asks to be credited, with a link, wherever its data is shown. -->
          <p class="mt-2 text-[13px] leading-[1.5] text-faint">
            {#each t("about_comics_credit", "Comics data: {comicvine} and AniList.").split("{comicvine}") as part, i (i)}{#if i}<a
                  class="underline"
                  href="https://comicvine.gamespot.com/"
                  target="_blank"
                  rel="noreferrer">Comic Vine</a
                >{/if}{part}{/each}
          </p>
          <div class="mt-2.5">
            <a class="key key-sm" href={DOCS_URL} target="_blank" rel="noreferrer">
              {t("web_documentation", "Documentation")} ↗
            </a>
          </div>
        </div>
      </section>
    </div>
  {/if}

  {#snippet scene()}
    {#if !data}
      <div></div>
    {:else if view === "browse" && browsing}
      <FolderPicker
        title={t("web_folder_for", "A folder for {role}", {
          role:
            browsing === "seedbox"
              ? t("web_seedbox_arrival", "Arrival on the server")
              : (ROLES.find((r) => r.role === browsing)?.label ?? ""),
        })}
        start={startOf(browsing)}
        onpick={pickFolder}
        oncancel={() => (browsing = null)}
      />
    {:else if view === "choice"}
      <SeedboxChoice />
    {:else if view === "file"}
      <NamePreview
        label={t("web_live_preview", "Live preview")}
        type={example}
        model={modelOf(example)}
        destination={destinationOf(example)}
        source={data.folders.sources[0] ?? ""}
        {mode}
      />
    {:else if view === "subtitles"}
      <SubtitlesPreview test={subtitlesTest} />
    {:else if view === "seedbox"}
      {@const box = seedbox.settings}
      {@const last = seedbox.status?.last}
      {@const tested = seedboxTest !== "testing" ? seedboxTest : null}
      <p class="label mb-[22px] self-stretch">
        {t("web_live_preview", "Live preview")} · {t("web_seedbox", "Seedbox")}
      </p>
      <div
        class="grid gap-2.5 self-stretch rounded-xl bg-surface px-[18px] py-4 text-[14px] shadow-[inset_0_1px_0_var(--color-hi),0_0_0_1px_var(--color-line),0_30px_60px_var(--drop)]"
        role="status"
      >
        {#if seedboxTest === "testing"}
          <p class="text-muted">{t("testing", "Testing...")}</p>
        {:else if tested || last}
          <SeedboxAnswer answer={tested ?? last!} protocol={box?.protocol ?? "sftp"} />
        {:else}
          <p class="text-muted">
            {box?.enabled
              ? t("web_seedbox_first_pass", "The first pass comes in a moment.")
              : t("web_seedbox_try", "Fill in the fields, then Test the connection.")}
          </p>
        {/if}
      </div>
      <p class="mt-[22px] self-stretch text-[13px] leading-[1.5] text-faint">
        {t(
          "web_seedbox_rule",
          "A file is taken once its size no longer moves from one pass to the next. An album or a season arrives whole, once all its files are there.",
        )}
      </p>
    {:else if view === "auto"}
      {@const status = watch.status}
      <p class="label mb-[26px] self-stretch">{t("web_live_preview", "Live preview")}</p>
      <SortDial
        enabled={Boolean(data.settings.auto_sort)}
        minutes={Number(data.settings.auto_sort_minutes)}
        lastCheck={status?.last_check ? new Date(status.last_check) : null}
        {now}
      />
      <div class="mt-[30px] grid self-stretch">
        {#if status?.last_check}
          <div
            class="grid grid-cols-[54px_minmax(0,1fr)] items-baseline gap-3 py-[9px] text-[13.5px] text-muted"
          >
            <span class="font-mono text-[13px] text-faint">{clock(status.last_check)}</span>
            <span>{t("web_sort_last_look", "Last look at the folders")}</span>
          </div>
        {/if}
        {#each runs as op (op.id)}
          <div
            class="grid grid-cols-[54px_minmax(0,1fr)_auto] items-baseline gap-3 border-t border-line py-[9px] text-[13.5px] text-muted"
          >
            <span class="font-mono text-[13px] text-faint">{clock(op.date)}</span>
            <span class="min-w-0 truncate">
              <b class="font-medium text-ink">
                {tn("web_files_sorted", videos(op).length, "{n} file sorted", "{n} files sorted")}
              </b>{#if titleOf(op)}, {titleOf(op)}{/if}
            </span>
            <span class="font-mono text-[12.5px] text-faint">auto</span>
          </div>
        {/each}
        {#if !runs.length && !status?.last_check}
          <p class="text-center text-[13.5px] text-muted">
            {t("web_sort_no_run", "No automatic sorting yet.")}
          </p>
        {/if}
      </div>
    {:else if view === "library"}
      {@const checked = library.summary}
      <p class="label mb-[26px] self-stretch">{t("web_library", "Library")}</p>
      <div class="grid self-stretch">
        <Line
          label={t("web_library_last", "Last check")}
          value={checked?.last
            ? new Intl.DateTimeFormat(i18n.language, {
                day: "numeric",
                month: "short",
                hour: "2-digit",
                minute: "2-digit",
              }).format(new Date(checked.last.date))
            : t("web_library_never", "never")}
        />
        <Line
          label={t("web_library_next", "Next check")}
          value={checked?.next
            ? new Intl.DateTimeFormat(i18n.language, {
                weekday: "long",
                hour: "2-digit",
                minute: "2-digit",
              }).format(new Date(checked.next))
            : t("web_library_on_demand", "on demand")}
        />
        <Line
          label={t("web_library_trash", "Trash")}
          value={tn(
            "web_library_trash_value",
            Number(data.settings.library_trash_days),
            "emptied after {n} day",
            "emptied after {n} days",
          )}
        />
      </div>
      <div class="mt-6">
        <a href={href("/library")} onclick={followLink} class="key key-sm">
          {t("web_library_open", "Open the library")}
        </a>
      </div>
    {:else if view === "notify"}
      <p class="label mb-[26px] self-stretch">
        {t("web_live_preview", "Live preview")} · {preview.name}
      </p>
      {#if preview.kind === "refresh"}
        <p class="self-stretch text-[14px] leading-[1.5] text-muted">
          {t(
            "web_preview_refresh",
            "{name} gets no message: after each sorting, S.O.K Server asks it to look at its libraries again.",
            { name: preview.name },
          )}
        </p>
      {:else if preview.kind === "data"}
        <pre
          class="m-0 max-h-[420px] self-stretch overflow-auto rounded-xl bg-surface px-4 py-3.5 font-mono text-[12px] leading-[1.55] break-all whitespace-pre-wrap text-ink shadow-[inset_0_1px_0_var(--color-hi),0_0_0_1px_var(--color-line)]">{preview.json}</pre>
        <p class="mt-2 self-stretch text-[12.5px] leading-[1.5] text-faint">
          {previewTarget === "script"
            ? t("web_preview_script", "On the input of the command, after each sorting.")
            : t("web_preview_webhook", "Sent with POST, after each sorting.")}
        </p>
      {:else}
        <div class="grid gap-3 self-stretch">
          {#each preview.messages as msg, i (i)}
            {#if preview.kind === "chat"}
              <div
                class="grid grid-cols-[36px_minmax(0,1fr)] gap-3 rounded-xl bg-surface px-4 py-3.5 shadow-[inset_0_1px_0_var(--color-hi),0_0_0_1px_var(--color-line),0_24px_48px_var(--drop)]"
              >
                <div
                  class="flex size-9 items-center justify-center rounded-full bg-key text-ink"
                  aria-hidden="true"
                >
                  <svg
                    width="18"
                    height="18"
                    viewBox="0 0 512 508"
                    fill="none"
                    stroke="currentColor"
                    stroke-width="40"
                    stroke-linejoin="round"
                    stroke-linecap="round"
                  >
                    <path
                      d="M124 121 256 62 442 146 256 229 70 146 70 360 256 446 442 360 442 146"
                    /><path d="M256 284V446" class="stroke-accent" />
                  </svg>
                </div>
                <div class="min-w-0 text-[13.5px] leading-[1.5]">
                  <p class="font-semibold text-ink">
                    S.O.K Server{#if msg.at}<small
                        class="ml-2 font-mono text-[11px] font-normal text-faint">{msg.at}</small
                      >{/if}
                  </p>
                  {#if msg.mention}
                    <p class="text-accent">{msg.mention}</p>
                  {/if}
                  {#if preview.short}
                    <p class="text-muted">
                      <b class="font-semibold text-ink">{msg.title}</b> · {msg.text}
                    </p>
                  {:else if previewTarget === "telegram"}
                    <div class="mt-1 rounded-2xl rounded-tl-md bg-raised px-3 py-2">
                      <p class="font-semibold text-ink">{msg.title}</p>
                      <p class="text-muted">{msg.text}</p>
                      {#each msg.names as name, j (j)}
                        <p class="truncate text-ink">• {name}</p>
                      {/each}
                      {#if msg.more}<p class="text-muted">{msg.more}</p>{/if}
                    </div>
                    {#if msg.link}
                      <p
                        class="mt-1 rounded-lg bg-key py-1 text-center text-[12.5px] text-ink shadow-[inset_0_0_0_1px_var(--color-line)]"
                      >
                        {msg.linkLabel}
                      </p>
                    {/if}
                  {:else}
                    <div
                      class={[
                        "mt-1 rounded-md border-l-[3px] bg-raised px-3 py-2",
                        msg.problem ? "border-caution" : "border-accent",
                      ]}
                    >
                      <p class="font-semibold text-ink">{msg.title}</p>
                      <p class="text-muted">{msg.text}</p>
                      {#each msg.names as name, j (j)}
                        <p class={["truncate text-ink", msg.files && "font-mono text-[12px]"]}>
                          • {name}
                        </p>
                      {/each}
                      {#if msg.more}<p class="text-muted">{msg.more}</p>{/if}
                      {#if msg.link}
                        <p class="mt-1 text-accent">{msg.linkLabel}</p>
                      {/if}
                    </div>
                  {/if}
                </div>
              </div>
            {:else if preview.kind === "phone"}
              <div
                class="rounded-[18px] bg-raised px-4 py-3 shadow-[inset_0_1px_0_var(--color-hi),0_0_0_1px_var(--color-line),0_24px_48px_var(--drop)]"
              >
                <p class="flex items-center gap-1.5 text-[11.5px] text-faint">
                  <span class={["size-2 rounded-full", msg.problem ? "bg-caution" : "bg-accent"]}
                  ></span>
                  {preview.name} · S.O.K Server
                  {#if msg.at}<span class="ml-auto font-mono">{msg.at}</span>{/if}
                </p>
                <p class="mt-1 text-[14px] font-semibold text-ink">{msg.title}</p>
                <p class="text-[13.5px] leading-[1.45] text-muted">{msg.text}</p>
                {#if !preview.short}
                  {#each msg.names as name, j (j)}
                    <p class="truncate text-[13px] text-muted">• {name}</p>
                  {/each}
                  {#if msg.link}
                    <p
                      class="mt-2 inline-block rounded-full bg-key px-3 py-1 text-[12.5px] text-ink"
                    >
                      {msg.linkLabel}
                    </p>
                  {/if}
                {/if}
              </div>
            {:else}
              <div
                class="overflow-hidden rounded-xl bg-surface shadow-[inset_0_1px_0_var(--color-hi),0_0_0_1px_var(--color-line),0_24px_48px_var(--drop)]"
              >
                <div class="border-b border-line px-4 py-2.5 text-[12.5px] text-faint">
                  <p>
                    <span class="inline-block w-12">{t("web_preview_subject", "Subject")}</span>
                    <b class="font-semibold text-ink">{msg.title}</b>
                  </p>
                  <p>
                    <span class="inline-block w-12">{t("web_preview_from", "From")}</span>
                    S.O.K Server
                  </p>
                </div>
                <div class="px-4 py-3 text-[13.5px] leading-[1.5]">
                  {#if !preview.short}
                    <div
                      class={["mb-2 h-1 rounded-full", msg.problem ? "bg-caution" : "bg-accent"]}
                    ></div>
                  {/if}
                  <p class="text-muted">{msg.text}</p>
                  {#if !preview.short}
                    {#each msg.names as name, j (j)}
                      <p class={["truncate text-ink", msg.files && "font-mono text-[12px]"]}>
                        • {name}
                      </p>
                    {/each}
                    {#if msg.more}<p class="text-muted">{msg.more}</p>{/if}
                    {#if msg.link}
                      <p
                        class="mt-2 inline-block rounded-md bg-accent px-3 py-1 text-[12.5px] font-medium text-on-accent"
                      >
                        {msg.linkLabel}
                      </p>
                    {/if}
                  {/if}
                </div>
              </div>
            {/if}
          {:else}
            <p class="text-[13.5px] text-muted">
              {t("web_preview_nothing", "None of these events is chosen for it.")}
            </p>
          {/each}
        </div>
        {#if previewNote}
          <p class="mt-3 self-stretch text-[12.5px] leading-[1.5] text-faint">{previewNote}</p>
        {/if}
        {#if !preview.publicUrl}
          <p class="mt-1 self-stretch text-[12.5px] leading-[1.5] text-caution">
            {t("web_preview_no_links", "No links: fill in the address of S.O.K Server.")}
          </p>
        {/if}
      {/if}
      <p class="label mt-[30px] mb-2 self-stretch">{t("web_notify_who", "Who is told")}</p>
      <div class="grid self-stretch">
        {#each told as [name, does] (name)}
          <Line label={name} value={does} tone="muted" />
        {:else}
          <p class="text-[13.5px] text-muted">{t("web_told_nobody", "No app is told yet.")}</p>
        {/each}
      </div>
    {:else}
      {@const name = session.current?.username ?? ""}
      <p class="label mb-[26px] self-stretch">{t("web_your_account", "Your account")}</p>
      <div
        class="flex size-24 items-center justify-center rounded-full bg-linear-[165deg] from-key to-surface text-[38px] font-[650] tracking-[-0.03em] shadow-[inset_0_0_0_1px_var(--color-line-strong),0_30px_60px_var(--drop)]"
        aria-hidden="true"
      >
        {name ? name.charAt(0).toLocaleUpperCase() : "·"}
      </div>
      <p class="mt-[22px] text-center text-[30px] leading-[1.1] font-[650] tracking-[-0.035em]">
        {name || "S.O.K Server"}
      </p>
      <p class="mt-1.5 text-center text-[14px] text-muted">
        {session.current?.auth === "none"
          ? t("web_login_off", "Turned off (SOK_AUTH=none)")
          : t("web_only_account", "Only account of this server")}
      </p>
      <div class="mt-[22px] grid self-stretch">
        <Line label={t("web_address", "Address")} value={location.host} />
        <Line label={t("web_data", "Data")} value={data.about.data} />
        <Line label={t("version", "Version")} value={data.about.version} />
      </div>
    {/if}
  {/snippet}
</Split>
