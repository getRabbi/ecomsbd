/// Settings, the rules of the web's `lib/seller-settings.ts`.
library;

/// Quiet at night: what turning it on starts with.
const ({int from, int to}) night = (from: 22, to: 8);

/// The categories that stay off after one switch.
List<String> mutedAfter(
  List<String> muted,
  String category, {
  required bool on,
}) => <String>[
  for (final one in muted)
    if (one != category) one,
  if (!on) category,
];

/// "14:00" in the clock people read here: 2 in the afternoon.
({int hour, String part}) hourOf(int hour) => (
  hour: hour % 12 == 0 ? 12 : hour % 12,
  part: hour < 5 || hour >= 20
      ? 'night'
      : hour < 12
      ? 'morning'
      : hour < 16
      ? 'noon'
      : hour < 18
      ? 'afternoon'
      : 'evening',
);
