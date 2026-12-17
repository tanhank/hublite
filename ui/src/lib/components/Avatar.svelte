<script lang="ts">
  import { initials } from '../format';
  import type { GhUser } from '../types';

  let { user = null, login = '', size = 24 }: { user?: Pick<GhUser, 'avatar_url' | 'login' | 'name'> | null; login?: string; size?: number } = $props();
  let failed = $state(false);
  const src = $derived(user?.avatar_url || (login ? `https://github.com/${login}.png?size=${Math.max(64, size * 2)}` : ''));
  const label = $derived(user?.name || user?.login || login || '?');
  $effect(() => {
    // reset the error flag when the avatar source changes
    src;
    failed = false;
  });
</script>

<span
  class="avatar-fallback"
  style={`width:${size}px;height:${size}px;font-size:${Math.max(9, Math.round(size * 0.4))}px`}
  title={label}
>
  {#if src && !failed}
    <img {src} alt="" onerror={() => (failed = true)} />
  {:else}
    {initials(label)}
  {/if}
</span>
