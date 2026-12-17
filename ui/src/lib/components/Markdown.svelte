<script lang="ts">
  import { renderMarkdown } from '../format';
  import { openExternal } from '../bridge';

  let { source = '', baseUrl = '', rawBase = '' }: { source?: string; baseUrl?: string; rawBase?: string } = $props();

  function resolveImage(src: string): string {
    if (!src || /^(?:data:|https?:)/i.test(src)) return src;
    if (src.startsWith('//')) return `https:${src}`;
    try {
      return new URL(src, rawBase || baseUrl || 'https://github.com/').toString();
    } catch {
      return src;
    }
  }

  function resolveLink(href: string): string {
    if (!href || href.startsWith('#')) return href;
    try {
      return new URL(href, baseUrl || 'https://github.com/').toString();
    } catch {
      return href;
    }
  }

  const html = $derived.by(() => {
    const raw = renderMarkdown(source);
    if (!baseUrl && !rawBase) return raw;
    // Rewrite relative URLs so README images actually load from the raw host
    // and relative links resolve against the repository on GitHub.
    const doc = new DOMParser().parseFromString(raw, 'text/html');
    for (const img of Array.from(doc.querySelectorAll('img[src], source[src]'))) {
      img.setAttribute('src', resolveImage(img.getAttribute('src') || ''));
    }
    for (const el of Array.from(doc.querySelectorAll('img[srcset], source[srcset]'))) {
      const fixed = (el.getAttribute('srcset') || '')
        .split(',')
        .map((part) => {
          const [url, ...descriptor] = part.trim().split(/\s+/);
          return [resolveImage(url), ...descriptor].join(' ');
        })
        .join(', ');
      el.setAttribute('srcset', fixed);
    }
    for (const a of Array.from(doc.querySelectorAll('a'))) {
      a.setAttribute('href', resolveLink(a.getAttribute('href') || ''));
    }
    return doc.body.innerHTML;
  });

  let el = $state<HTMLDivElement | null>(null);

  function handleClick(event: MouseEvent) {
    const target = event.target as HTMLElement | null;
    const anchor = target?.closest('a');
    if (!anchor) return;
    const href = anchor.getAttribute('href') || '';
    if (!href || href.startsWith('#')) {
      event.preventDefault();
      return;
    }
    event.preventDefault();
    try {
      const url = new URL(href, baseUrl || 'https://github.com/');
      if (url.protocol === 'http:' || url.protocol === 'https:') openExternal(url.toString());
    } catch {
      /* ignore malformed links */
    }
  }

  $effect(() => {
    const node = el;
    if (!node) return;
    const listener = (event: MouseEvent) => handleClick(event);
    node.addEventListener('click', listener);
    return () => node.removeEventListener('click', listener);
  });
</script>

<div class="markdown" bind:this={el} role="document">
  {@html html}
</div>

<style>
  .markdown {
    line-height: 1.6;
    word-wrap: break-word;
  }
  .markdown :global(> :first-child) { margin-top: 0; }
  .markdown :global(> :last-child) { margin-bottom: 0; }
  .markdown :global(h1), .markdown :global(h2), .markdown :global(h3), .markdown :global(h4) {
    margin: 1.4em 0 0.6em;
    font-weight: 600;
    line-height: 1.25;
  }
  .markdown :global(h1) { font-size: 1.7em; padding-bottom: 0.3em; border-bottom: 1px solid var(--border); }
  .markdown :global(h2) { font-size: 1.35em; padding-bottom: 0.3em; border-bottom: 1px solid var(--border); }
  .markdown :global(h3) { font-size: 1.15em; }
  .markdown :global(h4) { font-size: 1em; }
  .markdown :global(p) { margin: 0.7em 0; }
  .markdown :global(a) { color: var(--accent); text-decoration: none; }
  .markdown :global(a:hover) { text-decoration: underline; }
  .markdown :global(ul), .markdown :global(ol) { padding-left: 1.6em; margin: 0.6em 0; }
  .markdown :global(li) { margin: 0.25em 0; }
  .markdown :global(li > p) { margin: 0.3em 0; }
  .markdown :global(code) {
    font-family: var(--mono);
    font-size: 85%;
    background: var(--code-bg);
    padding: 0.15em 0.38em;
    border-radius: 5px;
  }
  .markdown :global(pre) {
    background: var(--bg-inset);
    border: 1px solid var(--border-muted);
    border-radius: 8px;
    padding: 12px 14px;
    overflow-x: auto;
    margin: 0.8em 0;
    line-height: 1.5;
  }
  .markdown :global(pre code) { background: none; padding: 0; font-size: 85%; }
  .markdown :global(blockquote) {
    margin: 0.8em 0;
    padding: 0 1em;
    color: var(--muted);
    border-left: 3px solid var(--border);
  }
  .markdown :global(table) { border-collapse: collapse; margin: 0.8em 0; display: block; overflow-x: auto; max-width: 100%; }
  .markdown :global(th), .markdown :global(td) { border: 1px solid var(--border); padding: 6px 12px; }
  .markdown :global(th) { background: var(--panel); font-weight: 600; }
  .markdown :global(img) { max-width: 100%; border-radius: 6px; }
  .markdown :global(hr) { border: 0; border-top: 1px solid var(--border); margin: 1.4em 0; }
  .markdown :global(input[type='checkbox']) { margin-right: 0.45em; vertical-align: middle; }
  .markdown :global(kbd) {
    font-family: var(--mono);
    font-size: 80%;
    border: 1px solid var(--border);
    border-bottom-width: 2px;
    border-radius: 5px;
    padding: 0.1em 0.4em;
    background: var(--panel);
  }
</style>
