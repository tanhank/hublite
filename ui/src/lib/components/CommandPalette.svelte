<script lang="ts">
  import { onMount } from 'svelte';
  import {
    Search, House, Plus, FolderGit2, Settings, Sun, RefreshCw, GitBranch, HardDrive, Globe, CornerDownLeft,
    ArrowUp, ArrowDown, Moon, ExternalLink, Star,
  } from '@lucide/svelte';
  import { call, errText } from '../bridge';
  import {
    app, closeModal, navigate, openHome, openAddRepo, openSettings, openLocalFolder, openRepo, openShelf, toggleTheme,
  } from '../app.svelte';
  import { compactNumber } from '../format';
  import type { RepoSummary } from '../types';

  type Item = {
    id: string;
    group: string;
    label: string;
    sub?: string;
    hint?: string;
    kind: 'home' | 'add' | 'folder' | 'settings' | 'theme' | 'refresh' | 'recent' | 'local' | 'search';
    run: () => void;
  };

  let query = $state('');
  let active = $state(0);
  let inputEl = $state<HTMLInputElement | null>(null);
  let results = $state<RepoSummary[]>([]);
  let searching = $state(false);
  let searchError = $state<string | null>(null);
  let searchReq = 0;

  onMount(() => {
    inputEl?.focus();
  });

  const direct = $derived.by(() => {
    const m = query.trim().match(/^([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+)$/);
    return m ? { owner: m[1], repo: m[2] } : null;
  });

  $effect(() => {
    const q = query.trim();
    if (q.length < 2) {
      results = [];
      searching = false;
      searchError = null;
      return;
    }
    const id = ++searchReq;
    searching = true;
    const timer = window.setTimeout(async () => {
      try {
        const rows = await call<RepoSummary[]>('repos.search', { q });
        if (id === searchReq) {
          results = rows.slice(0, 8);
          searchError = null;
        }
      } catch (err) {
        if (id === searchReq) {
          results = [];
          searchError = errText(err);
        }
      } finally {
        if (id === searchReq) searching = false;
      }
    }, 320);
    return () => window.clearTimeout(timer);
  });

  const items = $derived.by(() => {
    const q = query.trim().toLowerCase();
    const out: Item[] = [];
    const match = (text: string) => !q || text.toLowerCase().includes(q);

    if (direct && app.user) {
      const { owner, repo } = direct;
      out.push({
        id: `direct:${owner}/${repo}`,
        group: 'Jump to repository',
        label: `${owner}/${repo}`,
        sub: 'Open on GitHub via HubLite',
        kind: 'search',
        run: () => openRepo(owner, repo),
      });
    }

    const actions: Item[] = [
      { id: 'a:home', group: 'Actions', label: 'Go to Home dashboard', kind: 'home', run: () => openHome() },
      { id: 'a:add', group: 'Actions', label: 'Add repository', sub: 'Browse, search, clone, or open a local folder', kind: 'add', run: () => openAddRepo() },
      { id: 'a:folder', group: 'Actions', label: 'Open local folder…', sub: 'Pick a git repository on this computer', kind: 'folder', run: () => { closeModal(); openLocalFolder(); } },
      { id: 'a:refresh', group: 'Actions', label: 'Refresh current view', kind: 'refresh', run: () => window.dispatchEvent(new CustomEvent('hublite:refresh')) },
      { id: 'a:theme', group: 'Actions', label: app.theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme', kind: 'theme', run: () => toggleTheme() },
      { id: 'a:settings', group: 'Actions', label: 'Settings & account', sub: 'Token, theme, shortcuts', kind: 'settings', run: () => openSettings() },
    ];
    for (const a of actions) if (match(a.label) || match(a.sub || '')) out.push(a);

    for (const r of app.locals) {
      const label = r.full_name || r.name;
      if (!match(label) && !match(r.path)) continue;
      out.push({
        id: `l:${r.path}`,
        group: 'Local clones',
        label,
        sub: r.path,
        hint: 'Changes',
        kind: 'local',
        run: () => {
          if (r.full_name && r.owner && r.repo) {
            openRepo(r.owner, r.repo);
            openShelf(r.path);
          } else {
            navigate({ name: 'local', path: r.path, label: r.name });
          }
        },
      });
    }

    for (const r of app.recent) {
      if (!match(r.full_name) && !match(r.name)) continue;
      out.push({
        id: `r:${r.full_name}`,
        group: 'Recent repositories',
        label: r.full_name,
        sub: r.description || undefined,
        kind: 'recent',
        run: () => openRepo(r.owner, r.name),
      });
    }

    for (const r of results) {
      if (direct && `${direct.owner}/${direct.repo}`.toLowerCase() === r.full_name.toLowerCase()) continue;
      out.push({
        id: `s:${r.full_name}`,
        group: 'GitHub search',
        label: r.full_name,
        sub: r.description || undefined,
        hint: `${compactNumber(r.stargazers_count)} ★`,
        kind: 'search',
        run: () => openRepo(r.owner.login, r.name),
      });
    }

    return out;
  });

  const grouped = $derived.by(() => {
    const groups: { name: string; items: Item[] }[] = [];
    for (const item of items) {
      const last = groups[groups.length - 1];
      if (last && last.name === item.group) last.items.push(item);
      else groups.push({ name: item.group, items: [item] });
    }
    return groups;
  });

  $effect(() => {
    // Clamp the active index when the result list changes.
    if (active >= items.length) active = Math.max(0, items.length - 1);
  });

  function run(item: Item | undefined) {
    if (!item) return;
    closeModal();
    item.run();
  }

  function onKey(event: KeyboardEvent) {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      if (items.length) active = (active + 1) % items.length;
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      if (items.length) active = (active - 1 + items.length) % items.length;
    } else if (event.key === 'Enter') {
      event.preventDefault();
      run(items[active]);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      closeModal();
    }
  }

  const activeId = $derived(items[active]?.id || '');
</script>

<div
  class="scrim palette-scrim"
  role="presentation"
  onmousedown={(e) => {
    if (e.target === e.currentTarget) closeModal();
  }}
>
  <div class="palette" role="dialog" aria-modal="true" aria-label="Command palette">
    <div class="palette-input-row">
      <Search size={18} class="muted" />
      <input
        bind:this={inputEl}
        bind:value={query}
        onkeydown={onKey}
        placeholder="Search repositories or jump to anything…"
        spellcheck="false"
        autocomplete="off"
        aria-label="Search commands and repositories"
      />
      {#if searching}<span class="spinner"></span>{/if}
      <kbd class="kbd">Esc</kbd>
    </div>
    <div class="palette-list">
      {#if items.length === 0}
        <div class="palette-empty">
          {#if searching}
            <span class="spinner"></span> Searching GitHub…
          {:else if searchError}
            {searchError}
          {:else if query.trim()}
            No matches for “{query.trim()}”. Try a repository name or <span class="code-inline">owner/repo</span>.
          {:else}
            Start typing to search repositories and commands.
          {/if}
        </div>
      {:else}
        {#each grouped as group (group.name)}
          <div class="palette-group">{group.name}</div>
          {#each group.items as item (item.id)}
            <button
              class="palette-item"
              class:active={activeId === item.id}
              onclick={() => run(item)}
              onmouseenter={() => (active = items.findIndex((x) => x.id === item.id))}
            >
              <span class="item-icon">
                {#if item.kind === 'home'}<House size={15} />
                {:else if item.kind === 'add'}<Plus size={15} />
                {:else if item.kind === 'folder'}<FolderGit2 size={15} />
                {:else if item.kind === 'settings'}<Settings size={15} />
                {:else if item.kind === 'theme'}{#if app.theme === 'dark'}<Sun size={15} />{:else}<Moon size={15} />{/if}
                {:else if item.kind === 'refresh'}<RefreshCw size={15} />
                {:else if item.kind === 'local'}<HardDrive size={15} />
                {:else if item.kind === 'recent'}<GitBranch size={15} />
                {:else}<Globe size={15} />{/if}
              </span>
              <span class="item-text">
                <span class="item-label truncate">{item.label}</span>
                {#if item.sub}<span class="item-sub truncate">{item.sub}</span>{/if}
              </span>
              {#if item.hint}<span class="hint">{item.hint}</span>{/if}
              {#if activeId === item.id}<span class="enter-hint"><CornerDownLeft size={13} /></span>{/if}
            </button>
          {/each}
        {/each}
      {/if}
    </div>
    <div class="palette-foot">
      <span><kbd>↑</kbd> <kbd>↓</kbd> navigate</span>
      <span><kbd>Enter</kbd> open</span>
      <span><kbd>Esc</kbd> close</span>
      <span class="spacer"></span>
      <span>{app.recent.length} recent · {app.locals.length} local</span>
    </div>
  </div>
</div>

<style>
  .palette-scrim { padding-top: 11vh; z-index: 100; }
  .palette-empty { display: flex; align-items: center; justify-content: center; gap: 8px; padding: 26px 16px; color: var(--muted); font-size: 13px; text-align: center; }
  .item-icon { display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; border-radius: 6px; background: var(--panel-2); color: var(--muted); flex: 0 0 auto; }
  .palette-item.active .item-icon { background: var(--accent-soft); color: var(--accent); }
  .item-text { flex: 1; min-width: 0; display: flex; flex-direction: column; line-height: 1.35; }
  .item-label { font-weight: 500; }
  .item-sub { font-size: 11.5px; color: var(--faint); }
  .enter-hint { display: inline-flex; color: var(--faint); }
</style>
