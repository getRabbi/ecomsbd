import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/notifications/notification_centre_screen.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';

import '../helpers.dart';

/// V5 WP-M6.2: the Friday summary sheet shows the week's creators when the
/// payload carries them (fits 360×800 in English and Bangla) and is unchanged
/// for a shop without creators.

Map<String, dynamic> _payload({Map<String, dynamic>? creators}) =>
    <String, dynamic>{
      'week_start': '2026-11-29',
      'week_end': '2026-12-05',
      'order_count': 40,
      'delivered_count': 31,
      'return_count': 4,
      'sales_paisa': 3100000,
      'contribution_profit_paisa': 620000,
      'return_loss_paisa': 48000,
      'ad_spend_paisa': 310000,
      'cod_outstanding_paisa': 900000,
      'overdue_paisa': 0,
      'mismatch_count': 0,
      'best_product': null,
      'worst_product': null,
      'best_courier': null,
      'worst_courier': null,
      'ranking_note': 'Not enough deliveries to rank yet.',
      'courier_note': 'Not enough deliveries to rank yet.',
      'creators': creators,
    };

const _creators = <String, dynamic>{
  'attributed_orders': 9,
  'delivered_orders': 7,
  'returned_orders': 1,
  'sales_paisa': 700000,
  'commission_cost_paisa': 84000,
  'cost_per_delivered_paisa': 12000,
  'ad_cost_per_delivered_paisa': 10000,
  'net_contribution_paisa': 150000,
  'top_creator': <String, dynamic>{
    'name': 'Rima Styles',
    'handle': 'rima.styles',
    'delivered': 5,
  },
};

Future<void> _pump(
  WidgetTester tester,
  Map<String, dynamic> payload,
  AppLocale locale,
) async {
  tester.view.physicalSize = referencePhone * 3;
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  addTearDown(() => activeAppLocale = AppLocale.en);
  activeAppLocale = locale;
  await tester.pumpWidget(
    MaterialApp(
      theme: buildEcomsbdTheme(),
      locale: locale.locale,
      supportedLocales: const <Locale>[Locale('bn'), Locale('en')],
      localizationsDelegates: const <LocalizationsDelegate<Object>>[
        AppStrings.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      home: Scaffold(body: WeeklySummarySheet(payload: payload)),
    ),
  );
  await tester.pump();
}

void main() {
  for (final locale in AppLocale.values) {
    final bn = locale == AppLocale.bn;
    testWidgets('the week of creators fits 360×800 (${locale.name})', (
      tester,
    ) async {
      await _pump(tester, _payload(creators: _creators), locale);
      expect(tester.takeException(), isNull);
      expect(
        find.text(bn ? 'এই সপ্তাহে ক্রিয়েটর' : 'Creators this week'),
        findsOneWidget,
      );
      expect(find.textContaining('Rima Styles (@rima.styles)'), findsOneWidget);
      expect(find.text(bn ? 'কমিশন + ফি' : 'Commission + fee'), findsOneWidget);
    });

    testWidgets('no creators, no section (${locale.name})', (tester) async {
      await _pump(tester, _payload(), locale);
      expect(tester.takeException(), isNull);
      expect(
        find.text(bn ? 'এই সপ্তাহে ক্রিয়েটর' : 'Creators this week'),
        findsNothing,
      );
    });
  }
}
