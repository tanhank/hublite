<script lang="ts">
  import { House, Plus, Lock, Settings, HardDrive, GitBranch, Zap, FolderGit2 } from '@lucide/svelte';
  import { app, openHome, openRepo, openAddRepo, openSettings, openShelf, navigate } from '../app.svelte';
  import { repoHue } from '../format';
  import Avatar from './Avatar.svelte';

  function openLocal(l: (typeof app.locals)[number]) {
    if (l.full_name && l.owner && l.repo) {
      openRepo(l.owner, l.repo);
      openShelf(l.path);
    } else {
      navigate({ name: 'local', path: l.path, label: l.name });
      openShelf(l.path);
    }
  }

  function isRepoActive(owner: string, name: string): boolean {
    return app.route.name === 'repo' && app.route.owner === owner && app.route.repo === name;
  }

  function isLocalActive(path: string): boolean {
    if (app.route.name === 'local' && app.route.path === path) return true;
    if (app.shelf.open && app.shelf.path === path) return true;
    return false;
  }
</script>

<aside class="sidebar">
  <button class="brand" onclick={openHome} title="HubLite home">
    <span class="brand-mark"><Zap size={16} strokeWidth={2.4} /></span>
    <span class="brand-name">HubLite</span>
    <span class="brand-tag">for GitHub</span>
  </button>

  <nav class="nav">
    <button class="nav-item" class:active={app.route.name === 'home'} onclick={openHome}>
      <House size={16} />
      <span>Home</span>
    </button>
  </nav>

  <div class="section-head">
    <span>Repositories</span>
    <button class="add-btn" onclick={openAddRepo} title="Add or open a repository" aria-label="Add repository">
      <Plus size={15} />
    </button>
  </div>

  <div class="scroll">
    {#if app.recent.length === 0}
      <div class="side-empty">
        No repositories yet.
        <button class="link-button" onclick={openAddRepo}>Add one</button>
      </div>
    {:else}
      {#each app.recent as r (r.full_name)}
        <button class="repo-item" class:active={isRepoActive(r.owner, r.name)} onclick={() => openRepo(r.owner, r.name)} title={r.full_name}>
          <span class="repo-dot" style={`--h:${repoHue(r.full_name)}`}>
            <Avatar login={r.owner} size={18} />
          </span>
          <span class="repo-label truncate">{r.name}</span>
          {#if r.private}<Lock size={11} class="muted" />{/if}
        </button>
      {/each}
    {/if}

    {#if app.locals.length > 0}
      <div class="section-head local-head">
        <span>Local clones</span>
        <span class="badge-count">{app.locals.length}</span>
      </div>
      {#each app.locals as l (l.path)}
        <button class="repo-item local-item" class:active={isLocalActive(l.path)} onclick={() => openLocal(l)} title={l.path}>
          {#if l.full_name}
            <GitBranch size={14} class="muted" />
            <span class="repo-label truncate">{l.full_name.split('/')[1]}</span>
          {:else}
            <HardDrive size={14} class="muted" />
            <span class="repo-label truncate">{l.name}</span>
          {/if}
          {#if l.full_name}<span class="local-tag">local</span>{/if}
        </button>
      {/each}
    {/if}
  </div>

  <div class="foot">
    <button class="user-row" onclick={openSettings} title="Account & settings">
      <Avatar user={app.user} login={app.user?.login || ''} size={26} />
      <span class="user-text">
        <span class="user-login truncate">{app.user ? app.user.login : 'Not signed in'}</span>
        <span class="user-sub truncate">{app.user ? app.user.name || 'GitHub account' : 'Add a token in Settings'}</span>
      </span>
      <Settings size={15} class="muted" />
    </button>
  </div>
</aside>

<style>
  .sidebar {
    width: 236px; flex: 0 0 236px; height: 100%; background: var(--sidebar);
    border-right: 1px solid var(--border); display: flex; flex-direction: column;
    padding: 13px 9px 9px; min-height: 0;
  }
  .brand { display: flex; align-items: center; gap: 8px; padding: 4px 7px 13px; background: none; border: none; cursor: pointer; text-align: left; color: var(--text); }
  .brand-mark { width: 27px; height: 27px; border-radius: 8px; display: grid; place-items: center; color: #fff; background: linear-gradient(135deg, #2f81f7, #8250df); box-shadow: 0 2px 8px rgba(47, 129, 247, 0.35); }
  .brand-name { font-weight: 700; font-size: 15.5px; letter-spacing: -0.01em; }
  .brand-tag { font-size: 10.5px; color: var(--faint); margin-left: auto; font-weight: 500; }
  .nav { display: flex; flex-direction: column; gap: 2px; }
  .nav-item { display: flex; align-items: center; gap: 9px; height: 34px; padding: 0 9px; border: none; border-radius: 7px; background: transparent; color: var(--muted); cursor: pointer; font-size: 13.5px; font-weight: 500; text-align: left; }
  .nav-item:hover { background: var(--panel); color: var(--text); }
  .nav-item.active { background: var(--panel-2); color: var(--text); font-weight: 600; }
  .section-head { display: flex; align-items: center; justify-content: space-between; padding: 16px 8px 6px; font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.055em; color: var(--faint); }
  .add-btn { display: grid; place-items: center; width: 22px; height: 22px; border-radius: 5px; border: none; background: transparent; color: var(--muted); cursor: pointer; }
  .add-btn:hover { background: var(--panel-2); color: var(--text); }
  .local-head { padding-top: 14px; }
  .scroll { flex: 1; overflow-y: auto; min-height: 0; padding-bottom: 10px; }
  .side-empty { padding: 8px 9px; font-size: 12px; color: var(--muted); line-height: 1.6; }
  .repo-item { display: flex; align-items: center; gap: 8px; width: 100%; height: 33px; padding: 0 8px; border: none; border-radius: 7px; background: transparent; color: var(--muted); cursor: pointer; text-align: left; font-size: 13px; }
  .repo-item:hover { background: var(--panel); color: var(--text); }
  .repo-item.active { background: var(--panel-2); color: var(--text); font-weight: 600; }
  .repo-dot { display: inline-flex; border-radius: 50%; flex: 0 0 auto; box-shadow: 0 0 0 1px color-mix(in srgb, hsl(var(--h) 50% 55%) 50%, var(--border)); }
  .repo-label { flex: 1; min-width: 0; }
  .local-tag { font-size: 9.5px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--faint); font-weight: 600; border: 1px solid var(--border-muted); border-radius: 4px; padding: 1px 4px; }
  .local-item.active .local-tag { color: var(--green); border-color: color-mix(in srgb, var(--green) 40%, transparent); }
  .foot { border-top: 1px solid var(--border-muted); padding-top: 7px; margin-top: 4px; }
  .user-row { display: flex; align-items: center; gap: 9px; width: 100%; padding: 6px 7px; border: none; border-radius: 8px; background: transparent; cursor: pointer; text-align: left; color: var(--text); }
  .user-row:hover { background: var(--panel); }
  .user-text { flex: 1; min-width: 0; display: flex; flex-direction: column; line-height: 1.3; }
  .user-login { font-size: 12.5px; font-weight: 600; }
  .user-sub { font-size: 11px; color: var(--faint); margin-top: 1px; }
</style>
