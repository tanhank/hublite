<script lang="ts">
  import { onMount } from 'svelte';
  import {
    Plus, Star, Lock, RefreshCw, GitBranch, HardDrive, FolderGit2, KeyRound, ArrowUpRight, Sparkles, CircleAlert,
  } from '@lucide/svelte';
  import { call, errText } from '../bridge';
  import {
    app, openRepo, openAddRepo, openSettings, openLocalFolder, openShelf, cloneRepo, toast, localFor, applyBootstrap,
  } from '../app.svelte';
  import { compactNumber, repoHue, timeAgo } from '../format';
  import type { HomeData } from '../types';
  import WorkList from '../components/WorkList.svelte';
  import Avatar from '../components/Avatar.svelte';

  let data = $state<HomeData | null>(null);
  let loading = $state(true);
  let error = $state<string | null>(null);
  let loadedOnce = $state(false);
  let loadSeq = 0;

  async function load(silent = false) {
    if (!app.user && !app.hasToken) {
      data = null;
      error = null;
      loading = false;
      return;
    }
    const id = ++loadSeq;
    if (!silent) loading = true;
    error = null;
    try {
      const result = await call<HomeData>('home.load');
      if (id !== loadSeq) return;
      data = result;
      loadedOnce = true;
      // home.load also returns fresh bootstrap data (including remembered
      // repos), so no second app.bootstrap round trip is needed here.
      if (result.bootstrap) applyBootstrap(result.bootstrap);
    } catch (err) {
      if (id !== loadSeq) return;
      error = errText(err);
      if (!loadedOnce) data = null;
    } finally {
      if (id === loadSeq) loading = false;
    }
  }

  onMount(() => {
    load();
    const refresh = () => load(true);
    const authChanged = () => {
      data = null;
      loadedOnce = false;
      load();
    };
    window.addEventListener('hublite:refresh', refresh);
    window.addEventListener('hublite:auth-changed', authChanged);
    return () => {
      window.removeEventListener('hublite:refresh', refresh);
      window.removeEventListener('hublite:auth-changed', authChanged);
    };
  });

  const greeting = $derived.by(() => {
    const h = new Date().getHours();
    return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening';
  });
  const displayName = $derived(app.user?.name?.split(' ')[0] || app.user?.login || 'there');

  function openRecent(owner: string, name: string) {
    openRepo(owner, name);
  }

  function openLocal(l: (typeof app.locals)[number]) {
    if (l.full_name && l.owner && l.repo) {
      openRepo(l.owner, l.repo);
      openShelf(l.path);
    } else {
      openShelf(l.path);
    }
  }
</script>

<div class="page home">
  {#if app.bootError}
    <div class="error-box mb-16"><CircleAlert size={16} /><span>{app.bootError}</span></div>
  {/if}

  {#if loading && !data}
    <div class="home-head">
      <div>
        <div class="skeleton" style="width:210px;height:26px"></div>
        <div class="skeleton mt-8" style="width:320px;height:14px"></div>
      </div>
    </div>
    <div class="home-grid">
      <div class="col-main">
        {#each [1, 2, 3] as _}
          <div class="card" style="padding:16px">
            <div class="skeleton" style="width:160px;height:16px"></div>
            <div class="skeleton mt-12" style="width:82%;height:13px"></div>
            <div class="skeleton mt-8" style="width:64%;height:13px"></div>
          </div>
        {/each}
      </div>
      <div class="col-side"><div class="card" style="padding:16px"><div class="skeleton" style="width:140px;height:16px"></div><div class="skeleton mt-12" style="height:56px"></div></div></div>
    </div>
  {:else if data}
    <div class="home-head">
      <div>
        <h1>{greeting}, {displayName} <span class="wave">👋</span></h1>
        <p class="muted">Your open work across GitHub. Pick up right where you left off.</p>
      </div>
      <div class="row">
        <button class="btn" onclick={() => load()} title="Reload dashboard"><RefreshCw size={14} /> Refresh</button>
        <button class="btn btn-primary" onclick={openAddRepo}><Plus size={15} /> Add repository</button>
      </div>
    </div>

    {#if error}
      <div class="error-box mb-16"><CircleAlert size={16} /><div class="grow"><strong>Couldn't refresh your dashboard.</strong> {error}</div><button class="btn btn-sm" onclick={() => load()}>Retry</button></div>
    {/if}

    <div class="home-grid">
      <div class="col-main">
        <WorkList kind="review" title="Review requested" subtitle="Waiting on you" items={data.review_requested} emptyText="Nothing is waiting on your review. Enjoy the quiet." />
        <WorkList kind="pull" title="Your pull requests" subtitle="Open" items={data.your_pulls} emptyText="You don't have any open pull requests." />
        <WorkList kind="issue" title="Assigned issues" subtitle="Open" items={data.assigned_issues} emptyText="No open issues are assigned to you." />
      </div>

      <div class="col-side">
        <section class="card side-card">
          <div class="side-head">
            <h3>Recent repositories</h3>
            <button class="btn btn-ghost btn-sm btn-icon" onclick={openAddRepo} title="Add repository"><Plus size={15} /></button>
          </div>
          {#if data.recent_repos.length === 0}
            <div class="side-empty">No repositories yet.</div>
          {:else}
            <div class="repo-cards">
              {#each data.recent_repos as r (r.full_name)}
                <button class="repo-card" onclick={() => openRecent(r.owner.login, r.name)}>
                  <Avatar login={r.owner.login} size={26} />
                  <span class="grow">
                    <span class="repo-full truncate">{r.full_name}</span>
                    {#if r.description}<span class="repo-desc clamp-2">{r.description}</span>{/if}
                    <span class="repo-meta">
                      {#if r.language}<span class="lang-dot" style={`--h:${repoHue(r.language)}`}></span><span>{r.language}</span>{/if}
                      <span><Star size={11} /> {compactNumber(r.stargazers_count)}</span>
                      {#if r.private}<span><Lock size={11} /> Private</span>{/if}
                    </span>
                  </span>
                </button>
              {/each}
            </div>
          {/if}
          <button class="see-all" onclick={openAddRepo}>Browse all repositories <ArrowUpRight size={13} /></button>
        </section>

        {#if app.locals.length > 0}
          <section class="card side-card">
            <div class="side-head">
              <h3>Local clones</h3>
              <button class="btn btn-ghost btn-sm btn-icon" onclick={openLocalFolder} title="Open a local folder"><FolderGit2 size={14} /></button>
            </div>
            <div class="locals">
              {#each app.locals as l (l.path)}
                <button class="local-row" onclick={() => openLocal(l)} title={l.path}>
                  {#if l.full_name}<GitBranch size={14} class="muted" />{:else}<HardDrive size={14} class="muted" />{/if}
                  <span class="grow truncate">
                    <span class="local-name truncate">{l.full_name || l.name}</span>
                    <span class="local-path truncate">{l.path}</span>
                  </span>
                  <span class="open-local">Changes</span>
                </button>
              {/each}
            </div>
          </section>
        {/if}
      </div>
    </div>
  {:else}
    <div class="welcome">
      <div class="welcome-card card">
        <div class="welcome-icon"><Sparkles size={24} /></div>
        <h1>GitHub, without the browser tab.</h1>
        {#if app.authError}
          <div class="error-box mb-16" style="text-align:left">
            <CircleAlert size={15} />
            <div class="grow">{app.authError}</div>
          </div>
        {/if}
        <p class="muted welcome-lead">
          Browse repositories, triage issues, review pull requests, and commit local changes from one fast window.
          Sign in once to see your work here.
        </p>
        <div class="welcome-actions">
          <button class="btn btn-primary" onclick={openSettings}><KeyRound size={15} /> Connect GitHub</button>
          <button class="btn" onclick={openAddRepo}><FolderGit2 size={15} /> Open a repository</button>
          <button class="btn" onclick={openLocalFolder}><HardDrive size={15} /> Open local folder</button>
        </div>
        <div class="welcome-hint muted small">
          HubLite also picks up an existing <span class="code-inline">gh auth login</span> automatically. Tokens stay in your system keychain and are never shown to the interface.
        </div>
        {#if app.locals.length > 0}
          <div class="welcome-locals">
            <div class="tiny faint semibold">YOUR LOCAL CLONES</div>
            {#each app.locals as l (l.path)}
              <button class="welcome-local" onclick={() => openLocal(l)}>
                <HardDrive size={14} /><span class="semibold">{l.full_name || l.name}</span><span class="muted small truncate">{l.path}</span>
              </button>
            {/each}
          </div>
        {/if}
      </div>
      <div class="welcome-features">
        <div class="feat"><span class="feat-icon blue"><GitBranch size={16} /></span><div><strong>Real local git</strong><div class="muted small">Stage, commit, branch, fetch, pull and push through your own git.</div></div></div>
        <div class="feat"><span class="feat-icon green"><Star size={16} /></span><div><strong>GitHub-shaped</strong><div class="muted small">Repos, code, issues and pull requests laid out the way you already know.</div></div></div>
        <div class="feat"><span class="feat-icon purple"><Sparkles size={16} /></span><div><strong>Actually lightweight</strong><div class="muted small">Svelte UI in the system webview, Python bridge, no bundled browser.</div></div></div>
      </div>
    </div>
  {/if}
</div>

<style>
  .home-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; margin-bottom: 20px; flex-wrap: wrap; }
  .home-head h1 { font-size: 23px; letter-spacing: -0.02em; }
  .home-head p { margin-top: 4px; font-size: 13.5px; }
  .wave { font-size: 20px; }
  .home-grid { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: 20px; align-items: start; }
  .col-main { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
  .col-side { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
  .side-card { overflow: hidden; }
  .side-head { display: flex; align-items: center; justify-content: space-between; padding: 11px 14px; border-bottom: 1px solid var(--border-muted); background: var(--panel); }
  .side-head h3 { font-size: 13px; }
  .side-empty { padding: 20px 14px; color: var(--muted); font-size: 13px; text-align: center; }
  .repo-cards { display: flex; flex-direction: column; }
  .repo-card { display: flex; align-items: flex-start; gap: 10px; padding: 12px 14px; background: transparent; border: none; border-bottom: 1px solid var(--border-muted); text-align: left; cursor: pointer; color: inherit; width: 100%; }
  .repo-card:hover { background: var(--panel); }
  .repo-full { display: block; font-weight: 600; font-size: 13px; color: var(--text); }
  .repo-desc { display: block; margin-top: 3px; font-size: 12px; color: var(--muted); line-height: 1.45; }
  .repo-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; margin-top: 7px; font-size: 11.5px; color: var(--faint); }
  .repo-meta span { display: inline-flex; align-items: center; gap: 4px; }
  .lang-dot { width: 8px; height: 8px; border-radius: 50%; background: hsl(var(--h) 55% 55%); }
  .see-all { display: flex; align-items: center; justify-content: center; gap: 5px; width: 100%; padding: 10px; border: none; background: transparent; color: var(--accent); font-size: 12.5px; font-weight: 500; cursor: pointer; }
  .see-all:hover { background: var(--panel); }
  .locals { display: flex; flex-direction: column; }
  .local-row { display: flex; align-items: center; gap: 9px; padding: 9px 14px; border: none; border-bottom: 1px solid var(--border-muted); background: transparent; cursor: pointer; text-align: left; color: inherit; width: 100%; }
  .local-row:last-child { border-bottom: none; }
  .local-row:hover { background: var(--panel); }
  .local-name { display: block; font-size: 12.5px; font-weight: 600; }
  .local-path { display: block; font-size: 11px; color: var(--faint); margin-top: 1px; }
  .open-local { font-size: 11px; color: var(--accent); flex: 0 0 auto; }
  .welcome { max-width: 850px; margin: 4vh auto 0; }
  .welcome-card { padding: 36px 38px 30px; text-align: center; background: linear-gradient(180deg, color-mix(in srgb, var(--accent) 8%, var(--card)), var(--card) 55%); }
  .welcome-icon { width: 52px; height: 52px; border-radius: 14px; display: grid; place-items: center; margin: 0 auto 16px; color: #fff; background: linear-gradient(135deg, #2f81f7, #8250df); box-shadow: 0 6px 20px rgba(47, 129, 247, 0.35); }
  .welcome h1 { font-size: 27px; letter-spacing: -0.025em; }
  .welcome-lead { max-width: 560px; margin: 10px auto 0; font-size: 14px; line-height: 1.65; }
  .welcome-actions { display: flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 9px; margin-top: 22px; }
  .welcome-hint { max-width: 560px; margin: 18px auto 0; line-height: 1.6; }
  .welcome-locals { margin-top: 24px; padding-top: 18px; border-top: 1px solid var(--border-muted); text-align: left; display: flex; flex-direction: column; gap: 6px; }
  .welcome-local { display: flex; align-items: center; gap: 8px; padding: 8px 10px; border-radius: 7px; background: var(--panel); border: 1px solid var(--border-muted); cursor: pointer; color: inherit; width: 100%; text-align: left; }
  .welcome-local:hover { border-color: var(--border-strong); }
  .welcome-features { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; margin-top: 18px; }
  .feat { display: flex; align-items: flex-start; gap: 10px; padding: 13px 14px; border: 1px solid var(--border-muted); border-radius: 10px; background: var(--card); }
  .feat strong { font-size: 12.5px; }
  .feat .small { line-height: 1.5; margin-top: 2px; }
  .feat-icon { width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; flex: 0 0 auto; }
  .feat-icon.blue { background: var(--accent-soft); color: var(--accent); }
  .feat-icon.green { background: var(--green-bg); color: var(--green); }
  .feat-icon.purple { background: var(--purple-bg); color: var(--purple); }
  @media (max-width: 1120px) {
    .home-grid { grid-template-columns: minmax(0, 1fr) 292px; }
  }
  @media (max-width: 980px) {
    .home-grid { grid-template-columns: minmax(0, 1fr); }
    .col-side { order: -1; }
  }
</style>
