/* Support operator dashboard — plain JS, real FastAPI endpoints only. */
(() => {
  'use strict';

  const API_BASE = '/api/v1';
  const KEY_STORAGE = 'support-dashboard:api-key';
  const REMEMBER_STORAGE = 'support-dashboard:remember';
  const THEME_STORAGE = 'support-dashboard:theme';
  const PANEL_KEYS = [
    'prefix', 'automod', 'tickets', 'welcome', 'autoreact',
    'antinuke', 'leveling', 'verification', 'logging', 'admin'
  ];

  let apiKey = '';
  let authed = false;
  let currentGuildId = '';
  let statusPollBusy = false;
  let toastTimer = null;

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  class ApiError extends Error {
    constructor(status, message, detail = null) {
      super(message);
      this.name = 'ApiError';
      this.status = status;
      this.detail = detail;
    }
  }

  // --- tiny storage helpers (private mode can throw) -----------------------
  function storageGet(store, key) {
    try { return store.getItem(key); } catch (_) { return null; }
  }
  function storageSet(store, key, value) {
    try { store.setItem(key, value); } catch (_) { /* no-op */ }
  }
  function storageRemove(store, key) {
    try { store.removeItem(key); } catch (_) { /* no-op */ }
  }

  function readStoredKey() {
    const remember = storageGet(localStorage, REMEMBER_STORAGE) === '1';
    const store = remember ? localStorage : sessionStorage;
    return { key: storageGet(store, KEY_STORAGE) || '', remember };
  }
  function saveKey(key, remember) {
    clearStoredKey();
    storageSet(remember ? localStorage : sessionStorage, KEY_STORAGE, key);
    storageSet(localStorage, REMEMBER_STORAGE, remember ? '1' : '0');
  }
  function clearStoredKey() {
    storageRemove(localStorage, KEY_STORAGE);
    storageRemove(sessionStorage, KEY_STORAGE);
    storageRemove(localStorage, REMEMBER_STORAGE);
  }

  // --- API plumbing --------------------------------------------------------
  function readableDetail(detail) {
    if (detail == null || detail === '') return '';
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      return detail.map(item => {
        if (item && typeof item === 'object') {
          const loc = Array.isArray(item.loc) ? item.loc.join('.') : '';
          return `${loc ? loc + ': ' : ''}${item.msg || JSON.stringify(item)}`;
        }
        return String(item);
      }).join('; ');
    }
    if (typeof detail === 'object') {
      if (typeof detail.message === 'string') return detail.message;
      if (typeof detail.error === 'string') return detail.error;
      return JSON.stringify(detail);
    }
    return String(detail);
  }

  function formatError(status, detail) {
    const extra = readableDetail(detail);
    const join = (base) => extra ? `${base} ${extra}` : base;
    switch (status) {
      case 401: return join('401 — Invalid or missing API key.');
      case 403: return join('403 — Access denied for this key/operator.');
      case 404: return join('404 — Resource not found (guild may be offline).');
      case 422: return join('422 — Some form values were rejected. Check IDs and JSON shapes.');
      case 500: return join('500 — Server error; check service logs. No change may have been saved.');
      case 503: return join('503 — Discord bot/service is not ready yet.');
      case 0: return extra || 'Cannot reach the API.';
      default: return join(`${status || 'Network'} — Request failed.`);
    }
  }

  function handleUnauthorized() {
    apiKey = '';
    authed = false;
    clearStoredKey();
    setAuthUI();
    setManagementEnabled();
  }

  async function request(path, { method = 'GET', body = null, auth = false } = {}) {
    const headers = { Accept: 'application/json' };
    if (auth) {
      if (!apiKey) throw new ApiError(401, '401 — Sign in with the operator API key first.');
      headers.Authorization = `Bearer ${apiKey}`;
    }
    if (body !== null && body !== undefined) headers['Content-Type'] = 'application/json';

    let response;
    try {
      response = await fetch(path, {
        method,
        headers,
        body: body === null || body === undefined ? undefined : JSON.stringify(body),
        cache: 'no-store'
      });
    } catch (err) {
      throw new ApiError(0, `Cannot reach the API: ${err && err.message ? err.message : err}`);
    }

    let data = null;
    try { data = await response.json(); } catch (_) { /* non-JSON body */ }

    if (!response.ok) {
      const message = formatError(response.status, data && data.detail);
      if (response.status === 401 && auth) handleUnauthorized();
      throw new ApiError(response.status, message, data && data.detail);
    }
    return data;
  }

  // --- UI helpers ----------------------------------------------------------
  function toast(message, kind = '') {
    const el = $('#toast');
    el.textContent = message;
    el.className = `toast ${kind}`.trim();
    el.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 4200);
  }

  function setBadge(selector, kind, text) {
    const el = $(selector);
    if (!el) return;
    el.className = `badge ${kind}`;
    el.textContent = text;
  }

  function setState(key, kind, text) {
    const badge = $(`[data-state-for="${key}"]`);
    const msg = $(`[data-msg="${key}"]`);
    const labels = { loading: 'Loading', ok: 'Saved', warn: 'Empty', error: 'Error', idle: 'Idle' };
    const classes = { loading: 'warn', ok: 'ok', warn: 'warn', error: 'bad', idle: 'muted-badge' };
    if (badge) {
      badge.className = `badge ${classes[kind] || 'muted-badge'}`;
      badge.textContent = labels[kind] || 'Idle';
    }
    if (msg) {
      const msgClass = kind === 'error' ? 'error' : kind === 'ok' ? 'ok' : kind === 'loading' ? 'loading' : '';
      msg.className = `msg ${msgClass}`.trim();
      msg.textContent = text || '';
    }
  }

  function setAuthMsg(text, kind = '') {
    const el = $('#auth-msg');
    el.className = `msg ${kind}`.trim();
    el.textContent = text || '';
  }

  function setStatusMsg(text, kind = '') {
    const el = $('#status-msg');
    el.className = `msg ${kind}`.trim();
    el.textContent = text || '';
  }

  function setAuthUI() {
    const pill = $('#auth-pill');
    pill.className = `pill ${authed ? 'ok' : 'warn'}`;
    pill.textContent = authed ? 'Unlocked' : 'Locked';
    $('#auth').hidden = authed;
    $('#logout-btn').hidden = !authed;
    $('#top-subtitle').textContent = authed
      ? 'Operator access active. Select a guild to load its real configuration.'
      : 'Public status is live. Sign in with the operator API key to manage guild settings.';
    setManagementEnabled();
  }

  function setManagementEnabled() {
    const canEdit = authed && !!currentGuildId;
    $$('#guild-panels input, #guild-panels select, #guild-panels textarea, #guild-panels button')
      .forEach(el => { el.disabled = !canEdit; });
    $$('#admin-form input, #admin-form button').forEach(el => { el.disabled = !authed; });
    $('#guild-select').disabled = !authed;
    $('#refresh-guilds').disabled = !authed;
  }

  function resetPanelStates(message = 'Locked — sign in to load settings.') {
    PANEL_KEYS.forEach(key => setState(key, 'idle', message));
  }

  // --- value helpers -------------------------------------------------------
  function strOrNull(value) {
    const s = String(value === null || value === undefined ? '' : value).trim();
    return s || null;
  }
  function numOrNull(value) {
    const s = String(value === null || value === undefined ? '' : value).trim();
    if (!s) return null;
    const n = Number(s);
    return Number.isFinite(n) ? n : null;
  }
  function csvNumbers(value, label) {
    const parts = String(value || '').split(',').map(s => s.trim()).filter(Boolean);
    const bad = parts.filter(p => !/^\d+$/.test(p));
    if (bad.length) throw new Error(`${label} must contain numeric IDs (invalid: ${bad.join(', ')}).`);
    return parts.map(Number);
  }
  function csvStrings(value) {
    return String(value || '').split(',').map(s => s.trim()).filter(Boolean);
  }
  function idsToCsv(values) {
    return Array.isArray(values) ? values.join(', ') : '';
  }
  function parseJson(value, label, fallback) {
    const raw = String(value || '').trim();
    if (!raw) return fallback;
    try { return JSON.parse(raw); } catch (err) {
      throw new Error(`${label} is not valid JSON: ${err.message}`);
    }
  }
  function requireObject(value, label) {
    if (value === null || typeof value !== 'object' || Array.isArray(value)) {
      throw new Error(`${label} must be a JSON object.`);
    }
    return value;
  }
  function requireArray(value, label) {
    if (!Array.isArray(value)) throw new Error(`${label} must be a JSON array.`);
    return value;
  }
  function normalizeHex(value, label) {
    const raw = String(value || '').trim();
    if (!raw) return null;
    if (!/^#?[0-9a-fA-F]{6}$/.test(raw)) throw new Error(`${label} must be a 6-digit hex colour.`);
    return `#${raw.replace('#', '').toLowerCase()}`;
  }
  function hexToInt(value, label) {
    const hex = normalizeHex(value, label);
    return hex === null ? null : parseInt(hex.slice(1), 16);
  }
  function intToHex(value) {
    if (value === null || value === undefined) return '';
    const n = Number(value);
    if (!Number.isFinite(n)) return '';
    return `#${(n & 0xffffff).toString(16).padStart(6, '0')}`;
  }
  function setSelectValue(select, value, fallback = '') {
    const raw = value === null || value === undefined ? '' : String(value);
    if (raw && !Array.from(select.options).some(o => o.value === raw)) {
      const option = document.createElement('option');
      option.value = raw;
      option.textContent = `${raw} (current)`;
      select.appendChild(option);
    }
    select.value = raw || fallback;
  }
  function requireGuild() {
    if (!authed) { toast('Sign in with the operator API key first.', 'error'); return null; }
    if (!currentGuildId) { toast('Select a guild first.', 'error'); return null; }
    return currentGuildId;
  }

  // --- public status -------------------------------------------------------
  function renderStatusJson(data) {
    $('#status-json').textContent = JSON.stringify(data, null, 2);
  }

  function renderPublicStatus(data, fetchMs = null) {
    const web = data && data.web ? data.web.status : 'unknown';
    setBadge('#overview-web', web === 'online' ? 'ok' : 'bad', String(web || 'unknown').toUpperCase());

    const discord = data && data.discord ? data.discord : {};
    const dstate = discord.status || 'offline';
    setBadge('#overview-discord',
      dstate === 'online' ? 'ok' : dstate === 'starting' ? 'warn' : 'bad',
      String(dstate).toUpperCase());
    $('#overview-phase').textContent = discord.phase ? `phase: ${discord.phase}` : 'phase: —';

    $('#overview-guilds').textContent = data && data.guilds != null ? data.guilds : '—';
    $('#overview-users').textContent = data && data.users != null ? data.users : '—';

    const rest = data && data.rest ? data.rest : {};
    const retry = rest.cooldown_remaining_s > 0
      ? rest.cooldown_remaining_s
      : (discord.next_retry_in_s != null ? discord.next_retry_in_s : null);
    if (dstate === 'online') {
      $('#overview-next').textContent = `REST ${rest.state || 'CONNECTED'} · login probe idle (gateway connected)`;
    } else if (retry != null) {
      $('#overview-next').textContent = `Next login probe in ~${Math.round(Number(retry))}s · REST ${rest.state || 'unknown'}`;
    } else {
      $('#overview-next').textContent = `REST ${rest.state || 'unknown'} · no probe scheduled`;
    }
    $('#overview-error').textContent = `last error: ${discord.last_error || 'none'}`;

    const db = data && data.database ? data.database : {};
    const dbState = db.status || 'unknown';
    setBadge('#overview-db',
      dbState === 'healthy' ? 'ok' : dbState === 'degraded' ? 'bad' : 'warn',
      String(dbState).toUpperCase());
    $('#overview-db-detail').textContent = db.status
      ? `${db.databases || 0} dbs · corrupt ${db.corrupt || 0} · repaired ${db.repaired || 0}`
      : 'no database report';

    const backup = db.backup || {};
    const backupState = backup.last_status || (backup.enabled ? 'enabled' : 'unknown');
    const backupKind = /success|ok|complete/i.test(String(backupState)) ? 'ok'
      : /fail|error/i.test(String(backupState)) ? 'bad' : 'warn';
    setBadge('#overview-backup', backupKind, String(backupState).toUpperCase());
    const backupBits = [];
    if (backup.last_backup) backupBits.push(`last: ${backup.last_backup}`);
    if (backup.op_in_progress) backupBits.push(backup.op_in_progress);
    if (!backupBits.length) backupBits.push('status only · no restore control');
    $('#overview-backup-detail').textContent = backupBits.join(' · ');

    const lv = data && data.lavalink ? data.lavalink : {};
    const lvState = lv.status || 'unknown';
    setBadge('#overview-lavalink',
      lvState === 'connected' ? 'ok' : lvState === 'disconnected' ? 'warn' : 'bad',
      String(lvState).toUpperCase());
    $('#overview-lavalink-detail').textContent = lv.nodes != null
      ? `${lv.connected || 0}/${lv.nodes} nodes connected`
      : 'no node report';

    if (fetchMs !== null) {
      $('#overview-updated').textContent =
        `status updated ${discord.updated || '?'} · fetched in ${fetchMs} ms`;
    }
    renderStatusJson(data);
  }

  async function refreshPublicStatus() {
    if (statusPollBusy) return;
    statusPollBusy = true;
    try {
      const started = performance.now();
      const data = await request('/api/status');
      renderPublicStatus(data, Math.round(performance.now() - started));
      setStatusMsg(`Loaded /api/status at ${new Date().toLocaleTimeString()}.`, 'ok');
    } catch (err) {
      setBadge('#overview-web', 'bad', 'ERROR');
      $('#overview-error').textContent = `status fetch failed: ${err.message}`;
      $('#status-json').textContent = `Status fetch failed: ${err.message}`;
      setStatusMsg(err.message, 'error');
    } finally {
      statusPollBusy = false;
    }
  }

  async function refreshProtectedOverview() {
    if (!authed) {
      $('#overview-latency').textContent = '—';
      $('#overview-latency-note').textContent = 'Sign in for /api/v1/bot/status';
      return;
    }
    try {
      const status = await request(`${API_BASE}/bot/status`, { auth: true });
      const latency = Number(status.latency);
      $('#overview-latency').textContent = Number.isFinite(latency) ? `${latency.toFixed(1)} ms` : '—';
      $('#overview-latency-note').textContent =
        `shards: ${status.shards == null ? '—' : status.shards} · /api/v1/bot/status`;
    } catch (err) {
      $('#overview-latency').textContent = '—';
      $('#overview-latency-note').textContent = `Unavailable: ${err.message}`;
    }
  }

  // --- guild selector ------------------------------------------------------
  function setGuildsEmpty(text) {
    currentGuildId = '';
    const select = $('#guild-select');
    select.innerHTML = '';
    const option = document.createElement('option');
    option.value = '';
    option.textContent = 'No guild loaded';
    select.appendChild(option);
    $('#guild-empty').hidden = false;
    $('#guild-empty').textContent = text;
    resetPanelStates(text);
    setManagementEnabled();
  }

  async function refreshGuilds() {
    if (!authed) { setGuildsEmpty('Sign in to load guilds from GET /api/v1/guilds/.'); return; }
    const btn = $('#refresh-guilds');
    btn.disabled = true;
    btn.textContent = 'Loading…';
    try {
      const guilds = await request(`${API_BASE}/guilds/`, { auth: true });
      if (!Array.isArray(guilds) || !guilds.length) {
        setGuildsEmpty('No guilds returned. The bot may still be connecting or not invited to any server.');
        return;
      }
      const previous = currentGuildId;
      const select = $('#guild-select');
      select.innerHTML = '';
      guilds.forEach(guild => {
        const option = document.createElement('option');
        option.value = guild.id;
        option.textContent = `${guild.name || guild.id} (${guild.member_count ?? '?'} members)`;
        select.appendChild(option);
      });
      currentGuildId = guilds.some(g => g.id === previous) ? previous : guilds[0].id;
      select.value = currentGuildId;
      $('#guild-empty').hidden = true;
      setManagementEnabled();
      await loadAllGuildPanels();
    } catch (err) {
      setGuildsEmpty(`Could not load guilds: ${err.message}`);
      toast(err.message, 'error');
    } finally {
      btn.disabled = false;
      btn.textContent = 'Reload guilds';
      setManagementEnabled();
    }
  }

  // --- panel loaders -------------------------------------------------------
  async function loadPanel(key, loader) {
    if (!currentGuildId) return;
    setState(key, 'loading', 'Loading from the API…');
    try {
      const result = await loader() || {};
      setState(key, result.empty ? 'warn' : 'ok', result.message || 'Loaded.');
    } catch (err) {
      setState(key, 'error', err.message);
    }
  }

  async function loadAllGuildPanels() {
    if (!authed || !currentGuildId) return;
    const id = currentGuildId;
    const loaders = [
      ['prefix', loadPrefix], ['automod', loadAutomod], ['tickets', loadTickets],
      ['welcome', loadWelcome], ['autoreact', loadAutoreact], ['antinuke', loadAntinuke],
      ['leveling', loadLeveling], ['verification', loadVerification], ['logging', loadLogging]
    ];
    await Promise.all(loaders.map(([key, loader]) => loadPanel(key, () => {
      if (currentGuildId !== id) throw new Error('Guild changed while loading.');
      return loader(id);
    })));
  }

  async function loadPrefix(id) {
    const data = await request(`${API_BASE}/guilds/${id}/prefix`, { auth: true });
    $('#prefix-input').value = data.prefix || '';
    return data.prefix
      ? { message: `Prefix loaded: ${data.prefix}` }
      : { empty: true, message: 'No custom prefix stored; backend default is >.' };
  }

  async function loadAutomod(id) {
    const data = await request(`${API_BASE}/guilds/${id}/automod`, { auth: true });
    $('#automod-enabled').checked = !!data.enabled;
    $('#automod-punishments').value = JSON.stringify(data.punishments || {}, null, 2);
    $('#automod-roles').value = idsToCsv(data.ignored_roles);
    $('#automod-channels').value = idsToCsv(data.ignored_channels);
    $('#automod-log').value = data.logging_channel == null ? '' : data.logging_channel;
    const rules = Object.keys(data.punishments || {}).length;
    return rules || data.enabled
      ? { message: `Automod loaded · ${rules} punishment rule(s).` }
      : { empty: true, message: 'Automod is disabled and has no punishment rules.' };
  }

  async function loadTickets(id) {
    const data = await request(`${API_BASE}/guilds/${id}/tickets`, { auth: true });
    $('#tickets-panel-channel').value = data.panel_channel == null ? '' : data.panel_channel;
    $('#tickets-log-channel').value = data.logging_channel == null ? '' : data.logging_channel;
    $('#tickets-closed-category').value = data.closed_category == null ? '' : data.closed_category;
    setSelectValue($('#tickets-panel-type'), data.panel_type, 'button');
    $('#tickets-title-input').value = (data.embed && data.embed.title) || '';
    $('#tickets-description').value = (data.embed && data.embed.description) || '';
    $('#tickets-color').value = data.embed && data.embed.color != null ? intToHex(data.embed.color) : '';
    $('#tickets-image').value = (data.embed && data.embed.image_url) || '';
    $('#tickets-thumbnail').value = (data.embed && data.embed.thumbnail_url) || '';
    $('#tickets-staff-roles').value = idsToCsv(data.staff_roles);
    $('#tickets-categories').value = JSON.stringify(data.categories || [], null, 2);
    return data.panel_channel || (data.categories || []).length
      ? { message: `Ticket config loaded · ${data.open_ticket_count || 0} open ticket(s).` }
      : { empty: true, message: 'No ticket panel configured yet; defaults are shown.' };
  }

  async function loadWelcome(id) {
    const data = await request(`${API_BASE}/guilds/${id}/welcome`, { auth: true });
    setSelectValue($('#welcome-type'), data.welcome_type, 'simple');
    $('#welcome-message').value = data.welcome_message || '';
    $('#welcome-channel').value = data.channel_id == null ? '' : data.channel_id;
    $('#welcome-delete').value = data.auto_delete_duration == null ? '' : data.auto_delete_duration;
    $('#welcome-embed').value = data.embed_data ? JSON.stringify(data.embed_data, null, 2) : '';
    return data.welcome_type || data.welcome_message
      ? { message: 'Welcome config loaded.' }
      : { empty: true, message: 'No welcome config stored yet; defaults are shown.' };
  }

  async function loadAutoreact(id) {
    const data = await request(`${API_BASE}/guilds/${id}/autoreact`, { auth: true });
    const triggers = data.triggers || [];
    $('#autoreact-triggers').value = JSON.stringify(triggers, null, 2);
    return triggers.length
      ? { message: `Auto-react loaded · ${triggers.length} trigger(s).` }
      : { empty: true, message: 'No auto-react triggers configured.' };
  }

  async function loadAntinuke(id) {
    const data = await request(`${API_BASE}/guilds/${id}/antinuke`, { auth: true });
    $('#antinuke-enabled').checked = !!data.status;
    $('#antinuke-whitelist').textContent = (data.whitelisted_users || []).join(', ') || 'none';
    return data.status || (data.whitelisted_users || []).length
      ? { message: `Antinuke loaded · ${(data.whitelisted_users || []).length} whitelisted user(s).` }
      : { empty: true, message: 'Antinuke is disabled with no whitelist.' };
  }

  async function loadLeveling(id) {
    const data = await request(`${API_BASE}/guilds/${id}/leveling`, { auth: true });
    $('#leveling-enabled').checked = !!data.enabled;
    $('#leveling-xp').value = data.xp_per_message == null ? '' : data.xp_per_message;
    $('#leveling-cooldown').value = data.cooldown == null ? '' : data.cooldown;
    $('#leveling-channel').value = data.level_up_channel == null ? '' : data.level_up_channel;
    $('#leveling-color').value = data.embed_style && data.embed_style.color ? data.embed_style.color : '';
    return data.enabled
      ? { message: 'Leveling config loaded.' }
      : { empty: true, message: 'Leveling is disabled; defaults are shown.' };
  }

  async function loadVerification(id) {
    const data = await request(`${API_BASE}/guilds/${id}/verification`, { auth: true });
    $('#verification-enabled').checked = data.enabled !== false;
    setSelectValue($('#verification-method'), data.verification_method, 'both');
    $('#verification-channel').value = data.verification_channel_id == null ? '' : data.verification_channel_id;
    $('#verification-role').value = data.verified_role_id == null ? '' : data.verified_role_id;
    $('#verification-log').value = data.log_channel_id == null ? '' : data.log_channel_id;
    return data.verification_channel_id
      ? { message: 'Verification config loaded.' }
      : { empty: true, message: 'No verification channel configured; defaults are shown.' };
  }

  async function loadLogging(id) {
    const data = await request(`${API_BASE}/guilds/${id}/logging`, { auth: true });
    $('#logging-enabled').value = JSON.stringify(data.log_enabled || {}, null, 2);
    $('#logging-channels').value = JSON.stringify(data.log_channels || {}, null, 2);
    const ignored = [
      `channels: ${idsToCsv(data.ignore_channels) || 'none'}`,
      `roles: ${idsToCsv(data.ignore_roles) || 'none'}`,
      `users: ${idsToCsv(data.ignore_users) || 'none'}`
    ].join(' · ');
    $('#logging-ignored').textContent = ignored;
    const events = Object.keys(data.log_enabled || {}).length;
    return events
      ? { message: `Logging loaded · ${events} event setting(s).` }
      : { empty: true, message: 'No logging events enabled yet.' };
  }

  async function loadAdminConfig() {
    if (!authed) return;
    setState('admin', 'loading', 'Loading from /api/v1/admin/config…');
    try {
      const data = await request(`${API_BASE}/admin/config`, { auth: true });
      $('#admin-maintenance').checked = !!data.maintenance_mode;
      $('#admin-notification').value = data.global_notification || '';
      $('#admin-ids').value = idsToCsv(data.admin_ids);
      setState('admin', 'ok', `Admin config loaded · ${(data.admin_ids || []).length} admin ID(s) (display only).`);
    } catch (err) {
      setState('admin', 'error', err.message);
    }
  }

  // --- save plumbing -------------------------------------------------------
  async function runSave(key, form, action, successMessage) {
    setState(key, 'loading', 'Saving to the API…');
    const buttons = $$('button', form);
    buttons.forEach(button => { button.disabled = true; });
    try {
      await action();
      setState(key, 'ok', successMessage);
      toast(successMessage, 'ok');
      return true;
    } catch (err) {
      setState(key, 'error', err.message);
      toast(err.message, 'error');
      return false;
    } finally {
      buttons.forEach(button => { button.disabled = false; });
      setManagementEnabled();
    }
  }

  function bindForms() {
    $('#login-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const key = $('#api-key').value.trim();
      if (!key) { setAuthMsg('Enter the dashboard API key.', 'error'); return; }
      const remember = $('#remember-key').checked;
      saveKey(key, remember);
      apiKey = key;
      setAuthMsg('Checking the key against GET /api/v1/bot/info…', 'loading');
      try {
        await request(`${API_BASE}/bot/info`, { auth: true });
        authed = true;
        setAuthUI();
        setAuthMsg('Key accepted.', 'ok');
        toast('Operator access unlocked.', 'ok');
        await afterAuth();
      } catch (err) {
        apiKey = '';
        authed = false;
        clearStoredKey();
        setAuthMsg(err.message, 'error');
        setAuthUI();
      }
    });

    $('#clear-key').addEventListener('click', () => {
      clearStoredKey();
      apiKey = '';
      authed = false;
      currentGuildId = '';
      $('#api-key').value = '';
      setAuthMsg('Saved key cleared.', 'ok');
      setAuthUI();
      setGuildsEmpty('Sign in to load guilds from GET /api/v1/guilds/.');
      $('#overview-latency').textContent = '—';
      $('#overview-latency-note').textContent = 'Sign in for /api/v1/bot/status';
      toast('Saved key cleared from this browser.', 'ok');
    });

    $('#logout-btn').addEventListener('click', () => {
      apiKey = '';
      authed = false;
      currentGuildId = '';
      $('#api-key').value = '';
      setAuthUI();
      setGuildsEmpty('Signed out. Sign in to load guilds.');
      $('#overview-latency').textContent = '—';
      $('#overview-latency-note').textContent = 'Sign in for /api/v1/bot/status';
      setState('admin', 'idle', 'Signed out.');
      setAuthMsg('Signed out. The key is no longer in memory.', 'ok');
      toast('Signed out.', 'ok');
    });

    $('#guild-select').addEventListener('change', (event) => {
      currentGuildId = event.target.value;
      if (currentGuildId) {
        $('#guild-empty').hidden = true;
        setManagementEnabled();
        loadAllGuildPanels();
      }
    });

    $('#refresh-guilds').addEventListener('click', refreshGuilds);
    $('#refresh-status').addEventListener('click', refreshPublicStatus);
    $('#status-refresh').addEventListener('click', refreshPublicStatus);

    $('#status-netcheck').addEventListener('click', async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      setStatusMsg('Running outbound diagnosis (cached 5 minutes)…', 'loading');
      try {
        const data = await request('/api/status?netcheck=1', { auth: true });
        renderPublicStatus(data);
        setStatusMsg('Netcheck complete — see the raw payload below.', 'ok');
      } catch (err) {
        setStatusMsg(err.message, 'error');
      } finally {
        button.disabled = false;
      }
    });

    $('#theme-toggle').addEventListener('click', () => {
      const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      applyTheme(next);
      storageSet(localStorage, THEME_STORAGE, next);
    });

    $('#prefix-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const id = requireGuild(); if (!id) return;
      const prefix = $('#prefix-input').value.trim();
      if (!prefix || prefix.length > 10) {
        setState('prefix', 'error', 'Prefix must be 1–10 characters.');
        return;
      }
      await runSave('prefix', event.currentTarget, async () => {
        await request(`${API_BASE}/guilds/${id}/prefix`, { method: 'POST', auth: true, body: { prefix } });
      }, `Prefix saved (${prefix}).`);
    });

    $('#automod-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const id = requireGuild(); if (!id) return;
      let body;
      try {
        body = {
          enabled: $('#automod-enabled').checked,
          punishments: requireObject(parseJson($('#automod-punishments').value, 'Punishments', {}), 'Punishments'),
          ignored_roles: csvNumbers($('#automod-roles').value, 'Ignored roles'),
          ignored_channels: csvNumbers($('#automod-channels').value, 'Ignored channels'),
          logging_channel: numOrNull($('#automod-log').value)
        };
      } catch (err) {
        setState('automod', 'error', err.message);
        return;
      }
      await runSave('automod', event.currentTarget, async () => {
        await request(`${API_BASE}/guilds/${id}/automod`, { method: 'PATCH', auth: true, body });
      }, 'Automod saved.');
    });

    $('#tickets-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const id = requireGuild(); if (!id) return;
      let body;
      try {
        body = {
          panel_channel: numOrNull($('#tickets-panel-channel').value),
          logging_channel: numOrNull($('#tickets-log-channel').value),
          closed_category: numOrNull($('#tickets-closed-category').value),
          panel_type: $('#tickets-panel-type').value,
          embed_title: strOrNull($('#tickets-title-input').value),
          embed_description: strOrNull($('#tickets-description').value),
          embed_color: hexToInt($('#tickets-color').value, 'Embed colour'),
          embed_image_url: strOrNull($('#tickets-image').value),
          embed_thumbnail_url: strOrNull($('#tickets-thumbnail').value),
          staff_roles: csvNumbers($('#tickets-staff-roles').value, 'Staff roles'),
          categories: requireArray(parseJson($('#tickets-categories').value, 'Categories', []), 'Categories')
        };
      } catch (err) {
        setState('tickets', 'error', err.message);
        return;
      }
      await runSave('tickets', event.currentTarget, async () => {
        await request(`${API_BASE}/guilds/${id}/tickets`, { method: 'PATCH', auth: true, body });
      }, 'Ticket config saved.');
    });

    $('#welcome-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const id = requireGuild(); if (!id) return;
      let body;
      try {
        body = {
          welcome_type: $('#welcome-type').value,
          welcome_message: strOrNull($('#welcome-message').value),
          channel_id: strOrNull($('#welcome-channel').value),
          auto_delete_duration: numOrNull($('#welcome-delete').value),
          embed_data: parseJson($('#welcome-embed').value, 'Embed data', null)
        };
      } catch (err) {
        setState('welcome', 'error', err.message);
        return;
      }
      await runSave('welcome', event.currentTarget, async () => {
        await request(`${API_BASE}/guilds/${id}/welcome`, { method: 'PATCH', auth: true, body });
      }, 'Welcome config saved.');
    });

    $('#welcome-delete-btn').addEventListener('click', async (event) => {
      const id = requireGuild(); if (!id) return;
      if (!window.confirm('Delete the welcome configuration for this guild? This calls DELETE on the API.')) return;
      const form = $('#welcome-form');
      await runSave('welcome', form, async () => {
        await request(`${API_BASE}/guilds/${id}/welcome`, { method: 'DELETE', auth: true });
      }, 'Welcome config deleted.');
      await loadPanel('welcome', () => loadWelcome(currentGuildId));
    });

    $('#autoreact-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const id = requireGuild(); if (!id) return;
      let triggers;
      try {
        triggers = requireArray(parseJson($('#autoreact-triggers').value, 'Triggers', []), 'Triggers');
      } catch (err) {
        setState('autoreact', 'error', err.message);
        return;
      }
      await runSave('autoreact', event.currentTarget, async () => {
        await request(`${API_BASE}/guilds/${id}/autoreact`, { method: 'PATCH', auth: true, body: { triggers } });
      }, `Auto-react saved (${triggers.length} trigger(s)).`);
    });

    $('#antinuke-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const id = requireGuild(); if (!id) return;
      const body = {
        status: $('#antinuke-enabled').checked,
        add_whitelist: strOrNull($('#antinuke-add').value),
        remove_whitelist: strOrNull($('#antinuke-remove').value)
      };
      const form = event.currentTarget;
      const saved = await runSave('antinuke', form, async () => {
        await request(`${API_BASE}/guilds/${id}/antinuke`, { method: 'PATCH', auth: true, body });
      }, 'Antinuke saved.');
      if (saved) {
        $('#antinuke-add').value = '';
        $('#antinuke-remove').value = '';
        await loadPanel('antinuke', () => loadAntinuke(currentGuildId));
      }
    });

    $('#leveling-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const id = requireGuild(); if (!id) return;
      let body;
      try {
        body = {
          enabled: $('#leveling-enabled').checked,
          xp_per_message: numOrNull($('#leveling-xp').value),
          cooldown: numOrNull($('#leveling-cooldown').value),
          level_up_channel: numOrNull($('#leveling-channel').value),
          embed_color: normalizeHex($('#leveling-color').value, 'Embed colour')
        };
      } catch (err) {
        setState('leveling', 'error', err.message);
        return;
      }
      await runSave('leveling', event.currentTarget, async () => {
        await request(`${API_BASE}/guilds/${id}/leveling`, { method: 'PATCH', auth: true, body });
      }, 'Leveling saved.');
    });

    $('#verification-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const id = requireGuild(); if (!id) return;
      const body = {
        verification_channel_id: strOrNull($('#verification-channel').value),
        verified_role_id: strOrNull($('#verification-role').value),
        log_channel_id: strOrNull($('#verification-log').value),
        verification_method: $('#verification-method').value,
        enabled: $('#verification-enabled').checked
      };
      await runSave('verification', event.currentTarget, async () => {
        await request(`${API_BASE}/guilds/${id}/verification`, { method: 'PATCH', auth: true, body });
      }, 'Verification saved.');
    });

    $('#logging-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const id = requireGuild(); if (!id) return;
      let body;
      try {
        body = {
          log_enabled: requireObject(parseJson($('#logging-enabled').value, 'Event toggles', {}), 'Event toggles'),
          log_channels: requireObject(parseJson($('#logging-channels').value, 'Log channels', {}), 'Log channels')
        };
      } catch (err) {
        setState('logging', 'error', err.message);
        return;
      }
      await runSave('logging', event.currentTarget, async () => {
        await request(`${API_BASE}/guilds/${id}/logging`, { method: 'PATCH', auth: true, body });
      }, 'Logging saved.');
    });

    $('#admin-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const body = {
        maintenance_mode: $('#admin-maintenance').checked,
        global_notification: strOrNull($('#admin-notification').value),
        admin_ids: csvStrings($('#admin-ids').value)
      };
      const form = event.currentTarget;
      const saved = await runSave('admin', form, async () => {
        await request(`${API_BASE}/admin/config`, { method: 'PATCH', auth: true, body });
      }, 'Admin config saved.');
      if (saved) {
        await loadAdminConfig();
      }
    });
  }

  // --- boot ----------------------------------------------------------------
  function applyTheme(theme) {
    const value = theme === 'light' ? 'light' : 'dark';
    document.documentElement.dataset.theme = value;
    const button = $('#theme-toggle');
    button.textContent = value === 'dark' ? 'Light mode' : 'Dark mode';
    button.setAttribute('aria-pressed', String(value === 'light'));
  }

  async function afterAuth() {
    await Promise.all([refreshProtectedOverview(), loadAdminConfig()]);
    await refreshGuilds();
  }

  async function validateSavedKey() {
    setAuthMsg('Checking the saved key against GET /api/v1/bot/info…', 'loading');
    try {
      await request(`${API_BASE}/bot/info`, { auth: true });
      authed = true;
      setAuthUI();
      setAuthMsg('Saved key accepted.', 'ok');
      await afterAuth();
    } catch (err) {
      apiKey = '';
      authed = false;
      clearStoredKey();
      $('#api-key').value = '';
      setAuthMsg(`Saved key was not accepted: ${err.message}`, 'error');
      setAuthUI();
    }
  }

  function boot() {
    const savedTheme = storageGet(localStorage, THEME_STORAGE);
    applyTheme(savedTheme || (window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'));
    bindForms();
    resetPanelStates();
    setAuthUI();
    refreshPublicStatus();
    setInterval(refreshPublicStatus, 5000);

    const stored = readStoredKey();
    if (stored.key) {
      apiKey = stored.key;
      $('#api-key').value = stored.key;
      $('#remember-key').checked = stored.remember;
      validateSavedKey();
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot, { once: true });
  } else {
    boot();
  }
})();
