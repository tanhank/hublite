<script lang="ts">
  import { HardDrive, FolderGit2, Trash2, ExternalLink, RefreshCw, CircleAlert } from '@lucide/svelte';
  import { call, errText, openExternal } from '../bridge';
  import { app, navigate, openRepo, openShelf, refreshBootstrap, toast } from '../app.svelte';
  import type { Route } from '../app.svelte';
  import { repoHue } from '../format';
  import ChangesPanel from '../components/ChangesPanel.svelte';

  let { route }: { route: Extract<Route, { name: 'local' }> } = $props();
  const path = $derived(route.path);
  const info = $derived(app.locals.find((l) => l.path === path) || null);
  const name = $derived(info?.full_name || info?.name || route.label || path.split('/').pop() || 'Local repository');

  let removing = $state(false);
  let error = $state<string | null>(null);

  async function removeLocal() {
    if (removing) return;
    removing = true;
    error = null;
    try {
      await call('local.remove', { path });
      await refreshBootstrap();
      toast(`Removed ${info?.name || name} from HubLite. The folder on disk wasn't touched.`, 'success');
      navigate({ name: 'home' });
    } catch (err) {
      error = errText(err);
    } finally {
      removing = false;
    }
  }

  function openGithub() {
    if (info?.owner && info?.repo) {
      openRepo(info.owner, info.repo);
      openShelf(path);
    }
  }
</script>

<div class="page wide local-page">
  <header class="local-head">
    <div class="row wrap">
      <span class="local-icon"><FolderGit2 size={20} /></span>
      <div class="grow">
        <div class="row wrap">
          <h1>{name}</h1>
          <span class="pill pill-neutral">Local repository</span>
        </div>
        <div class="muted small mono mt-4 truncate" title={path}>{path}</div>
      </div>
      <div class="row wrap head-actions">
        {#if info?.owner && info?.repo}
          <button class="btn btn-blue" onclick={openGithub}><ExternalLink size={14} /> Open on GitHub</button>
        {/if}
        {#if info?.remote}
          <button class="btn" onclick={() => openExternal(info!.remote!)} disabled={!info!.remote!.startsWith('http')} title={info.remote}><ExternalLink size={14} /> Remote</button>
        {/if}
        <button class="btn btn-danger" onclick={removeLocal} disabled={removing} title="Remove from HubLite (does not delete files)">
          <Trash2 size={14} /> Remove
        </button>
      </div>
    </div>
    {#if info && !info.full_name}
      <div class="notice-box mt-12">
        <HardDrive size={15} />
        <div>
          This folder's <code>origin</code> remote {info.remote ? 'is not a GitHub repository' : 'isn’t set'}.
          You can still use every local git feature here. Push it to GitHub, then re-open it via <strong>Add repository</strong> to get issues and pull requests.
        </div>
      </div>
    {/if}
    {#if error}<div class="error-box mt-12"><CircleAlert size={15} /><span>{error}</span></div>{/if}
  </header>

  {#if path}
    <ChangesPanel
      {path}
      repoFullName={info?.full_name || null}
      owner={info?.owner || null}
      repo={info?.repo || null}
      defaultBranch={info?.name === 'main' ? 'main' : 'main'}
      embedded
    />
  {/if}
</div>

<style>
  .local-page { padding-top: 22px; }
  .local-head { margin-bottom: 16px; }
  .local-head h1 { font-size: 21px; letter-spacing: -0.015em; }
  .local-icon { width: 38px; height: 38px; border-radius: 10px; display: grid; place-items: center; background: var(--purple-bg); color: var(--purple); flex: 0 0 auto; }
  .head-actions { flex: 0 0 auto; }
  .notice-box code { font-family: var(--mono); font-size: 12px; background: var(--code-bg); padding: 1px 5px; border-radius: 4px; }
</style>
