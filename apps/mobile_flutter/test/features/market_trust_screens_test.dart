import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/data/auth/auth_controller.dart';
import 'package:ecomsbd/data/auth/auth_models.dart';
import 'package:ecomsbd/data/hire/review.dart';
import 'package:ecomsbd/data/market/trust.dart';
import 'package:ecomsbd/data/network/network_access.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/market_trust/trust_views.dart';
import 'package:ecomsbd/features/network/network_widgets.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/growth_strings.dart';
import 'package:ecomsbd/l10n/trust_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// V5 WP-M6.1 on the phone:
///
/// * the creator's level card, deals to review, the review sheet (stars, the
///   side's tags, text) and the leaderboard opt-in;
/// * the seller's badges and what each needs;
/// * every screen fits 360×800 in English and Bangla; no amount on the board.

AccountProfile _profile(String kind) =>
    AccountProfile.fromJson(<String, dynamic>{
      'user_id': 'user-1',
      'session_id': 'session-1',
      'masked_phone': null,
      'display_name': 'Rima',
      'locale': 'en',
      'tenant_id': 'ws-1',
      'role': 'OWNER',
      'permissions': const <String>['market.view', 'market.manage'],
      'needs_onboarding': false,
      'market_available': true,
      'market_creator_signup': true,
      'tenants': <Map<String, dynamic>>[
        <String, dynamic>{
          'id': 'ws-1',
          'name': 'Rima',
          'role': 'OWNER',
          'onboarding_complete': true,
          'kind': kind,
        },
      ],
    });

class _Profiled extends AuthController {
  _Profiled(super.repository, AccountProfile profile)
    : super(providerSignIn: FakeProviderSignIn()) {
    state = AuthState(stage: AuthStage.ready, profile: profile);
  }
}

Future<AuthHarness> _pump(
  WidgetTester tester,
  Widget home, {
  required AppLocale locale,
  required String kind,
  required void Function(AuthHarness) routes,
}) async {
  final auth = AuthHarness();
  routes(auth);
  final controller = _Profiled(auth.repository, _profile(kind));
  tester.view.physicalSize = referencePhone * 3;
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  addTearDown(() async {
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump();
    if (controller.mounted) controller.dispose();
    auth.dispose();
    activeAppLocale = AppLocale.en;
  });
  activeAppLocale = locale;
  await tester.pumpWidget(
    ProviderScope(
      key: UniqueKey(),
      overrides: <Override>[
        effectsModeProvider.overrideWith((ref) => EffectsMode.reduced),
        authControllerProvider.overrideWith((ref) => controller),
        trustRepositoryProvider.overrideWithValue(
          TrustRepository(auth.repository.api),
        ),
        hireReviewRepositoryProvider.overrideWithValue(
          HireReviewRepository(auth.repository.api),
        ),
        networkRepositoryProvider.overrideWithValue(
          NetworkRepository(auth.repository.api),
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
        home: home,
      ),
    ),
  );
  await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
  return auth;
}

String _tr(AppLocale locale, String key) =>
    (locale == AppLocale.bn ? trustBn : trustEn)[key]!;

final _pending = <String, dynamic>{
  'enabled': true,
  'tags': reviewTags['CREATOR'],
  'items': <Map<String, dynamic>>[
    <String, dynamic>{
      'contract_id': 'contract-1',
      'listing_id': 'listing-1',
      'opens_at': '2026-12-01T00:00:00Z',
      'closes_at': DateTime.now()
          .add(const Duration(days: 5))
          .toUtc()
          .toIso8601String(),
      'deal': <String, dynamic>{
        'title_en': 'Cotton Panjabi for Eid with a long descriptive title',
      },
      'counterpart': <String, dynamic>{'name': 'Noor Fashion'},
    },
  ],
  'hire_items': <Map<String, dynamic>>[
    <String, dynamic>{
      'hire_id': 'hire-1',
      'title': 'Eid short',
      'deal': null,
      'counterpart': <String, dynamic>{'name': 'Noor Fashion'},
      'opens_at': '2026-12-01T00:00:00Z',
      'closes_at': DateTime.now()
          .add(const Duration(days: 2))
          .toUtc()
          .toIso8601String(),
      'tags': hireReviewTags['CREATOR'],
    },
  ],
};

/// What others read about one creator: two pages.
Map<String, dynamic> _reader({required bool second}) => <String, dynamic>{
  'summary': <String, dynamic>{
    'rating_avg': '4.7',
    'count': 12,
    'bars': <String, int>{'5': 9, '4': 2, '3': 1, '2': 0, '1': 0},
    'top_tags': <Map<String, dynamic>>[
      <String, dynamic>{'tag': 'GREAT_CONTENT', 'count': 8},
    ],
    'is_new': false,
  },
  'items': <Map<String, dynamic>>[
    <String, dynamic>{
      'stars': second ? 3 : 5,
      'tags': <String>['ON_BRIEF', 'POSTED_ON_TIME', 'REAL_BUYERS'],
      'text': second ? null : 'Great posts, real buyers',
      'text_hidden': second,
      'month': '2026-12',
      'author_kind': <String, dynamic>{
        'side': second ? 'CREATOR' : 'SELLER',
        'category': second ? 'home-kitchen' : 'CLOTHING',
      },
      'work': 'DEAL',
      'reply': second ? null : 'Thank you',
    },
  ],
  'next_cursor': second ? null : 'page-2',
};

final _received = <String, dynamic>{
  'items': <Map<String, dynamic>>[
    <String, dynamic>{
      'id': 'review-1',
      'contract_id': 'contract-2',
      'author_side': 'SELLER',
      'stars': 4,
      'tags': <String>['GREAT_CONTENT', 'POSTED_ON_TIME'],
      'text': 'Great posts, real buyers',
      'text_masked': true,
      'submitted_at': '2026-12-02T10:00:00Z',
      'revealed': true,
      'moderation': 'VISIBLE',
      'reply': null,
      'can_reply': true,
      'can_report': true,
      'reported': false,
      'deal': <String, dynamic>{'title_en': 'Silk saree'},
      'counterpart': <String, dynamic>{'name': 'Noor Fashion'},
    },
  ],
};

final _referrals = <String, dynamic>{
  'code': 'rima.styles',
  'path': '/earn?ref=rima.styles',
  'boost_until': DateTime.now()
      .add(const Duration(days: 20))
      .toUtc()
      .toIso8601String(),
  'boost_days': 30,
  'counts': <String, int>{
    'PENDING': 1,
    'QUALIFIED': 0,
    'REWARDED': 1,
    'VOID': 0,
  },
  'items': <Map<String, dynamic>>[
    <String, dynamic>{
      'id': 'r-1',
      'handle': 'nila.looks',
      'state': 'REWARDED',
      'created_at': '2026-11-01T00:00:00Z',
      'rewarded_at': '2026-12-01T00:00:00Z',
      'reward_until': '2026-12-31T00:00:00Z',
    },
    <String, dynamic>{
      'id': 'r-2',
      'handle': null,
      'state': 'PENDING',
      'created_at': '2026-12-02T00:00:00Z',
      'rewarded_at': null,
      'reward_until': null,
    },
  ],
};

void _creatorRoutes(AuthHarness auth) {
  auth.adapter
    ..onJson('GET', '/market/creator/referrals', _referrals)
    ..onJson('GET', '/market/trust', <String, dynamic>{
      'kind': 'CREATOR',
      'level': 2,
      'level_name': 'RISING',
      'level_changed_at': '2026-12-03T20:00:00Z',
      'progress': <String, dynamic>{
        'delivered': 12,
        'failed': 2,
        'lower_bound': 0.6,
        'upheld_disputes': 0,
        'next': <String, dynamic>{
          'level': 3,
          'name': 'PRO',
          'min_delivered': 50,
          'min_lower_bound': 0.65,
          'max_upheld': 1,
          'delivered_to_go': 38,
        },
      },
      'history': <Map<String, dynamic>>[
        <String, dynamic>{
          'from': 1,
          'to': 2,
          'changed_at': '2026-12-03T20:00:00Z',
        },
      ],
      'rating': '4.6',
      'reviews': 3,
      'leaderboard_opt_in': false,
      'leaderboard': null,
      'computed': true,
      'reviews_enabled': true,
    })
    ..onJson('GET', '/market/reviews/pending', _pending)
    ..onJson('GET', '/market/reviews', _received)
    ..onJson('GET', '/market/leaderboard', <String, dynamic>{
      'month': '2026-12',
      'entries': <Map<String, dynamic>>[
        <String, dynamic>{
          'rank': 1,
          'handle': 'rima.styles',
          'display_name': 'Rima Styles',
          'level': 3,
          'orders_band': '10+',
        },
      ],
      'count': 1,
      'updated_at': '2026-12-05T20:00:00Z',
      'opted_in': false,
      'me': null,
    })
    ..onJson('POST', '/market/reviews', <String, dynamic>{})
    ..onJson('POST', '/hires/hire-1/review', <String, dynamic>{})
    ..onJson('POST', '/market/reviews/review-1/reply', <String, dynamic>{})
    ..onJson('POST', '/market/reviews/review-1/report', <String, dynamic>{})
    ..onJson('PATCH', '/market/creator/profile', <String, dynamic>{});
}

void main() {
  test('stars, tags, level share and days left', () {
    expect(starLine(4), '★★★★☆');
    expect(starLine(0), '☆☆☆☆☆');
    expect(toggleTag('SELLER', const <String>[], 'PAYS_ON_TIME'), isEmpty);
    var picked = <String>[];
    for (final tag in reviewTags['SELLER']!) {
      picked = toggleTag('SELLER', picked, tag);
    }
    expect(picked, hasLength(maxReviewTags));
    expect(toggleTag('SELLER', picked, picked.first), picked.skip(1).toList());
    expect(levelShare(12, 50), closeTo(0.24, 1e-9));
    expect(levelShare(80, 50), 1);
    expect(levelShare(400, null), 1);
    final now = DateTime.utc(2026, 12, 5);
    expect(daysLeft(DateTime.utc(2026, 12, 6, 12), now: now), 2);
    expect(daysLeft(DateTime.utc(2026, 12, 4), now: now), 0);
    expect(daysLeft(null, now: now), 0);
  });

  test('both kinds wait, soonest first; an older API still reads', () {
    final both = PendingReviews.fromJson(_pending);
    expect(both.items.map((i) => i.id), <String>['hire-1', 'contract-1']);
    expect(both.items.map((i) => i.title).first, 'Eid short');
    final old = PendingReviews.fromJson(
      <String, dynamic>{..._pending}..remove('hire_items'),
    );
    expect(old.items.single.hire, isFalse);
    final review = TrustReview.fromJson(const <String, dynamic>{
      'id': 'r',
      'author_side': 'SELLER',
      'stars': 4,
      'tags': <String>[],
      'text': 'ok',
    });
    expect(review.moderation, 'VISIBLE');
    expect(review.reply, isNull);
    expect(review.canReply || review.canReport || review.reported, isFalse);
  });

  test('WP-M6.3: every growth string is in English and Bangla', () {
    expect(growthBn.keys.toSet(), growthEn.keys.toSet());
    for (final state in <String>['PENDING', 'QUALIFIED', 'REWARDED', 'VOID']) {
      expect(growthEn['growth.ref.state.$state'], isNotNull, reason: state);
    }
    const referrals = Referrals(items: <ReferredCreator>[], boostDays: 30);
    expect(referrals.url, isNull);
    expect(referrals.boostActive(), isFalse);
    final linked = Referrals.fromJson(_referrals);
    expect(linked.url, 'https://ecomsbd.com/earn?ref=rima.styles');
    expect(linked.boostActive(), isTrue);
    expect(linked.items.map((i) => i.handle), <String?>['nila.looks', null]);
  });

  test(
    'every trust string is in English and Bangla, with every tag and badge',
    () {
      expect(trustBn.keys.toSet(), trustEn.keys.toSet());
      for (final tag in <String>[
        ...reviewTags['SELLER']!,
        ...reviewTags['CREATOR']!,
      ]) {
        expect(trustEn['trust.tag.$tag'], isNotNull, reason: tag);
      }
      for (final badge in sellerBadges) {
        expect(trustBn['trust.badge.$badge'], isNotNull, reason: badge);
      }
    },
  );

  for (final locale in AppLocale.values) {
    group('reviews (${locale.name})', () {
      testWidgets('a hire is reviewed from the list, on its own address', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          const Scaffold(
            body: SingleChildScrollView(
              child: PendingReviewsCard(side: 'CREATOR'),
            ),
          ),
          locale: locale,
          kind: 'CREATOR',
          routes: _creatorRoutes,
        );
        await tester.tap(find.text('Eid short'));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        // A screen reader hears "4 of 5", not five loose stars.
        expect(
          find.byTooltip(
            locale == AppLocale.bn ? '৫ তারার মধ্যে ৪' : '4 of 5 stars',
          ),
          findsOneWidget,
        );
        await tester.tap(find.byKey(const ValueKey<String>('review-star-4')));
        await tester.pump();
        final send = find.text(_tr(locale, 'trust.form.send'));
        await tester.ensureVisible(send);
        await tester.tap(send);
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter.to('POST', '/hires/hire-1/review').single.jsonBody,
          containsPair('stars', 4),
        );
        expect(auth.adapter.to('POST', '/market/reviews'), isEmpty);
        expect(tester.takeException(), isNull);
      });

      testWidgets('a received review is answered once and reported', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          const Scaffold(
            body: SingleChildScrollView(child: ReceivedReviewsCard()),
          ),
          locale: locale,
          kind: 'CREATOR',
          routes: _creatorRoutes,
        );
        final send = find.byKey(const ValueKey<String>('review-answer-send'));
        await tester.tap(find.byKey(const ValueKey<String>('reply-review-1')));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(tester.widget<FilledButton>(send).onPressed, isNull);
        await tester.enterText(
          find.byKey(const ValueKey<String>('review-answer')),
          ' Thank you ',
        );
        await tester.pump();
        await tester.tap(send);
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter
              .to('POST', '/market/reviews/review-1/reply')
              .single
              .jsonBody,
          <String, dynamic>{'text': 'Thank you'},
        );
        await tester.tap(find.byKey(const ValueKey<String>('report-review-1')));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(tester.widget<FilledButton>(send).onPressed, isNull);
        await tester.tap(find.text(_tr(locale, 'trust.report.FAKE')));
        await tester.pump();
        await tester.tap(send);
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter
              .to('POST', '/market/reviews/review-1/report')
              .single
              .jsonBody,
          <String, dynamic>{'reason': 'FAKE', 'note': null},
        );
        expect(tester.takeException(), isNull);
      });

      testWidgets('the shop card opens its reviews, page by page', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          const BrandsScreen(),
          locale: locale,
          kind: 'CREATOR',
          routes: (auth) => auth.adapter
            ..onJson('GET', '/network/brands', <String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'shop-1',
                  'name': 'Noor Fashion',
                  'rating_avg': '4.7',
                  'reviews': 12,
                },
                <String, dynamic>{'id': 'shop-2', 'name': 'No reviews yet'},
              ],
            })
            ..on(
              'GET',
              '/network/brands/shop-1/reviews',
              (request) =>
                  FakeReply(_reader(second: request.query['cursor'] != null)),
            ),
        );
        expectNoOverflow(tester);
        final bangla = locale == AppLocale.bn;
        // Only the shop with reviews shows a rating.
        final badge = find.byKey(const ValueKey<String>('open-reviews'));
        expect(badge, findsOneWidget);
        expect(find.text(bangla ? '★ ৪.৭ (১২)' : '★ 4.7 (12)'), findsOneWidget);
        await tester.tap(badge);
        await settle(
          tester,
          frames: 10,
          step: const Duration(milliseconds: 50),
        );
        expectNoOverflow(tester);
        expect(find.byType(LinearProgressIndicator), findsNWidgets(5));
        expect(find.textContaining('Great posts'), findsOneWidget);
        expect(find.textContaining('Thank you'), findsOneWidget);
        if (bangla) {
          expect(find.textContaining('২০২৬'), findsOneWidget);
          expect(find.textContaining('কাপড় / ফ্যাশন'), findsOneWidget);
        }
        final more = find.byKey(const ValueKey<String>('reviews-more'));
        await scrollTo(tester, more);
        await tester.ensureVisible(more);
        await settle(tester);
        await tester.tap(more);
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        final hidden = find.text(_tr(locale, 'trust.textHidden'));
        await scrollTo(tester, hidden);
        expect(hidden, findsOneWidget);
        expect(find.textContaining('home-kitchen'), findsNothing);
        expect(
          find.textContaining(bangla ? 'ঘর ও রান্নাঘর' : 'Home & kitchen'),
          findsOneWidget,
        );
        expect(more, findsNothing);
        expect(
          auth.adapter
              .to('GET', '/network/brands/shop-1/reviews')
              .last
              .query['cursor'],
          'page-2',
        );
        expectNoOverflow(tester);
      });
    });

    group('creator (${locale.name})', () {
      testWidgets('the level card, a review written, the leaderboard opt-in', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          const Scaffold(
            body: SingleChildScrollView(child: CreatorTrustView()),
          ),
          locale: locale,
          kind: 'CREATOR',
          routes: _creatorRoutes,
        );
        expect(tester.takeException(), isNull);
        expect(
          find.textContaining(_tr(locale, 'trust.level.RISING')),
          findsOneWidget,
        );
        expect(find.textContaining('Cotton Panjabi'), findsOneWidget);
        expect(find.textContaining('★★★★☆'), findsOneWidget);
        expect(find.textContaining('Rima Styles'), findsOneWidget);
        // The board carries no amount.
        expect(find.textContaining('৳'), findsNothing);

        await tester.ensureVisible(find.textContaining('Cotton Panjabi'));
        await tester.tap(find.textContaining('Cotton Panjabi'));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(tester.takeException(), isNull);
        await tester.tap(find.byKey(const ValueKey<String>('review-star-4')));
        await tester.pump();
        await tester.tap(find.text(_tr(locale, 'trust.tag.PAYS_ON_TIME')));
        await tester.pump();
        await tester.enterText(
          find.byType(TextField).last,
          'Paid every Friday',
        );
        final send = find.text(_tr(locale, 'trust.form.send'));
        await tester.ensureVisible(send);
        await tester.tap(send);
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        final body = auth.adapter.to('POST', '/market/reviews').single.jsonBody;
        expect(body['contract_id'], 'contract-1');
        expect(body['stars'], 4);
        expect(body['tags'], <String>['PAYS_ON_TIME']);
        expect(body['text'], 'Paid every Friday');

        final optIn = find.byType(Switch);
        await tester.ensureVisible(optIn);
        await tester.tap(optIn);
        await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter
              .to('PATCH', '/market/creator/profile')
              .single
              .jsonBody['leaderboard_opt_in'],
          isTrue,
        );
      });

      testWidgets(
        'WP-M6.3: the invite link, boost and who joined fit 360×800',
        (tester) async {
          await _pump(
            tester,
            const Scaffold(body: SingleChildScrollView(child: ReferralCard())),
            locale: locale,
            kind: 'CREATOR',
            routes: _creatorRoutes,
          );
          expect(tester.takeException(), isNull);
          String g(String key) =>
              (locale == AppLocale.bn ? growthBn : growthEn)[key]!;
          expect(
            find.text('https://ecomsbd.com/earn?ref=rima.styles'),
            findsOneWidget,
          );
          expect(
            find.textContaining(
              g('growth.ref.boostOn').replaceAll('{date}', '').trim(),
            ),
            findsOneWidget,
          );
          expect(
            find.textContaining(
              '@nila.looks · ${g('growth.ref.state.REWARDED')}',
            ),
            findsOneWidget,
          );
          expect(
            find.textContaining(
              '${g('growth.ref.unnamed')} · ${g('growth.ref.state.PENDING')}',
            ),
            findsOneWidget,
          );
          // Visibility only: no amount anywhere on the card.
          expect(find.textContaining('৳'), findsNothing);
          await tester.tap(find.byKey(const Key('referral-copy')));
          await tester.pump();
          expect(find.text(g('growth.ref.copied')), findsOneWidget);
        },
      );
    });

    group('seller (${locale.name})', () {
      testWidgets('the badges and what each needs fit 360×800', (tester) async {
        await _pump(
          tester,
          const SellerTrustScreen(),
          locale: locale,
          kind: 'SELLER',
          routes: (auth) {
            auth.adapter
              ..onJson('GET', '/market/trust', <String, dynamic>{
                'kind': 'SELLER',
                'badges': <String>['HIGH_DELIVERY'],
                'progress': <String, dynamic>{
                  'PAYS_ON_TIME': <String, dynamic>{
                    'on_time_statements': 1,
                    'needed': 3,
                    'within_days': 3,
                    'overdue_now': false,
                    'escrow_funded': false,
                  },
                  'HIGH_DELIVERY': <String, dynamic>{
                    'parcels': 120,
                    'needed_parcels': 50,
                    'lower_bound': 0.82,
                    'needed_lower_bound': 0.75,
                  },
                  'FAST_REPLY': <String, dynamic>{
                    'threads': 4,
                    'needed_threads': 10,
                    'median_minutes': 35.5,
                    'under_minutes': 120,
                  },
                },
                'delivered_rate_band': '80–90%',
                'rating': null,
                'reviews': 0,
                'computed': true,
                'reviews_enabled': true,
              })
              ..onJson('GET', '/market/reviews/pending', <String, dynamic>{
                'enabled': true,
                'items': <Map<String, dynamic>>[],
              })
              ..onJson('GET', '/market/reviews', <String, dynamic>{
                'items': <Map<String, dynamic>>[],
              });
          },
        );
        expect(tester.takeException(), isNull);
        for (final badge in sellerBadges) {
          expect(find.text(_tr(locale, 'trust.badge.$badge')), findsOneWidget);
        }
        expect(find.byIcon(Icons.verified_rounded), findsOneWidget);
        expect(find.textContaining('80–90%'), findsOneWidget);
        expect(
          find.text(_tr(locale, 'trust.reviews.pendingEmpty')),
          findsOneWidget,
        );
      });
    });
  }
}
