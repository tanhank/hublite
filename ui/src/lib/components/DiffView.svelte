<script lang="ts">
  import type { Hunk } from '../types';

  let { hunks = [], maxLines = 800 }: { hunks?: Hunk[]; maxLines?: number } = $props();

  type Row = { kind: 'ctx' | 'add' | 'del' | 'hunk'; old_no: number | null; new_no: number | null; text: string };

  const built = $derived.by(() => {
    const rows: Row[] = [];
    let hidden = 0;
    for (const hunk of hunks) {
      rows.push({
        kind: 'hunk',
        old_no: null,
        new_no: null,
        text: `@@ -${hunk.old_start},${hunk.old_lines} +${hunk.new_start},${hunk.new_lines} @@${hunk.header ? ' ' + hunk.header : ''}`,
      });
      for (const line of hunk.lines) {
        if (rows.length >= maxLines) {
          hidden += 1;
          continue;
        }
        rows.push({ kind: line.kind, old_no: line.old_no, new_no: line.new_no, text: line.text });
      }
    }
    return { rows, hidden };
  });
</script>

<div class="diff-wrap">
  <table class="diff-table">
    <tbody>
      {#each built.rows as row, i (i)}
        {#if row.kind === 'hunk'}
          <tr class="diff-hunk"><td colspan="3">{row.text}</td></tr>
        {:else}
          <tr class:diff-line-add={row.kind === 'add'} class:diff-line-del={row.kind === 'del'}>
            <td class="ln">{row.old_no ?? ''}</td>
            <td class="ln">{row.new_no ?? ''}</td>
            <td class="code"><span class="diff-marker">{row.kind === 'add' ? '+' : row.kind === 'del' ? '−' : ' '}</span>{row.text || ' '}</td>
          </tr>
        {/if}
      {/each}
    </tbody>
  </table>
  {#if built.hidden > 0}
    <div class="diff-more muted small">… {built.hidden} more lines hidden for speed. Open the file on GitHub to see everything.</div>
  {/if}
</div>

<style>
  .diff-more { padding: 8px 12px; border-top: 1px solid var(--border-muted); font-family: var(--sans); background: var(--panel); }
</style>
