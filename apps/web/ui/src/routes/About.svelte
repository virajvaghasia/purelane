<script lang="ts">
  import type { Config } from '../lib/api/client';

  let { config }: { config: Config } = $props();
</script>

<h1>About</h1>
<p>Running {config.model}.</p>
