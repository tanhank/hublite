<script lang="ts">
  import { X, GitBranch, FolderGit2 } from '@lucide/svelte';
  import { app, closeShelf, notifyGitChanged } from '../app.svelte';
  import ChangesPanel from './ChangesPanel.svelte';

  const path = $derived(app.shelf.path || '');
  const info = $derived(app.locals.find((l) => l.path === path) || null);
  const route = $derived(app.route);
  const routeOwner = $derived(route.name === 'repo' ? route.owner : null);
  const routeRepo = $derived(route.name === 'repo' ? route.repo : null);
  const defaultBranch = $derived(
    app.repoMeta && routeOwner && routeRepo && app.repoMeta.full_name.toLowerCase() === `${routeOwner}/${routeRepo}`.toLowerCase()
      ? app.repoMeta.default_branch
      : 'main'
  );

  function onKey(event: KeyboardEvent) {
    if (event.key === 'Escape') {
      event.stopPropagation();
      closeShelf();
    }
  }
</script>

<svelte:window onkeydown={onKey} />

<div class="shelf-scrim" role="presentation" onclick={(e) => { if (e.target === e.currentTarget) closeShelf(); }}>
  <aside class="shelf" aria-label="Local changes">
    <header class="shelf-head">
      <span class="shelf-icon"><FolderGit2 size={16} /></span>
      <div class="grow">
        <div class="shelf-title truncate">{info?.full_name || info?.name || 'Local repository'}</div>
        <div class="shelf-path truncate mono" title={path}>{path}</div>
      </div>
      <button class="btn btn-ghost btn-icon" onclick={closeShelf} title="Close changes (Esc)" aria-label="Close changes"><X size={17} /></button>
    </header>
    <div class="shelf-body">
      {#if path}
        <ChangesPanel
          {path}
          repoFullName={info?.full_name || null}
          owner={routeOwner}
          repo={routeRepo}
          {defaultBranch}
          onclose={closeShelf}
        />
      {/if}
    </div>
  </aside>
</div>

<style>
  .shelf-scrim { position: fixed; inset: 0; z-index: 70; background: rgba(1, 4, 9, 0.5); display: flex; justify-content: flex-end; backdrop-filter: blur(1.5px); animation: fade-in 0.14s ease-out; }
  .shelf { width: min(900px, 94vw); height: 100%; background: var(--bg); border-left: 1px solid var(--border); box-shadow: -14px 0 40px rgba(0, 0, 0, 0.45); display: flex; flex-direction: column; animation: slide-in 0.18s ease-out; }
  .shelf-head { display: flex; align-items: center; gap: 10px; padding: 11px 12px 11px 16px; border-bottom: 1px solid var(--border); background: var(--panel); flex: 0 0 auto; }
  .shelf-icon { width: 30px; height: 30px; border-radius: 8px; display: grid; place-items: center; background: var(--accent-soft); color: var(--accent); flex: 0 0 auto; }
  .shelf-title { font-size: 14px; font-weight: 600; }
  .shelf-path { font-size: 11px; color: var(--faint); margin-top: 1px; }
  .shelf-body { flex: 1; min-height: 0; display: flex; flex-direction: column; }
  .shelf-body :global(.changes) { flex: 1; min-height: 0; }
  @keyframes fade-in { from { opacity: 0; } to { opacity: 1; } }
  @keyframes slide-in { from { transform: translateX(28px); opacity: 0.6; } to { transform: none; opacity: 1; } }
</style>
