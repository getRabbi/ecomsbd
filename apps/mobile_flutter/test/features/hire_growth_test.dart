import 'dart:io';

import 'package:ecomsbd/data/hire/growth.dart';
import 'package:ecomsbd/data/hire/work.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/hire/growth_widgets.dart';
import 'package:ecomsbd/features/hire/hire_screens.dart';
import 'package:ecomsbd/features/hire/opportunity_screens.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/hire_growth_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// V6 WP-H4 on the phone: swarm join, badges, the result card; the strings and
/// rules are the web's and the API's.

const _future = '2099-01-01T00:00:00+06:00';

Map<String, dynamic> _opportunity({Map<String, dynamic>? mySlot}) =>
    <String, dynamic>{
      'id': 'c1',
      'state': 'OPEN',
      'accepting': true,
      'published_at': _future,
      'brief': <String, dynamic>{
        'title': 'Eid swarm for short videos',
        'pricing_mode': 'SWARM',
        'key_messages': <String>['Say the code twice'],
        'timeline': <String, dynamic>{'draft_due': _future},
      },
      'items': <dynamic>[
        <String, dynamic>{
          'id': 'i1',
          'format': 'SHORT_VIDEO',
          'platforms': <String>['youtube', 'tiktok'],
        },
      ],
      'reasons': <String>[],
      'my_bids': <dynamic>[],
      'swarm': <String, dynamic>{
        'slots': 20,
        'slots_filled': 7,
        'slots_left': 13,
        'slot_price_paisa': 200000,
      },
      'my_slot': mySlot,
    };

Map<String, dynamic> _hire(String? card) => <String, dynamic>{
  'id': 'h1234567',
  'state': 'SETTLED',
  'side': 'CREATOR',
  'title': 'Eid short',
  'format': 'SHORT_VIDEO',
  'platform': 'youtube',
  'terms': <String, dynamic>{'model': 'FLAT', 'price_paisa': 200000},
  'funding_paisa': 200000,
  'net_max_paisa': 190000,
  'protection': 'ESCROW',
  'unprotected': false,
  'draft_due_at': _future,
  'counterpart': <String, dynamic>{'name': 'Noor Fashion House'},
  'milestones': <dynamic>[],
  'timeline': <dynamic>[],
  'version': 3,
  'deliverable': null,
  'result_card': card,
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
        hireGrowthRepositoryProvider.overrideWithValue(
          HireGrowthRepository(auth.repository.api),
        ),
        creatorHireProvider.overrideWithValue(true),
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

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await scrollTo(tester, finder);
  await tester.ensureVisible(finder);
  await settle(tester);
  await tester.tap(finder);
  await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
}

List<String> _quoted(String source, String pattern) => RegExp(pattern)
    .firstMatch(source)!
    .group(1)!
    .split(',')
    .map((s) => s.trim())
    .where((s) => s.isNotEmpty)
    .map((s) => s.replaceAll(RegExp('["\']'), ''))
    .toList();

void main() {
  test('strings and rules match the web and the API', () {
    expect(hireGrowthBn.keys.toSet(), hireGrowthEn.keys.toSet());
    final web = File('../web/lib/hire-growth.ts').readAsStringSync();
    final webKeys = RegExp(r"^  '([^']+)':", multiLine: true)
        .allMatches(web.substring(0, web.indexOf('export const hireGrowthBn')))
        .map((m) => m.group(1))
        .toSet();
    expect(hireGrowthEn.keys.toSet(), webKeys);
    for (final entry in hireGrowthBn.entries) {
      expect(entry.value, matches(RegExp('[ঀ-৿]')), reason: entry.key);
    }
    final growth = File(
      '../../backend/app/creator_profiles/growth.py',
    ).readAsStringSync();
    expect(_quoted(growth, r'\nBADGES = \(([^)]*)\)'), growthBadges);
    expect(_quoted(growth, r'\nMETRICS = \(([^)]*)\)'), boardMetrics);
    final brief = File(
      '../../backend/app/hire_campaigns/brief.py',
    ).readAsStringSync();
    expect(
      RegExp(r'\nMAX_SLOTS = (\d+)').firstMatch(brief)!.group(1),
      '$maxSlots',
    );

    expect(canJoin(_opportunity()), isTrue);
    expect(canJoin(_opportunity(mySlot: <String, dynamic>{'id': 's'})), false);
    expect(
      canJoin(<String, dynamic>{..._opportunity(), 'accepting': false}),
      false,
    );
    expect(cardActions(seller: false, state: 'MEASURING', card: null), <String>[
      'ask',
    ]);
    expect(cardActions(seller: false, state: 'PUBLISHED', card: null), isEmpty);
    expect(
      cardActions(seller: true, state: 'SETTLED', card: 'REQUESTED'),
      <String>['allow', 'refuse'],
    );
    expect(
      cardHeadline(<String, dynamic>{
        'state': 'ALLOWED',
        'orders': 47,
        'views': 9,
      }),
      (key: 'hire.g.card.orders', n: 47),
    );
    expect(
      cardHeadline(<String, dynamic>{
        'state': 'ALLOWED',
        'orders': 0,
        'views': 900,
      }),
      (key: 'hire.g.card.views', n: 900),
    );
    expect(cardHeadline(<String, dynamic>{'state': 'REQUESTED'}), isNull);
  });

  for (final locale in AppLocale.values) {
    testWidgets('a creator joins a swarm at 360x800 (${locale.name})', (
      tester,
    ) async {
      final auth = await _pump(
        tester,
        locale,
        const OpportunityScreen(campaignId: 'c1'),
        (auth) => auth.adapter
          ..onJson('GET', '/opportunities/c1', _opportunity())
          ..onJson('POST', '/opportunities/c1/join', <String, dynamic>{
            'slot': <String, dynamic>{'id': 's1', 'hire_id': 'h1'},
            'hire': _hire(null),
          }),
      );
      expectNoOverflow(tester);
      expect(
        find.text(
          AppStrings(
            locale,
          ).t('hire.g.slotsLeft', <String, Object?>{'left': 13, 'slots': 20}),
        ),
        findsOneWidget,
      );
      expect(find.byKey(const ValueKey<String>('bid-submit')), findsNothing);
      await _tap(tester, find.byKey(const ValueKey<String>('swarm-join')));
      final sent = auth.adapter.requests.firstWhere(
        (r) => r.path == '/opportunities/c1/join',
      );
      expect(sent.jsonBody['platform'], 'youtube');
      expectNoOverflow(tester);
    });

    testWidgets('an allowed result card can be saved (${locale.name})', (
      tester,
    ) async {
      await _pump(
        tester,
        locale,
        const HireScreen(hireId: 'h1234567'),
        (auth) => auth.adapter
          ..onJson('GET', '/hires/h1234567', _hire('ALLOWED'))
          ..onJson('GET', '/hires/h1234567/result-card', <String, dynamic>{
            'state': 'ALLOWED',
            'hire_id': 'h1234567',
            'views': 42300,
            'clicks': 120,
            'orders': 47,
            'shop': 'Noor Fashion House',
            'creator': 'Rima',
          }),
      );
      expectNoOverflow(tester);
      final save = find.byKey(const ValueKey<String>('card-save'));
      await scrollTo(tester, save);
      expect(save, findsOneWidget);
      expect(find.text('Rima'), findsOneWidget);
      expectNoOverflow(tester);
    });
  }

  testWidgets('badges are labelled', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        localizationsDelegates: <LocalizationsDelegate<Object>>[
          AppStrings.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
        ],
        home: Scaffold(
          body: BadgeChips(codes: <String>['VERIFIED_VIEWS', 'RISING']),
        ),
      ),
    );
    await tester.pump();
    expect(find.text('Verified views'), findsOneWidget);
    expect(find.text('Rising'), findsOneWidget);
  });
}
