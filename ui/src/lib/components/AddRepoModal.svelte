<script lang="ts">
  import { onMount } from 'svelte';
  import {
    Search, Star, Lock, HardDrive, Download, FolderGit2, CircleAlert, CheckCircle2, Globe, RefreshCw, KeyRound,
  } from '@lucide/svelte';
  import { call, errText } from '../bridge';
  import {
    app, closeModal, openRepo, openLocalFolder, openSettings, cloneRepo, localFor, openShelf, toast,
  } from '../app.svelte';
  import { compactNumber, repoHue } from '../format';
  import type { RepoSummary } from '../types';
  import ModalShell from './ModalShell.svelte';
  import Avatar from './Avatar.svelte';

  let tab = $state<'mine' | 'search'>('mine');
  let mine = $state<RepoSummary[]>([]);
  let mineLoading = $state(false);
  let mineError = $state<string | null>(null);

  let query = $state('');
  let results = $state<RepoSummary[]>([]);
  let searchLoading = $state(false);
  let searchError = $state<string | null>(null);
  let searchReq = 0;

  let cloningKey = $state<string | null>(null);

  async function loadMine() {
    if (!app.user) return;
    mineLoading = true;
    mineError = null;
    try {
      mine = await call<RepoSummary[]>('repos.mine');
    } catch (err) {
      mineError = errText(err);
      mine = [];
    } finally {
      mineLoading = false;
    }
  }

  onMount(() => {
    loadMine();
  });

  $effect(() => {
    if (tab !== 'search') return;
    const q = query.trim();
    if (!q) {
      results = [];
      searchError = null;
      searchLoading = false;
      return;
    }
    const id = ++searchReq;
    searchLoading = true;
    const timer = window.setTimeout(async () => {
      try {
        const rows = await call<RepoSummary[]>('repos.search', { q });
        if (id === searchReq) {
          results = rows;
          searchError = null;
        }
      } catch (err) {
        if (id === searchReq) {
          searchError = errText(err);
          results = [];
        }
      } finally {
        if (id === searchReq) searchLoading = false;
      }
    }, 380);
    return () => window.clearTimeout(timer);
  });

  function open(r: RepoSummary) {
    openRepo(r.owner.login, r.name);
    closeModal();
  }

  async function onClone(r: RepoSummary) {
    const key = r.full_name;
    if (cloningKey) return;
    cloningKey = key;
    try {
      await cloneRepo(r.owner.login, r.name);
      closeModal();
    } finally {
      cloningKey = null;
    }
  }

  function openChanges(r: RepoSummary) {
    const local = localFor(r.owner.login, r.name);
    if (!local) return;
    openRepo(r.owner.login, r.name);
    openShelf(local.path);
    closeModal();
  }

  async function openFolder() {
    await openLocalFolder();
  }
</script>

<ModalShell title="Add a repository" subtitle="Open one of your GitHub repositories, search all of GitHub, or pick a folder on this computer." wide>
  <div class="add-top">
    <div class="seg">
      <button class:active={tab === 'mine'} onclick={() => (tab = 'mine')}><Star size={13} /> My repositories</button>
      <button class:active={tab === 'search'} onclick={() => (tab = 'search')}><Search size={13} /> Search GitHub</button>
    </div>
    <span class="spacer"></span>
    <button class="btn btn-sm" onclick={openFolder}><FolderGit2 size={14} /> Open local folder</button>
  </div>

  {#if !app.user && tab === 'mine'}
    <div class="signin-note">
      <div class="empty-icon"><KeyRound size={20} /></div>
      <div class="semibold">Connect GitHub to list your repositories</div>
      <div class="muted small">HubLite uses your <code>gh auth login</code> automatically, or you can add a personal access token.</div>
      <div class="row mt-8">
        <button class="btn btn-primary btn-sm" onclick={() => openSettings()}><KeyRound size={13} /> Open settings</button>
        <button class="btn btn-sm" onclick={openFolder}><HardDrive size={13} /> Open local folder</button>
      </div>
    </div>
  {:else if tab === 'mine'}
    {#if mineError}
      <div class="error-box mb-12"><CircleAlert size={15} /><div class="grow">{mineError}</div><button class="btn btn-sm" onclick={loadMine}>Retry</button></div>
    {/if}
    {#if mineLoading && mine.length === 0}
      <div class="repo-list">
        {#each [1, 2, 3, 4] as _}
          <div class="repo-row" style="cursor:default">
            <div class="skeleton" style="width:28px;height:28px;border-radius:50%"></div>
            <div class="grow"><div class="skeleton" style="width:42%;height:14px"></div><div class="skeleton mt-8" style="width:66%;height:11px"></div></div>
          </div>
        {/each}
      </div>
    {:else if mine.length === 0}
      <div class="empty"><div class="empty-icon"><Globe size={20} /></div><div>No repositories found.</div></div>
    {:else}
      <div class="repo-list">
        {#each mine as r (r.full_name)}
          {@const local = localFor(r.owner.login, r.name)}
          <button class="repo-row" onclick={() => open(r)}>
            <Avatar login={r.owner.login} user={{ login: r.owner.login, avatar_url: r.owner.avatar_url }} size={28} />
            <span class="grow">
              <span class="repo-name-row">
                <span class="semibold">{r.full_name}</span>
                {#if r.private}<span class="pill pill-neutral"><Lock size={10} /> Private</span>{/if}
                {#if r.archived}<span class="pill pill-draft">Archived</span>{/if}
              </span>
              {#if r.description}<span class="repo-desc clamp-2">{r.description}</span>{/if}
              <span class="repo-meta">
                {#if r.language}<span><span class="lang-dot" style={`--h:${repoHue(r.language)}`}></span>{r.language}</span>{/if}
                <span><Star size={11} /> {compactNumber(r.stargazers_count)}</span>
              </span>
            </span>
            {#if local}
              <span class="local-pill" role="button" tabindex="0" onclick={(e) => { e.stopPropagation(); openChanges(r); }} onkeydown={(e) => { if (e.key === 'Enter') { e.stopPropagation(); openChanges(r); } }} title="Open local changes">
                <CheckCircle2 size={13} /> Local
              </span>
            {:else}
              <span class="clone-action" role="button" tabindex="0" onclick={(e) => { e.stopPropagation(); onClone(r); }} onkeydown={(e) => { if (e.key === 'Enter') { e.stopPropagation(); onClone(r); } }} title="Clone this repository">
                {#if cloningKey === r.full_name}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<Download size={13} />{/if} Clone
              </span>
            {/if}
          </button>
        {/each}
      </div>
    {/if}
  {:else}
    <div class="search-row">
      <Search size={15} class="muted" />
      <input class="search-input" placeholder="Search repositories on GitHub… e.g. svelte, rust, owner/repo" bind:value={query} spellcheck="false" />
      {#if searchLoading}<span class="spinner"></span>{/if}
    </div>
    {#if searchError}
      <div class="error-box"><CircleAlert size={15} /><div class="grow">{searchError}</div></div>
    {:else if query.trim().length === 0}
      <div class="empty">
        <div class="empty-icon"><Search size={20} /></div>
        <div class="semibold">Search GitHub repositories</div>
        <div class="small">Public repositories appear here. Private ones are in <button class="link-button" onclick={() => (tab = 'mine')}>My repositories</button>.</div>
      </div>
    {:else if !searchLoading && results.length === 0}
      <div class="empty"><div class="empty-icon"><Search size={20} /></div><div>No repositories matched “{query.trim()}”.</div></div>
    {:else}
      <div class="repo-list">
        {#each results as r (r.full_name)}
          {@const local = localFor(r.owner.login, r.name)}
          <button class="repo-row" onclick={() => open(r)}>
            <Avatar login={r.owner.login} user={{ login: r.owner.login, avatar_url: r.owner.avatar_url }} size={28} />
            <span class="grow">
              <span class="repo-name-row">
                <span class="semibold">{r.full_name}</span>
                {#if r.private}<span class="pill pill-neutral"><Lock size={10} /> Private</span>{/if}
              </span>
              {#if r.description}<span class="repo-desc clamp-2">{r.description}</span>{/if}
              <span class="repo-meta">
                {#if r.language}<span><span class="lang-dot" style={`--h:${repoHue(r.language)}`}></span>{r.language}</span>{/if}
                <span><Star size={11} /> {compactNumber(r.stargazers_count)}</span>
                <span>{compactNumber(r.forks_count)} forks</span>
              </span>
            </span>
            {#if local}
              <span class="local-pill" role="button" tabindex="0" onclick={(e) => { e.stopPropagation(); openChanges(r); }} onkeydown={(e) => { if (e.key === 'Enter') { e.stopPropagation(); openChanges(r); } }}><CheckCircle2 size={13} /> Local</span>
            {:else}
              <span class="clone-action" role="button" tabindex="0" onclick={(e) => { e.stopPropagation(); onClone(r); }} onkeydown={(e) => { if (e.key === 'Enter') { e.stopPropagation(); onClone(r); } }}>
                {#if cloningKey === r.full_name}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<Download size={13} />{/if} Clone
              </span>
            {/if}
          </button>
        {/each}
      </div>
    {/if}
  {/if}
</ModalShell>

<style>
  .add-top { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
  .signin-note { display: flex; flex-direction: column; align-items: center; text-align: center; gap: 6px; padding: 26px 18px; }
  .signin-note code { font-family: var(--mono); font-size: 12px; background: var(--code-bg); padding: 1px 5px; border-radius: 4px; }
  .repo-list { display: flex; flex-direction: column; border: 1px solid var(--border); border-radius: 9px; overflow: hidden; }
  .repo-row { display: flex; align-items: flex-start; gap: 10px; padding: 10px 12px; background: transparent; border: none; border-bottom: 1px solid var(--border-muted); text-align: left; color: inherit; cursor: pointer; width: 100%; }
  .repo-row:last-child { border-bottom: none; }
  .repo-row:hover { background: var(--panel); }
  .repo-name-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; font-size: 13px; }
  .repo-desc { display: block; margin-top: 2px; font-size: 12px; color: var(--muted); line-height: 1.45; }
  .repo-meta { display: flex; align-items: center; gap: 12px; margin-top: 5px; font-size: 11.5px; color: var(--faint); }
  .repo-meta span { display: inline-flex; align-items: center; gap: 4px; }
  .lang-dot { width: 8px; height: 8px; border-radius: 50%; background: hsl(var(--h) 55% 55%); }
  .clone-action, .local-pill { display: inline-flex; align-items: center; gap: 5px; height: 27px; padding: 0 9px; border-radius: 6px; font-size: 12px; font-weight: 600; flex: 0 0 auto; margin-top: 2px; border: 1px solid var(--border); background: var(--panel-2); color: var(--text); }
  .clone-action:hover { background: var(--panel-3); border-color: var(--border-strong); }
  .local-pill { color: var(--green); border-color: color-mix(in srgb, var(--green) 40%, transparent); background: var(--green-bg); }
  .search-row { display: flex; align-items: center; gap: 9px; height: 40px; padding: 0 12px; border: 1px solid var(--border); border-radius: 8px; background: var(--bg-inset); margin-bottom: 12px; }
  .search-row:focus-within { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
  .search-input { flex: 1; background: transparent; border: none; outline: none; font-size: 13.5px; color: var(--text); }
  .search-input::placeholder { color: var(--faint); }
</style>
