/**
 * `withBase` under a non-empty base path (subpath deployments). The rest of
 * the client suite runs with the default `base = ''`, which already pins the
 * identity behaviour at the root — this file mocks the base to a prefix and
 * pins the gluing rules.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

const network = vi.hoisted(() => {
	const mock = vi.fn<typeof fetch>();
	globalThis.fetch = mock;
	return mock;
});
vi.mock('$lib/auth/dpop-proof', () => ({
	buildDpopProof: vi.fn(async () => null),
	updateNonceFromResponse: vi.fn(),
	isDpopNonceChallenge: () => false
}));
vi.mock('$lib/api/csrf', () => ({ getCsrfHeaders: () => ({}) }));

vi.mock('$app/paths', () => ({ base: '/enoiko' }));

import { apiFetch, withBase } from './client';
import { renamePerson } from './generated/openapi/sdk.gen';
import { fetchAsset } from '$lib/utils/assets';

beforeEach(() => {
	network.mockReset();
	network.mockResolvedValue(Response.json({}));
});

describe('withBase under base=/enoiko', () => {
	it('prefixes root-relative paths', () => {
		expect(withBase('/api/files/123')).toBe('/enoiko/api/files/123');
		expect(withBase('/login?source=session_expired')).toBe('/enoiko/login?source=session_expired');
	});

	it('never double-prefixes', () => {
		expect(withBase('/enoiko/api/files/123')).toBe('/enoiko/api/files/123');
		expect(withBase('/enoiko')).toBe('/enoiko');
	});

	it('leaves absolute URLs untouched', () => {
		expect(withBase('https://example.com/api/x')).toBe('https://example.com/api/x');
	});

	it('does not treat a lookalike prefix as already prefixed', () => {
		// `/oxicloudfoo` is a DIFFERENT root-relative path, not the base —
		// it must still be prefixed.
		expect(withBase('/oxicloudfoo/api')).toBe('/enoiko/oxicloudfoo/api');
	});
});

describe('requests under base=/enoiko', () => {
	it('prefixes endpoint requests and session refresh without doubling the base', async () => {
		network.mockResolvedValueOnce(new Response(null, { status: 401 }));
		await apiFetch('/enoiko/api/people');
		expect(
			network.mock.calls.map(([input]) =>
				typeof input === 'string'
					? input
					: new URL(input instanceof URL ? input.href : input.url).pathname
			)
		).toEqual(['/enoiko/api/people', '/enoiko/api/auth/refresh', '/enoiko/api/people']);
	});
	it('prefixes generated SDK operations', async () => {
		await renamePerson({ path: { id: 'person' }, body: { name: 'Alice' } });
		const [input, init] = network.mock.calls[0];
		expect(new Request(input, init).url).toBe(`${location.origin}/enoiko/api/people/person`);
	});
	it('prefixes static assets once and rejects prefixed API paths', async () => {
		await fetchAsset('/locales/en.json');
		expect(network).toHaveBeenLastCalledWith('/enoiko/locales/en.json', undefined);
		await fetchAsset('/enoiko/locales/en.json');
		expect(network).toHaveBeenLastCalledWith('/enoiko/locales/en.json', undefined);
		expect(() => fetchAsset('/enoiko/api/files')).toThrow('API requests must use');
	});
});
