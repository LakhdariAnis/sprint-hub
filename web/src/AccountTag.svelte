<script lang="ts">
  import { accountName } from './accounts.svelte'
  import { hub } from './hub.svelte'
  import { loadProjects } from './projects'
  import { accountOf, lists } from './store.svelte'

  // The account's colour and name, only where it is not the project's (`claude` without a project).
  let { account, project }: { account?: string | null; project?: string | null } = $props()
  $effect(() => {
    if (project && account && !lists.projects) loadProjects().then((p) => (lists.projects ??= p), () => {})
  })
  const other = $derived(!!account && (!project ? account !== 'claude' : !!lists.projects && account !== accountOf(project)))
  const color = $derived(hub.usage.find((a) => a.account === account)?.color)
</script>

{#if other}<span class="acct" title="Claude account {account}" style:color={color ? `var(--${color})` : undefined}>{accountName(account!)}</span>{/if}

<style>
  .acct { flex: none; font: 600 11px/16px var(--mono); padding: 0 6px; border: 1px solid currentColor; border-radius: 8px; color: var(--fg2); white-space: nowrap; }
</style>
