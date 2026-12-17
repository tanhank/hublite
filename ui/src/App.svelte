<script lang="ts">
  import { onMount } from 'svelte';
  import { Zap } from '@lucide/svelte';
  import { app, bootstrapApp, back, forward, closeModal, closeShelf, openPalette, openHome, navigate, toast } from './lib/app.svelte';
  import Sidebar from './lib/components/Sidebar.svelte';
  import Topbar from './lib/components/Topbar.svelte';
  import Home from './lib/views/Home.svelte';
  import RepoView from './lib/views/RepoView.svelte';
  import LocalView from './lib/views/LocalView.svelte';
  import Shelf from './lib/components/Shelf.svelte';
  import AddRepoModal from './lib/components/AddRepoModal.svelte';
  import SettingsModal from './lib/components/SettingsModal.svelte';
  import NewIssueModal from './lib/components/NewIssueModal.svelte';
  import NewPRModal from './lib/components/NewPRModal.svelte';
  import CommandPalette from './lib/components/CommandPalette.svelte';
  import Toasts from './lib/components/Toasts.svelte';

  let contentEl = $state<HTMLElement | null>(null);

  const modal = $derived(app.modal);

  function isEditable(target: EventTarget | null): boolean {
    const el = target as HTMLElement | null;
    if (!el) return false;
    const tag = el.tagName;
    return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || el.isContentEditable;
  }

  function onKeydown(event: KeyboardEvent) {
    const mod = event.ctrlKey || event.metaKey;
    const key = event.key;

    if (mod && !event.altKey && key.toLowerCase() === 'k') {
      event.preventDefault();
      event.stopPropagation();
      openPalette();
      return;
    }

    if (key === 'Escape') {
      if (app.modal) {
        event.preventDefault();
        closeModal();
        return;
      }
      if (app.shelf.open) {
        event.preventDefault();
        closeShelf();
        return;
      }
    }

    if (event.altKey && !mod) {
      if (key === 'ArrowLeft') {
        event.preventDefault();
        back();
        return;
      }
      if (key === 'ArrowRight') {
        event.preventDefault();
        forward();
        return;
      }
      if (key.toLowerCase() === 'h') {
        event.preventDefault();
        openHome();
        return;
      }
      if (['1', '2', '3'].includes(key) && app.route.name === 'repo' && !app.modal) {
        event.preventDefault();
        const tabs = ['code', 'issues', 'pulls'] as const;
        navigate({ ...app.route, tab: tabs[Number(key) - 1], issue: undefined, pull: undefined });
        return;
      }
    }

    if ((key === 'F5' || (mod && !event.shiftKey && key.toLowerCase() === 'r')) && !isEditable(event.target)) {
      event.preventDefault();
      window.dispatchEvent(new CustomEvent('hublite:refresh'));
    }

    if (mod && key === ',') {
      event.preventDefault();
      if (app.modal?.type !== 'settings') app.modal = { type: 'settings' };
    }
  }

  onMount(() => {
    bootstrapApp();
    window.addEventListener('keydown', onKeydown, true);
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      // Nothing to save; this prevents accidental webview reload shortcuts.
      e.preventDefault();
    };
    return () => {
      window.removeEventListener('keydown', onKeydown, true);
    };
  });

  // Scroll the main column back to the top whenever the page target changes.
  let lastRouteKey = '';
  $effect(() => {
    const r = app.route;
    const key = r.name === 'repo'
      ? `repo:${r.owner}/${r.repo}:${r.tab}:${r.issue ?? ''}:${r.pull ?? ''}:${r.path ?? ''}:${r.branch ?? ''}`
      : r.name === 'local'
        ? `local:${r.path}`
        : 'home';
    if (key !== lastRouteKey) {
      lastRouteKey = key;
      if (contentEl) contentEl.scrollTop = 0;
    }
  });

  // Reflect the current page in the window title.
  $effect(() => {
    const r = app.route;
    if (r.name === 'repo') {
      const suffix = r.issue ? `#${r.issue}` : r.pull ? `#${r.pull}` : r.tab === 'issues' ? 'Issues' : r.tab === 'pulls' ? 'Pull requests' : '';
      document.title = `${suffix ? suffix + ' · ' : ''}${r.owner}/${r.repo} · HubLite`;
    } else if (r.name === 'local') {
      document.title = `${r.label || r.path.split('/').pop() || 'Local repo'} · HubLite`;
    } else {
      document.title = 'HubLite';
    }
  });

  // Surface uncaught UI errors as toasts so the window doesn't fail silently.
  function onUnhandled(event: PromiseRejectionEvent) {
    const msg = event.reason?.message || String(event.reason || '');
    if (msg.includes('bridge is not available')) return;
    toast(`Something went wrong: ${msg.slice(0, 180)}`, 'error', 6000);
  }
</script>

<svelte:window onunhandledrejection={onUnhandled} />

{#if !app.ready}
  <div class="boot">
    <div class="boot-mark"><Zap size={26} strokeWidth={2.4} /></div>
    <div class="boot-name">HubLite</div>
    <div class="boot-sub">for GitHub</div>
    <div class="boot-loading"><span class="spinner"></span> Signing you in…</div>
  </div>
{:else}
  <div class="app-shell">
    <Sidebar />
    <div class="main-col">
      <Topbar />
      <main class="content" bind:this={contentEl} id="main-content">
        {#if app.route.name === 'home'}
          <Home />
        {:else if app.route.name === 'repo'}
          {#key `${app.route.owner}/${app.route.repo}`}
            {@const route = app.route}
            <RepoView {route} />
          {/key}
        {:else if app.route.name === 'local'}
          {#key app.route.path}
            {@const route = app.route}
            <LocalView {route} />
          {/key}
        {/if}
      </main>
    </div>
  </div>

  {#if app.shelf.open && app.shelf.path}
    <Shelf />
  {/if}

  {#if modal?.type === 'add-repo'}
    <AddRepoModal />
  {:else if modal?.type === 'settings'}
    <SettingsModal />
  {:else if modal?.type === 'palette'}
    <CommandPalette />
  {:else if modal?.type === 'new-issue'}
    <NewIssueModal owner={modal.owner} repo={modal.repo} />
  {:else if modal?.type === 'new-pr'}
    <NewPRModal owner={modal.owner} repo={modal.repo} head={modal.head} base={modal.base} />
  {/if}

  <Toasts />
{/if}

<style>
  .boot { height: 100vh; display: flex; flex-direction: column; align-items: center; justify-content: center; background: var(--bg); color: var(--text); }
  .boot-mark { width: 56px; height: 56px; border-radius: 16px; display: grid; place-items: center; color: #fff; background: linear-gradient(135deg, #2f81f7, #8250df); box-shadow: 0 8px 26px rgba(47, 129, 247, 0.35); }
  .boot-name { font-size: 24px; font-weight: 700; margin-top: 14px; letter-spacing: -0.02em; }
  .boot-sub { font-size: 12px; color: var(--faint); text-transform: uppercase; letter-spacing: 0.08em; margin-top: 2px; }
  .boot-loading { display: flex; align-items: center; gap: 9px; margin-top: 28px; font-size: 13px; color: var(--muted); }
</style>
