<script lang="ts">
  import {
    KeyRound, LogOut, CheckCircle2, CircleAlert, ExternalLink, Eye, EyeOff, ShieldCheck, Sun, Moon,
    Keyboard, Info, RefreshCw,
  } from '@lucide/svelte';
  import { call, errText, openExternal } from '../bridge';
  import { app, onAuthChanged, toggleTheme, toast } from '../app.svelte';
  import type { Bootstrap } from '../types';
  import ModalShell from './ModalShell.svelte';
  import Avatar from './Avatar.svelte';

  let token = $state('');
  let showToken = $state(false);
  let busy = $state<string | null>(null);
  let error = $state<string | null>(null);

  const sourceLabel = $derived.by(() => {
    switch (app.tokenSource) {
      case 'environment': return 'HUBLITE_TOKEN environment variable';
      case 'keychain': return 'System keychain (saved by HubLite)';
      case 'gh': return 'GitHub CLI (gh auth login)';
      default: return 'No token found';
    }
  });

  async function saveToken() {
    if (busy || !token.trim()) return;
    busy = 'save';
    error = null;
    try {
      const data = await call<Bootstrap>('auth.set_token', { token: token.trim() });
      token = '';
      showToken = false;
      await onAuthChanged(data);
      toast(`Signed in as ${data.user?.login || 'GitHub user'}.`, 'success');
    } catch (err) {
      error = errText(err);
    } finally {
      busy = null;
    }
  }

  async function clearToken() {
    if (busy) return;
    busy = 'clear';
    error = null;
    try {
      const data = await call<Bootstrap>('auth.clear_token');
      await onAuthChanged(data);
      toast(data.hasToken ? `Removed saved token. Still using ${data.tokenSource === 'gh' ? 'GitHub CLI' : 'environment'} credentials.` : 'Signed out of HubLite.', 'success');
    } catch (err) {
      error = errText(err);
    } finally {
      busy = null;
    }
  }

  async function signInWithGh() {
    if (busy) return;
    busy = 'gh';
    error = null;
    try {
      const data = await call<Bootstrap>('auth.reload_token');
      await onAuthChanged(data);
      toast(data.user ? `Signed in as ${data.user.login}.` : 'Refreshed GitHub CLI credentials.', 'success');
    } catch (err) {
      error = errText(err);
    } finally {
      busy = null;
    }
  }
</script>

<ModalShell title="Settings" subtitle="Account, appearance, and shortcuts">
  <section class="settings-section">
    <h3 class="section-title">GitHub account</h3>
    {#if app.user}
      <div class="account-card">
        <Avatar user={app.user} size={38} />
        <div class="grow">
          <div class="semibold">{app.user.name || app.user.login}</div>
          <div class="muted small">@{app.user.login}</div>
        </div>
        {#if app.user.html_url}
          <button class="btn btn-sm" onclick={() => openExternal(app.user!.html_url!)}><ExternalLink size={13} /> Profile</button>
        {/if}
      </div>
      <div class="source-line small muted">
        <ShieldCheck size={14} class="icon-green" />
        <span>Token source: <strong>{sourceLabel}</strong>. Tokens stay in the Python host and are never exposed to this window.</span>
      </div>
    {:else if app.hasToken}
      <div class="error-box">
        <CircleAlert size={15} />
        <div class="grow">A token was found ({sourceLabel}) but GitHub didn't accept it. {app.authError || ''}</div>
      </div>
    {:else}
      <div class="notice-box">
        <Info size={15} />
        <div>Not signed in yet. If you already use <code>gh auth login</code>, HubLite picks that token up automatically on launch. Otherwise paste a token below.</div>
      </div>
    {/if}
  </section>

  <section class="settings-section">
    <h3 class="section-title">Personal access token</h3>
    <p class="muted small mb-8">
      Create a <strong>fine-grained</strong> or <strong>classic</strong> token with <code>repo</code> access (plus <code>read:org</code> if you want organization repositories).
      Classic tokens need <span class="code-inline">repo</span>, <span class="code-inline">read:org</span>, and <span class="code-inline">workflow</span>.
    </p>
    <div class="token-row">
      <div class="token-input-wrap">
        <KeyRound size={14} class="muted" />
        <input
          class="token-input"
          type={showToken ? 'text' : 'password'}
          placeholder="ghp_… or github_pat_…"
          bind:value={token}
          spellcheck="false"
          autocomplete="off"
          onkeydown={(e) => { if (e.key === 'Enter') saveToken(); }}
        />
        <button class="btn btn-ghost btn-sm btn-icon" onclick={() => (showToken = !showToken)} title={showToken ? 'Hide token' : 'Show token'} aria-label="Toggle token visibility">
          {#if showToken}<EyeOff size={14} />{:else}<Eye size={14} />{/if}
        </button>
      </div>
      <button class="btn btn-primary" onclick={saveToken} disabled={!!busy || !token.trim()}>
        {#if busy === 'save'}<span class="spinner" style="width:13px;height:13px;border-width:2px"></span>{:else}<CheckCircle2 size={14} />{/if} Save token
      </button>
    </div>
    {#if error}<div class="error-box form-error mt-8"><CircleAlert size={15} /><span>{error}</span></div>{/if}
    <div class="row wrap token-links">
      <button class="link-button small" onclick={() => openExternal('https://github.com/settings/tokens/new?scopes=repo,read:org,workflow&description=HubLite')}><ExternalLink size={12} /> Create classic token</button>
      <span class="faint">·</span>
      <button class="link-button small" onclick={() => openExternal('https://github.com/settings/personal-access-tokens/new')}><ExternalLink size={12} /> Create fine-grained token</button>
      <span class="spacer"></span>
      {#if app.tokenSource === 'gh'}
        <button class="btn btn-sm" onclick={signInWithGh}><RefreshCw size={12} /> Re-read gh auth</button>
      {/if}
      {#if app.tokenSource === 'keychain'}
        <button class="btn btn-sm btn-danger" onclick={clearToken} disabled={!!busy}>
          {#if busy === 'clear'}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<LogOut size={13} />{/if} Remove saved token
        </button>
      {/if}
    </div>
    {#if app.tokenSource === 'environment'}
      <div class="tiny faint mt-8">A keychain token saved here is overridden while <span class="code-inline">HUBLITE_TOKEN</span> is set in the environment.</div>
    {/if}
  </section>

  <section class="settings-section">
    <h3 class="section-title">Appearance</h3>
    <div class="row">
      <button class="btn" onclick={toggleTheme}>
        {#if app.theme === 'dark'}<Sun size={14} /> Dark theme — switch to light{:else}<Moon size={14} /> Light theme — switch to dark{/if}
      </button>
    </div>
  </section>

  <section class="settings-section">
    <h3 class="section-title"><Keyboard size={14} /> Keyboard shortcuts</h3>
    <div class="shortcut-grid">
      <span>Command palette</span><span><kbd class="kbd">Ctrl</kbd> <kbd class="kbd">K</kbd></span>
      <span>Go home</span><span><kbd class="kbd">Alt</kbd> <kbd class="kbd">H</kbd></span>
      <span>Refresh current view</span><span><kbd class="kbd">F5</kbd> or <kbd class="kbd">Ctrl</kbd> <kbd class="kbd">R</kbd></span>
      <span>Back / forward</span><span><kbd class="kbd">Alt</kbd> <kbd class="kbd">←</kbd> / <kbd class="kbd">→</kbd></span>
      <span>Open settings</span><span><kbd class="kbd">Ctrl</kbd> <kbd class="kbd">,</kbd></span>
      <span>Close dialog or shelf</span><span><kbd class="kbd">Esc</kbd></span>
      <span>Submit comment / commit</span><span><kbd class="kbd">Ctrl</kbd> <kbd class="kbd">Enter</kbd></span>
      <span>Switch repository tabs</span><span><kbd class="kbd">Alt</kbd> <kbd class="kbd">1</kbd> / <kbd class="kbd">2</kbd> / <kbd class="kbd">3</kbd></span>
    </div>
  </section>

  <div class="about-line tiny faint">
    HubLite {app.version} · A lightweight desktop client for GitHub and local git. Not affiliated with GitHub, Inc.
  </div>
</ModalShell>

<style>
  .settings-section { padding-bottom: 16px; margin-bottom: 16px; border-bottom: 1px solid var(--border-muted); }
  .settings-section:last-of-type { border-bottom: none; padding-bottom: 4px; margin-bottom: 8px; }
  .section-title { display: flex; align-items: center; gap: 6px; font-size: 12px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); margin-bottom: 10px; }
  .account-card { display: flex; align-items: center; gap: 11px; padding: 10px 12px; border: 1px solid var(--border); border-radius: 9px; background: var(--panel); }
  .source-line { display: flex; align-items: center; gap: 5px; flex-wrap: wrap; margin-top: 8px; line-height: 1.5; }
  .source-line strong { color: var(--text); font-weight: 500; }
  .settings-section code { font-family: var(--mono); font-size: 12px; background: var(--code-bg); padding: 1px 5px; border-radius: 4px; }
  .token-row { display: flex; align-items: center; gap: 8px; }
  .token-input-wrap { flex: 1; display: flex; align-items: center; gap: 7px; height: 34px; padding: 0 4px 0 10px; border: 1px solid var(--border); border-radius: 7px; background: var(--bg-inset); min-width: 0; }
  .token-input-wrap:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
  .token-input { flex: 1; min-width: 0; background: transparent; border: none; outline: none; font-size: 13px; font-family: var(--mono); color: var(--text); }
  .token-input::placeholder { color: var(--faint); }
  .token-links { margin-top: 9px; gap: 8px; }
  .token-links .link-button { display: inline-flex; align-items: center; gap: 4px; }
  .shortcut-grid { display: grid; grid-template-columns: 1fr auto; gap: 7px 16px; font-size: 12.5px; color: var(--muted); }
  .shortcut-grid > span:nth-child(even) { text-align: right; }
  .about-line { text-align: center; padding-top: 4px; line-height: 1.5; }
  @media (max-width: 560px) {
    .token-row { flex-direction: column; align-items: stretch; }
  }
</style>
