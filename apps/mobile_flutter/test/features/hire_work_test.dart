import 'dart:io';

import 'package:ecomsbd/data/billing/billing_providers.dart';
import 'package:ecomsbd/data/hire/placements.dart';
import 'package:ecomsbd/data/hire/work.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/hire/campaign_screens.dart';
import 'package:ecomsbd/features/hire/hire_screens.dart';
import 'package:ecomsbd/features/hire/opportunity_screens.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/hire_work_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// V6 WP-H2.5 on the phone: the wizard publishes, a bid becomes a hire, a
/// creator accepts an unprotected offer only after saying so, a bid is sent;
/// every screen fits 360×800 in English and Bangla.

const _future = '2099-01-01T00:00:00+06:00';

Map<String, dynamic> _hire({
  String state = 'OFFERED',
  String side = 'CREATOR',
  String protection = 'DIRECT_UNPROTECTED',
}) => <String, dynamic>{
  'id': 'h1',
  'state': state,
  'side': side,
  'title': 'Eid panjabi review videos for the whole family',
  'terms': <String, dynamic>{'model': 'FLAT', 'price_paisa': 300000},
  'funding_paisa': 300000,
  'seller_fee_paisa': 30000,
  'total_paisa': 330000,
  'net_max_paisa': 285000,
  'protection': protection,
  'unprotected': protection == 'DIRECT_UNPROTECTED',
  'respond_by': state == 'OFFERED' ? _future : null,
  'fund_by': null,
  'draft_due_at': _future,
  'counterpart': <String, dynamic>{'name': 'Noor Fashion House'},
  'milestones': <dynamic>[],
  'timeline': <Map<String, dynamic>>[
    <String, dynamic>{
      'event': 'OFFERED',
      'actor': 'SELLER',
      'to': 'OFFERED',
      'at': _future,
    },
  ],
};

Map<String, dynamic> _bid() => <String, dynamic>{
  'id': 'b1',
  'campaign_id': 'c1',
  'item_id': 'i1',
  'kind': 'BID',
  'format': 'SHORT_VIDEO',
  'platform': 'youtube',
  'terms': <String, dynamic>{'model': 'FLAT', 'price_paisa': 300000},
  'funding_paisa': 300000,
  'delivery_date': '2099-01-10',
  'revisions': 2,
  'pitch': 'I review panjabis every week for my viewers in Dhaka and Sylhet.',
  'samples': <String>[],
  'state': 'SUBMITTED',
  'can_edit': true,
  'agreed_at': null,
  'counter': null,
  'creator': <String, dynamic>{
    'display_name': 'Rima Styles and Everyday Fashion',
  },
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
        creatorHireProvider.overrideWithValue(creator),
        canManageBillingProvider.overrideWithValue(!creator),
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

List<String> _calls(AuthHarness auth) =>
    auth.adapter.requests.map((r) => '${r.method} ${r.path}').toList();

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await scrollTo(tester, finder);
  await tester.ensureVisible(finder);
  await settle(tester);
  await tester.tap(finder);
  await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
}

void main() {
  test('strings, states and buttons match the API and the web', () {
    expect(hireWorkBn.keys.toSet(), hireWorkEn.keys.toSet());
    final web = File('../web/lib/hire-work.ts').readAsStringSync();
    final webKeys = RegExp(r"^  '(hire\.w\.[^']+)':", multiLine: true)
        .allMatches(web.substring(0, web.indexOf('export const workBn')))
        .map((m) => m.group(1))
        .toSet();
    expect(
      hireWorkEn.keys.where((k) => k.startsWith('hire.w.')).toSet(),
      webKeys,
    );
    final models = File('../../backend/app/hires/models.py').readAsStringSync();
    final body = RegExp(
      r'class HireState\(StrEnum\):([\s\S]*?)\n\n\n',
    ).firstMatch(models)!.group(1)!;
    expect(
      RegExp(
        r'^ {4}([A-Z_]+) = "',
        multiLine: true,
      ).allMatches(body).map((m) => m.group(1)),
      hireStates,
    );
    for (final state in hireStates) {
      expect(hireWorkEn['hire.w.hireState.$state'], isNotNull, reason: state);
      expect(hireGroups, contains(hireGroup(state)));
    }
    expect(
      hireActions('OFFERED', seller: false, protection: 'ESCROW'),
      <String>['accept', 'decline'],
    );
    expect(
      hireActions('ACCEPTED', seller: true, protection: 'ESCROW'),
      <String>['fund', 'cancel'],
    );
    expect(
      hireActions('ACCEPTED', seller: true, protection: 'DIRECT_UNPROTECTED'),
      <String>['cancel'],
    );
    expect(bidActions(_bid()), <String>[
      'shortlist',
      'counter',
      'hire',
      'decline',
    ]);
    expect(milestoneActions('MARKED', iPay: false), <String>[
      'received',
      'notReceived',
    ]);
  });

  test('a brief reads the same from an offer and from a campaign', () {
    final offer = briefText(<String, dynamic>{
      'instructions':
          'Ad placement: Short vertical video\n\nShow the collar closely',
    });
    expect(offer!.lines, hasLength(2));
    final campaign = briefText(<String, dynamic>{
      'key_messages': <String>['Free delivery in Dhaka', ' '],
      'dos': <String>['Film in daylight'],
      'donts': <String>['No other brand'],
      'references': <String>['https://youtu.be/abc', 'ask me'],
    })!;
    expect(campaign.lines, <String>['Free delivery in Dhaka']);
    expect(campaign.dos, <String>['Film in daylight']);
    expect(campaign.donts, <String>['No other brand']);
    expect(campaign.references, <String>['https://youtu.be/abc']);
    expect(briefText(null), isNull);
    expect(briefText(<String, dynamic>{'dos': <String>[]}), isNull);
    // The page draws the placement: its line is not written a second time.
    final line = placementLine('SHORT_VIDEO', null, bangla: false)!;
    expect(
      briefText(<String, dynamic>{
        'key_messages': <String>[line, 'Say the price'],
      }, placed: true)!.lines,
      <String>['Say the price'],
    );
  });

  for (final locale in AppLocale.values) {
    testWidgets('the wizard publishes a campaign (${locale.name})', (
      tester,
    ) async {
      final auth = await _pump(tester, locale, const NewHireCampaignScreen(), (
        auth,
      ) {
        auth.adapter
          ..onJson('GET', '/hire/campaigns/hiring', <String, dynamic>{
            'problem': 'seller_new',
            'hire_from': '2027-01-12T19:00:00Z',
          })
          ..onJson('GET', '/hire/campaigns/templates', <String, dynamic>{
            'items': <dynamic>[],
          })
          ..onJson('GET', '/hire/campaigns/formats', <String, dynamic>{
            'items': <Map<String, dynamic>>[
              <String, dynamic>{
                'code': 'SHORT_VIDEO',
                'name_en': 'Short video',
                'name_bn': 'শর্ট ভিডিও',
                'platforms': <String>['youtube'],
                'pricing': <String>['FLAT', 'CPM'],
              },
            ],
          })
          ..onJson('GET', '/market/categories', <String, dynamic>{
            'items': <Map<String, dynamic>>[
              <String, dynamic>{
                'slug': 'mens-fashion',
                'name_en': "Men's fashion",
                'name_bn': 'ছেলেদের ফ্যাশন',
              },
            ],
          })
          ..onJson('POST', '/hire/campaigns', <String, dynamic>{'id': 'c1'})
          ..onJson('POST', '/hire/campaigns/c1/publish', <String, dynamic>{
            'id': 'c1',
          })
          ..onJson('GET', '/hire/campaigns/c1', <String, dynamic>{
            'id': 'c1',
            'title': 'Eid panjabi videos',
            'state': 'OPEN',
            'apply_until': _future,
          })
          ..onJson('GET', '/hire/campaigns/c1/bids', <String, dynamic>{
            'items': <dynamic>[],
          });
      });
      expectNoOverflow(tester);
      // A new shop hears the day (in Dhaka) before it writes the brief.
      expect(
        find.byKey(const ValueKey<String>('hiring-notice')),
        findsOneWidget,
      );
      expect(find.textContaining('2027-01-13'), findsOneWidget);
      await tester.enterText(
        find.byKey(const ValueKey<String>('campaign-title')),
        'Eid panjabi videos',
      );
      await _tap(
        tester,
        find.byKey(const ValueKey<String>('campaign-category')),
      );
      await tester.tap(
        find
            .text(locale == AppLocale.bn ? 'ছেলেদের ফ্যাশন' : "Men's fashion")
            .last,
      );
      await settle(tester);
      await _tap(tester, find.byKey(const ValueKey<String>('campaign-next')));
      await _tap(tester, find.byKey(const ValueKey<String>('campaign-next')));
      await _tap(tester, find.byKey(const ValueKey<String>('campaign-format')));
      await tester.tap(
        find.text(locale == AppLocale.bn ? 'শর্ট ভিডিও' : 'Short video').last,
      );
      await settle(tester);
      await _tap(
        tester,
        find.byKey(const ValueKey<String>('platform-youtube')),
      );
      await _tap(tester, find.byKey(const ValueKey<String>('campaign-next')));
      await tester.enterText(
        find.byKey(const ValueKey<String>('campaign-budget')),
        '50000',
      );
      await tester.enterText(
        find.byKey(const ValueKey<String>('campaign-per-creator')),
        '5000',
      );
      await settle(tester);
      await _tap(tester, find.byKey(const ValueKey<String>('campaign-next')));
      await tester.enterText(
        find.byKey(const ValueKey<String>('campaign-messages')),
        'Soft cotton',
      );
      await settle(tester);
      expectNoOverflow(tester);
      await _tap(
        tester,
        find.byKey(const ValueKey<String>('campaign-publish')),
      );
      expect(
        _calls(auth),
        containsAllInOrder(<String>[
          'POST /hire/campaigns',
          'POST /hire/campaigns/c1/publish',
        ]),
      );
      final brief = auth.adapter.requests
          .firstWhere((r) => r.path == '/hire/campaigns')
          .jsonBody;
      expect(brief['budget_paisa'], 5000000);
      expect(brief['items'], <dynamic>[
        <String, dynamic>{
          'format': 'SHORT_VIDEO',
          'platforms': <dynamic>['youtube'],
        },
      ]);
    });

    testWidgets('a bid becomes a hire (${locale.name})', (tester) async {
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
              'apply_until': _future,
            })
            ..onJson('GET', '/hire/campaigns/c1/bids', <String, dynamic>{
              'items': <Map<String, dynamic>>[_bid()],
            })
            ..onJson('GET', '/hire/bids/b1/quote', <String, dynamic>{
              'funding_paisa': 300000,
              'fee_paisa': 30000,
              'total_paisa': 330000,
              'max_advance_paisa': 0,
              'protection': 'ESCROW',
              'problem': null,
            })
            ..onJson(
              'POST',
              '/hire/bids/b1/accept',
              _hire(state: 'ACCEPTED', side: 'SELLER', protection: 'ESCROW'),
            )
            ..onJson(
              'GET',
              '/hires/h1',
              _hire(state: 'ACCEPTED', side: 'SELLER', protection: 'ESCROW'),
            );
        },
      );
      expectNoOverflow(tester);
      await _tap(tester, find.byKey(const ValueKey<String>('bid-b1-hire')));
      expectNoOverflow(tester);
      await tester.tap(find.byKey(const ValueKey<String>('hire-confirm')));
      await settle(tester, frames: 12, step: const Duration(milliseconds: 50));
      expect(
        _calls(auth),
        containsAllInOrder(<String>[
          'GET /hire/bids/b1/quote',
          'POST /hire/bids/b1/accept',
          'GET /hires/h1',
        ]),
      );
      expect(find.byType(HireScreen), findsOneWidget);
      expect(find.byKey(const ValueKey<String>('hire-fund')), findsOneWidget);
      expectNoOverflow(tester);
    });

    testWidgets(
      'an unprotected offer needs the creator\'s yes (${locale.name})',
      (tester) async {
        final auth = await _pump(
          tester,
          locale,
          const HireScreen(hireId: 'h1'),
          (auth) {
            auth.adapter
              ..onJson('GET', '/hires/h1', _hire())
              ..onJson('POST', '/hires/h1/accept', _hire(state: 'ACCEPTED'));
          },
          creator: true,
        );
        expectNoOverflow(tester);
        final accept = find.byKey(const ValueKey<String>('hire-accept'));
        await scrollTo(tester, accept);
        expect(tester.widget<FilledButton>(accept).onPressed, isNull);
        await _tap(tester, find.byKey(const ValueKey<String>('hire-consent')));
        await _tap(tester, accept);
        final sent = auth.adapter.requests.firstWhere(
          (r) => r.path == '/hires/h1/accept',
        );
        expect(sent.jsonBody, <String, dynamic>{'accept_unprotected': true});
        expectNoOverflow(tester);
      },
    );

    testWidgets('a creator sends a bid (${locale.name})', (tester) async {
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
                'title': 'Videos for my own ads (UGC)',
                'pricing_mode': 'BIDDING',
                'key_messages': <String>['Film in daylight, vertical 9:16'],
              },
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'i1',
                  'format': 'UGC_ASSET',
                  'platforms': <String>[],
                },
              ],
              'reasons': <String>[],
              'my_bids': <dynamic>[],
            })
            ..onJson('POST', '/opportunities/c1/bids', _bid())
            ..onJson('GET', '/opportunities', <String, dynamic>{
              'items': <dynamic>[],
            });
        },
        creator: true,
      );
      expectNoOverflow(tester);
      await tester.enterText(
        find.byKey(const ValueKey<String>('bid-price')),
        '3000',
      );
      await tester.enterText(
        find.byKey(const ValueKey<String>('bid-pitch')),
        'I film clean product videos in daylight.',
      );
      await settle(tester);
      await _tap(tester, find.byKey(const ValueKey<String>('bid-submit')));
      final sent = auth.adapter.requests.firstWhere(
        (r) => r.path == '/opportunities/c1/bids',
      );
      expect(sent.jsonBody['terms'], <String, dynamic>{
        'model': 'FLAT',
        'price_paisa': 300000,
      });
      expect(sent.jsonBody['item_id'], 'i1');
      expectNoOverflow(tester);
    });

    testWidgets('a shop sees where to pay and says how (${locale.name})', (
      tester,
    ) async {
      Map<String, dynamic> owed({bool sent = false}) => <String, dynamic>{
        ..._hire(state: 'MEASURING', side: 'SELLER'),
        'publish_from': '2099-01-02T00:00:00+06:00',
        'publish_by': '2099-01-09T00:00:00+06:00',
        'brief': <String, dynamic>{
          'key_messages': <String>['Free delivery in Dhaka'],
          'dos': <String>['Film in daylight'],
          'donts': <String>['No other brand'],
          'references': <String>[
            'https://www.youtube.com/watch?v=abcdefghijklmnopqrstuvwxyz0123456789',
          ],
        },
        'milestones': <Map<String, dynamic>>[
          for (final (id, kind) in <(String, String)>[
            ('m1', 'ADVANCE'),
            ('m2', 'FINAL'),
          ])
            <String, dynamic>{
              'id': id,
              'kind': kind,
              'amount_paisa': 150000,
              'state': sent && id == 'm1' ? 'MARKED' : 'DUE',
              'due_at': _future,
              'trx_ref': sent && id == 'm1' ? 'bKash 8N7A2X' : null,
              'refused_at': id == 'm1' ? _future : null,
              'i_pay': true,
            },
        ],
        'pay_to': <String, dynamic>{'kind': 'BKASH', 'number': '01700000099'},
      };
      final auth = await _pump(tester, locale, const HireScreen(hireId: 'h1'), (
        auth,
      ) {
        auth.adapter
          ..onJson('GET', '/hires/h1', owed())
          ..onJson('POST', '/hires/h1/milestones/m1/paid', owed(sent: true));
      });
      final words = locale == AppLocale.bn ? hireWorkBn : hireWorkEn;
      expectNoOverflow(tester);
      await scrollTo(tester, find.text(words['hire.w.brief']!));
      expect(find.text('Free delivery in Dhaka'), findsOneWidget);
      expect(find.text('• Film in daylight'), findsOneWidget);
      expect(find.text('• No other brand'), findsOneWidget);
      expect(find.textContaining('2099-01-09'), findsOneWidget);
      expectNoOverflow(tester);

      final buttons = find.byKey(const ValueKey<String>('milestone-paid'));
      await scrollTo(tester, buttons);
      final paid = buttons.first;
      await tester.ensureVisible(paid);
      await settle(tester);
      expect(find.textContaining('bKash 01700000099'), findsWidgets);
      expect(find.text(words['hire.w.notArrived']!), findsOneWidget);
      // Nothing is sent before the way it was paid is picked.
      expect(tester.widget<OutlinedButton>(paid).onPressed, isNull);
      final method = find.byKey(const ValueKey<String>('paid-method')).first;
      await tester.ensureVisible(method);
      await tester.tap(method);
      await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
      await tester.tap(
        find.text(locale == AppLocale.bn ? 'বিকাশ' : 'bKash').last,
      );
      await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
      await tester.enterText(
        find.byKey(const ValueKey<String>('paid-trx')).first,
        ' 8N7A2X ',
      );
      await _tap(tester, paid);
      expect(
        auth.adapter.to('POST', '/hires/h1/milestones/m1/paid').single.jsonBody,
        <String, dynamic>{'trx_ref': 'bKash 8N7A2X'},
      );
      expect(find.text('bKash · TrxID: 8N7A2X'), findsOneWidget);
      expectNoOverflow(tester);
    });

    testWidgets('a level 1 creator hears why a shop is closed to them '
        '(${locale.name})', (tester) async {
      await _pump(tester, locale, const OpportunityScreen(campaignId: 'c1'), (
        auth,
      ) {
        auth.adapter.onJson('GET', '/opportunities/c1', <String, dynamic>{
          'id': 'c1',
          'accepting': true,
          'brief': <String, dynamic>{
            'title': 'Eid panjabi review',
            'pricing_mode': 'BIDDING',
            'key_messages': <String>['Say the price'],
            'dos': <String>['Film in daylight'],
            'timeline': <String, dynamic>{'draft_due': _future},
          },
          'items': <dynamic>[],
          'reasons': <String>['PROTECTED_ONLY'],
          'my_bids': <dynamic>[],
        });
      }, creator: true);
      final words = locale == AppLocale.bn ? hireWorkBn : hireWorkEn;
      expect(find.text('• Film in daylight'), findsOneWidget);
      expect(find.text(words['hire.w.draftDue']!), findsOneWidget);
      expect(find.text(words['hire.w.protectedOnly']!), findsOneWidget);
      expect(find.byKey(const ValueKey<String>('see-level')), findsOneWidget);
      expect(find.byKey(const ValueKey<String>('bid-submit')), findsNothing);
      expectNoOverflow(tester);
    });

    testWidgets('hires are grouped by what happens next (${locale.name})', (
      tester,
    ) async {
      await _pump(tester, locale, const HiresScreen(), (auth) {
        auth.adapter.onJson('GET', '/hires', <String, dynamic>{
          'items': <Map<String, dynamic>>[
            _hire(),
            _hire(state: 'FUNDED', protection: 'ESCROW')..['id'] = 'h2',
          ],
        });
      }, creator: true);
      final words = locale == AppLocale.bn ? hireWorkBn : hireWorkEn;
      expect(find.text(words['hire.w.group.offers']!), findsOneWidget);
      expect(find.text(words['hire.w.group.working']!), findsOneWidget);
      expectNoOverflow(tester);
    });
  }
}
