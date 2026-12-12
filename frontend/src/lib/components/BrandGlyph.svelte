<script lang="ts">
	/**
	 * The Enoiko mark — house outline, connectors, nodes.
	 *
	 * The ONE place the SPA turns the mark into markup. Five routes and
	 * dialogs used to carry their own copy of the path data, which is how the
	 * old cloud glyph survived in six files after the rebrand; they render
	 * this instead.
	 *
	 * `{@html}` is confined here deliberately. The content is
	 * `BRAND_MARK_INNER`, generated at build time by
	 * `scripts/helpers/make-brand-assets.py` from `brand/enoiko-mark.svg` and
	 * committed — it never touches user input, a network response or a route
	 * parameter. Keeping the single unsafe-looking construct in one reviewed
	 * component is worth more than six `eslint-disable` comments nobody reads.
	 */
	import {
		BRAND_MARK_VIEWBOX,
		BRAND_MARK_INNER,
		BRAND_DISC_VIEWBOX,
		BRAND_DISC_INNER
	} from '$lib/icons/brandMark';

	interface Props {
		/** Extra classes for the caller's layout. */
		class?: string;
		/**
		 * An accessible name. Omitted (the default) renders the mark as
		 * decoration — correct when it sits beside the wordmark or a heading
		 * that already names the product.
		 */
		label?: string;
		/**
		 * Draw the mark on its ground disc — the app-icon form, identical in
		 * geometry to `logo-plain.svg`. Use it where the mark sits on a
		 * coloured surface and needs its own ground; the bare mark is for
		 * light backgrounds.
		 */
		disc?: boolean;
	}

	let { class: className = '', label, disc = false }: Props = $props();

	const viewBox = $derived(disc ? BRAND_DISC_VIEWBOX : BRAND_MARK_VIEWBOX);
	const inner = $derived(disc ? BRAND_DISC_INNER : BRAND_MARK_INNER);
</script>

{#if label}
	<svg class={className} {viewBox} role="img" aria-label={label}>
		<!-- eslint-disable-next-line svelte/no-at-html-tags -- build-time constant; see above -->
		{@html inner}
	</svg>
{:else}
	<svg class={className} {viewBox} aria-hidden="true">
		<!-- eslint-disable-next-line svelte/no-at-html-tags -- build-time constant; see above -->
		{@html inner}
	</svg>
{/if}
