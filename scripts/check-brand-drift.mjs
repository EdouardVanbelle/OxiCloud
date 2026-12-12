#!/usr/bin/env node
// check-brand-drift.mjs — guard the brand mark against silent change.
//
// Fails (exit 1) if the canonical logo SVG or the logo gradient token drift
// from the locked baseline below. The brand is an ownable asset; an accidental
// recolour, a stretched glyph, or a "tweaked" gradient should never sneak in
// via an unrelated PR. If a change IS intentional, update LOCK deliberately
// (with design sign-off) — that diff is the audit trail.
//
//   node scripts/check-brand-drift.mjs
import { readFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const repo = join(dirname(fileURLToPath(import.meta.url)), '..');
const sha16 = (s) => createHash('sha256').update(s).digest('hex').slice(0, 16);

// ── Locked baseline ─────────────────────────────────────────────────────────
// Update INTENTIONALLY when the brand changes (and only then).
const LOCK = {
    // Updated for the Enoiko rebrand. `logo-plain.svg` is GENERATED now —
    // `scripts/helpers/make-brand-assets.py` composes it from
    // `brand/enoiko-mark.svg`, so this hash locks the OUTPUT and the
    // master together: edit either without regenerating, and this fails.
    logoHash: 'a9fa592639dd1d07', // sha256(frontend/static/logo/logo-plain.svg)[:16]
    // `--color-logo-gradient` has NO use sites left: it painted the tile
    // behind the old white-silhouette mark, in the sidebar and on the auth
    // pages. The current mark carries its own disc, so both tiles are gone.
    // The lock stays as a tripwire — if the token reappears behind a logo,
    // that is a deliberate decision and this should make someone say so.
    gradient: 'linear-gradient(135deg, #ff5e3a 0%, #ff8a5c 100%)' // --color-logo-gradient
};

const logo = readFileSync(join(repo, 'frontend/static/logo/logo-plain.svg'), 'utf8');
// Regression pin: extracting themes moved the gradient out of variables.css.
// Read the canonical defaults so the existing lock still checks the same brand.
const vars = readFileSync(join(repo, 'resources/themes/tokens.css'), 'utf8');
const gradMatch = vars.match(/--color-logo-gradient:\s*([^;]+);/);
const gradient = gradMatch ? gradMatch[1].trim().replace(/\s+/g, ' ') : '(token missing!)';

// ── Inlined copies ──────────────────────────────────────────────────────────
// Five consumers cannot use <img src> and carry the glyph in their markup:
// the SPA splash, which paints before any JS runs so the mark is there even
// if a request is still in flight, and the four askama magic-link pages,
// served from routes that do not mount the SPA's static tree.
//
// `scripts/helpers/make-brand-assets.py` writes all five from
// `brand/enoiko-mark.svg`. This asserts they still AGREE — with each other
// and with the master — so editing a master without running
// `just brand-assets` fails here rather than shipping four stale glyphs,
// which is exactly how the previous mark came to differ across sites.
// `app.html` hosts two regions with different content: `brand:glyph` is the
// boot splash, which draws the OUTLINE PATH alone so it matches
// `LoaderMark.svelte` exactly — the two render back to back and any
// difference reads as a flash — and `brand:wordmark` is the no-JavaScript
// brand line. Only the full-mark sites are compared against the mark master.
const INLINE_SITES = [
    'templates/magic_link/page_generic_error.html',
    'templates/magic_link/page_expired_or_used.html',
    'templates/magic_link/page_cross_browser_confirm.html',
    'templates/magic_link/page_resend_confirmation.html'
];
// The wrapper's attributes are per-site on purpose (id, size, aria), so
// compare the glyph BODY only.
// Whitespace-insensitive: prettier reflows `app.html`, and that must not
// read as brand drift.
// NORMALISE FIRST, then strip the tags. Prettier writes the closing tag as
// `</svg\n\t\t\t>` — a newline INSIDE the tag — so a literal `</svg>` strip
// runs before that is repaired and silently leaves it behind, which reads as
// six characters of brand drift.
const normalise = (markup) =>
    markup
        .replace(/\s+/g, ' ')
        .replace(/\s*\/>/g, '/>')
        .replace(/\s+>/g, '>')
        .replace(/>\s+</g, '><')
        .trim();
const glyphBody = (svg) =>
    normalise(svg)
        .replace(/^.*?<svg[^>]*>/, '')
        .replace(/<\/svg>.*$/, '')
        .trim();
const masterBody = glyphBody(readFileSync(join(repo, 'brand/enoiko-mark.svg'), 'utf8').replace(/<title>[\s\S]*?<\/title>/i, ''));

let failed = false;

// The splash carries only the outline, so compare that one `d` against the
// master's — the full-mark comparison below would always disagree.
{
    const html = readFileSync(join(repo, 'frontend/src/app.html'), 'utf8');
    const region = html.match(/<!-- brand:glyph:start -->([\s\S]*?)<!-- brand:glyph:end -->/);
    const masterD = masterBody.match(/<path[^>]*\bd="([^"]+)"/);
    const splashD = region && region[1].match(/<path[^>]*\bd="([^"]+)"/);
    if (!region || !splashD) {
        console.error('\u2716 app.html: brand:glyph region missing or has no path — run `just brand-assets`');
        failed = true;
    } else if (splashD[1] !== masterD[1]) {
        console.error('\u2716 app.html: the boot splash draws a different outline than brand/enoiko-mark.svg.\n    Run `just brand-assets`.');
        failed = true;
    }
}

for (const site of INLINE_SITES) {
    const text = readFileSync(join(repo, site), 'utf8');
    const region = text.match(/<!-- brand:mark:start -->([\s\S]*?)<!-- brand:mark:end -->/);
    if (!region) {
        console.error(`\u2716 ${site}: brand:mark markers missing — run \`just brand-assets\``);
        failed = true;
        continue;
    }
    if (glyphBody(region[1]) !== masterBody) {
        console.error(
            `\u2716 ${site}: inlined mark differs from brand/enoiko-mark.svg.\n` +
            '    Run `just brand-assets` — do not hand-edit the inlined copy.'
        );
        failed = true;
    }
}

const actualLogoHash = sha16(logo);
if (actualLogoHash !== LOCK.logoHash) {
    console.error(`✖ Brand mark drift: logo-plain.svg hash ${actualLogoHash} ≠ locked ${LOCK.logoHash}`);
    failed = true;
}
if (gradient !== LOCK.gradient) {
    console.error(`✖ Logo gradient drift:\n    actual: ${gradient}\n    locked: ${LOCK.gradient}`);
    failed = true;
}

if (failed) {
    console.error(
        '\nThe brand mark or logo gradient changed. If this is intentional, update' +
            '\nLOCK in scripts/check-brand-drift.mjs (with design sign-off).'
    );
    process.exit(1);
}
console.log('✓ Brand mark + logo gradient match the locked baseline.');
