import 'package:flutter/material.dart';

/// Controlled timeframe picker.
///
/// Uses [DropdownButton.value] so the element stays mounted when the
/// selection changes. A [ValueKey] on [DropdownButtonFormField] disposed the
/// focused button and Flutter moved focus to the previous text field.
class TimeframeDropdown extends StatelessWidget {
  static const List<String> values = ['1m', '5m', '15m', '1h', '4h', '1d'];

  final String value;
  final ValueChanged<String> onChanged;
  final InputDecoration decoration;
  final bool isExpanded;
  final TextStyle? style;

  const TimeframeDropdown({
    super.key,
    required this.value,
    required this.onChanged,
    this.decoration = const InputDecoration(
      border: OutlineInputBorder(),
    ),
    this.isExpanded = true,
    this.style,
  });

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final effectiveStyle = style ??
        theme.textTheme.bodyLarge?.copyWith(
          color: theme.colorScheme.onSurface,
        );

    return InputDecorator(
      decoration: decoration,
      isEmpty: false,
      child: DropdownButtonHideUnderline(
        child: DropdownButton<String>(
          value: value,
          isExpanded: isExpanded,
          isDense: decoration.isDense ?? false,
          style: effectiveStyle,
          items: [
            for (final timeframe in values)
              DropdownMenuItem(value: timeframe, child: Text(timeframe)),
          ],
          onChanged: (selected) {
            if (selected == null) return;
            onChanged(selected);
            WidgetsBinding.instance.addPostFrameCallback((_) {
              FocusManager.instance.primaryFocus?.unfocus();
            });
          },
        ),
      ),
    );
  }
}
