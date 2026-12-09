import 'dart:io';

import 'package:ecomsbd/data/hire/intel.dart';
import 'package:ecomsbd/data/hire/work.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/hire/campaign_screens.dart';
import 'package:ecomsbd/features/hire/hire_page.dart';
import 'package:ecomsbd/features/hire/intel_widgets.dart';
import 'package:ecomsbd/features/hire/opportunity_screens.dart';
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
      'value': prediction == null ? null : _value(),
    };

Map<String, dynamic> _value() => <String, dynamic>{
  'score': 7.36,
  'rank': 1,
  'expected_cost_paisa': 400000,
  'views_per_taka': 1.48,
  'reliability': 0.92,
  'new': false,
  'on_time': <String, dynamic>{'done': 19, 'of': 20},
  'badges': <String>['BEST_VALUE', 'SAFEST'],
};

Map<String, dynamic> _member(String id, int funding) => <String, dynamic>{
  'bid_id': id,
  'handle': id,
  'display_name': 'Creator $id with a long display name',
  'platform': 'youtube',
  'format': 'MIDROLL_SEGMENT',
  'funding_paisa': funding,
  'views': <String, dynamic>{'p10': 4625, 'median': 7730, 'p90': 12921},
  'value': _value(),
};

Future<AuthHarness> _pump(
  WidgetTester tester,
  AppLocale locale,
  Widget home,
  void Function(AuthHarness) routes, {
  bool creator = false,
}) async {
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
        hireIntelRepositoryProvider.overrideWithValue(
          HireIntelRepository(auth.repository.api),
        ),
        creatorHireProvider.overrideWithValue(creator),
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

    // H5.2: the same advice body and per cent as the web's test.
    expect(
      budgetAdviceBody(
        budgetPaisa: 1000000,
        format: 'MIDROLL_SEGMENT',
        platforms: <String>['youtube'],
        category: '',
      ),
      <String, dynamic>{
        'budget_paisa': 1000000,
        'format': 'MIDROLL_SEGMENT',
        'platforms': <String>['youtube'],
        'category': null,
      },
    );
    expect(
      budgetAdviceBody(
        budgetPaisa: null,
        format: 'X',
        platforms: <String>['youtube'],
        category: '',
      ),
      isNull,
    );
    expect(percentOf(4000), 40);

    // H5.3: sorts, badges and the edited team.
    List<String> listed(String file, String name) => RegExp('"(\\w+)"')
        .allMatches(
          RegExp('\n$name = \\(([^)]*)\\)')
              .firstMatch(
                File(
                  '../../backend/app/discovery/hire/$file',
                ).readAsStringSync().replaceAll('\r\n', '\n'),
              )!
              .group(1)!,
        )
        .map((m) => m.group(1)!)
        .toList();
    expect(listed('bidscore.py', 'SORTS'), bidSorts);
    expect(listed('value.py', 'BADGES'), valueBadges);
    expect(listed('match.py', 'FIT'), fitChips);
    expect(listed('match.py', 'WHY'), whyChips);
    expect(
      File('../../backend/app/discovery/recommend.py').readAsStringSync(),
      contains('INVITE_TOP_MAX = $inviteTopMax'),
    );
    expect(
      memberKey(<String, dynamic>{'bid_id': null, 'handle': 'rima'}),
      '@rima',
    );
    final team = <String, dynamic>{
      'budget_paisa': 900000,
      'members': <dynamic>[_member('a', 400000), _member('b', 300000)],
    };
    expect(teamTotals(team, <String>{}), (
      count: 2,
      totalPaisa: 700000,
      leftPaisa: 200000,
    ));
    expect(teamTotals(team, <String>{'a'}).leftPaisa, 600000);
    final advice = File(
      '../../backend/app/discovery/hire/advice.py',
    ).readAsStringSync();
    for (final basis in <String>['CREATORS', 'BENCHMARK']) {
      expect(advice, contains('basis="$basis"'));
      expect(hireIntelEn['hire.i.basis.$basis'], isNotNull);
    }
    // No seed table (2026-12-09): below 30 market prices, "not enough data yet".
    expect(advice, contains('"$notEnoughData"'));
    expect(
      hireIntelEn.keys.where((k) => k.startsWith('hire.i.source.')),
      isEmpty,
    );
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
        (locale == AppLocale.bn
            ? hireWorkBn
            : hireWorkEn)['hire.w.prediction']!,
      );
      await scrollTo(tester, none);
      expect(none, findsOneWidget);
      expectNoOverflow(tester);
    });

    testWidgets('bids are ranked and a team is suggested (${locale.name})', (
      tester,
    ) async {
      final auth = await _pump(
        tester,
        locale,
        const CampaignBidsScreen(campaignId: 'c1'),
        (auth) {
          auth.adapter
            ..onJson('GET', '/hire/campaigns/c1', <String, dynamic>{
              'id': 'c1',
              'title': 'Eid panjabi review videos for the whole family',
              'state': 'OPEN',
              'pricing_mode': 'BIDDING',
              'apply_until': _future,
            })
            ..onJson('GET', '/hire/campaigns/c1/bids', <String, dynamic>{
              'items': <Map<String, dynamic>>[
                _bid('b1', prediction: _prediction()),
                _bid('b2'),
              ],
            })
            ..onJson(
              'GET',
              '/hire/campaigns/c1/team-suggestion',
              <String, dynamic>{
                'budget_paisa': 900000,
                'total_paisa': 700000,
                'left_paisa': 200000,
                'overlap_bps': 1700,
                'members': <dynamic>[
                  _member('a', 400000),
                  _member('b', 300000),
                ],
                'open_bids': 2,
                'scored_bids': 2,
              },
            );
        },
      );
      final strings = locale == AppLocale.bn ? hireIntelBn : hireIntelEn;
      String total(int n, int sum, int left) => strings['hire.i.teamTotal']!
          .replaceAll('{n}', '$n')
          .replaceAll('{total}', taka(sum))
          .replaceAll('{left}', taka(left));
      await tester.tap(find.byKey(const ValueKey<String>('team-ask')));
      await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
      expect(find.text(total(2, 700000, 200000)), findsOneWidget);
      expectNoOverflow(tester);
      await tester.tap(find.byKey(const ValueKey<String>('team-a')));
      await settle(tester);
      expect(find.text(total(1, 300000, 600000)), findsOneWidget);
      final badge = find.text(strings['hire.i.badge.SAFEST']!);
      await scrollTo(tester, badge);
      expect(badge, findsOneWidget);
      expect(
        find.text(
          strings['hire.i.onTime']!
              .replaceAll('{done}', '19')
              .replaceAll('{of}', '20'),
        ),
        findsOneWidget,
      );
      expectNoOverflow(tester);
      expect(
        auth.adapter.requests.any(
          (r) => r.path == '/hire/campaigns/c1/team-suggestion',
        ),
        isTrue,
      );
    });

    testWidgets('a seller invites who suits the brief (${locale.name})', (
      tester,
    ) async {
      Map<String, dynamic> person(String handle, {bool capped = false}) =>
          <String, dynamic>{
            'handle': handle,
            'display_name': 'Rima Styles and Everyday Fashion',
            'level': 2,
            'rating': '4.6',
            'niches': <String>['kids'],
            'platform': 'youtube',
            'format': 'MIDROLL_SEGMENT',
            'price_paisa': 300000,
            'price_source': 'FAIR',
            'prediction': _prediction(),
            'value': _value(),
            'why': whyChips,
            'invite_capped': capped,
          };
      final auth = await _pump(
        tester,
        locale,
        const Scaffold(
          body: SingleChildScrollView(
            child: RecommendedCreatorsCard(campaignId: 'c1'),
          ),
        ),
        (auth) {
          auth.adapter
            ..onJson(
              'GET',
              '/hire/campaigns/c1/recommended-creators',
              <String, dynamic>{
                'can_invite': true,
                'items': <dynamic>[
                  person('rima'),
                  person('nadia'),
                  person('busy', capped: true),
                ],
              },
            )
            ..onJson('POST', '/hire/campaigns/c1/invite-top', <String, dynamic>{
              'sent': <dynamic>[
                <String, dynamic>{'handle': 'rima'},
              ],
              'skipped': <dynamic>[
                <String, dynamic>{'handle': 'nadia', 'reason': 'capacity'},
              ],
            });
        },
      );
      expectNoOverflow(tester);
      final strings = locale == AppLocale.bn ? hireIntelBn : hireIntelEn;
      expect(
        find.text(strings['hire.i.recInviteTop']!.replaceAll('{n}', '2')),
        findsOneWidget,
      );
      expect(
        tester
            .widget<OutlinedButton>(
              find.byKey(const ValueKey<String>('invite-busy')),
            )
            .onPressed,
        isNull,
      );
      await tester.tap(find.byKey(const ValueKey<String>('invite-top')));
      await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
      expect(find.textContaining('@nadia'), findsNWidgets(2));
      final sent = auth.adapter.requests.firstWhere(
        (r) => r.path == '/hire/campaigns/c1/invite-top',
      );
      expect(sent.jsonBody['count'], 10);
      expectNoOverflow(tester);
    });

    testWidgets('a brief says why it fits (${locale.name})', (tester) async {
      await _pump(tester, locale, const OpportunitiesScreen(), (auth) {
        auth.adapter.onJson('GET', '/opportunities', <String, dynamic>{
          'items': <dynamic>[
            <String, dynamic>{
              'id': 'c1',
              'brief': <String, dynamic>{'title': 'Eid panjabi review videos'},
              'reasons': <String>[],
              'fit': fitChips,
              'bids': '<5',
              'invited': false,
              'answered': true,
            },
          ],
        });
      }, creator: true);
      final strings = locale == AppLocale.bn ? hireIntelBn : hireIntelEn;
      for (final fit in fitChips) {
        expect(find.text(strings['hire.i.fit.$fit']!), findsOneWidget);
      }
      expect(find.text(strings['hire.i.answered']!), findsOneWidget);
      expectNoOverflow(tester);
    });

    testWidgets('a creator sees a fair range (${locale.name})', (tester) async {
      final auth = await _pump(
        tester,
        locale,
        const OpportunityScreen(campaignId: 'c1'),
        (auth) {
          auth.adapter
            ..onJson('GET', '/opportunities/c1', <String, dynamic>{
              'id': 'c1',
              'accepting': true,
              'brief': <String, dynamic>{
                'title': 'Eid panjabi review videos',
                'pricing_mode': 'BIDDING',
                'key_messages': <String>['Soft cotton, true to size'],
              },
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'i1',
                  'format': 'MIDROLL_SEGMENT',
                  'platforms': <String>['youtube'],
                },
              ],
              'reasons': <String>[],
              'my_bids': <dynamic>[],
            })
            ..onJson('GET', '/opportunities/c1/advice', <String, dynamic>{
              'item_id': 'i1',
              'platform': 'youtube',
              'format': 'MIDROLL_SEGMENT',
              'status': 'OK',
              'min_data_points': 30,
              'prediction': _prediction(),
              'cpm': <String, dynamic>{
                'p25_paisa': 6000,
                'median_paisa': 9000,
                'p75_paisa': 13000,
                'data_points': 34,
              },
              'fair': <String, dynamic>{
                'low_paisa': 77000,
                'mid_paisa': 116000,
                'high_paisa': 167000,
              },
              'acceptance': null,
            });
        },
        creator: true,
      );
      await tester.tap(find.byKey(const ValueKey<String>('bid-platform')));
      await settle(tester);
      await tester.tap(find.text('youtube').last);
      await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
      final card = find.byKey(const ValueKey<String>('fair-range'));
      await scrollTo(tester, card);
      final strings = locale == AppLocale.bn ? hireIntelBn : hireIntelEn;
      expect(
        find.text(
          strings['hire.i.fair']!
              .replaceAll('{low}', taka(77000))
              .replaceAll('{high}', taka(167000)),
        ),
        findsOneWidget,
      );
      expect(
        find.textContaining(
          strings['hire.i.dataPoints']!.replaceAll('{n}', '34'),
        ),
        findsOneWidget,
      );
      expect(
        auth.adapter.requests.any((r) => r.path == '/opportunities/c1/advice'),
        isTrue,
      );
      expectNoOverflow(tester);
    });

    testWidgets('a seller sees what a budget buys (${locale.name})', (
      tester,
    ) async {
      final auth = await _pump(
        tester,
        locale,
        const Scaffold(
          body: SingleChildScrollView(
            child: BudgetAdviceCard(
              body: <String, dynamic>{
                'budget_paisa': 1000000,
                'format': 'MIDROLL_SEGMENT',
                'platforms': <String>['youtube'],
                'category': 'mens-fashion',
              },
            ),
          ),
        ),
        (auth) {
          auth.adapter.onJson('POST', '/hire/campaigns/advice', <
            String,
            dynamic
          >{
            'budget_paisa': 1000000,
            'format': 'MIDROLL_SEGMENT',
            'platforms': <String>['youtube'],
            'basis': 'CREATORS',
            'creators': 8,
            'typical_price_paisa': 116000,
            'views': <String, dynamic>{
              'p10': 41000,
              'median': 62000,
              'p90': 98000,
            },
            'clicks': <String, dynamic>{'p10': 164, 'median': 248, 'p90': 392},
            // Orders per click without 30 data points: no orders line numbers.
            'orders': null,
            'delivered_orders': null,
            'status': 'OK',
            'min_data_points': 30,
            'cpm': <String, dynamic>{
              'p25_paisa': 6000,
              'median_paisa': 9000,
              'p75_paisa': 13000,
              'data_points': 41,
            },
            'rates': <String, dynamic>{
              'ctr_bps': 40,
              'conversion_bps': null,
              'delivered_bps': 7000,
            },
          });
        },
      );
      await tester.tap(find.byKey(const ValueKey<String>('budget-advice')));
      await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
      final strings = locale == AppLocale.bn ? hireIntelBn : hireIntelEn;
      expect(
        find.text(
          strings['hire.i.creators']!
              .replaceAll('{n}', '8')
              .replaceAll('{price}', taka(116000)),
        ),
        findsOneWidget,
      );
      expect(
        find.text(
          strings['hire.i.span']!
              .replaceAll('{low}', '41000')
              .replaceAll('{high}', '98000')
              .replaceAll('{mid}', '62000'),
        ),
        findsOneWidget,
      );
      expect(find.text(strings['hire.i.basis.CREATORS']!), findsOneWidget);
      // Orders and delivered orders say "not enough data yet", never a guess.
      expect(find.text(strings['hire.i.notEnoughData']!), findsNWidgets(2));
      expect(
        find.textContaining(
          strings['hire.i.dataPoints']!.replaceAll('{n}', '41'),
        ),
        findsOneWidget,
      );
      final sent = auth.adapter.requests.firstWhere(
        (r) => r.path == '/hire/campaigns/advice',
      );
      expect(sent.jsonBody['category'], 'mens-fashion');
      expectNoOverflow(tester);
    });

    testWidgets(
      'below 30 market prices: not enough data yet (${locale.name})',
      (tester) async {
        await _pump(
          tester,
          locale,
          const Scaffold(
            body: SingleChildScrollView(
              child: BudgetAdviceCard(
                body: <String, dynamic>{
                  'budget_paisa': 1000000,
                  'format': 'MIDROLL_SEGMENT',
                  'platforms': <String>['youtube'],
                  'category': null,
                },
              ),
            ),
          ),
          (auth) {
            auth.adapter.onJson(
              'POST',
              '/hire/campaigns/advice',
              <String, dynamic>{
                'budget_paisa': 1000000,
                'format': 'MIDROLL_SEGMENT',
                'platforms': <String>['youtube'],
                'status': 'NOT_ENOUGH_DATA',
                'min_data_points': 30,
                'basis': null,
                'creators': null,
                'typical_price_paisa': null,
                'views': null,
                'clicks': null,
                'orders': null,
                'delivered_orders': null,
                'cpm': null,
                'rates': null,
              },
            );
          },
        );
        await tester.tap(find.byKey(const ValueKey<String>('budget-advice')));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        final strings = locale == AppLocale.bn ? hireIntelBn : hireIntelEn;
        expect(
          find.byKey(const ValueKey<String>('budget-not-enough-data')),
          findsOneWidget,
        );
        expect(find.text(strings['hire.i.notEnoughData']!), findsOneWidget);
        expect(find.text(strings['hire.i.noViews']!), findsNothing);
        expectNoOverflow(tester);
      },
    );

    testWidgets(
      'a creator sees no fair range without the data (${locale.name})',
      (tester) async {
        await _pump(
          tester,
          locale,
          const Scaffold(
            body: SingleChildScrollView(
              child: FairRangeCard(campaignId: 'c1', platform: 'youtube'),
            ),
          ),
          (auth) {
            auth.adapter
                .onJson('GET', '/opportunities/c1/advice', <String, dynamic>{
                  'item_id': 'i1',
                  'platform': 'youtube',
                  'format': 'MIDROLL_SEGMENT',
                  'status': 'NOT_ENOUGH_DATA',
                  'min_data_points': 30,
                  'prediction': _prediction(),
                  'cpm': null,
                  'fair': null,
                  'acceptance': null,
                });
          },
          creator: true,
        );
        final strings = locale == AppLocale.bn ? hireIntelBn : hireIntelEn;
        expect(find.text(strings['hire.i.notEnoughData']!), findsOneWidget);
        expect(find.text(strings['hire.i.fairNone']!), findsNothing);
        expectNoOverflow(tester);
      },
    );
  }
}
