<script lang="ts">
  import { api, type Config } from './lib/api/client';
  import SiteHeader from './lib/components/SiteHeader.svelte';
  import { router } from './lib/router.svelte';
  import About from './routes/About.svelte';
  import Compare from './routes/Compare.svelte';
  import Explore from './routes/Explore.svelte';
  import RedTeam from './routes/RedTeam.svelte';

  let config = $state<Config | null>(null);
  let failed = $state<string | null>(null);

  api
    .config()
    .then((c) => (config = c))
    .catch((e: Error) => (failed = e.message));
</script>

<SiteHeader {config} />

<main id="main">
  {#if failed}
    <p class="failed" role="alert">{failed}</p>
  {:else if config}
    {#if router.route === '/compare'}
      <Compare {config} />
    {:else if router.route === '/redteam' && config.redteam_enabled}
      <RedTeam {config} />
    {:else if router.route === '/about'}
      <About {config} />
    {:else}
      <Explore {config} />
    {/if}
  {/if}
</main>

<style>
  main {
    max-width: 82rem;
    margin: 0 auto;
    padding: var(--space-4) var(--space-3) var(--space-6);
  }

  .failed {
    max-width: var(--doc-measure);
    padding: var(--space-2);
    background: var(--sheet);
    border-left: 3px solid var(--held);
  }
</style>
