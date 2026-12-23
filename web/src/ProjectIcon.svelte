<script lang="ts">
  // A project's pixel icon in the text colour; its short name when hubd sends none.
  import { hub, shortName } from './hub.svelte'
  import { pixelPath } from './project'

  let { project }: { project: string } = $props()
  const path = $derived(pixelPath(hub.looks[project]?.icon))
</script>

{#if path}<svg viewBox="0 0 9 9" shape-rendering="crispEdges" aria-hidden="true"><path d={path} /></svg>{:else}{shortName(project)}{/if}

<style>
  /* 2 screen pixels per square. */
  svg { display: block; width: 18px; height: 18px; flex: none; fill: currentColor; }
</style>
