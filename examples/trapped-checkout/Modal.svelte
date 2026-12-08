<script>
  let open = true;
  function confirmPurchase() {}
</script>

{#if open}
  <div role="dialog" aria-modal="true" aria-label="Order confirmation">
    <h2>Confirm purchase</h2>
    <div id="pay" role="button" on:click={() => confirmPurchase()}>Pay now</div>
    <div role="button" on:click={() => { open = false; }}>Cancel</div>
  </div>
{/if}
