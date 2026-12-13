import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../app/providers.dart';
import '../../design/glass.dart';
import '../../l10n/app_strings.dart';

/// G3 "Kom effect" (less effect): the seller's own switch to the reduced
/// glass, saved on the phone. It overrides the device tier in one direction
/// only: a low-end phone stays reduced with the switch off.
const String komEffectKey = 'glass.kom';

final komEffectProvider = StateProvider<bool>((ref) => false);

/// Read the saved choice at launch (before the first frame).
Future<void> restoreKomEffect(ProviderContainer container) async {
  try {
    final prefs = await SharedPreferences.getInstance();
    final on = prefs.getBool(komEffectKey) ?? false;
    container.read(komEffectProvider.notifier).state = on;
    container.read(effectsModeProvider.notifier).state = effectsModeFor(
      lowEnd: container.read(isLowEndDeviceProvider),
      kom: on,
    );
  } on Object {
    // A preference that cannot be read leaves the device tier in charge.
  }
}

Future<void> setKomEffect(WidgetRef ref, {required bool on}) async {
  ref.read(komEffectProvider.notifier).state = on;
  ref.read(effectsModeProvider.notifier).state = effectsModeFor(
    lowEnd: ref.read(isLowEndDeviceProvider),
    kom: on,
  );
  try {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(komEffectKey, on);
  } on Object {
    // Applied for this session even if it cannot be saved.
  }
}

/// The switch, in Settings and on the creator's Profile.
class KomEffectSwitch extends ConsumerWidget {
  const KomEffectSwitch({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return SwitchListTile(
      key: const ValueKey<String>('kom-effect'),
      value: ref.watch(komEffectProvider),
      onChanged: (on) => setKomEffect(ref, on: on),
      secondary: const Icon(Icons.blur_off_rounded),
      title: Text(context.tr('glass.kom')),
      subtitle: Text(context.tr('glass.komHint')),
    );
  }
}
