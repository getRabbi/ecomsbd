/// A creator's first steps without a screen, the same rules as the web's
/// (`apps/web/lib/setup.ts`). The API has the last word on every answer.
library;

import '../../core/phone_digits.dart';

/// 3 to 24 of a-z, 0-9, `_` and `.` (`app/creators/handles.py`).
bool handleShaped(String handle) =>
    RegExp(r'^[a-z0-9_.]{3,24}$').hasMatch(handle) &&
    !RegExp(r'^\.|\.$|\.\.').hasMatch(handle);

/// What was typed or pasted, as a name: small letters, no `@`, no address.
String asHandle(String typed) {
  final name = typed
      .trim()
      .toLowerCase()
      .replaceFirst(RegExp(r'^.*ecomsbd\.com/'), '')
      .replaceFirst(RegExp('^@+'), '')
      .replaceAll(RegExp(r'\s+'), '.');
  return name.length > 24 ? name.substring(0, 24) : name;
}

/// A first idea from somebody's own name; empty for a name in Bangla letters.
String handleFrom(String name) {
  var idea = name
      .toLowerCase()
      .replaceAll(RegExp('[^a-z0-9]+'), '.')
      .replaceAll(RegExp(r'^\.+|\.+$'), '');
  if (idea.length > 24) idea = idea.substring(0, 24);
  idea = idea.replaceFirst(RegExp(r'\.+$'), '');
  return idea.length >= 3 ? idea : '';
}

const int topicsMin = 3;
const int topicsMax = 8;

/// "12,000", "১২,০০০".
int followerCount(String typed) {
  final digits = asciiDigits(typed).replaceAll(RegExp(r'\D'), '');
  return (int.tryParse(digits) ?? 0).clamp(0, 100000000);
}
