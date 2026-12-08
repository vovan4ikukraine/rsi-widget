import { describe, expect, it } from 'vitest';
import { DataProviderService } from './data-provider-service';
import { candleFromQuote, isUsablePrice } from './yahoo-service';

describe('Yahoo candle validation', () => {
    it('rejects non-finite, zero, and negative prices', () => {
        expect(isUsablePrice(10.5)).toBe(true);
        expect(isUsablePrice(0)).toBe(false);
        expect(isUsablePrice(-1)).toBe(false);
        expect(isUsablePrice(Number.NaN)).toBe(false);
        expect(isUsablePrice(Number.POSITIVE_INFINITY)).toBe(false);
        expect(isUsablePrice(null)).toBe(false);
        expect(isUsablePrice('10')).toBe(false);
    });

    it('drops a quote row with an unusable close', () => {
        expect(candleFromQuote(100, 10, 11, 9, 10.5, 1)?.close).toBe(10.5);
        expect(candleFromQuote(100, 10, 11, 9, 0, 1)).toBeNull();
        expect(candleFromQuote(100, 10, 11, 9, -3, 1)).toBeNull();
        expect(candleFromQuote(100, 10, 11, 9, Number.NaN, 1)).toBeNull();
        expect(candleFromQuote(100, 10, 11, 9, null, 1)).toBeNull();
        expect(candleFromQuote(100, 0, 11, 9, 10, 1)).toBeNull();
    });
});

describe('candle cache', () => {
    function db() {
        const writes: string[] = [];
        let row: { candles_json: string; cached_at: number; provider: string } | null = null;
        return {
            writes,
            setRow(next: typeof row) {
                row = next;
            },
            prepare(sql: string) {
                return {
                    bind(...args: unknown[]) {
                        return {
                            async first() {
                                return row;
                            },
                            async run() {
                                writes.push(sql);
                                if (sql.includes('INSERT INTO candles_cache')) {
                                    row = {
                                        candles_json: args[2] as string,
                                        cached_at: args[3] as number,
                                        provider: args[4] as string,
                                    };
                                }
                                return { success: true, meta: { changes: 1, last_row_id: 1, duration: 0 } };
                            },
                        };
                    },
                };
            },
        };
    }

    it('does not cache an empty Yahoo response', async () => {
        const store = db();
        const yahoo = { getCandles: async () => [] };
        const service = new DataProviderService(yahoo as never, {} as never, store as never);
        const result = await service.getCandles('AAPL', '15m', { limit: 10 });
        expect(result.candles).toEqual([]);
        expect(store.writes.some((sql) => sql.includes('INSERT INTO candles_cache'))).toBe(false);
    });

    it('caches a non-empty response and ignores a stored empty array', async () => {
        const store = db();
        const candles = [{ timestamp: 1, open: 1, high: 1, low: 1, close: 1, volume: 1 }];
        const yahoo = { getCandles: async () => candles };
        const service = new DataProviderService(yahoo as never, {} as never, store as never);
        await service.getCandles('AAPL', '1h', { limit: 10 });
        expect(store.writes.some((sql) => sql.includes('INSERT INTO candles_cache'))).toBe(true);

        store.setRow({ candles_json: '[]', cached_at: Date.now(), provider: 'yahoo' });
        expect(await service.getCachedCandles('AAPL', '1h')).toBeNull();
    });
});
