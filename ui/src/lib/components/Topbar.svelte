<script lang="ts">
  import { ArrowLeft, ArrowRight, Search, RefreshCw, Sun, Moon } from '@lucide/svelte';
  import { app, back, forward, openPalette, openSettings, toggleTheme } from '../app.svelte';
  import Avatar from './Avatar.svelte';

  let spinning = $state(false);

  function refresh() {
    spinning = true;
    window.dispatchEvent(new CustomEvent('hublite:refresh'));
    window.setTimeout(() => (spinning = false), 650);
  }
</script>

<header class="topbar">
  <div class="history">
    <button class="btn btn-ghost btn-icon btn-sm" disabled={app.historyIndex <= 0} onclick={back} title="Back" aria-label="Back">
      <ArrowLeft size={16} />
    </button>
    <button class="btn btn-ghost btn-icon btn-sm" disabled={app.historyIndex >= app.history.length - 1} onclick={forward} title="Forward" aria-label="Forward">
      <ArrowRight size={16} />
    </button>
  </div>

  <button class="omni" onclick={openPalette} title="Search or jump to (Ctrl+K)">
    <Search size={14} />
    <span class="omni-text">Search or jump to…</span>
    <span class="omni-hint"><kbd class="kbd">Ctrl</kbd><kbd class="kbd">K</kbd></span>
  </button>

  <div class="spacer"></div>

  <button class="btn btn-ghost btn-icon" onclick={refresh} title="Refresh" aria-label="Refresh">
    <RefreshCw size={15} class={spinning ? 'spin' : ''} />
  </button>
  <button class="btn btn-ghost btn-icon" onclick={toggleTheme} title={app.theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'} aria-label="Toggle theme">
    {#if app.theme === 'dark'}<Sun size={16} />{:else}<Moon size={16} />{/if}
  </button>
  <button class="avatar-btn" onclick={openSettings} title="Account settings">
    <Avatar user={app.user} size={25} />
  </button>
</header>

<style>
  .topbar {
    height: 50px; flex: 0 0 50px; display: flex; align-items: center; gap: 8px;
    padding: 0 16px; border-bottom: 1px solid var(--border); background: var(--bg);
  }
  .history { display: flex; align-items: center; gap: 1px; }
  .omni {
    display: flex; align-items: center; gap: 8px; height: 32px; min-width: 230px; max-width: 440px; flex: 1;
    padding: 0 8px 0 11px; border-radius: 8px; border: 1px solid var(--border);
    background: var(--bg-inset); color: var(--muted); cursor: pointer; font-size: 13px; text-align: left;
    transition: border-color 0.12s, background 0.12s;
  }
  .omni:hover { border-color: var(--border-strong); background: var(--panel); }
  .omni-text { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .omni-hint { display: inline-flex; gap: 3px; align-items: center; flex: 0 0 auto; }
  .avatar-btn { display: inline-flex; align-items: center; justify-content: center; background: none; border: none; padding: 2px; border-radius: 50%; cursor: pointer; margin-left: 2px; }
  .avatar-btn:hover { box-shadow: 0 0 0 2px var(--accent); }
  @media (max-width: 1040px) {
    .omni-hint { display: none; }
  }
</style>
