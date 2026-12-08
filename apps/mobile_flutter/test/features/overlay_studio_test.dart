import 'dart:convert';
import 'dart:io';

import 'package:ecomsbd/data/hire/overlay.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/hire/overlay_studio_screen.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/overlay_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:qr/qr.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// V6 WP-H3.2 on the phone: the server's QR encoder matches the Dart `qr`
/// package module by module; strings and rules match the web; the studio
/// paints every template at 360×800 in English and Bangla.

String _backend(String path) =>
    File('../../backend/$path').readAsStringSync();

Map<String, dynamic> _kit() => <String, dynamic>{
  'id': 'k1',
  'hire_id': 'h1',
  'title': 'Eid panjabi with a very long product title for the bar',
  'price_paisa': 150000,
  'code': 'RIMA10',
  'link': 'https://ecomsbd.com/go/AB12CD3',
  'link_text': 'ecomsbd.com/go/AB12CD3',
  'message': null,
  'photo': false,
  'qr': <String, dynamic>{
    'version': 3,
    'mask': 4,
    'rows':
        ((jsonDecode(_backend('tests/fixtures/overlay_qr.json'))
                    as Map<String, dynamic>)['https://ecomsbd.com/go/AB12CD3']
                as Map<String, dynamic>)['rows'],
  },
  'sizes': <String, dynamic>{
    '16:9': <int>[1920, 1080],
    '9:16': <int>[1080, 1920],
  },
  'templates': <dynamic>[
    <String, dynamic>{
      'code': 'LOWER_THIRD_CLASSIC',
      'kind': 'LOWER_THIRD',
      'name_en': 'Lower third with QR',
      'name_bn': 'নিচের বার, QR সহ',
      'transparent': true,
      'layouts': <String, dynamic>{
        '16:9': <dynamic>[
          <String, dynamic>{
            'type': 'rect',
            'x': 96,
            'y': 820,
            'w': 1728,
            'h': 180,
            'fill': '#111827E6',
            'radius': 28,
          },
          <String, dynamic>{
            'type': 'text',
            'slot': 'title',
            'x': 284,
            'y': 846,
            'w': 980,
            'h': 64,
            'size': 52,
            'weight': 700,
            'color': '#FFFFFF',
            'align': 'left',
          },
          <String, dynamic>{
            'type': 'qr',
            'x': 1648,
            'y': 832,
            'w': 156,
            'h': 156,
          },
        ],
        '9:16': <dynamic>[
          <String, dynamic>{
            'type': 'text',
            'slot': 'code_line',
            'x': 84,
            'y': 1672,
            'w': 440,
            'h': 76,
            'size': 38,
            'weight': 700,
            'color': '#111827',
            'align': 'center',
          },
        ],
      },
    },
  ],
  'suggested': <String>['LOWER_THIRD_CLASSIC'],
  'version': 1,
};

void main() {
  test('the server QR matches the qr package module by module', () {
    final fixtures =
        jsonDecode(_backend('tests/fixtures/overlay_qr.json'))
            as Map<String, dynamic>;
    expect(fixtures.length, greaterThanOrEqualTo(5));
    for (final entry in fixtures.entries) {
      final fixture = entry.value as Map<String, dynamic>;
      final rows = (fixture['rows'] as List<dynamic>).cast<String>();
      final code = QrCode(fixture['version'] as int, QrErrorCorrectLevel.M)
        ..addData(entry.key);
      final image = QrImage.withMaskPattern(code, fixture['mask'] as int);
      expect(image.moduleCount, rows.length, reason: entry.key);
      for (var y = 0; y < rows.length; y++) {
        final expected = StringBuffer();
        for (var x = 0; x < rows.length; x++) {
          expected.write(image.isDark(y, x) ? '1' : '0');
        }
        expect(rows[y], expected.toString(), reason: '${entry.key} row $y');
      }
    }
  });

  test('strings, slots and minimums match the web and the API', () {
    expect(overlayBn.keys.toSet(), overlayEn.keys.toSet());
    final web = File('../web/lib/overlay.ts').readAsStringSync();
    final webKeys = RegExp(r"^  '(ov\.[^']+)':", multiLine: true)
        .allMatches(web.substring(0, web.indexOf('export const ovBn')))
        .map((m) => m.group(1))
        .toSet();
    expect(overlayEn.keys.toSet(), webKeys);
    final slots = RegExp(
      r'TEXT_SLOTS = \(([^)]*)\)',
    ).firstMatch(_backend('app/overlay_studio/templates.py'))!.group(1)!;
    expect(
      RegExp(r'"(\w+)"').allMatches(slots).map((m) => m.group(1)),
      overlayTextSlots,
    );
    final formats = _backend('app/hires/formats.yaml');
    final minimums = <String, int>{};
    for (final block in formats.split('\n  - code: ').skip(1)) {
      final seconds = RegExp(
        r'min_on_screen_seconds: (\d+)',
      ).firstMatch(block);
      if (seconds != null) {
        minimums[block.split('\n').first.trim()] = int.parse(seconds.group(1)!);
      }
    }
    expect(minOnScreen, minimums);

    String tr(String key, [Map<String, Object?>? values]) =>
        key == 'ov.codeLine' ? 'Code ${values!['code']}' : key;
    final texts = slotTexts(OverlayKit(_kit()), tr, (p) => '৳${p ~/ 100}');
    expect(texts['code_line'], 'Code RIMA10');
    expect(texts['price'], '৳1500');
    expect(texts['message'], 'ov.defaultMessage');
    double measure(String text, double px) => text.length * px * 0.5;
    expect(fitFont('short', 50, 1000, measure), 50);
    expect(fitFont('a much longer product title here', 50, 500, measure), 30);
    final geometry = qrGeometry(156, 29);
    expect(geometry.cell, 4);
    expect(hexColour('#11182780'), const Color(0x80111827));
    expect(hexColour('#FACC15'), const Color(0xFFFACC15));
    expect(
      pngName('CORNER_BADGE', '9:16', 'RIMA10'),
      'ecomsbd-corner_badge-1080x1920-RIMA10.png',
    );
  });

  for (final locale in AppLocale.values) {
    testWidgets('the studio paints every template (${locale.name})', (
      tester,
    ) async {
      final auth = AuthHarness();
      auth.adapter.onJson('POST', '/overlays', _kit());
      tester.view.physicalSize = referencePhone * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      addTearDown(() async {
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.pump();
        auth.dispose();
        activeAppLocale = AppLocale.en;
      });
      activeAppLocale = locale;
      await tester.pumpWidget(
        ProviderScope(
          overrides: <Override>[
            effectsModeProvider.overrideWith((ref) => EffectsMode.reduced),
            overlayRepositoryProvider.overrideWithValue(
              OverlayRepository(auth.repository.api),
            ),
          ],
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
            home: const OverlayStudioScreen(
              hireId: 'h1',
              format: 'OVERLAY_CORNER',
            ),
          ),
        ),
      );
      await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
      final sent = auth.adapter.requests.firstWhere(
        (r) => r.path == '/overlays',
      );
      expect(sent.jsonBody, <String, dynamic>{'hire_id': 'h1'});
      expect(find.byType(CustomPaint), findsWidgets);
      expect(
        find.byKey(const ValueKey<String>('save-LOWER_THIRD_CLASSIC')),
        findsOneWidget,
      );
      expectNoOverflow(tester);
      await tester.tap(find.byKey(const ValueKey<String>('aspect-9:16')));
      await settle(tester);
      expectNoOverflow(tester);
      final guide = find.textContaining('30');
      await scrollTo(tester, guide.first);
      expect(guide, findsWidgets);
    });
  }
}
