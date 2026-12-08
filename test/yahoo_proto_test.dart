import 'package:flutter_test/flutter_test.dart';
import 'package:rsi_widget/services/yahoo_proto.dart';

void main() {
  test('missing or non-numeric close is not turned into 0', () {
    final parsed = [
      {
        'timestamp': 1,
        'open': 10,
        'high': 11,
        'low': 9,
        'close': 10.5,
        'volume': 1,
      },
      {
        'timestamp': 2,
        'open': 10,
        'high': 11,
        'low': 9,
        'close': null,
        'volume': 1,
      },
      {
        'timestamp': 3,
        'open': 10,
        'high': 11,
        'low': 9,
        'close': 'n/a',
        'volume': 1,
      },
      {
        'timestamp': 4,
        'open': 10,
        'high': 11,
        'low': 9,
        'close': 0,
        'volume': 1,
      },
      {
        'timestamp': 5,
        'open': 10,
        'high': 11,
        'low': 9,
        'close': -2,
        'volume': 1,
      },
      [6, 10, 11, 9, null, 1],
      [7, 10, 11, 9, 12.25, 3],
    ].map(candleFromPayload).whereType<CandleData>().toList();

    expect(parsed.map((c) => c.close).toList(), [10.5, 12.25]);
    expect(parsed.every((c) => c.close > 0), isTrue);
  });
}
