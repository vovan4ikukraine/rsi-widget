/// Application-wide constants
class AppConstants {
  // Watchlist limits
  static const int maxWatchlistItems = 30;
  static const int elevatedWatchlistItems = 100;

  /// Accounts that may keep a longer favorites list. Everyone else stays at 30.
  static const Set<String> elevatedWatchlistUserIds = {
    'nYZ29LcfEoMwEhG7bUQv8ohKQyN2',
    'T6veN0rMlIUD7HELRojHDY1DGAN2',
    'q7AKOCRuseZ7QVPKCFn5jPL1sdD3',
  };

  static int watchlistLimitFor(String? userId) {
    if (userId != null && elevatedWatchlistUserIds.contains(userId)) {
      return elevatedWatchlistItems;
    }
    return maxWatchlistItems;
  }
  
  // Alert limits
  static const int maxCustomAlerts = 20;
  
  // Chart and data limits
  static const int minCandlesForChart = 100;
  static const int periodBuffer = 20;
  /// Extra candles for indices (^GDAXI, ^DJI, etc.) - markets closed on weekends/holidays
  static const int indexCandleBuffer = 50;

  /// True if symbol is a stock index (Yahoo prefix ^)
  static bool isIndexSymbol(String symbol) =>
      symbol.trim().toUpperCase().startsWith('^');
  
  // Alert defaults
  static const int defaultCooldownSec = 600;
  static const int defaultIndicatorPeriod = 14;
  static const List<double> defaultLevels = [30.0, 70.0];
  
  // Alert prefixes
  static const String watchlistAlertPrefix = 'WATCHLIST:';
  
  // Timeframes
  static const List<String> availableTimeframes = ['1m', '5m', '15m', '1h', '4h', '1d'];
  
  // Indicator ranges
  static const double minIndicatorLevel = 1.0;
  static const double maxIndicatorLevel = 99.0;
  static const double minWilliamsLevel = -99.0;
  static const double maxWilliamsLevel = -1.0;
  
  // Period limits
  static const int minPeriod = 2;
  static const int maxPeriod = 100;
  
  // SnackBar durations
  static const Duration snackBarShortDuration = Duration(seconds: 2);
  static const Duration snackBarMediumDuration = Duration(seconds: 3);
  static const Duration snackBarLongDuration = Duration(seconds: 30);
}
