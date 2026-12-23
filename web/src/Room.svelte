<script lang="ts">
  import { stepHash, type Profile, type Room } from './now'
  import { CHOICES, choiceName as cap, setProfile } from './profile'

  // Now's line for the PC (1406): the profile, what the runs take and what is free; under it what runs and waits.
  let { room, profile }: { room: Room; profile: Profile } = $props()
  const text = $derived(`${cap(profile.now)} · runs ${room.used} of ${profile.gb} GB${room.free === null ? '' : ` · ${room.free} GB free`}`)
</script>

<section class="room" aria-label="This PC">
  <div class="line"><span class="pc">{text}</span>
    <span class="pick" role="group" aria-label="How much the runs may take">
      {#each CHOICES as c (c)}
        <button type="button" aria-pressed={profile.choice === c} onclick={(e) => (e.currentTarget.blur(), setProfile(c))}>{cap(c)}</button>
      {/each}
      <span class="kb">v</span>
    </span>
  </div>
  {#if room.running.length || room.waiting.length}
    <ul>
      {#each room.running as r (r.project + r.step)}
        <li class="run"><span class="mark" aria-hidden="true">▶</span><a href={stepHash(r.project, r.step)}>{r.project} {r.step}</a> <span>running</span></li>
      {/each}
      {#each room.waiting as w (w.project + w.step)}
        <li class="wait"><span class="mark" aria-hidden="true">◌</span><a href={stepHash(w.project, w.step)}>{w.project} {w.step}</a> <span>{w.reason}</span></li>
      {/each}
    </ul>
  {/if}
</section>

<style>
  .room { flex: none; padding: 0 28px 8px; font: 12.5px var(--mono); color: var(--fg2); display: flex; flex-direction: column; gap: 6px; }
  .line { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; }
  .pc { color: var(--fg); }
  .pick { display: inline-flex; gap: 4px; align-items: center; }
  button { font: inherit; color: var(--fg2); background: none; border: 1px solid var(--mu); border-radius: 5px; padding: 1px 9px; cursor: pointer; }
  button[aria-pressed='true'] { color: var(--bg); background: var(--ac); border-color: var(--ac); }
  ul { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px; max-height: 96px; overflow-y: auto; }
  li { display: flex; gap: 6px; align-items: baseline; min-width: 0; padding: 2px 10px; border-radius: 6px; border: 1px solid var(--sel); overflow-wrap: anywhere; }
  li a { color: var(--fg); white-space: nowrap; }
  .run .mark { color: var(--b); }
  .wait { border-style: dashed; border-color: var(--m); color: var(--m); }
  @container (max-width: 860px) { .room { padding: 0 16px 8px; } }
</style>
