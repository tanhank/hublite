<script lang="ts">
  import { onMount } from 'svelte';
  import {
    Code2, CircleDot, GitPullRequest, Lock, Star, GitFork, RefreshCw, GitBranch, Download, ExternalLink,
    ChevronRight, CircleAlert, Folder, FileText, ArrowLeft, HardDrive, Plus, FileImage, FileQuestion, Clock,
  } from '@lucide/svelte';
  import { call, errText, openExternal } from '../bridge';
  import {
    app, navigate, openShelf, cloneRepo, localFor, setModal, toast,
  } from '../app.svelte';
  import { compactNumber, formatBytes, repoHue, timeAgo } from '../format';
  import type { Route } from '../app.svelte';
  import type { ContentsData, RepoViewData, RepoSummary } from '../types';
  import Avatar from '../components/Avatar.svelte';
  import Markdown from '../components/Markdown.svelte';
  import IssuesPanel from '../components/IssuesPanel.svelte';
  import IssueDetail from '../components/IssueDetail.svelte';
  import PullsPanel from '../components/PullsPanel.svelte';
  import PullDetail from '../components/PullDetail.svelte';

  let { route }: { route: Extract<Route, { name: 'repo' }> } = $props();

  const owner = $derived(route.owner);
  const repo = $derived(route.repo);

  let data = $state<RepoViewData | null>(null);
  let repoLoading = $state(true);
  let repoError = $state<string | null>(null);
  let repoReq = 0;

  let contents = $state<ContentsData | null>(null);
  let contentsLoading = $state(false);
  let contentsError = $state<string | null>(null);
  let contentsReq = 0;

  let cloning = $state(false);
  let openingPr = $state(false);

  // Reset when switching repositories
  let lastKey = '';
  $effect(() => {
    const key = `${owner}/${repo}`;
    if (key !== lastKey) {
      lastKey = key;
      data = null;
      contents = null;
      repoError = null;
      contentsError = null;
    }
  });

  const branch = $derived(route.branch || data?.repo.default_branch || 'main');
  const isDefaultBranch = $derived(!!data && branch === data.repo.default_branch);
  const local = $derived(localFor(owner, repo));
  const path = $derived(route.path || '');
  const crumbs = $derived(path ? path.split('/').filter(Boolean) : []);

  async function loadRepo(silent = false) {
    const id = ++repoReq;
    if (!silent) repoLoading = true;
    repoError = null;
    try {
      const res = await call<RepoViewData>('repo.view', { owner, repo });
      if (id !== repoReq) return;
      data = res;
      app.repoMeta = res.repo;
    } catch (err) {
      if (id !== repoReq) return;
      repoError = errText(err);
      if (!silent) data = null;
    } finally {
      if (id === repoReq) repoLoading = false;
    }
  }

  async function loadContents(silent = false) {
    const id = ++contentsReq;
    if (!silent) {
      contentsLoading = true;
      contents = null;
    }
    contentsError = null;
    try {
      const res = await call<ContentsData>('repo.contents', { owner, repo, path, ref: branch });
      if (id !== contentsReq) return;
      contents = res;
    } catch (err) {
      if (id !== contentsReq) return;
      contentsError = errText(err);
      if (!silent) contents = null;
    } finally {
      if (id === contentsReq) contentsLoading = false;
    }
  }

  $effect(() => {
    owner;
    repo;
    loadRepo();
  });

  let contentsKey = '';
  $effect(() => {
    if (route.tab !== 'code') return;
    const key = `${owner}/${repo}@${branch}:${path}`;
    if (key === contentsKey) return;
    contentsKey = key;
    loadContents();
  });

  onMount(() => {
    const refresh = () => {
      loadRepo(true);
      if (route.tab === 'code') loadContents(true);
      app.repoRefresh += 1;
    };
    window.addEventListener('hublite:refresh', refresh);
    return () => window.removeEventListener('hublite:refresh', refresh);
  });

  function switchTab(tab: 'code' | 'issues' | 'pulls') {
    navigate({ ...route, tab, issue: undefined, pull: undefined });
  }

  function switchBranch(name: string) {
    navigate({ ...route, branch: name === data?.repo.default_branch ? undefined : name, path: undefined });
  }

  function openEntry(target: string) {
    navigate({ ...route, path: target || undefined });
  }

  function parentOf(p: string): string {
    const i = p.lastIndexOf('/');
    return i >= 0 ? p.slice(0, i) : '';
  }

  function openIssue(n: number) {
    navigate({ ...route, tab: 'issues', issue: n });
  }

  function openPull(n: number) {
    navigate({ ...route, tab: 'pulls', pull: n });
  }

  async function onClone() {
    if (cloning) return;
    cloning = true;
    try {
      await cloneRepo(owner, repo);
    } finally {
      cloning = false;
    }
  }

  async function openNewPr() {
    if (openingPr) return;
    openingPr = true;
    let head = '';
    if (local) {
      try {
        const st = await call<{ branch: string }>('git.status', { path: local.path });
        head = st.branch || '';
      } catch {
        /* ignore */
      }
    }
    openingPr = false;
    setModal({ type: 'new-pr', owner, repo, head, base: data?.repo.default_branch || 'main' });
  }

  const fileView = $derived(contents && contents.kind === 'file' ? contents.file : null);
  const dirView = $derived(contents && contents.kind === 'dir' ? contents : null);
  const lines = $derived.by(() => {
    if (!fileView?.content) return [];
    return fileView.content.replace(/\n$/, '').split('\n');
  });
  const lineLimit = 4000;
  const shownLines = $derived(lines.slice(0, lineLimit));

  function fileRawUrl(ownerName: string, repoName: string, ref: string, p: string): string {
    return `https://github.com/${ownerName}/${repoName}/blob/${encodeURIComponent(ref)}/${p.split('/').map(encodeURIComponent).join('/')}`;
  }
</script>

{#if repoError && !data}
  <div class="page">
    <div class="error-box">
      <CircleAlert size={16} />
      <div class="grow">{repoError}</div>
      <button class="btn btn-sm" onclick={() => loadRepo()}>Retry</button>
    </div>
  </div>
{:else if repoLoading && !data}
  <div class="page">
    <div class="skeleton" style="width:280px;height:28px"></div>
    <div class="skeleton mt-12" style="width:460px;height:14px"></div>
    <div class="skeleton mt-24" style="width:100%;height:42px"></div>
    <div class="skeleton mt-16" style="width:100%;height:320px"></div>
  </div>
{:else if data}
  <div class="page wide repo-page">
    <header class="repo-head">
      <div class="repo-title-row">
        <Avatar login={owner} user={{ login: owner, avatar_url: data.repo.owner.avatar_url }} size={24} />
        <button class="crumb-link muted" onclick={() => { navigate({ name: 'home' }); }}>{owner}</button>
        <span class="slash">/</span>
        <h1>{repo}</h1>
        {#if data.repo.private}
          <span class="pill pill-neutral"><Lock size={11} /> Private</span>
        {/if}
        {#if data.repo.fork}
          <span class="pill pill-neutral">Fork</span>
        {/if}
        {#if data.repo.archived}
          <span class="pill pill-draft">Archived</span>
        {/if}
      </div>
      {#if data.repo.description}
        <p class="repo-desc">{data.repo.description}</p>
      {/if}
      <div class="repo-meta-row">
        {#if data.repo.language}
          <span class="meta-item"><span class="lang-dot" style={`--h:${repoHue(data.repo.language)}`}></span>{data.repo.language}</span>
        {/if}
        <button class="meta-item linkish" onclick={() => data?.repo.html_url && openExternal(data.repo.html_url)} title="Stars on GitHub">
          <Star size={14} /> {compactNumber(data.repo.stargazers_count)}
        </button>
        <span class="meta-item"><GitFork size={14} /> {compactNumber(data.repo.forks_count)}</span>
        {#if data.repo.pushed_at}
          <span class="meta-item"><Clock size={13} /> Updated {timeAgo(data.repo.pushed_at)}</span>
        {/if}
        <span class="spacer"></span>
        <div class="row wrap">
          {#if local}
            <button class="btn btn-sm local-btn" onclick={() => openShelf(local.path)} title={`Local clone at ${local.path}`}>
              <HardDrive size={13} /> Local changes
            </button>
          {:else}
            <button class="btn btn-sm" onclick={onClone} disabled={cloning} title="Clone this repository to a folder on your computer">
              {#if cloning}<span class="spinner" style="width:12px;height:12px;border-width:2px"></span>{:else}<Download size={13} />{/if}
              Clone
            </button>
          {/if}
          {#if data.repo.html_url}
            <button class="btn btn-sm btn-ghost btn-icon" title="Open on GitHub" onclick={() => openExternal(data!.repo.html_url!)}><ExternalLink size={14} /></button>
          {/if}
          <button class="btn btn-sm btn-ghost btn-icon" title="Refresh" onclick={() => { loadRepo(true); if (route.tab === 'code') loadContents(true); }}>
            <RefreshCw size={14} />
          </button>
        </div>
      </div>
    </header>

    <div class="tabs repo-tabs">
      <button class="tab" class:active={route.tab === 'code'} onclick={() => switchTab('code')}>
        <Code2 size={15} /> Code
      </button>
      <button class="tab" class:active={route.tab === 'issues'} onclick={() => switchTab('issues')}>
        <CircleDot size={15} /> Issues
      </button>
      <button class="tab" class:active={route.tab === 'pulls'} onclick={() => switchTab('pulls')}>
        <GitPullRequest size={15} /> Pull requests
      </button>
    </div>

    <div class="tab-body">
      {#if route.tab === 'code'}
        <div class="code-toolbar">
          <div class="branch-select">
            <GitBranch size={14} class="muted" />
            <select
              class="branch-native"
              value={branch}
              onchange={(e) => switchBranch((e.currentTarget as HTMLSelectElement).value)}
              title="Switch branch"
            >
              {#if !data.branches.includes(branch)}<option value={branch}>{branch}</option>{/if}
              {#each data.branches as b (b)}
                <option value={b}>{b}</option>
              {/each}
            </select>
          </div>
          <nav class="breadcrumbs" aria-label="Breadcrumb">
            <button class="crumb-link" onclick={() => openEntry('')}>{repo}</button>
            {#each crumbs as c, i (i)}
              <ChevronRight size={13} class="muted" />
              <button class="crumb-link" class:current={i === crumbs.length - 1} onclick={() => openEntry(crumbs.slice(0, i + 1).join('/'))}>{c}</button>
            {/each}
          </nav>
          <span class="spacer"></span>
          {#if branch !== data.repo.default_branch}<span class="tiny faint">viewing a non-default branch</span>{/if}
        </div>

        {#if contentsError}
          <div class="error-box">
            <CircleAlert size={16} />
            <div class="grow">{contentsError}</div>
            <button class="btn btn-sm" onclick={() => loadContents()}>Retry</button>
            {#if path}<button class="btn btn-sm" onclick={() => openEntry(parentOf(path))}>Up one level</button>{/if}
          </div>
        {:else if contentsLoading && !contents}
          <div class="card file-box" style="padding:16px">
            {#each [1, 2, 3, 4, 5, 6] as _}
              <div class="skeleton mb-12" style="height:20px;width:{50 + Math.random() * 40}%"></div>
            {/each}
          </div>
        {:else if fileView}
          <section class="card file-view-card">
            <header class="file-view-head">
              <button class="btn btn-ghost btn-sm btn-icon" title="Back to folder" onclick={() => openEntry(parentOf(fileView.path))}><ArrowLeft size={15} /></button>
              {#if fileView.is_image}<FileImage size={15} class="muted" />{:else}<FileText size={15} class="muted" />{/if}
              <span class="file-path" title={fileView.path}>{fileView.path}</span>
              <span class="muted tiny">{formatBytes(fileView.size)}</span>
              <span class="spacer"></span>
              <button class="btn btn-sm" onclick={() => openExternal(fileRawUrl(owner, repo, branch, fileView.path))}>
                <ExternalLink size={13} /> GitHub
              </button>
            </header>
            {#if fileView.is_image && fileView.data_url}
              <div class="image-wrap"><img src={fileView.data_url} alt={fileView.name} /></div>
            {:else if fileView.binary}
              <div class="file-notice"><FileQuestion size={22} /><div><strong>Binary file</strong><div class="muted small">This file can't be shown as text.</div></div></div>
            {:else if fileView.too_large || fileView.content === null}
              <div class="file-notice"><FileQuestion size={22} /><div><strong>File is too large to preview</strong><div class="muted small">It's {formatBytes(fileView.size)}. Open it on GitHub to view or download it.</div></div></div>
            {:else}
              <div class="code-view-wrap">
                <table class="code-table">
                  <tbody>
                    {#each shownLines as line, i (i)}
                      <tr>
                        <td class="ln">{i + 1}</td>
                        <td class="cl"><span class="line-text">{line || ' '}</span></td>
                      </tr>
                    {/each}
                  </tbody>
                </table>
                {#if lines.length > lineLimit}
                  <div class="file-more muted small">Showing the first {lineLimit} of {lines.length} lines. <button class="link-button" onclick={() => openExternal(fileRawUrl(owner, repo, branch, fileView.path))}>Open on GitHub</button> for the rest.</div>
                {/if}
              </div>
            {/if}
          </section>
        {:else if dirView}
          <section class="card entries-card">
            <div class="entries-head">
              <span class="grow truncate semibold tiny faint">
                {#if path}{path}{:else}Repository files{/if}
              </span>
              {#if path}
                <button class="btn btn-ghost btn-sm" onclick={() => openEntry(parentOf(path))}><ArrowLeft size={13} /> Parent folder</button>
              {/if}
            </div>
            {#if dirView.entries.length === 0}
              <div class="empty"><div class="empty-icon"><Folder size={20} /></div><div>This folder is empty.</div></div>
            {:else}
              <div class="entry-list">
                {#each dirView.entries as entry (entry.path)}
                  <button class="entry-row" onclick={() => openEntry(entry.path)}>
                    {#if entry.type === 'dir'}
                      <span class="entry-icon dir"><Folder size={16} /></span>
                      <span class="entry-name">{entry.name}</span>
                      <span class="spacer"></span>
                      <ChevronRight size={14} class="faint" />
                    {:else}
                      <span class="entry-icon"><FileText size={16} /></span>
                      <span class="entry-name">{entry.name}</span>
                      <span class="spacer"></span>
                      <span class="entry-size muted tiny">{entry.size ? formatBytes(entry.size) : ''}</span>
                    {/if}
                  </button>
                {/each}
              </div>
            {/if}
          </section>

          {#if !path && data.readme && isDefaultBranch}
            <section class="card readme-card">
              <header class="readme-head">
                <FileText size={16} class="muted" />
                <span class="semibold">{data.readme.name}</span>
                <span class="spacer"></span>
                {#if data.readme.html_url}
                  <button class="btn btn-sm btn-ghost" onclick={() => openExternal(data!.readme!.html_url!)}><ExternalLink size={13} /> View on GitHub</button>
                {/if}
              </header>
              <div class="readme-body">
                <Markdown
                  source={data.readme.content}
                  baseUrl={`https://github.com/${owner}/${repo}/blob/${branch}/${data.readme.path}`}
                  rawBase={`https://raw.githubusercontent.com/${owner}/${repo}/${branch}/${data.readme.path.slice(0, data.readme.path.lastIndexOf('/') + 1)}`}
                />
              </div>
            </section>
          {/if}
        {/if}
      {:else if route.tab === 'issues'}
        {#if route.issue}
          <IssueDetail {owner} {repo} number={route.issue} onback={() => navigate({ ...route, issue: undefined })} />
        {:else}
          <IssuesPanel {owner} {repo} onopen={openIssue} />
        {/if}
      {:else if route.tab === 'pulls'}
        {#if route.pull}
          <PullDetail
            {owner}
            {repo}
            number={route.pull}
            repoMeta={data.repo}
            localPath={local?.path || null}
            onback={() => navigate({ ...route, pull: undefined })}
          />
        {:else}
          <div class="panel-wrap">
            {#if app.user}
              <div class="pr-toolbar">
                <span class="muted small">Review, comment, approve, and merge pull requests without leaving HubLite.</span>
                <span class="spacer"></span>
                <button class="btn btn-primary btn-sm" onclick={openNewPr} disabled={openingPr}>
                  <Plus size={14} /> New pull request
                </button>
              </div>
            {/if}
            <PullsPanel {owner} {repo} onopen={openPull} />
          </div>
        {/if}
      {/if}
    </div>
  </div>
{/if}

<style>
  .repo-page { padding-top: 20px; }
  .repo-head { display: flex; flex-direction: column; gap: 7px; margin-bottom: 14px; }
  .repo-title-row { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; }
  .repo-title-row h1 { font-size: 20px; letter-spacing: -0.01em; }
  .crumb-link { background: none; border: none; padding: 0; font: inherit; color: var(--accent); cursor: pointer; font-size: 15px; }
  .crumb-link.muted { color: var(--muted); }
  .crumb-link:hover { text-decoration: underline; }
  .crumb-link.current { color: var(--text); font-weight: 600; text-decoration: none; cursor: default; }
  .slash { color: var(--faint); font-size: 16px; }
  .repo-desc { color: var(--muted); font-size: 13.5px; max-width: 820px; }
  .repo-meta-row { display: flex; align-items: center; flex-wrap: wrap; gap: 14px; font-size: 12.5px; color: var(--muted); margin-top: 2px; }
  .meta-item { display: inline-flex; align-items: center; gap: 5px; }
  .meta-item.linkish { background: none; border: none; padding: 0; color: var(--muted); cursor: pointer; font-size: 12.5px; }
  .meta-item.linkish:hover { color: var(--text); }
  .lang-dot { width: 10px; height: 10px; border-radius: 50%; background: hsl(var(--h) 55% 55%); display: inline-block; }
  .local-btn { color: var(--green); border-color: color-mix(in srgb, var(--green) 40%, var(--border)); }
  .local-btn:hover { background: var(--green-bg) !important; border-color: var(--green) !important; }
  .repo-tabs { margin-top: 2px; }
  .tab-body { padding-top: 16px; }
  .code-toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; }
  .branch-select { display: inline-flex; align-items: center; gap: 6px; height: 32px; padding: 0 8px 0 10px; border: 1px solid var(--border); border-radius: 7px; background: var(--panel); }
  .branch-native { background: transparent; border: none; outline: none; font-size: 13px; font-weight: 600; color: var(--text); cursor: pointer; max-width: 240px; }
  .branch-native option { background: var(--panel); color: var(--text); }
  .breadcrumbs { display: flex; align-items: center; gap: 5px; flex-wrap: wrap; font-size: 13px; min-width: 0; }
  .breadcrumbs .crumb-link { font-size: 13px; }
  .entries-card { overflow: hidden; }
  .entries-head { display: flex; align-items: center; gap: 8px; padding: 8px 12px; background: var(--panel); border-bottom: 1px solid var(--border-muted); min-height: 40px; }
  .entry-list { display: flex; flex-direction: column; }
  .entry-row { display: flex; align-items: center; gap: 9px; width: 100%; padding: 8px 13px; border: none; border-bottom: 1px solid var(--border-muted); background: transparent; color: var(--text); cursor: pointer; text-align: left; font-size: 13.5px; }
  .entry-row:last-child { border-bottom: none; }
  .entry-row:hover { background: var(--panel); }
  .entry-icon { display: inline-flex; align-items: center; color: var(--faint); flex: 0 0 auto; }
  .entry-icon.dir { color: var(--accent); }
  .entry-name { font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .entry-size { flex: 0 0 auto; padding-right: 6px; }
  .readme-card { margin-top: 16px; overflow: hidden; }
  .readme-head { display: flex; align-items: center; gap: 8px; padding: 9px 14px; background: var(--panel); border-bottom: 1px solid var(--border-muted); font-size: 13px; }
  .readme-body { padding: 20px 24px 24px; font-size: 14px; }
  .file-view-card { overflow: hidden; }
  .file-view-head { display: flex; align-items: center; gap: 8px; padding: 8px 10px; background: var(--panel); border-bottom: 1px solid var(--border-muted); min-width: 0; }
  .file-path { font-family: var(--mono); font-size: 12.5px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
  .image-wrap { padding: 24px; display: flex; justify-content: center; background: var(--bg-inset); }
  .image-wrap img { max-width: 100%; max-height: 70vh; border-radius: 6px; }
  .file-notice { display: flex; align-items: center; gap: 12px; padding: 28px 22px; color: var(--muted); }
  .code-view-wrap { overflow-x: auto; background: var(--bg); }
  .code-table { border-collapse: collapse; width: 100%; font-family: var(--mono); font-size: 12.5px; line-height: 1.6; }
  .code-table td { padding: 0 10px; vertical-align: top; }
  .code-table .ln { width: 52px; min-width: 52px; text-align: right; color: var(--faint); user-select: none; font-size: 11.5px; border-right: 1px solid var(--border-muted); padding: 0 10px 0 4px; background: var(--bg-inset); position: sticky; left: 0; }
  .code-table .cl { white-space: pre; }
  .line-text { display: inline; }
  .file-more { padding: 10px 14px; border-top: 1px solid var(--border-muted); background: var(--panel); text-align: center; }
  .panel-wrap { display: flex; flex-direction: column; gap: 12px; }
  .pr-toolbar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
</style>
