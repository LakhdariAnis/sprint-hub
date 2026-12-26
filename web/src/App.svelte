<script lang="ts">
  import './theme.css'
  import { keys } from './keys.svelte'
  import { hub } from './hub.svelte'
  import { nav } from './nav.svelte'
  import { dayData } from './day.svelte'
  import { sx } from './settings.svelte'
  import NewChat from './screens/NewChat.svelte'
  import Project from './screens/Project.svelte'
  import Questions from './screens/Questions.svelte'
  import Projects from './screens/Projects.svelte'
  import Step from './screens/Step.svelte'
  import Settings from './screens/Settings.svelte'
  import Usage from './screens/Usage.svelte'
  import Now from './screens/Now.svelte'
  import Tomorrow from './screens/Tomorrow.svelte'
  import SprintReview from './screens/SprintReview.svelte'
  import Review from './screens/Review.svelte'
  import GraphPane from './graph/GraphPane.svelte'
  import { chatAbout } from './chat.svelte'
  import Errors from './Errors.svelte'
  import Confirm from './Confirm.svelte'
  import Form from './Form.svelte'
  import Help from './Help.svelte'
  import Palette from './Palette.svelte'
  import Push from './Push.svelte'
  import ScreenBar from './ScreenBar.svelte'
  import Sidebar from './Sidebar.svelte'
  import StatusLine from './StatusLine.svelte'
  import TopBar from './TopBar.svelte'

  const r = $derived(nav.route)
</script>

<div class="app">
  <Help />
  <Confirm />
  <Form />
  <Errors />
  {#if keys.push}<Push cancel={() => (keys.push = false)} />{/if}
  <Palette />
  <Sidebar />
  <div class="mn">
    <TopBar />
    <ScreenBar />
    <!-- The event stream reconnects by itself: the first reply from hubd clears this. -->
    {#if hub.live === false}
      <div class="down" role="alert">hubd is not running, so this screen may be out of date. Start it with <code>uv run hubd</code>; this goes away by itself when it is back.</div>
    {/if}
    <!-- data-shown: the hash whose screen is on show (it lags the URL while data loads), for e2e. -->
    <main data-shown={keys.shown}>
      <!-- A plain line, no motion: the next screen is still loading. -->
      {#if nav.slow}<div class="slow"></div>{/if}
      {#if !r}<!-- first load: nothing to keep on show -->
      {:else if r.name === 'chat'}<NewChat id={r.id} />
      {:else if r.name === 'now'}<Now />
      {:else if r.name === 'tomorrow'}{#key dayData.date}<Tomorrow />{/key}
      {:else if r.name === 'questions'}<Questions />
      {:else if r.name === 'review'}<Review />
      {:else if r.name === 'usage'}<Usage />
      {:else if r.name === 'settings'}{#if sx.settings && sx.doctor}<Settings />{:else}<p style="padding: 12px 16px; margin: 0; color: var(--fgd)">Cannot load settings. Is hubd running?</p>{/if}
      {:else if r.name === 'projects'}<Projects />
      {:else if r.name === 'archived'}<Projects archived />
      {:else if r.name === 'project'}<Project project={r.project} />
      {:else if r.name === 'sprintreview'}<SprintReview project={r.project} sprint={r.sprint} />
      {:else if r.name === 'graph'}<GraphPane project={r.project} onask={() => chatAbout(r.project)} />
      {:else}<Step project={r.project} id={r.id} />{/if}
    </main>
    <StatusLine />
  </div>
</div>

<style>
  .app { height: 100%; display: flex; overflow: hidden; }
  .mn { flex: 1; min-width: 0; display: flex; flex-direction: column; overflow: clip; } /* a page slides in from the side */
  main { position: relative; flex: 1; min-height: 0; overflow: auto; background: var(--bg); }
  .down { flex: none; padding: 8px 28px; background: color-mix(in srgb, var(--r) 14%, var(--dk)); border-bottom: 1px solid var(--r); color: var(--r); overflow-wrap: anywhere; }
  .down code { font: 12.5px var(--mono); color: var(--fg); }
  .slow { position: sticky; top: 0; height: 0; border-top: 2px solid var(--b); z-index: 1; }
</style>
