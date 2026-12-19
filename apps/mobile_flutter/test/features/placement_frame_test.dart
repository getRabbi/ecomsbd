import 'dart:io';

import 'package:ecomsbd/data/hire/placements.dart';
import 'package:ecomsbd/design/components/placement_frame.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/hire/ad_placement.dart';
import 'package:ecomsbd/features/market_deals/sponsored_card.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/placement_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../helpers.dart';
import 'commerce_harness.dart';

/// Fees program P1 on the phone: every ad format draws at 360×800 in both
/// languages, with the web's table and words.

Future<void> _pump(WidgetTester tester, AppLocale locale, Widget child) async {
  tester.view.physicalSize = referencePhone * 3;
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  addTearDown(() => activeAppLocale = AppLocale.en);
  activeAppLocale = locale;
  await tester.pumpWidget(
    ProviderScope(
      child: MaterialApp(
        theme: buildEcomsbdTheme(),
        locale: locale.locale,
        supportedLocales: const <Locale>[Locale('bn'), Locale('en')],
        localizationsDelegates: const <LocalizationsDelegate<Object>>[
          AppStrings.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
        ],
        home: Scaffold(
          body: SingleChildScrollView(
            padding: const EdgeInsets.all(16),
            child: child,
          ),
        ),
      ),
    ),
  );
  await settle(tester, frames: 3);
}

void main() {
  test('formats, words and the brief line are the web’s', () {
    final web = File('../web/lib/placements.ts').readAsStringSync();
    final channel = File('../web/lib/channel.ts').readAsStringSync();
    expect(placementBn.keys.toSet(), placementEn.keys.toSet());
    final copy = web.substring(web.indexOf('export const placementCopy'));
    final split = copy.indexOf('\n  bn: {');
    for (final (words, source) in <(Map<String, String>, String)>[
      (placementEn, copy.substring(0, split)),
      (placementBn, copy.substring(split)),
    ]) {
      for (final MapEntry(:key, :value) in words.entries) {
        final from = key.startsWith('ad.formats.') ? channel : source;
        expect(from, contains("'$value'"), reason: key);
      }
    }
    expect(adFormats.length, 14);
    expect(adFormats.values.map((f) => f.scene).toSet(), adScenes.toSet());
    for (final MapEntry(key: code, value: entry) in adFormats.entries) {
      final row = RegExp(
        '^  $code: \\{(.*)\\},\$',
        multiLine: true,
      ).firstMatch(web)!.group(1)!;
      expect(row, contains("scene: '${entry.scene}'"), reason: code);
      final seconds = entry.seconds;
      expect(
        row,
        contains(
          seconds == null
              ? 'seconds: null'
              : 'seconds: [${seconds.min}, ${seconds.max}]',
        ),
        reason: code,
      );
      final share = entry.exposure;
      expect(
        double.tryParse(
          RegExp(r'exposure: ([\d.]+)').firstMatch(row)?.group(1) ?? '',
        ),
        share,
        reason: code,
      );
      for (final bangla in <bool>[false, true]) {
        for (final position in <String?>[null, ...entry.positions]) {
          final brief = withPlacement(
            'Say the price',
            code,
            position,
            bangla: bangla,
          );
          expect(readPlacement(<String>[brief]), (
            format: code,
            position: position,
          ));
        }
      }
    }
    expect(
      placementLine('MIDROLL_SEGMENT', 'MIDDLE', bangla: false),
      'Ad placement: Product segment inside a video · Middle',
    );
    expect(
      readPlacement(<Object?>['Ad placement: somewhere', null, 3]),
      isNull,
    );
    expect(
      hirePlacement('MIDROLL_SEGMENT', <String, dynamic>{
        'key_messages': <dynamic>[
          placementLine('MIDROLL_SEGMENT', 'END', bangla: true),
        ],
      }),
      (format: 'MIDROLL_SEGMENT', position: 'END'),
    );
    expect(hirePlacement('NEW_FORMAT', null), isNull);
  });

  for (final locale in AppLocale.values) {
    testWidgets('every format draws at 360x800 (${locale.name})', (
      tester,
    ) async {
      for (final code in adFormats.keys) {
        final positions = adFormats[code]!.positions;
        await _pump(
          tester,
          locale,
          AdPlacement(
            format: code,
            position: positions.isEmpty ? null : positions.last,
            facts: true,
          ),
        );
        expect(find.byType(PlacementFrame), findsOneWidget, reason: code);
        expectNoOverflow(tester);
      }
    });

    testWidgets('the guide opens and shows each scene (${locale.name})', (
      tester,
    ) async {
      await _pump(tester, locale, const AdPlacementGuide());
      expect(find.byType(PlacementFrame), findsNothing);
      await tester.tap(find.byKey(const ValueKey<String>('ad-guide')));
      await settle(tester, frames: 3);
      for (final scene in adScenes) {
        final chip = find.byKey(ValueKey<String>('ad-scene-$scene'));
        await tester.ensureVisible(chip);
        await tester.tap(chip);
        await settle(tester, frames: 3);
        expect(
          tester.widget<PlacementFrame>(find.byType(PlacementFrame)).scene,
          scene,
        );
        expectNoOverflow(tester);
      }
    });

    testWidgets(
      'an offer carries its placement in the brief (${locale.name})',
      (tester) async {
        String? sent;
        await _pump(
          tester,
          locale,
          Builder(
            builder: (context) => TextButton(
              onPressed: () => showSponsoredOfferSheet(
                context,
                onSend: (fee, days, brief) async => sent = brief,
              ),
              child: const Text('open'),
            ),
          ),
        );
        Future<void> pick(Finder field, String text) async {
          await tester.ensureVisible(field);
          await tester.tap(field);
          await settle(tester);
          await tester.tap(find.text(text).last);
          await settle(tester);
        }

        final words = locale == AppLocale.bn ? placementBn : placementEn;
        await tester.tap(find.text('open'));
        await settle(tester);
        await tester.enterText(find.byKey(const Key('sponsor-fee')), '500');
        await pick(
          find.byKey(const Key('sponsor-format')),
          words['ad.formats.MIDROLL_SEGMENT']!,
        );
        await pick(
          find.byKey(const ValueKey<String>('ad-position-MIDROLL_SEGMENT')),
          words['ad.positions.MIDDLE']!,
        );
        expectNoOverflow(tester);
        final brief = find.byKey(const Key('sponsor-brief'));
        await tester.ensureVisible(brief);
        await tester.enterText(brief, 'Say the price');
        await settle(tester);
        final send = find.byKey(const Key('sponsor-send'));
        await tester.ensureVisible(send);
        await tester.tap(send);
        await settle(tester);
        expect(
          sent,
          '${words['ad.line']}: ${words['ad.formats.MIDROLL_SEGMENT']} · '
          '${words['ad.positions.MIDDLE']}\nSay the price',
        );
      },
    );
  }
}
