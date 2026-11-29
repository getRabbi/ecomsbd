import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/core/api/api_client.dart';
import 'package:ecomsbd/features/settings/feedback_screen.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/shop_switch_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/fake_api.dart';

typedef _Fake = ({ApiClient client, FakeApiAdapter adapter});

final _png = Uint8List.fromList(<int>[
  0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, //
  ...List<int>.filled(32, 0),
]);

Widget _app(_Fake fake, String language, {PickedScreenshot? shot}) {
  activeAppLocale = language == 'bn' ? AppLocale.bn : AppLocale.en;
  return ProviderScope(
    overrides: [apiClientProvider.overrideWithValue(fake.client)],
    child: MaterialApp(
      locale: Locale(language),
      supportedLocales: const [Locale('en'), Locale('bn')],
      localizationsDelegates: const [
        AppStrings.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      home: FeedbackScreen(
        screen: 'settings',
        pick: () async => shot,
        appVersion: () async => '3.1.0+314',
      ),
    ),
  );
}

void main() {
  tearDown(() => activeAppLocale = AppLocale.en);

  test('the form refuses what the API would', () {
    expect(feedbackProblem('hi', null), 'TOO_SHORT');
    expect(feedbackProblem('x' * 2001, null), 'TOO_LONG');
    expect(
      feedbackProblem('Courier page slow', (
        name: 'a.gif',
        bytes: Uint8List.fromList('GIF89a....'.codeUnits),
      )),
      'NOT_AN_IMAGE',
    );
    expect(
      feedbackProblem('Courier page slow', (name: 'a.png', bytes: _png)),
      isNull,
    );
    expect(
      feedbackFields(
        text: '  slow  ',
        screen: 'orders',
        appVersion: '3.1.0+314',
        platform: 'android',
      ),
      {
        'text': 'slow',
        'screen': 'orders',
        'app_version': '3.1.0+314',
        'platform': 'android',
      },
    );
    for (final key in shopSwitchEn.keys.where((k) => k.startsWith('fb.'))) {
      expect(shopSwitchBn[key], isNotNull, reason: key);
    }
  });

  for (final language in ['en', 'bn']) {
    testWidgets('feedback goes with its screen, version and screenshot in '
        '$language', (tester) async {
      final fake = buildFakeApi();
      fake.adapter.onJson('POST', '/feedback', {
        'reference': 'SC-20261130-0007',
        'received': true,
      });
      await tester.pumpWidget(
        _app(fake, language, shot: (name: 'shot.png', bytes: _png)),
      );
      await tester.pumpAndSettle();
      final strings = language == 'bn' ? shopSwitchBn : shopSwitchEn;

      // Too short first: nothing is sent.
      await tester.tap(find.byKey(const ValueKey('fb.send')));
      await tester.pumpAndSettle();
      expect(find.text(strings['fb.p.TOO_SHORT']!), findsOneWidget);
      expect(fake.adapter.to('POST', '/feedback'), isEmpty);

      await tester.enterText(
        find.byKey(const ValueKey('fb.text')),
        'The courier page is slow',
      );
      await tester.tap(find.byKey(const ValueKey('fb.attach')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('fb.send')));
      await tester.pumpAndSettle();

      final sent = fake.adapter.to('POST', '/feedback').single.body as FormData;
      expect(Map<String, String>.fromEntries(sent.fields), {
        'text': 'The courier page is slow',
        'screen': 'settings',
        'app_version': '3.1.0+314',
        'platform': 'android',
      });
      expect(sent.files.single.key, 'screenshot');
      expect(
        find.text(
          strings['fb.sent']!.replaceAll('{reference}', 'SC-20261130-0007'),
        ),
        findsOneWidget,
      );
    });
  }
}
