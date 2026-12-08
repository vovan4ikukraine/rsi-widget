import { afterEach, describe, expect, it, vi } from 'vitest';
import { FcmService } from './fcm-service';

async function serviceAccountJson(): Promise<string> {
    const key = await crypto.subtle.generateKey(
        {
            name: 'RSASSA-PKCS1-v1_5',
            modulusLength: 2048,
            publicExponent: new Uint8Array([1, 0, 1]),
            hash: 'SHA-256',
        },
        true,
        ['sign']
    );
    const pkcs8 = await crypto.subtle.exportKey('pkcs8', key.privateKey);
    const bytes = new Uint8Array(pkcs8);
    let binary = '';
    for (const byte of bytes) binary += String.fromCharCode(byte);
    const pem = `-----BEGIN PRIVATE KEY-----\n${btoa(binary)}\n-----END PRIVATE KEY-----\n`;
    return JSON.stringify({
        type: 'service_account',
        project_id: 'rsi-test',
        private_key_id: 'key',
        private_key: pem,
        client_email: 'fcm@rsi-test.iam.gserviceaccount.com',
        client_id: '1',
        auth_uri: 'https://accounts.google.com/o/oauth2/auth',
        token_uri: 'https://oauth2.googleapis.com/token',
    });
}

class MemoryKv {
    store = new Map<string, string>();
    async get(key: string, options?: { type?: string }) {
        const raw = this.store.get(key);
        if (raw == null) return null;
        return options?.type === 'json' ? JSON.parse(raw) : raw;
    }
    async put(key: string, value: string) {
        this.store.set(key, value);
    }
    async delete(key: string) {
        this.store.delete(key);
    }
}

function deviceDb(tokens: string[]) {
    return {
        prepare(sql: string) {
            return {
                bind() {
                    return {
                        async all() {
                            if (sql.includes('FROM device')) {
                                return { results: tokens.map((fcm_token) => ({ fcm_token })) };
                            }
                            return { results: [] };
                        },
                        async first() {
                            return tokens.length > 0 ? { user_id: 'user-1' } : null;
                        },
                        async run() {
                            return { success: true };
                        },
                    };
                },
            };
        },
    };
}

function trigger(partial: Record<string, unknown> = {}) {
    return {
        ruleId: 5685,
        userId: 'user-1',
        symbol: 'BTC-USD',
        indicatorValue: 0,
        indicator: 'rsi',
        timeframe: '15m',
        source: 'custom',
        level: 10,
        type: 'cross_down',
        timestamp: Date.now(),
        barTimestamp: Date.now() - 15 * 60 * 1000,
        message: 'RSI crossed level 10 downward (0.0)',
        rsi: 0,
        ...partial,
    };
}

describe('FCM delivery', () => {
    afterEach(() => {
        vi.unstubAllGlobals();
        vi.restoreAllMocks();
    });

    it('skips when the user has no token', async () => {
        const fetchMock = vi.fn();
        vi.stubGlobal('fetch', fetchMock);
        const service = new FcmService(await serviceAccountJson(), 'rsi-test', new MemoryKv() as never, deviceDb([]) as never);
        await service.sendAlert(trigger());
        expect(fetchMock).not.toHaveBeenCalled();
    });

    it('skips a stale detection without calling FCM', async () => {
        const fetchMock = vi.fn();
        vi.stubGlobal('fetch', fetchMock);
        const service = new FcmService(await serviceAccountJson(), 'rsi-test', new MemoryKv() as never, deviceDb(['device-token']) as never);
        await service.sendAlert(trigger({ timestamp: Date.now() - 31 * 60 * 1000 }));
        expect(fetchMock).not.toHaveBeenCalled();
    });

    it('reports acceptance and keeps the notification payload', async () => {
        const fetchMock = vi.fn(async () => new Response('{}', { status: 200 }));
        vi.stubGlobal('fetch', fetchMock);
        const logs: string[] = [];
        vi.spyOn(console, 'log').mockImplementation((message?: unknown) => {
            logs.push(String(message));
        });
        const kv = new MemoryKv();
        kv.store.set('fcm_access_token', JSON.stringify({ token: 'cached-access', expiry: Date.now() + 10 * 60 * 1000 }));
        const service = new FcmService(await serviceAccountJson(), 'rsi-test', kv as never, deviceDb(['device-token']) as never);

        await service.sendAlert(trigger());

        expect(fetchMock).toHaveBeenCalledTimes(1);
        const body = JSON.parse((fetchMock.mock.calls[0][1] as RequestInit).body as string);
        expect(body.message.notification.title).toContain('BTC-USD');
        expect(body.message.android.priority).toBe('high');
        expect(body.message.android.notification.channel_id).toBe('rsi_alerts');
        expect(body.message.android.collapse_key).toBe('alert_5685');
        expect(body.message.token).toBe('device-token');
        expect(logs.some((line) => line.includes('FCM delivery attempted'))).toBe(true);
        expect(logs.some((line) => line.includes('FCM accepted for rule 5685'))).toBe(true);
        expect(logs.join('\n')).not.toContain('device-token');
    });

    it('does not claim success when Firebase rejects the message', async () => {
        const fetchMock = vi.fn(async () => new Response('unavailable', { status: 500 }));
        vi.stubGlobal('fetch', fetchMock);
        const logs: string[] = [];
        const errors: string[] = [];
        vi.spyOn(console, 'log').mockImplementation((message?: unknown) => {
            logs.push(String(message));
        });
        vi.spyOn(console, 'error').mockImplementation((message?: unknown) => {
            errors.push(String(message));
        });
        const kv = new MemoryKv();
        kv.store.set('fcm_access_token', JSON.stringify({ token: 'cached-access', expiry: Date.now() + 10 * 60 * 1000 }));
        const service = new FcmService(await serviceAccountJson(), 'rsi-test', kv as never, deviceDb(['device-token']) as never);

        await service.sendAlert(trigger());

        expect(errors.some((line) => line.includes('FCM rejected for rule 5685'))).toBe(true);
        expect(logs.some((line) => line.includes('FCM accepted for rule 5685'))).toBe(false);
    });

    it('drops the cached access token before retrying a 401', async () => {
        let fcmCalls = 0;
        const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
            if (String(url).includes('oauth2.googleapis.com')) {
                return new Response(JSON.stringify({ access_token: 'fresh-access', expires_in: 3600 }), { status: 200 });
            }
            fcmCalls += 1;
            const auth = new Headers(init?.headers).get('Authorization');
            if (fcmCalls === 1) {
                expect(auth).toBe('Bearer cached-access');
                return new Response(JSON.stringify({ error: { status: 'UNAUTHENTICATED' } }), { status: 401 });
            }
            expect(auth).toBe('Bearer fresh-access');
            return new Response('{}', { status: 200 });
        });
        vi.stubGlobal('fetch', fetchMock);
        vi.spyOn(console, 'log').mockImplementation(() => undefined);
        vi.spyOn(console, 'error').mockImplementation(() => undefined);
        const kv = new MemoryKv();
        kv.store.set('fcm_access_token', JSON.stringify({ token: 'cached-access', expiry: Date.now() + 10 * 60 * 1000 }));
        const service = new FcmService(await serviceAccountJson(), 'rsi-test', kv as never, deviceDb(['device-token']) as never);

        await service.sendAlert(trigger());

        expect(fcmCalls).toBe(2);
        const cached = await kv.get('fcm_access_token', { type: 'json' }) as { token: string };
        expect(cached.token).toBe('fresh-access');
    });
});
