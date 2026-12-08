import 'dart:io';

import 'package:ecomsbd/data/hire/intel.dart';
import 'package:ecomsbd/data/hire/work.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/hire/campaign_screens.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/hire_intel_strings.dart';
import 'package:ecomsbd/l10n/hire_work_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// V6 Phase H5 on the phone: predicted views on the bid table (H5.1); the strings
/// and rules are the web's and the API's.

const _future = '2099-01-01T00:00:00+06:00';

Map<String, dynamic> _prediction() => <String, dynamic>{
  'platform': 'youtube',
  'format': 'MIDROLL_SEGMENT',
  'p10': 4625,
  'p25': 5900,
  'median': 7730,
  'p75': 10128,
  'p90': 12921,
  'content': <String, dynamic>{
    'p10': 7708,
    'p25': 9834,
    'median': 12883,
    'p75': 16880,
    'p90': 21535,
  },
  'exposure': 0.6,
  'learned': false,
  'videos': 8,
  'tier': 'youtube:MICRO:mens-fashion',
};

Map<String, dynamic> _bid(String id, {Map<String, dynamic>? prediction}) =>
    <String, dynamic>{
      'id': id,
      'campaign_id': 'c1',
      'item_id': 'i1',
      'kind': 'BID',
      'format': 'MIDROLL_SEGMENT',
      'platform': 'youtube',
      'terms': <String, dynamic>{'model': 'FLAT', 'price_paisa': 400000},
      'funding_paisa': 400000,
      'delivery_date': '2099-01-10',
      'revisions': 2,
      'pitch': 'I review panjabis every week for my viewers in Dhaka.',
      'samples': <String>[],
      'state': 'SUBMITTED',
      'can_edit': true,
      'agreed_at': null,
      'counter': null,
      'creator': <String, dynamic>{
        'display_name': 'Rima Styles and Everyday Fashion',
      },
      'prediction': prediction,
    };

Future<AuthHarness> _pump(
  WidgetTester tester,
  AppLocale locale,
  Widget home,
  void Function(AuthHarness) routes,
) async {
  final auth = AuthHarness();
  routes(auth);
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
        hireWorkRepositoryProvider.overrideWithValue(
          HireWorkRepository(auth.repository.api),
        ),
        creatorHireProvider.overrideWithValue(false),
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
        home: home,
      ),
    ),
  );
  await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
  return auth;
}

void main() {
  test('strings and rules match the web and the API', () {
    expect(hireIntelBn.keys.toSet(), hireIntelEn.keys.toSet());
    final web = File('../web/lib/hire-intel.ts').readAsStringSync();
    final en = web.substring(
      web.indexOf('export const hireIntelEn'),
      web.indexOf('export const hireIntelBn'),
    );
    final webEn = <String, String>{
      for (final m in RegExp(
        r"^  '([^']+)':\s*'((?:[^'\\]|\\.)*)',$",
        multiLine: true,
      ).allMatches(en))
        m.group(1)!: m.group(2)!.replaceAll(r"\'", "'"),
    };
    expect(hireIntelEn, webEn);
    for (final entry in hireIntelBn.entries) {
      expect(entry.value, matches(RegExp('[ঀ-৿]')), reason: entry.key);
    }
    final service = File(
      '../../backend/app/discovery/hire/service.py',
    ).readAsStringSync();
    for (final key in <String>['content', 'exposure', 'learned', 'videos']) {
      expect(service, contains('"$key":'), reason: key);
    }

    // The same bar as the web's test.
    expect(
      predictionBar(<String, dynamic>{
        'p10': 7708,
        'p25': 9834,
        'median': 12883,
        'p90': 21535,
      }),
      (p25: 15, median: 37),
    );
    expect(exposurePercent(<String, dynamic>{'exposure': 0.6}), 60);
    expect(exposurePercent(<String, dynamic>{'exposure': 1}), isNull);
  });

  for (final locale in AppLocale.values) {
    testWidgets('the bid table shows P10–P90 (${locale.name})', (tester) async {
      await _pump(tester, locale, const CampaignBidsScreen(campaignId: 'c1'), (
        auth,
      ) {
        auth.adapter
          ..onJson('GET', '/hire/campaigns/c1', <String, dynamic>{
            'id': 'c1',
            'title': 'Eid panjabi review videos for the whole family',
            'state': 'OPEN',
            'apply_until': _future,
          })
          ..onJson('GET', '/hire/campaigns/c1/bids', <String, dynamic>{
            'items': <Map<String, dynamic>>[
              _bid('b1', prediction: _prediction()),
              _bid('b2'),
            ],
          });
      });
      expectNoOverflow(tester);
      final strings = locale == AppLocale.bn ? hireIntelBn : hireIntelEn;
      expect(find.textContaining('7730'), findsOneWidget);
      expect(
        find.textContaining(
          strings['hire.i.range']!
              .replaceAll('{low}', '4625')
              .replaceAll('{high}', '12921'),
        ),
        findsOneWidget,
      );
      expect(
        find.textContaining(
          strings['hire.i.exposure']!.replaceAll('{pct}', '60'),
        ),
        findsOneWidget,
      );
      // The second creator has no verified videos: no prediction, said so.
      final none = find.text(
        (locale == AppLocale.bn ? hireWorkBn : hireWorkEn)['hire.w.prediction']!,
      );
      await scrollTo(tester, none);
      expect(none, findsOneWidget);
      expectNoOverflow(tester);
    });
  }
}
