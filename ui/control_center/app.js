let state = null;

const $ = (id) => document.getElementById(id);

const api = async (path, options = {}) => {
  const response = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-Jarvis-Control-Token": window.JARVIS_CONTROL_TOKEN,
      ...(options.headers || {}),
    },
  });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.error || "Request failed");
  }
  return data;
};

const setStatus = (text, error = false) => {
  const target = $("saveState");
  target.textContent = text;
  target.classList.toggle("error", error);
};

const numberValue = (id) => Number($(id).value);
const boolValue = (id) => $(id).checked;

const bindRange = (inputId, outputId) => {
  const input = $(inputId);
  const output = $(outputId);
  const update = () => {
    output.textContent = input.value;
  };
  input.oninput = update;
  update();
};

const showTab = (name) => {
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.tab === name);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === name);
  });
};

const loadState = async () => {
  setStatus("Loading");
  state = await api("/api/state");
  render();
  setStatus("Ready");
};

const whenText = (value) => (value ? new Date(value).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "");

const renderVoiceId = (device, voiceId) => {
  $("interruptEnabled").checked = Boolean(device.interrupt?.enabled ?? true);
  $("voiceIdEnabled").checked = Boolean(device.voice_id?.enabled ?? true);
  $("guestMode").checked = Boolean(voiceId.guest_mode);
  $("forgetVoice").disabled = !voiceId.learned;

  const ignored = voiceId.last_ignored;
  const score = typeof ignored?.score === "number" ? `, score ${ignored.score.toFixed(2)} (yours needs ${voiceId.threshold.toFixed(2)})` : "";
  const rows = [
    statusRow("Your voice", voiceId.learned ? `learned ${whenText(voiceId.learned_at)}` : "not learned yet, so he answers everyone", true, voiceId.learned ? "ok" : "warn"),
    statusRow("Last voice he ignored", ignored ? `${whenText(ignored.at)}${score}` : "none", true),
  ];
  if (voiceId.guest_mode) {
    rows.push(statusRow("Guest mode", `on until ${whenText(voiceId.guest_until)}`, true, "warn"));
  }
  if (!voiceId.model_present) {
    rows.push(statusRow("Voice model", "missing: run python main.py --get-voice-models", false));
  }
  renderStatusRows("voiceIdStatus", rows);
};

// Saves one switch without redrawing the page, so unsaved edits elsewhere survive.
const saveVoiceSwitch = async (payload) => {
  setStatus("Saving");
  state.device = (await api("/api/device", { method: "POST", body: JSON.stringify(payload) })).device;
  renderVoiceId(state.device, state.voice_id || {});
  setStatus("Saved");
};

const changeVoiceId = async (action) => {
  setStatus("Saving");
  const result = await api("/api/voice-id", { method: "POST", body: JSON.stringify({ action }) });
  state.voice_id = result.voice_id;
  renderVoiceId(state.device || {}, state.voice_id);
  setStatus("Saved");
};

const render = () => {
  const device = state.device || {};
  const voice = device.voice || {};
  const tts = device.tts || {};
  const local = tts.local || {};
  const eleven = tts.elevenlabs || {};

  $("deviceName").textContent = device.device_name || "Jarvis";
  $("wakeWord").value = voice.wake_word || "hey jarvis";
  $("wakeThreshold").value = voice.wake_threshold ?? 0.8;
  $("silenceSeconds").value = voice.silence_seconds ?? 3;
  $("startTimeout").value = voice.start_timeout_seconds ?? 8;
  $("commandSeconds").value = voice.command_seconds ?? 45;
  $("preRoll").value = voice.pre_roll_seconds ?? 0.7;
  $("minSpeechRms").value = voice.min_speech_rms_threshold ?? 120;
  $("audibleCues").checked = Boolean(voice.audible_cues ?? true);

  renderVoiceId(device, state.voice_id || {});

  $("ttsEnabled").checked = Boolean(tts.enabled ?? true);
  $("ttsProvider").value = tts.provider || "windows";
  $("ttsFallback").value = tts.fallback_provider || "local";
  $("localRate").value = local.rate ?? 185;
  $("elevenVoiceId").value = eleven.voice_id || "";
  $("elevenModel").value = eleven.model_id || "eleven_multilingual_v2";
  $("elevenStability").value = eleven.stability ?? 0.45;
  $("elevenSimilarity").value = eleven.similarity_boost ?? 0.75;

  renderMap("appsList", device.apps || {});
  renderMap("sitesList", device.websites || {});
  renderFolders(device.allowed_folders || []);
  renderVoiceProfiles(eleven.profiles || {}, eleven.active_voice || "");
  renderModes(device.assistant_modes || {});
  // state.sentinel is always the server-cleaned copy; raw device.sentinel may hold hand-edited bad types.
  renderSentinel(state.sentinel || {}, Boolean(state.sentinel_running));
  renderDashboard(state.dashboard || {});
  renderSystemStatus(state.system || {});
  renderLive(device, state.dashboard || {}, state.activity || []);
  renderActions();
  bindRange("wakeThreshold", "wakeThresholdValue");
  bindRange("elevenStability", "elevenStabilityValue");
  bindRange("elevenSimilarity", "elevenSimilarityValue");
};

const renderLive = (device, dashboard, activity) => {
  const modes = device.assistant_modes || {};
  const modeOptions = state.mode_options || {};
  const activeMode = modes.active || "command";
  const modeInfo = modeOptions[activeMode] || {};
  const tts = device.tts || {};
  const counts = dashboard.counts || {};
  const tasks = dashboard.tasks || {};
  const reminders = dashboard.reminders || {};

  $("liveModeTitle").textContent = `${modeInfo.label || "Command"} Mode`;
  $("liveModeMetric").textContent = modeInfo.label || activeMode;
  $("liveVoiceMetric").textContent = tts.enabled === false ? "Muted" : providerLabel(tts.provider || "windows");
  $("liveTaskMetric").textContent = counts.open_tasks ?? 0;
  $("liveDueMetric").textContent = counts.due_today ?? 0;
  $("liveFocusText").textContent = dashboard.recommended_focus || "Pick one concrete task";
  $("liveStateLabel").textContent = activeMode === "assist" ? "Low-cost standby" : "Online";

  renderLiveActivity(activity);
  renderList("liveTodayList", [
    ...(tasks.overdue || []).slice(0, 3).map((item) => listItem(item.title, `overdue ${item.due || ""}`.trim())),
    ...(tasks.due_today || []).slice(0, 3).map((item) => listItem(item.title, item.due || "due today")),
    ...(reminders.due_today || []).slice(0, 2).map((item) => listItem(item.title, item.due || "reminder")),
  ]);
};

const providerLabel = (provider) => ({
  elevenlabs: "ElevenLabs",
  windows: "Windows",
  local: "Local",
  none: "Muted",
}[provider] || provider);

const renderLiveActivity = (activity) => {
  const container = $("liveActivityList");
  container.replaceChildren();
  const useful = activity
    .filter((event) => event.status !== "started")
    .slice(-8)
    .reverse();

  if (!useful.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "No recent activity.";
    container.append(empty);
    return;
  }

  useful.forEach((event) => {
    const rowElement = document.createElement("div");
    rowElement.className = "timeline-row";
    const dot = document.createElement("span");
    dot.className = `timeline-dot ${event.status || "unknown"}`;
    const body = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = event.command || event.action || "Activity";
    const meta = document.createElement("span");
    meta.textContent = [event.action, event.status].filter(Boolean).join(" | ");
    body.append(title, meta);
    rowElement.append(dot, body);
    container.append(rowElement);
  });
};

const renderSystemStatus = (system) => {
  const python = system.python || {};
  const env = system.env || {};
  const tts = system.tts || {};
  const git = system.git || {};
  const processes = system.processes || {};

  renderStatusRows("runtimeStatusList", [
    statusRow("Root", system.root || "unknown", Boolean(system.root)),
    statusRow("Python", [python.version, python.executable].filter(Boolean).join(" | "), Boolean(python.version)),
    statusRow("OpenAI package", python.openai_package ? "installed" : "missing", Boolean(python.openai_package)),
    statusRow("Voice packages", packageSummary(python), Boolean(python.sounddevice_package && python.openwakeword_package)),
  ]);

  const keys = env.keys || {};
  renderStatusRows("envStatusList", [
    statusRow(".env", env.exists ? env.path : "missing", Boolean(env.exists)),
    statusRow("OPENAI_API_KEY", keys.OPENAI_API_KEY ? "present" : "missing", Boolean(keys.OPENAI_API_KEY)),
    statusRow("JARVIS_MODEL", keys.JARVIS_MODEL ? "present" : "using default", true, keys.JARVIS_MODEL ? "ok" : "warn"),
    statusRow("ELEVENLABS_API_KEY", keys.ELEVENLABS_API_KEY ? "present" : "missing", Boolean(keys.ELEVENLABS_API_KEY)),
    statusRow("ELEVENLABS_VOICE_ID", keys.ELEVENLABS_VOICE_ID ? "present" : "using config/profile", true, keys.ELEVENLABS_VOICE_ID ? "ok" : "warn"),
  ]);

  renderStatusRows("ttsStatusList", [
    statusRow("Enabled", tts.enabled === false ? "no" : "yes", tts.enabled !== false),
    statusRow("Provider", `${tts.provider || "unknown"} -> ${tts.fallback_provider || "none"}`, Boolean(tts.provider)),
    statusRow("Active voice", tts.active_voice || "manual/default", true, tts.active_voice ? "ok" : "warn"),
    statusRow("Voice ID", tts.voice_id_configured ? "configured" : "missing", Boolean(tts.voice_id_configured)),
    statusRow("Resolved status", tts.status || tts.error || "unknown", !tts.error, tts.error ? "bad" : "ok"),
  ]);

  renderStatusRows("gitStatusList", [
    statusRow("Git", git.available ? "available" : (git.error || "missing"), Boolean(git.available)),
    statusRow("Branch", git.status?.output || "unknown", Boolean(git.status?.ok), git.status?.output?.includes("ahead") ? "warn" : undefined),
    statusRow("HEAD", git.head?.output || "unknown", Boolean(git.head?.ok)),
  ]);

  renderProcesses(processes.items || [], processes.error || "");
  renderLogs(system.logs || []);
};

const packageSummary = (python) => {
  const packages = [
    ["sounddevice", python.sounddevice_package],
    ["openWakeWord", python.openwakeword_package],
    ["pyttsx3", python.pyttsx3_package],
  ];
  return packages.map(([name, ok]) => `${name}: ${ok ? "yes" : "no"}`).join(" | ");
};

const statusRow = (label, value, ok, severity) => ({
  label,
  value: value || "unknown",
  severity: severity || (ok ? "ok" : "bad"),
});

const renderStatusRows = (containerId, rows) => {
  const container = $(containerId);
  container.replaceChildren();
  rows.forEach((item) => {
    const rowElement = document.createElement("div");
    rowElement.className = "status-row";
    const label = document.createElement("span");
    label.textContent = item.label;
    const value = document.createElement("strong");
    value.textContent = item.value;
    const pill = document.createElement("i");
    pill.className = `status-pill ${item.severity}`;
    pill.textContent = item.severity === "ok" ? "OK" : item.severity === "warn" ? "Check" : "Fix";
    rowElement.append(label, value, pill);
    container.append(rowElement);
  });
};

const renderProcesses = (items, error) => {
  if (error) {
    renderList("processStatusList", [listItem("Process check failed", error)]);
    return;
  }
  renderList("processStatusList", items.length ? items.map((item) => (
    listItem(`PID ${item.pid}`, item.command || "python.exe")
  )) : [listItem("No Jarvis Python processes", "Start Jarvis from the Desktop shortcut")]);
};

const renderLogs = (logs) => {
  const container = $("logStatusList");
  container.replaceChildren();
  if (!logs.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "No logs found.";
    container.append(empty);
    return;
  }
  logs.forEach((log) => {
    const entry = document.createElement("div");
    entry.className = "log-entry";
    const title = document.createElement("strong");
    title.textContent = `${log.name} (${log.size} bytes)`;
    const body = document.createElement("pre");
    body.textContent = (log.tail || []).join("\n") || "No recent lines.";
    entry.append(title, body);
    container.append(entry);
  });
};

const defaultModeSettings = {
  enabled: true,
  use_llm_router: true,
  speak_responses: true,
  continuous_session: false,
  wake_word_required: true,
  session_idle_timeout_seconds: 18,
  session_max_turns: 1,
};

const renderModes = (assistantModes) => {
  const modeOptions = state.mode_options || {};
  const modes = assistantModes.modes || {};
  const realtime = assistantModes.realtime || {};
  const active = $("activeMode");
  active.replaceChildren();

  Object.entries(modeOptions).forEach(([name, info]) => {
    const option = document.createElement("option");
    option.value = name;
    option.textContent = info.label || name;
    active.append(option);
  });

  active.value = assistantModes.active || "command";
  active.onchange = updateActiveModeCopy;

  const container = $("modeList");
  container.replaceChildren();
  Object.entries(modeOptions).forEach(([name, info]) => {
    container.append(modeCard(name, info, { ...defaultModeSettings, ...(modes[name] || {}) }));
  });

  $("realtimeEnabled").checked = Boolean(realtime.enabled ?? false);
  $("realtimeProvider").value = realtime.provider || "openai";
  $("realtimeModel").value = realtime.model || "gpt-4o-realtime-preview";
  $("realtimeSessionTimeout").value = realtime.session_timeout_seconds ?? 600;
  $("realtimeIdleTimeout").value = realtime.idle_timeout_seconds ?? 45;
  $("realtimeProxyRequired").checked = Boolean(realtime.requires_backend_proxy ?? true);
  updateActiveModeCopy();
};

const updateActiveModeCopy = () => {
  const modeOptions = state?.mode_options || {};
  const info = modeOptions[$("activeMode").value] || {};
  $("activeModeTitle").textContent = info.label || $("activeMode").value;
  $("activeModeDescription").textContent = info.description || "";
};

const modeCard = (name, info, settings) => {
  const card = document.createElement("section");
  card.className = "mode-card";
  card.dataset.mode = name;

  const heading = document.createElement("div");
  heading.className = "mode-card-head";
  const title = document.createElement("div");
  title.innerHTML = `<h3>${escapeHtml(info.label || name)}</h3><p>${escapeHtml(info.description || "")}</p>`;
  heading.append(title);
  heading.append(checkField("enabled", "Enabled", settings.enabled));
  card.append(heading);

  const grid = document.createElement("div");
  grid.className = "settings-grid compact";
  grid.append(
    checkField("use_llm_router", "LLM Router", settings.use_llm_router),
    checkField("speak_responses", "Speak Responses", settings.speak_responses),
    checkField("continuous_session", "Continuous Session", settings.continuous_session),
    checkField("wake_word_required", "Wake Word Required", settings.wake_word_required),
    numberField("session_idle_timeout_seconds", "Idle Timeout", settings.session_idle_timeout_seconds, 1, 600, 1),
    numberField("session_max_turns", "Max Turns", settings.session_max_turns, 1, 100, 1),
  );
  card.append(grid);
  return card;
};

const checkField = (name, labelText, checked) => {
  const label = document.createElement("label");
  label.className = "check-row";
  const input = document.createElement("input");
  input.type = "checkbox";
  input.name = name;
  input.checked = Boolean(checked);
  label.append(input, document.createTextNode(labelText));
  return label;
};

const numberField = (name, labelText, value, min, max, step) => {
  const label = document.createElement("label");
  label.textContent = labelText;
  const input = document.createElement("input");
  input.type = "number";
  input.name = name;
  input.value = value;
  input.min = min;
  input.max = max;
  input.step = step;
  label.append(input);
  return label;
};

const renderDashboard = (dashboard) => {
  const counts = dashboard.counts || {};
  $("metricTasks").textContent = counts.open_tasks ?? 0;
  $("metricDueToday").textContent = counts.due_today ?? 0;
  $("metricProjects").textContent = counts.active_projects ?? 0;
  $("metricReminders").textContent = counts.open_reminders ?? 0;
  $("metricGmail").textContent = counts.gmail_messages ?? 0;
  $("recommendedFocus").textContent = dashboard.recommended_focus || "Pick one concrete task";
  $("briefText").textContent = dashboard.brief || "No brief available.";

  const tasks = dashboard.tasks || {};
  const reminders = dashboard.reminders || {};
  const projects = dashboard.projects || {};
  const school = dashboard.school || {};
  const gmail = dashboard.gmail || {};

  renderList("dueTodayList", [
    ...(tasks.due_today || []).map((item) => listItem(item.title, item.due || "task")),
    ...(reminders.due_today || []).map((item) => listItem(item.title, item.due || "reminder")),
  ]);
  renderList("upcomingList", [
    ...(tasks.upcoming || []).map((item) => listItem(item.title, item.due || "task")),
    ...(reminders.upcoming || []).map((item) => listItem(item.title, item.due || "reminder")),
  ]);
  renderList("projectList", (projects.active || []).map((item) => (
    listItem(item.name, [item.status || "active", item.due ? `due ${item.due}` : "", item.next_action ? `next: ${item.next_action}` : ""].filter(Boolean).join(" | "))
  )));
  renderList("schoolList", [
    ...(school.sources || []).map((source) => listItem(source, "source")),
    ...(school.courses || []).map((course) => listItem(course, "course")),
  ]);
  renderList("reminderList", (reminders.open || []).map((item) => (
    listItem(item.title, item.due ? `due ${item.due}` : "open")
  )));
  const gmailItems = (gmail.messages || []).map((item) => (
    listItem(item.subject || "No subject", [item.from || "unknown sender", item.date || ""].filter(Boolean).join(" | "))
  ));
  renderList("gmailList", gmailItems.length ? gmailItems : [
    listItem(gmail.configured ? "No matching email found" : "Gmail not connected", gmail.message || gmail.status || "Run python main.py --gmail-connect"),
  ]);
};

const listItem = (title, meta) => ({ title, meta });

const renderList = (containerId, items) => {
  const container = $(containerId);
  container.replaceChildren();
  if (!items.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Nothing here yet.";
    container.append(empty);
    return;
  }

  items.forEach((item) => {
    const entry = document.createElement("div");
    entry.className = "list-item";
    const title = document.createElement("strong");
    title.textContent = item.title || "Untitled";
    const meta = document.createElement("span");
    meta.textContent = item.meta || "";
    entry.append(title, meta);
    container.append(entry);
  });
};

const renderMap = (containerId, values) => {
  const container = $(containerId);
  container.replaceChildren();
  Object.entries(values).forEach(([name, target]) => {
    container.append(row([
      { value: name, placeholder: "Name" },
      { value: target, placeholder: "Path or URL" },
    ]));
  });
};

const renderVoiceProfiles = (profiles, activeVoice) => {
  const container = $("voiceProfilesList");
  const active = $("elevenActiveVoice");
  container.replaceChildren();
  active.replaceChildren();

  const none = document.createElement("option");
  none.value = "";
  none.textContent = "Manual Voice ID";
  active.append(none);

  Object.entries(profiles).forEach(([name, profile]) => {
    container.append(voiceProfileRow(name, profile.voice_id || "", profile.description || ""));
    const option = document.createElement("option");
    option.value = name;
    option.textContent = name;
    active.append(option);
  });

  active.value = activeVoice || "";
  active.onchange = () => {
    const selected = profiles[active.value];
    if (selected?.voice_id) {
      $("elevenVoiceId").value = selected.voice_id;
    }
  };
};

const renderFolders = (folders) => {
  const container = $("foldersList");
  container.replaceChildren();
  folders.forEach((folder) => {
    container.append(row([{ value: folder, placeholder: "Folder path" }]));
  });
};

const row = (fields) => {
  const wrapper = document.createElement("div");
  wrapper.className = "row";

  fields.forEach((field) => {
    const input = document.createElement("input");
    input.value = field.value;
    input.autocomplete = "off";
    input.placeholder = field.placeholder;
    if (field.ariaLabel) {
      input.setAttribute("aria-label", field.ariaLabel);
    }
    wrapper.append(input);
  });

  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "remove";
  remove.textContent = "X";
  remove.title = "Remove";
  remove.addEventListener("click", () => wrapper.remove());
  wrapper.append(remove);
  return wrapper;
};

const voiceProfileRow = (name = "", voiceId = "", description = "") => {
  const wrapper = row([
    { value: name, placeholder: "Profile name", ariaLabel: "Voice profile name" },
    { value: voiceId, placeholder: "ElevenLabs voice ID", ariaLabel: "ElevenLabs voice ID" },
    { value: description, placeholder: "Description", ariaLabel: "Voice profile description" },
  ]);
  wrapper.classList.add("voice-profile-row");
  return wrapper;
};

const readMap = (containerId) => {
  const result = {};
  $(containerId).querySelectorAll(".row").forEach((entry) => {
    const inputs = entry.querySelectorAll("input");
    const key = inputs[0].value.trim().toLowerCase();
    const value = inputs[1].value.trim();
    if (key && value) {
      result[key] = value;
    }
  });
  return result;
};

const readFolders = () => {
  const result = [];
  $("foldersList").querySelectorAll(".row").forEach((entry) => {
    const value = entry.querySelector("input").value.trim();
    if (value) {
      result.push(value);
    }
  });
  return result;
};

const readVoiceProfiles = () => {
  const result = {};
  $("voiceProfilesList").querySelectorAll(".row").forEach((entry) => {
    const inputs = entry.querySelectorAll("input");
    const name = inputs[0].value.trim();
    const voiceId = inputs[1].value.trim();
    const description = inputs[2].value.trim();
    if (name && voiceId) {
      result[name] = { voice_id: voiceId };
      if (description) {
        result[name].description = description;
      }
    }
  });
  return result;
};

const readModes = () => {
  const modes = {};
  $("modeList").querySelectorAll(".mode-card").forEach((card) => {
    const mode = card.dataset.mode;
    modes[mode] = {
      enabled: card.querySelector("input[name='enabled']").checked,
      use_llm_router: card.querySelector("input[name='use_llm_router']").checked,
      speak_responses: card.querySelector("input[name='speak_responses']").checked,
      continuous_session: card.querySelector("input[name='continuous_session']").checked,
      wake_word_required: card.querySelector("input[name='wake_word_required']").checked,
      session_idle_timeout_seconds: Number(card.querySelector("input[name='session_idle_timeout_seconds']").value),
      session_max_turns: Number.parseInt(card.querySelector("input[name='session_max_turns']").value, 10),
    };
  });
  return {
    active: $("activeMode").value,
    modes,
    realtime: {
      enabled: boolValue("realtimeEnabled"),
      provider: $("realtimeProvider").value,
      model: $("realtimeModel").value,
      session_timeout_seconds: Number.parseInt($("realtimeSessionTimeout").value, 10),
      idle_timeout_seconds: Number.parseInt($("realtimeIdleTimeout").value, 10),
      requires_backend_proxy: boolValue("realtimeProxyRequired"),
    },
  };
};

const renderActions = () => {
  const container = $("actionsList");
  container.replaceChildren();
  const permissions = state.permissions || {};
  const bucketByAction = {};
  ["auto_allow", "require_confirmation", "blocked"].forEach((bucket) => {
    (permissions[bucket] || []).forEach((action) => {
      bucketByAction[action] = bucket;
    });
  });

  Object.entries(state.actions || {}).forEach(([name, definition]) => {
    const wrapper = document.createElement("div");
    wrapper.className = "policy-row";
    wrapper.dataset.action = name;

    const title = document.createElement("div");
    title.innerHTML = `<div class="policy-name">${escapeHtml(name)}</div><div class="policy-risk">${escapeHtml(definition.risk)}</div>`;

    const description = document.createElement("div");
    description.className = "policy-description";
    description.textContent = definition.description;

    const select = document.createElement("select");
    select.innerHTML = `
      <option value="auto_allow">Auto Allow</option>
      <option value="require_confirmation">Confirm</option>
      <option value="blocked">Blocked</option>
    `;
    select.value = bucketByAction[name] || definition.default_policy;

    wrapper.append(title, description, select);
    container.append(wrapper);
  });
};

const readPermissions = () => {
  const result = {
    auto_allow: [],
    require_confirmation: [],
    blocked: [],
  };
  $("actionsList").querySelectorAll(".policy-row").forEach((rowElement) => {
    const action = rowElement.dataset.action;
    const bucket = rowElement.querySelector("select").value;
    result[bucket].push(action);
  });
  return result;
};

const SENTINEL_CORNERS = ["top_left", "top_right", "bottom_left", "bottom_right"];
// Spots can also be saved from the Sentinel's right-click menu while this page is open, so
// only send the spots list when it was edited here; otherwise the server keeps the file's list.
let sentinelSpotsEdited = false;

const sentinelSpotRow = (spot = {}) => {
  const third = spot.corner ?? (spot.x ?? "");
  return row([
    { value: spot.name ?? "", placeholder: "Name", ariaLabel: "Spot name" },
    { value: spot.monitor ?? "", placeholder: "Monitor", ariaLabel: "Spot monitor" },
    { value: third, placeholder: "Corner or x", ariaLabel: "Spot corner or x" },
    { value: spot.corner ? "" : (spot.y ?? ""), placeholder: "y", ariaLabel: "Spot y" },
  ]);
};

const sentinelAreaRow = (area = ["", "", "", ""]) => row([
  { value: area[0], placeholder: "x", ariaLabel: "Area x" },
  { value: area[1], placeholder: "y", ariaLabel: "Area y" },
  { value: area[2], placeholder: "width", ariaLabel: "Area width" },
  { value: area[3], placeholder: "height", ariaLabel: "Area height" },
]);

const renderSentinelLook = (look) => {
  document.querySelectorAll('input[name="sentinelLook"]').forEach((input) => {
    input.checked = input.value === (look || "classic");
  });
};

// Saves the look without redrawing the page, so unsaved edits elsewhere survive. Looks picked in
// quick succession are saved one after another, so the last one picked is the one that stays.
let sentinelLookWanted = null;
let sentinelLookSaves = Promise.resolve();
const saveSentinelLook = (look) => {
  sentinelLookWanted = look;
  sentinelLookSaves = sentinelLookSaves.then(() => sendSentinelLook(look)).catch((error) => {
    renderSentinelLook(state.sentinel?.look);
    setStatus(error.message, true);
  });
};

const sendSentinelLook = async (look) => {
  if (look !== sentinelLookWanted) return; // a newer pick is waiting
  setStatus("Saving");
  const { device } = await api("/api/device", { method: "POST", body: JSON.stringify({ sentinel: { look } }) });
  state.device = device;
  state.sentinel = device.sentinel;
  if (look !== sentinelLookWanted) return;
  renderSentinelLook(device.sentinel.look);
  setStatus(state.sentinel_running ? "Saved" : "Saved. You'll see it when the Sentinel is running.");
};

const renderSentinel = (sentinel, running) => {
  renderSentinelLook(sentinel.look);
  const status = $("sentinelRunning");
  status.textContent = running ? "Running" : "Not running";
  status.classList.toggle("on", running);

  $("sentinelEnabled").checked = Boolean(sentinel.enabled ?? true);
  $("sentinelStartMode").value = sentinel.start_mode || "wander";
  $("sentinelSize").value = sentinel.size ?? 120;
  $("sentinelSpeed").value = sentinel.wander_speed || "normal";
  $("sentinelRestlessness").value = sentinel.restlessness || "medium";
  $("sentinelMonitors").value = Array.isArray(sentinel.monitors) ? sentinel.monitors.join(",") : "all";
  $("sentinelEyeFollows").checked = Boolean(sentinel.eye_follows_cursor ?? true);
  $("sentinelHologram").checked = Boolean(sentinel.hologram);
  $("sentinelFsBehavior").value = sentinel.fullscreen_behavior || "warp_quiet";
  $("sentinelFsMonitor").value = sentinel.fullscreen_monitor ?? "auto";
  $("sentinelFsCorner").value = sentinel.fullscreen_corner || "bottom_right";
  $("sentinelQuietHours").checked = Boolean(sentinel.quiet_hours_enabled);
  $("sentinelQuietStart").value = sentinel.quiet_start || "22:00";
  $("sentinelQuietEnd").value = sentinel.quiet_end || "07:00";

  const spots = sentinel.saved_spots || [];
  const defaultSpot = $("sentinelDefaultSpot");
  defaultSpot.replaceChildren();
  [...SENTINEL_CORNERS, ...spots.map((spot) => spot.name)].forEach((name) => {
    const option = document.createElement("option");
    option.value = name;
    option.textContent = name.replaceAll("_", " ");
    defaultSpot.append(option);
  });
  defaultSpot.value = sentinel.default_stay_spot || "bottom_right";

  $("sentinelSpots").replaceChildren(...spots.map((spot) => sentinelSpotRow(spot)));
  sentinelSpotsEdited = false;
  $("sentinelAreas").replaceChildren(...(sentinel.avoid_areas || []).map((area) => sentinelAreaRow(area)));
};

const toInt = (text) => {
  const value = Number.parseInt(String(text).trim(), 10);
  return Number.isNaN(value) ? null : value;
};

const readSentinel = () => {
  const monitorsText = $("sentinelMonitors").value.trim().toLowerCase();
  const monitors = monitorsText === "" || monitorsText === "all"
    ? "all"
    : monitorsText.split(",").map(toInt).filter((value) => value !== null);
  const fsMonitorText = $("sentinelFsMonitor").value.trim().toLowerCase();

  const spots = [...$("sentinelSpots").querySelectorAll(".row")].map((item) => {
    const [name, monitor, third, y] = [...item.querySelectorAll("input")].map((input) => input.value.trim());
    const spot = { name };
    if (monitor !== "") spot.monitor = toInt(monitor);
    if (SENTINEL_CORNERS.includes(third.toLowerCase())) {
      spot.corner = third.toLowerCase();
    } else {
      spot.x = toInt(third);
      spot.y = toInt(y);
    }
    return spot;
  }).filter((spot) => spot.name);

  const areas = [...$("sentinelAreas").querySelectorAll(".row")]
    .map((item) => [...item.querySelectorAll("input")].map((input) => toInt(input.value)))
    .filter((area) => area.every((value) => value !== null));

  const payload = {
    enabled: boolValue("sentinelEnabled"),
    start_mode: $("sentinelStartMode").value,
    size: toInt($("sentinelSize").value) ?? 120,
    wander_speed: $("sentinelSpeed").value,
    restlessness: $("sentinelRestlessness").value,
    monitors,
    eye_follows_cursor: boolValue("sentinelEyeFollows"),
    hologram: boolValue("sentinelHologram"),
    saved_spots: spots,
    default_stay_spot: $("sentinelDefaultSpot").value,
    fullscreen_behavior: $("sentinelFsBehavior").value,
    fullscreen_monitor: fsMonitorText === "" || fsMonitorText === "auto" ? "auto" : (toInt(fsMonitorText) ?? "auto"),
    fullscreen_corner: $("sentinelFsCorner").value,
    avoid_areas: areas,
    quiet_hours_enabled: boolValue("sentinelQuietHours"),
    quiet_start: $("sentinelQuietStart").value || "22:00",
    quiet_end: $("sentinelQuietEnd").value || "07:00",
  };
  if (!sentinelSpotsEdited) {
    delete payload.saved_spots;
  }
  return payload;
};

const sendSentinelTest = async (important) => {
  const result = await api("/api/sentinel/test-signal", {
    method: "POST",
    body: JSON.stringify({ important }),
  });
  if (result.ok) {
    setStatus(important ? "Test signal sent" : "Ordinary test sent");
  } else {
    setStatus("The Sentinel isn't running.", true);
  }
};

const saveDevice = async (payload) => {
  setStatus("Saving");
  const result = await api("/api/device", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  state.device = result.device;
  if (payload.sentinel && result.device.sentinel) {
    state.sentinel = result.device.sentinel;
  }
  render();
  setStatus("Saved");
};

const setActiveMode = async (mode) => {
  const current = state.device?.assistant_modes || {};
  await saveDevice({
    assistant_modes: {
      ...current,
      active: mode,
    },
  });
};

const savePermissions = async () => {
  setStatus("Saving");
  const result = await api("/api/permissions", {
    method: "POST",
    body: JSON.stringify(readPermissions()),
  });
  state.permissions = result.permissions;
  renderActions();
  setStatus("Saved");
};

const escapeHtml = (text) => String(text).replace(/[&<>"']/g, (char) => ({
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
}[char]));

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => showTab(tab.dataset.tab));
  });

  $("refreshButton").addEventListener("click", () => loadState().catch((error) => setStatus(error.message, true)));
  $("refreshDashboard").addEventListener("click", () => loadState().catch((error) => setStatus(error.message, true)));
  $("refreshStatus").addEventListener("click", () => loadState().catch((error) => setStatus(error.message, true)));
  $("liveRefresh").addEventListener("click", () => loadState().catch((error) => setStatus(error.message, true)));
  $("liveConversation").addEventListener("click", () => setActiveMode("conversation").catch((error) => setStatus(error.message, true)));
  $("liveCommand").addEventListener("click", () => setActiveMode("command").catch((error) => setStatus(error.message, true)));
  $("liveAssist").addEventListener("click", () => setActiveMode("assist").catch((error) => setStatus(error.message, true)));

  $("saveModes").addEventListener("click", () => {
    saveDevice({
      assistant_modes: readModes(),
    }).catch((error) => setStatus(error.message, true));
  });

  $("saveVoice").addEventListener("click", () => {
    saveDevice({
      voice: {
        wake_word: $("wakeWord").value,
        wake_threshold: numberValue("wakeThreshold"),
        silence_seconds: numberValue("silenceSeconds"),
        start_timeout_seconds: numberValue("startTimeout"),
        command_seconds: numberValue("commandSeconds"),
        pre_roll_seconds: numberValue("preRoll"),
        min_speech_rms_threshold: Number.parseInt($("minSpeechRms").value, 10),
        audible_cues: boolValue("audibleCues"),
      },
    }).catch((error) => setStatus(error.message, true));
  });

  // These switches work at once, with no Save button. A failed one goes back to how it was.
  const switchFailed = (error) => {
    renderVoiceId(state.device || {}, state.voice_id || {});
    setStatus(error.message, true);
  };
  $("interruptEnabled").addEventListener("change", () => {
    saveVoiceSwitch({ interrupt: { enabled: boolValue("interruptEnabled") } }).catch(switchFailed);
  });
  $("voiceIdEnabled").addEventListener("change", () => {
    saveVoiceSwitch({ voice_id: { enabled: boolValue("voiceIdEnabled") } }).catch(switchFailed);
  });
  $("guestMode").addEventListener("change", () => {
    changeVoiceId(boolValue("guestMode") ? "guest_on" : "guest_off").catch(switchFailed);
  });
  $("forgetVoice").addEventListener("click", () => {
    if (window.confirm("Forget your voice? Jarvis will answer anyone until you teach him again.")) {
      changeVoiceId("forget").catch(switchFailed);
    }
  });

  $("saveTts").addEventListener("click", () => {
    saveDevice({
      tts: {
        enabled: boolValue("ttsEnabled"),
        provider: $("ttsProvider").value,
        fallback_provider: $("ttsFallback").value,
        local: {
          rate: Number.parseInt($("localRate").value, 10),
        },
        elevenlabs: {
          active_voice: $("elevenActiveVoice").value,
          voice_id: $("elevenVoiceId").value,
          profiles: readVoiceProfiles(),
          model_id: $("elevenModel").value,
          stability: numberValue("elevenStability"),
          similarity_boost: numberValue("elevenSimilarity"),
        },
      },
    }).catch((error) => setStatus(error.message, true));
  });

  $("saveTargets").addEventListener("click", () => {
    saveDevice({
      apps: readMap("appsList"),
      websites: readMap("sitesList"),
      allowed_folders: readFolders(),
    }).catch((error) => setStatus(error.message, true));
  });

  $("saveVoices").addEventListener("click", () => {
    saveDevice({
      tts: {
        provider: $("ttsProvider").value,
        enabled: boolValue("ttsEnabled"),
        elevenlabs: {
          active_voice: $("elevenActiveVoice").value,
          voice_id: $("elevenVoiceId").value,
          profiles: readVoiceProfiles(),
          model_id: $("elevenModel").value,
          stability: numberValue("elevenStability"),
          similarity_boost: numberValue("elevenSimilarity"),
        },
      },
    }).catch((error) => setStatus(error.message, true));
  });

  $("saveSafety").addEventListener("click", () => {
    savePermissions().catch((error) => setStatus(error.message, true));
  });

  $("addApp").addEventListener("click", () => $("appsList").append(row([
    { value: "", placeholder: "Name" },
    { value: "", placeholder: "Path or URL" },
  ])));
  $("addSite").addEventListener("click", () => $("sitesList").append(row([
    { value: "", placeholder: "Name" },
    { value: "", placeholder: "URL" },
  ])));
  $("addFolder").addEventListener("click", () => $("foldersList").append(row([
    { value: "", placeholder: "Folder path" },
  ])));
  $("addVoiceProfile").addEventListener("click", () => $("voiceProfilesList").append(voiceProfileRow()));
  document.querySelectorAll('input[name="sentinelLook"]').forEach((input) => {
    input.addEventListener("change", () => saveSentinelLook(input.value));
  });
  $("saveSentinel").addEventListener("click", () => {
    saveDevice({ sentinel: readSentinel() }).catch((error) => setStatus(error.message, true));
  });
  $("addSentinelSpot").addEventListener("click", () => {
    sentinelSpotsEdited = true;
    $("sentinelSpots").append(sentinelSpotRow());
  });
  $("sentinelSpots").addEventListener("input", () => { sentinelSpotsEdited = true; });
  $("sentinelSpots").addEventListener("click", (event) => {
    if (event.target.closest(".remove")) sentinelSpotsEdited = true;
  });
  $("addSentinelArea").addEventListener("click", () => $("sentinelAreas").append(sentinelAreaRow()));
  $("sentinelTestImportant").addEventListener("click", () => sendSentinelTest(true).catch((error) => setStatus(error.message, true)));
  $("sentinelTestOrdinary").addEventListener("click", () => sendSentinelTest(false).catch((error) => setStatus(error.message, true)));

  loadState().catch((error) => setStatus(error.message, true));
});
