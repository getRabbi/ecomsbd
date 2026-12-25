import 'dart:io';

import 'package:ecomsbd/data/hire/growth.dart';
import 'package:ecomsbd/data/hire/review.dart';
import 'package:ecomsbd/data/hire/work.dart';
import 'package:ecomsbd/data/market/trust.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/hire/hire_screens.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/hire_review_strings.dart';
import 'package:ecomsbd/l10n/trust_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// V6 WP-H6.1 on the phone: the review card and sheet of a hire; strings, tags and
/// rules are the web's and the API's.

const _future = '2099-01-01T00:00:00+06:00';

Json _review({bool written = false}) => <String, dynamic>{
  'state': 'OPEN',
  'opens_at': '2026-12-01T00:00:00Z',
  'closes_at': _future,
  'can_write': !written,
  'tags': hireReviewTags['SELLER'],
  'mine': written
      ? <String, dynamic>{
          'id': 'r1',
          'author_side': 'SELLER',
          'stars': 5,
          'tags': <String>['GREAT_CONTENT', 'GOOD_RESULTS'],
          'text': 'Great work',
          'text_masked': false,
          'submitted_at': '2026-12-02T00:00:00Z',
          'revealed': false,
        }
      : null,
  'theirs_submitted': true,
  'theirs': null,
  'enabled': true,
};

Json _hire(Json? review) => <String, dynamic>{
  'id': 'h1',
  'state': 'SETTLED',
  'side': 'SELLER',
  'title': 'Eid short',
  'format': 'SHORT_VIDEO',
  'platform': 'youtube',
  'terms': <String, dynamic>{'model': 'FLAT', 'price_paisa': 200000},
  'funding_paisa': 200000,
  'seller_fee_paisa': 10000,
  'total_paisa': 210000,
  'protection': 'ESCROW',
  'unprotected': false,
  'draft_due_at': _future,
  'counterpart': <String, dynamic>{'name': 'Rima'},
  'milestones': <dynamic>[],
  'timeline': <dynamic>[],
  'version': 3,
  'deliverable': null,
  'result_card': null,
  'review': review,
};

Future<AuthHarness> _pump(WidgetTester tester, AppLocale locale) async {
  final auth = AuthHarness();
  var sent = false;
  auth.adapter
    ..on('GET', '/hires/h1', (_) => FakeReply(_hire(_review(written: sent))))
    ..on('POST', '/hires/h1/review', (_) {
      sent = true;
      return FakeReply(_hire(_review(written: true)), statusCode: 201);
    });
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
        hireReviewRepositoryProvider.overrideWithValue(
          HireReviewRepository(auth.repository.api),
        ),
        trustRepositoryProvider.overrideWithValue(
          TrustRepository(auth.repository.api),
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
        home: const HireScreen(hireId: 'h1'),
      ),
    ),
  );
  await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
  return auth;
}

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await settle(tester);
  await tester.tap(finder);
  await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
}

void main() {
  test('strings, tags and the window line match the web and the API', () {
    final web = File('../web/lib/hire-review.ts').readAsStringSync();
    final webKeys = RegExp(r"^  '([^']+)':", multiLine: true)
        .allMatches(web.substring(0, web.indexOf('export const hireReviewBn')))
        .map((m) => m.group(1))
        .toSet();
    expect(hireReviewEn.keys.toSet(), webKeys);
    expect(hireReviewBn.keys.toSet(), webKeys);
    for (final entry in hireReviewBn.entries) {
      expect(entry.value, matches(RegExp('[ঀ-৿]')), reason: entry.key);
    }
    final api = File(
      '../../backend/app/reviews/trust.py',
    ).readAsStringSync().split('HIRE_TAGS: dict')[1].split('\n}')[0];
    for (final side in <String>['SELLER', 'CREATOR']) {
      final own = RegExp('"$side": \\(([^)]*)\\)').firstMatch(api)!.group(1)!;
      expect(
        RegExp(r'"(\w+)"').allMatches(own).map((m) => m.group(1)).toList(),
        hireReviewTags[side],
      );
      for (final tag in hireReviewTags[side]!) {
        final key = 'trust.tag.$tag';
        expect(trustBn[key] ?? hireReviewBn[key], isNotNull, reason: tag);
      }
    }
    expect(
      toggleTagOf(hireReviewTags['SELLER']!, const <String>[], 'REAL_BUYERS'),
      isEmpty,
    );
    expect(reviewLine(null), isNull);
    expect(
      reviewLine(<String, dynamic>{..._review(), 'state': 'NOT_YET'}),
      isNull,
    );
    expect(
      reviewLine(<String, dynamic>{..._review(), 'enabled': false}),
      isNull,
    );
    final now = DateTime.parse(_future).subtract(const Duration(days: 10));
    expect(reviewLine(_review(), now: now), (key: 'hire.rv.theirs', n: 10));
    expect(reviewLine(_review(written: true), now: now), (
      key: 'hire.rv.waiting',
      n: 10,
    ));
  });

  for (final locale in AppLocale.values) {
    testWidgets('a seller reviews a settled hire at 360x800 (${locale.name})', (
      tester,
    ) async {
      final auth = await _pump(tester, locale);
      expectNoOverflow(tester);
      final write = find.byKey(const ValueKey<String>('hire-review-write'));
      // It stands first while it can be written: no scrolling to find it.
      expect(write.hitTestable(), findsOneWidget);
      expect(
        tester.getTopLeft(write).dy,
        lessThan(
          tester
              .getTopLeft(
                find.text(AppStrings(locale).t('hire.w.hireState.SETTLED')),
              )
              .dy,
        ),
      );
      await tester.tap(write);
      await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
      expectNoOverflow(tester);
      await _tap(tester, find.byKey(const ValueKey<String>('review-star-5')));
      await _tap(
        tester,
        find.text(AppStrings(locale).t('trust.tag.GOOD_RESULTS')),
      );
      await _tap(tester, find.text(AppStrings(locale).t('trust.form.send')));
      final sent = auth.adapter.requests.firstWhere(
        (r) => r.path == '/hires/h1/review',
      );
      expect(sent.jsonBody['stars'], 5);
      expect(sent.jsonBody['tags'], <String>['GOOD_RESULTS']);
      expect(sent.jsonBody.containsKey('contract_id'), isFalse);
      // The card now shows my review and waits for theirs.
      final mine = find.text(AppStrings(locale).t('hire.rv.mine'));
      await scrollTo(tester, mine);
      expect(mine, findsOneWidget);
      expect(write, findsNothing);
      expectNoOverflow(tester);
    });
  }
}
