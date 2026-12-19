import { describe, expect, it } from 'vitest';
import { IndicatorEngine, type AlertRule, type AlertState, type AlertTrigger } from './rsi-engine';

function closes(values: number[], start = 1_700_000_000_000, step = 60_000) {
    return values.map((close, index) => ({
        timestamp: start + index * step,
        open: close,
        high: close,
        low: close,
        close,
        volume: 1,
    }));
}

function rule(partial: Partial<AlertRule> = {}): AlertRule {
    return {
        id: 5685,
        user_id: 'user-1',
        symbol: 'BTC-USD',
        timeframe: '15m',
        indicator: 'rsi',
        period: 1,
        levels: [10, 90],
        levelsWithNull: [10, 90],
        mode: 'cross',
        cooldown_sec: 600,
        active: 1,
        created_at: 1,
        alert_on_close: true,
        source: 'custom',
        ...partial,
    };
}

class MemoryDb {
    states = new Map<number, Record<string, unknown>>();
    events: Array<Record<string, unknown>> = [];

    prepare(sql: string) {
        const self = this;
        return {
            bind(...args: unknown[]) {
                return {
                    async first() {
                        if (sql.includes('alert_state')) {
                            return self.states.get(args[0] as number) ?? null;
                        }
                        return null;
                    },
                    async run() {
                        if (sql.includes('INSERT INTO alert_event')) {
                            self.events.push({
                                rule_id: args[0],
                                ts: args[1],
                                indicator_value: args[2],
                                indicator: args[3],
                                rsi: args[4],
                                level: args[5],
                                side: args[6],
                                bar_ts: args[7],
                                symbol: args[8],
                            });
                        } else if (sql.includes('INSERT INTO alert_state')) {
                            const match = sql.match(/INSERT INTO alert_state \(([^)]+)\)/);
                            const columns = match![1].split(',').map((column) => column.trim());
                            const row: Record<string, unknown> = {};
                            columns.forEach((column, index) => {
                                row[column] = args[index];
                            });
                            const ruleId = row.rule_id as number;
                            self.states.set(ruleId, { ...(self.states.get(ruleId) ?? {}), ...row });
                        }
                        return { success: true };
                    },
                    async all() {
                        return { results: [] };
                    },
                };
            },
        };
    }
}

function engine(db: MemoryDb = new MemoryDb(), provider: Record<string, unknown> = {}) {
    return new IndicatorEngine(db as unknown as D1Database, provider as never);
}

describe('RSI Wilder', () => {
    it('period 1 is 100 on an up bar and 0 on a down bar', () => {
        const calc = engine();
        expect(calc.calculateRsi(closes([10, 11, 12, 13]), 1)).toEqual([100, 100]);
        expect(calc.calculateRsi(closes([10, 11, 10, 9]), 1)).toEqual([0, 0]);
    });

    it('period 7 and 14 stay at the extreme on a one-way market', () => {
        const calc = engine();
        const up = Array.from({ length: 30 }, (_, i) => 100 + i);
        const down = Array.from({ length: 30 }, (_, i) => 200 - i);
        for (const period of [7, 14]) {
            expect(calc.calculateRsi(closes(up), period).every((value) => value === 100)).toBe(true);
            expect(calc.calculateRsi(closes(down), period).every((value) => value === 0)).toBe(true);
        }
    });

    it('a flat series is 100 because both averages are zero', () => {
        const calc = engine();
        const flat = Array.from({ length: 20 }, () => 50);
        expect(calc.calculateRsi(closes(flat), 1).every((value) => value === 100)).toBe(true);
        expect(calc.calculateRsi(closes(flat), 14).every((value) => value === 100)).toBe(true);
    });

    it('period 2 matches the Wilder smoothing step', () => {
        const values = engine().calculateRsi(closes([10, 11, 12, 11, 13]), 2);
        expect(values[0]).toBe(50);
        expect(values[1]).toBeCloseTo(83.33333333333333, 10);
    });

    it('does not alert or store a non-finite RSI', async () => {
        const db = new MemoryDb();
        db.states.set(5685, { rule_id: 5685, last_indicator_value: 40, last_rsi: 40 });
        const calc = engine(db);
        expect(calc.calculateRsi(closes([10, Number.NaN, 11, 12]), 1).every((value) => Number.isFinite(value))).toBe(false);

        const triggers = await calc.checkRule(rule(), closes([10, Number.NaN, 11, 12]));
        expect(triggers).toEqual([]);
        expect(db.events).toEqual([]);
        expect(db.states.get(5685)?.last_indicator_value).toBe(40);
    });
});

describe('crossings, cooldown, and candle identity', () => {
    const calc = engine();

    it('crosses down through the lower level and up through the upper level only', () => {
        const down = calc.checkCrossings(rule(), 0, 100, 5_000, 1_000, 'rsi');
        expect(down.map((trigger) => trigger.type)).toEqual(['cross_down']);
        expect(down[0].timestamp).toBe(5_000);
        expect(down[0].barTimestamp).toBe(1_000);
        expect(down[0].level).toBe(10);

        const up = calc.checkCrossings(rule(), 100, 0, 6_000, 2_000, 'rsi');
        expect(up.map((trigger) => trigger.type)).toEqual(['cross_up']);
        expect(up[0].level).toBe(90);

        const throughLowerUpward = calc.checkCrossings(rule(), 15, 5, 7_000, 3_000, 'rsi');
        expect(throughLowerUpward).toEqual([]);
    });

    it('keeps cooldown clocks separate per side', () => {
        const now = Date.now();
        const state = {
            rule_id: 5685,
            last_fire_ts_lower: now - 1_000,
        } as AlertState;
        const alert = rule({ cooldown_sec: 600 });
        expect(calc.checkCooldownForTrigger(alert, state, { type: 'cross_down' } as AlertTrigger)).toBe(false);
        expect(calc.checkCooldownForTrigger(alert, state, { type: 'cross_up' } as AlertTrigger)).toBe(true);
    });

    it('stores detection time in ts and the candle time in bar_ts', async () => {
        const db = new MemoryDb();
        db.states.set(5685, { rule_id: 5685, last_indicator_value: 50, last_rsi: 50 });
        const candles = closes([10, 11, 12, 9]);
        const before = Date.now();
        const triggers = await engine(db).checkRule(rule(), candles);
        const after = Date.now();

        expect(triggers).toHaveLength(1);
        expect(triggers[0].type).toBe('cross_down');
        expect(db.events).toHaveLength(1);
        const event = db.events[0];
        expect(event.bar_ts).toBe(candles[candles.length - 1].timestamp);
        expect(event.ts).not.toBe(event.bar_ts);
        expect(event.ts as number).toBeGreaterThanOrEqual(before);
        expect(event.ts as number).toBeLessThanOrEqual(after);
        expect(event.symbol).toBe('BTC-USD');
        expect(event.indicator).toBe('rsi');
        expect(event.side).toBe('cross_down');
        expect(event.level).toBe(10);
    });

    it('does not fire the same closed candle twice', async () => {
        const db = new MemoryDb();
        db.states.set(5685, { rule_id: 5685, last_indicator_value: 50, last_rsi: 50 });
        const candles = closes([10, 11, 12, 9]);
        const calcEngine = engine(db);
        expect(await calcEngine.checkRule(rule(), candles)).toHaveLength(1);

        const state = db.states.get(5685)!;
        state.last_indicator_value = 50;
        state.last_rsi = 50;
        expect(await calcEngine.checkRule(rule(), candles)).toEqual([]);
        expect(db.events).toHaveLength(1);
    });

    it('does not fire while that side is in cooldown', async () => {
        const db = new MemoryDb();
        db.states.set(5685, {
            rule_id: 5685,
            last_indicator_value: 50,
            last_rsi: 50,
            last_fire_ts_lower: Date.now() - 1_000,
        });
        const triggers = await engine(db).checkRule(rule(), closes([10, 11, 12, 9]));
        expect(triggers).toEqual([]);
        expect(db.events).toEqual([]);
    });

    it('still fires the other side during the first side cooldown', async () => {
        const db = new MemoryDb();
        db.states.set(5685, {
            rule_id: 5685,
            last_indicator_value: 50,
            last_rsi: 50,
            last_fire_ts_lower: Date.now() - 1_000,
        });
        const triggers = await engine(db).checkRule(rule(), closes([10, 9, 8, 12]));
        expect(triggers.map((trigger) => trigger.type)).toEqual(['cross_up']);
    });
});

describe('closed candles and cache freshness', () => {
    const tf = 15 * 60 * 1000;

    function series() {
        const formingOpen = Date.now() - 60_000;
        const opens = [4, 3, 2, 1].map((steps) => formingOpen - steps * tf);
        const closedCloses = [10, 11, 12, 9];
        const candles = opens.map((timestamp, index) => ({
            timestamp,
            open: closedCloses[index],
            high: closedCloses[index],
            low: closedCloses[index],
            close: closedCloses[index],
            volume: 1,
        }));
        candles.push({
            timestamp: formingOpen,
            open: 9,
            high: 20,
            low: 9,
            close: 20,
            volume: 1,
        });
        return { candles, formingOpen };
    }

    it('alert_on_close uses the closed candle and ignores the forming one', async () => {
        const db = new MemoryDb();
        db.states.set(5685, { rule_id: 5685, last_indicator_value: 50, last_rsi: 50 });
        const { candles, formingOpen } = series();
        let fetches = 0;
        const provider = {
            async getCachedCandles() {
                return null;
            },
            async getCandles() {
                fetches += 1;
                return { candles, provider: 'yahoo' };
            },
        };
        const result = await engine(db, provider).checkSymbolTimeframe('BTC-USD', '15m', [rule()]);
        expect(fetches).toBe(1);
        expect(result.triggers.map((trigger) => trigger.type)).toEqual(['cross_down']);
        expect(result.triggers[0].barTimestamp).toBe(formingOpen - tf);
        expect(db.events[0].bar_ts).toBe(formingOpen - tf);
    });

    it('a forming-candle rule uses the open bar', async () => {
        const db = new MemoryDb();
        db.states.set(5685, { rule_id: 5685, last_indicator_value: 50, last_rsi: 50 });
        const { candles, formingOpen } = series();
        const provider = {
            async getCachedCandles() {
                return null;
            },
            async getCandles() {
                return { candles, provider: 'yahoo' };
            },
        };
        const result = await engine(db, provider).checkSymbolTimeframe('BTC-USD', '15m', [
            rule({ alert_on_close: false }),
        ]);
        expect(result.triggers.map((trigger) => trigger.type)).toEqual(['cross_up']);
        expect(result.triggers[0].barTimestamp).toBe(formingOpen);
    });

    it('does not evaluate a closed candle that was already processed', async () => {
        const db = new MemoryDb();
        db.states.set(5685, { rule_id: 5685, last_indicator_value: 50, last_rsi: 50 });
        const { candles, formingOpen } = series();
        const provider = {
            async getCachedCandles() {
                return null;
            },
            async getCandles() {
                return { candles, provider: 'yahoo' };
            },
        };
        const calcEngine = engine(db, provider);
        const first = await calcEngine.checkSymbolTimeframe('BTC-USD', '15m', [rule()]);
        expect(first.triggers).toHaveLength(1);

        const state = db.states.get(5685)!;
        state.last_indicator_value = 50;
        state.last_rsi = 50;
        delete state.last_fire_bar_ts;
        delete state.last_fire_bar_ts_lower;
        delete state.last_fire_bar_ts_upper;
        expect(state.last_bar_ts).toBe(formingOpen - tf);

        const second = await calcEngine.checkSymbolTimeframe('BTC-USD', '15m', [rule()]);
        expect(second.triggers).toEqual([]);
        expect(db.events).toHaveLength(1);
    });

    it('refetches when the cache was taken before the candle closed', async () => {
        const last = Date.now() - tf - 1_000;
        const cachedCandles = closes([10, 11], last - tf, tf);
        let fetches = 0;
        const provider = {
            async getCachedCandles() {
                return { candles: cachedCandles, provider: 'yahoo', cachedAt: last + tf - 5_000 };
            },
            async getCandles() {
                fetches += 1;
                return { candles: cachedCandles, provider: 'yahoo' };
            },
        };
        await engine(new MemoryDb(), provider).checkSymbolTimeframe('BTC-USD', '15m', [rule()]);
        expect(fetches).toBe(1);
    });

    it('keeps a cache snapshot taken after the candle closed', async () => {
        const last = Date.now() - tf - 1_000;
        const cachedCandles = closes([10, 11], last - tf, tf);
        let fetches = 0;
        const provider = {
            async getCachedCandles() {
                return { candles: cachedCandles, provider: 'yahoo', cachedAt: last + tf + 1_000 };
            },
            async getCandles() {
                fetches += 1;
                return { candles: cachedCandles, provider: 'yahoo' };
            },
        };
        await engine(new MemoryDb(), provider).checkSymbolTimeframe('BTC-USD', '15m', [rule()]);
        expect(fetches).toBe(0);
    });

    it('rethrows Yahoo 429 so the cron backoff can run', async () => {
        const provider = {
            async getCachedCandles() {
                return null;
            },
            async getCandles() {
                throw new Error('Yahoo API error: 429');
            },
        };
        await expect(engine(new MemoryDb(), provider).checkSymbolTimeframe('BTC-USD', '15m', [rule()])).rejects.toThrow(/429/);
    });
});
