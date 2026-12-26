<script lang="ts">
  import { accountName, moveTo, type Target } from './accounts.svelte'
  import type { Full, Move } from './chat.svelte'

  // What the account of a chat or a step has to say: it is full (who can go on), or the chat moves.
  let { target, full, move }: { target: Target; full?: Full; move?: Move } = $props()
  const going = $derived(move?.state === 'waiting' || move?.state === 'moving')
  const next = $derived(full?.go_on[0])
</script>

{#if move && going}
  <p class="al" role="status">Moving to {accountName(move.to)}…{#if move.reason}&nbsp;{move.reason}{/if}</p>
{:else if full}
  <p class="al" role="status">
    <span>{accountName(full.account)} is full</span>
    {#if next}<button type="button" onclick={() => moveTo(target, next)}>go on with {accountName(next)}</button> <span class="kb">M</span>{:else}<span>· no other account has room</span>{/if}
  </p>
{/if}
{#if move?.state === 'refused'}
  <p class="al" role="status">Not moved to {accountName(move.to)}: {move.reason}</p>
{/if}

<style>
  .al { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 0; padding: 8px 12px; border: 1px solid var(--y); border-radius: 8px; font-size: 13.5px; overflow-wrap: anywhere; }
  button { font: inherit; padding: 2px 10px; border-radius: 6px; border: 1px solid var(--y); background: var(--y); color: var(--bg); font-weight: 600; cursor: pointer; }
</style>
