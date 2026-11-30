import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/core/api/api_client.dart';
import 'package:ecomsbd/features/settings/shop_switches_screen.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/shop_switch_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/fake_api.dart';

typedef _Fake = ({ApiClient client, FakeApiAdapter adapter});

Widget _app(_Fake fake, String language) {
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
      home: const ShopSwitchesScreen(),
    ),
  );
}

Map<String, dynamic> _body(
  Map<String, bool> enabled, {
  bool available = true,
}) => {
  'switches': [
    for (final key in switchOrder)
      {
        'key': key,
        'available': available,
        'enabled': enabled[key] ?? false,
        'blocker': available
            ? (key == 'voice_calls' && (enabled[key] ?? false)
                  ? 'INTRO_NEEDED'
                  : null)
            : 'NOT_AVAILABLE',
        'read_only': key == 'autopilot',
        'detail': const <String, Object?>{},
      },
  ],
  'limits': {
    'voice_calls_per_shop_per_day': 30,
    'ai_readings_per_shop_per_month': 300,
    'autopilot_orders_per_shop_per_day': 20,
  },
};

/// Tall enough that every card is built (the list is lazy).
void _tall(WidgetTester tester) {
  tester.view.physicalSize = const Size(1080, 8000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

void main() {
  tearDown(() => activeAppLocale = AppLocale.en);

  test('every English Features string has Bangla', () {
    expect(shopSwitchBn.keys.toSet(), shopSwitchEn.keys.toSet());
    expect(shopSwitchBn.values.where((v) => v.trim().isEmpty), isEmpty);
    for (final key in switchOrder) {
      expect(shopSwitchEn['sw.$key.title'], isNotNull, reason: key);
      expect(shopSwitchEn['sw.$key.hint'], isNotNull, reason: key);
    }
  });

  test('blockers, caps and who may change a switch', () {
    expect(blockerStringKey(null), isNull);
    expect(blockerStringKey('KEY_REQUIRED'), 'sw.b.KEY_REQUIRED');
    expect(blockerStringKey('NEW_CODE'), 'sw.b.NOT_AVAILABLE');
    final parsed = parseShopSwitches(_body(const {}));
    expect(capFor('voice_calls', parsed.limits), 30);
    expect(capFor('ai_parse', parsed.limits), 300);
    expect(capFor('autopilot', parsed.limits), 20);
    expect(capFor('bdcourier', parsed.limits), isNull);
    final autopilot = parsed.switches.firstWhere((s) => s.key == 'autopilot');
    expect(canChangeSwitch(autopilot), isFalse);
    final off = parseShopSwitches(_body(const {}, available: false));
    expect(off.switches.every((s) => !canChangeSwitch(s)), isTrue);
  });

  for (final language in ['en', 'bn']) {
    testWidgets('every switch starts off and calls turn on in $language', (
      tester,
    ) async {
      _tall(tester);
      _tall(tester);
      final fake = buildFakeApi();
      final enabled = <String, bool>{};
      fake.adapter.on(
        'GET',
        '/shop/switches',
        (_) => FakeReply(_body(enabled)),
      );
      fake.adapter.on('PATCH', '/shop/switches', (request) {
        enabled[request.jsonBody['key'] as String] =
            request.jsonBody['enabled'] == true;
        return FakeReply(_body(enabled));
      });
      await tester.pumpWidget(_app(fake, language));
      await tester.pumpAndSettle();

      final strings = language == 'bn' ? shopSwitchBn : shopSwitchEn;
      expect(find.text(strings['sw.voice_calls.title']!), findsOneWidget);
      expect(
        find.text(strings['sw.voice_calls.hint']!.replaceAll('{cap}', '30')),
        findsOneWidget,
      );
      final switches = find.byType(Switch);
      expect(
        tester.widgetList<Switch>(switches).map((s) => s.value),
        everyElement(isFalse),
      );
      // Autopilot is read-only here: six switches, one link.
      expect(switches, findsNWidgets(switchOrder.length - 1));
      expect(find.text(strings['sw.autopilot.open']!), findsOneWidget);

      await tester.tap(
        find.descendant(
          of: find.byKey(const ValueKey('sw.voice_calls')),
          matching: find.byType(Switch),
        ),
      );
      await tester.pumpAndSettle();
      expect(
        fake.adapter.requests.where((r) => r.method == 'PATCH').single.jsonBody,
        {'key': 'voice_calls', 'enabled': true},
      );
      expect(find.text(strings['sw.b.INTRO_NEEDED']!), findsOneWidget);
    });
  }

  testWidgets('nothing the platform does not offer can be turned on', (
    tester,
  ) async {
    _tall(tester);
    final fake = buildFakeApi();
    fake.adapter.onJson(
      'GET',
      '/shop/switches',
      _body(const {}, available: false),
    );
    await tester.pumpWidget(_app(fake, 'en'));
    await tester.pumpAndSettle();
    for (final widget in tester.widgetList<Switch>(find.byType(Switch))) {
      expect(widget.onChanged, isNull);
    }
    expect(
      find.text(shopSwitchEn['sw.b.NOT_AVAILABLE']!),
      findsNWidgets(switchOrder.length),
    );
  });
}
