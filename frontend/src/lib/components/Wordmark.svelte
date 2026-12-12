<script lang="ts">
	/**
	 * The `enoiko` wordmark, drawn from the brand master.
	 *
	 * Replaces the hand-split `<span class="brand-oxi">Eno</span>iko`
	 * treatment that stood in four places. That shape had three problems: the
	 * product name was markup rather than type, so each copy could letter it
	 * differently; a tag sat in the middle of the word, so no search for the
	 * brand name could find it (which is how it survived the rename until Ed
	 * read a no-JavaScript page); and it leaned on a webfont to look right.
	 *
	 * The master carries the letters as OUTLINES, so this renders identically
	 * with no font loaded — which is the point on the pages that use it:
	 * login, device pairing, upgrade. The letters inherit `currentColor` so
	 * one asset serves both themes; the dot on the `i` keeps its ember.
	 *
	 * Generated constants, not a file import: `brandMark.ts` is written by
	 * `scripts/helpers/make-brand-assets.py` from `brand/enoiko-wordmark.svg`,
	 * and `check-brand-drift.mjs` fails if they fall out of step.
	 */
	import { BRAND_WORDMARK_VIEWBOX, BRAND_WORDMARK_INNER } from '$lib/icons/brandMark';

	interface Props {
		/**
		 * Rendered height of the SVG BOX, not of the letters.
		 *
		 * The master's viewBox carries ascender/descender space and a 40-unit
		 * margin, so the ink is about 54% of the height you set — measured,
		 * not estimated. Sizing this against another element by its stated
		 * height therefore undershoots badly: next to the 40px sidebar disc,
		 * 3.2rem gives ~28px of actual letters, where 1.7rem gives ~15px and
		 * reads as a caption. Compare ink to ink.
		 *
		 * Width follows the aspect ratio.
		 */
		height?: string;
		/** Extra classes for the caller's layout. */
		class?: string;
	}

	let { height = '1.75rem', class: className = '' }: Props = $props();
</script>

<!-- `role="img"` + the label, because the outlines carry no text node: a
     screen reader would otherwise announce nothing at all. -->
<svg
	class="wordmark {className}"
	viewBox={BRAND_WORDMARK_VIEWBOX}
	style="height: {height}"
	role="img"
	aria-label="Enoiko"
>
	<!-- eslint-disable-next-line svelte/no-at-html-tags -- build-time constant; see above -->
	{@html BRAND_WORDMARK_INNER}
</svg>

<style>
	.wordmark {
		display: block;
		width: auto;
		/* Shrink to fit rather than overflow. The sidebar is resizable down to
		   200px, where the lockup at its chosen size wants more width than
		   there is; without this the wordmark ran under the container's
		   padding and off the edge. `preserveAspectRatio` keeps it
		   undistorted, so a narrow rail simply shows a smaller lockup. */
		max-width: 100%;
		/* Letters are `currentColor`; inheriting it here means a caller
		   changes the wordmark's colour the same way it changes text. */
		color: inherit;
	}
</style>
