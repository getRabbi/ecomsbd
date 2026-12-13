import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/core/device/kom_effect.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// G3: GlassSurface v2 (rim light and top sheen in both modes, live blur in
/// full only), the 4 GB device tier and the "Kom effect" switch.
void main() {
  Future<void> pumpSurface(WidgetTester tester, EffectsMode mode) =>
      tester.pumpWidget(
        ProviderScope(
          overrides: <Override>[overrideEffectsMode(mode)],
          child: const MaterialApp(
            home: Center(
              child: GlassSurface(child: SizedBox(width: 120, height: 60)),
            ),
          ),
        ),
      );

  for (final mode in EffectsMode.values) {
    testWidgets('rim and sheen show in ${mode.name} mode', (tester) async {
      await pumpSurface(tester, mode);
      expect(find.byKey(const ValueKey<String>('glass-rim')), findsOneWidget);
      expect(find.byKey(const ValueKey<String>('glass-sheen')), findsOneWidget);
      final rim = tester.widget<CustomPaint>(
        find.byKey(const ValueKey<String>('glass-rim')),
      );
      expect(rim.foregroundPainter, isA<GlassRimPainter>());
      expect(
        find.byType(BackdropFilter),
        mode == EffectsMode.full ? findsOneWidget : findsNothing,
      );
    });
  }

  testWidgets('blurSigma 0 (cards) never blurs, even in full mode', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: <Override>[overrideEffectsMode(EffectsMode.full)],
        child: const MaterialApp(
          home: GlassSurface(blurSigma: 0, child: SizedBox(height: 40)),
        ),
      ),
    );
    expect(find.byType(BackdropFilter), findsNothing);
    expect(find.byKey(const ValueKey<String>('glass-rim')), findsOneWidget);
  });

  test('device tier: under 4096 MB, low-RAM or Android 9 is reduced', () {
    bool low(int sdk, int ram, {bool lowRam = false}) =>
        isLowEndDevice(sdkInt: sdk, physicalRamMb: ram, lowRamDevice: lowRam);
    expect(low(33, 3072), isTrue, reason: '3 GB on Android 13');
    expect(low(31, 2048), isTrue);
    expect(low(34, 4096), isFalse);
    expect(low(34, 8192), isFalse);
    expect(low(28, 8192), isTrue, reason: 'Android 9');
    expect(low(34, 8192, lowRam: true), isTrue);
    expect(low(34, 0), isFalse, reason: 'unknown RAM stays full');
  });

  test('Kom effect overrides full, never lifts a low-end phone', () {
    expect(effectsModeFor(lowEnd: false, kom: false), EffectsMode.full);
    expect(effectsModeFor(lowEnd: false, kom: true), EffectsMode.reduced);
    expect(effectsModeFor(lowEnd: true, kom: false), EffectsMode.reduced);
  });

  testWidgets('the switch is saved and applied at once', (tester) async {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    final container = ProviderContainer();
    addTearDown(container.dispose);
    await tester.pumpWidget(
      UncontrolledProviderScope(
        container: container,
        child: const MaterialApp(home: Material(child: KomEffectSwitch())),
      ),
    );
    expect(container.read(effectsModeProvider), EffectsMode.full);
    await tester.tap(find.byType(Switch));
    await tester.pump();
    expect(container.read(komEffectProvider), isTrue);
    expect(container.read(effectsModeProvider), EffectsMode.reduced);
    final prefs = await SharedPreferences.getInstance();
    expect(prefs.getBool(komEffectKey), isTrue);

    await tester.tap(find.byType(Switch));
    await tester.pump();
    expect(container.read(effectsModeProvider), EffectsMode.full);

    container.read(isLowEndDeviceProvider.notifier).state = true;
    await restoreKomEffect(container);
    expect(container.read(effectsModeProvider), EffectsMode.reduced);
  });
}
