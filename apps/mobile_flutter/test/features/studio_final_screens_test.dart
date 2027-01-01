import 'package:ecomsbd/data/hire/work.dart';
import 'package:ecomsbd/data/market/market.dart';
import 'package:ecomsbd/features/creator_studio/earnings_view.dart';
import 'package:ecomsbd/features/creator_studio/studio_phone_home.dart';
import 'package:ecomsbd/features/creator_studio/studio_settings.dart';
import 'package:ecomsbd/features/creator_studio/verify_screen.dart';
import 'package:ecomsbd/features/creator_studio/work_view.dart';
import 'package:ecomsbd/features/market_deals/deal_inbox.dart';
import 'package:ecomsbd/features/market_money/payout_method_screen.dart';
import 'package:ecomsbd/features/market_v2/mv_ui.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'commerce_harness.dart';
import 'market_v2_harness.dart';

/// The Creator Studio's phone screens on a 360 wide phone: every block is drawn, nothing
/// overflows, every word exists, in both languages and with large text.

J _bucket(int count, int paisa) => <String, dynamic>{
  'count': count,
  'amount_paisa': paisa,
};

J _hire(String id, String state, {J more = const <String, dynamic>{}}) =>
    <String, dynamic>{
      'id': id,
      'state': state,
      'side': 'CREATOR',
      'title': 'Winter saree short video',
      'format': 'SHORT_VIDEO',
      'platform': 'youtube',
      'protection': 'UNPROTECTED',
      'net_max_paisa': 450000,
      'counterpart': <String, dynamic>{'name': 'Test Boutique'},
      ...more,
    };

J _request(String id, String state) => <String, dynamic>{
  'id': id,
  'state': state,
  'listing': <String, dynamic>{
    'title_en': 'Cotton saree',
    'title_bn': 'তাঁতের শাড়ি',
  },
  'counterpart': <String, dynamic>{'name': 'Test Boutique'},
  'per_delivered_paisa': 12500,
};

final List<J> _hires = <J>[
  _hire(
    'h-offer',
    'OFFERED',
    more: <String, dynamic>{'respond_by': ahead(const Duration(days: 2))},
  ),
  _hire(
    'h-draft',
    'IN_PROGRESS',
    more: <String, dynamic>{'draft_due_at': ahead(const Duration(days: 1))},
  ),
  _hire(
    'h-watch',
    'DRAFT_SUBMITTED',
    more: <String, dynamic>{'review_due_at': ahead(const Duration(hours: 30))},
  ),
  _hire('h-done', 'SETTLED'),
];

J _access({bool verified = false}) => <String, dynamic>{
  'status': verified ? 'APPROVED' : 'NONE',
  'setup': <String, dynamic>{
    'score': verified ? 100 : 65,
    'steps': <J>[
      for (final (key, gain) in const <(String, int)>[
        ('channel', 15),
        ('receive_method', 10),
        ('bio', 5),
        ('blue_tick', 15),
      ])
        <String, dynamic>{
          'key': key,
          'gain': gain,
          'done': verified || key == 'bio',
          'href': '/studio/settings',
          'locked': !verified && key == 'blue_tick',
        },
    ],
  },
  'verification': <String, dynamic>{
    'state': verified ? 'VERIFIED' : 'NOT_SUBMITTED',
    'missing': verified ? <String>[] : <String>['channel', 'receive_method'],
  },
};

void _serve(FakeApiAdapter api, {bool held = true, bool verified = false}) {
  for (final (path, body) in <(String, J)>[
    ('/market/today', todayJson(seller: false)),
    (
      '/market/money/summary',
      <String, dynamic>{
        'settlement_mode': held ? 'ESCROW' : 'DIRECT',
        'disputes_enabled': true,
        'statements': <String, dynamic>{},
        'receive_method': <String, dynamic>{
          'set': true,
          'masked': 'BKASH 01700••••98',
        },
        if (held)
          'balance': <String, dynamic>{
            'available_paisa': 1845000,
            'min_payout_paisa': 100000,
            'payout_fee_bps': 150,
            'cooldown_days': 7,
            'state': 'COOLDOWN',
            'next_payout_at': ahead(const Duration(days: 3)),
          },
      },
    ),
    (
      '/market/earnings/summary',
      <String, dynamic>{
        'buckets': <String, dynamic>{
          'tracked': _bucket(2, 25000),
          'on_hold': _bucket(3, 37500),
          'due': _bucket(4, 50000),
          'paid': _bucket(9, 112500),
        },
        'settlement_mode': held ? 'ESCROW' : 'DIRECT',
        'hires_paid': _bucket(2, 300000),
        'open_clawbacks_paisa': 5000,
        'months': <J>[],
        'next_releases': <J>[
          <String, dynamic>{
            'hold_until': ahead(const Duration(days: 2)),
            'amount_paisa': 12500,
          },
        ],
      },
    ),
    (
      '/market/earnings/series',
      <String, dynamic>{
        'range': '30d',
        'points': <J>[
          for (var day = 1; day <= 30; day += 1)
            <String, dynamic>{
              'date': '2026-12-${'$day'.padLeft(2, '0')}',
              'campaign_paisa': day % 9 == 0 ? 450000 : 0,
              'commission_paisa': day * 900,
              'orders': day % 4,
            },
        ],
        'totals': <String, dynamic>{
          'campaign_paisa': 1350000,
          'commission_paisa': 418500,
          'orders': 44,
        },
        'previous': <String, dynamic>{
          'totals': <String, dynamic>{
            'campaign_paisa': 900000,
            'commission_paisa': 300000,
          },
        },
      },
    ),
    (
      '/market/earnings/links',
      <String, dynamic>{
        'items': <J>[
          <String, dynamic>{
            'contract_id': 'ct-1',
            'title_en': 'Cotton saree',
            'title_bn': 'তাঁতের শাড়ি',
            'seller_name': 'Test Boutique',
            'code': 'mim1',
            'path': '/r/mim1',
            'clicks': 1210,
            'orders': 18,
            'delivered': 12,
            'earned_paisa': 150000,
          },
        ],
        'totals': <String, dynamic>{
          'clicks': 1210,
          'orders': 18,
          'delivered': 12,
          'on_the_way': 4,
          'returned': 2,
          'earned_paisa': 150000,
        },
      },
    ),
    (
      '/market/attributions',
      <String, dynamic>{
        'items': <J>[
          for (final (id, state) in const <(String, String)>[
            ('1', 'EARNED'),
            ('2', 'CANCELLED'),
          ])
            <String, dynamic>{
              'id': 'at-$id',
              'order_number': 'TB-20261210-000$id',
              'district': 'Dhaka',
              'items': <J>[
                <String, dynamic>{'name': 'Cotton saree', 'qty': 1},
              ],
              'commissions': <J>[
                <String, dynamic>{
                  'id': 'cm-$id',
                  'state': state,
                  'net_to_creator_paisa': 12500,
                  'hold_until': ahead(const Duration(days: 2)),
                },
              ],
            },
        ],
      },
    ),
    (
      '/market/rail-operations',
      <String, dynamic>{
        'items': <J>[
          for (final (id, status) in const <(String, String)>[
            ('1', 'PROCESSING'),
            ('2', 'FAILED'),
            ('3', 'SUCCEEDED'),
          ])
            <String, dynamic>{
              'id': 'op-$id',
              'kind': 'PAYOUT',
              'status': status,
              'amount_paisa': 100000,
              'fee_paisa': 1500,
              'fee_bps': 150,
              'net_paisa': 98500,
              'destination': 'BKASH 01700••••98',
              'note': status == 'FAILED'
                  ? 'The number did not accept it'
                  : null,
              'created_at': ago(Duration(days: int.parse(id) * 8)),
              'completed_at': ago(Duration(days: int.parse(id) * 8 - 1)),
            },
        ],
      },
    ),
    (
      '/market/creator/receive-method',
      <String, dynamic>{
        'set': true,
        'kind': 'BKASH',
        'masked': 'BKASH 01700••••98',
        'changed_at': ago(const Duration(days: 40)),
      },
    ),
    ('/market/statements', <String, dynamic>{'items': <J>[]}),
    (
      '/market/contracts',
      <String, dynamic>{
        'items': <J>[
          contractJson('ct-1', 'Cotton saree'),
          <String, dynamic>{
            ...contractJson('ct-2', 'Old deal'),
            'status': 'ENDED',
          },
        ],
      },
    ),
    ('/hires', <String, dynamic>{'items': _hires}),
    ('/hires/h-draft', _hires[1]),
    (
      '/opportunities',
      <String, dynamic>{
        'items': <J>[
          <String, dynamic>{
            'id': 'camp-1',
            'accepting': true,
            'answered': false,
            'reasons': <String>[],
            'brief': <String, dynamic>{
              'title': 'Winter sale, three short videos',
              'per_creator_max_paisa': 600000,
              'timeline': <String, dynamic>{
                'apply_until': ahead(const Duration(days: 4)),
              },
              'items': <J>[
                <String, dynamic>{
                  'format': 'SHORT_VIDEO',
                  'platforms': <String>['youtube'],
                },
              ],
            },
          },
        ],
      },
    ),
    (
      '/opportunities/bids/mine',
      <String, dynamic>{
        'items': <J>[
          <String, dynamic>{
            'id': 'bid-1',
            'campaign_id': 'camp-1',
            'title': 'Winter sale',
            'state': 'SUBMITTED',
          },
          <String, dynamic>{
            'id': 'bid-2',
            'campaign_id': 'camp-2',
            'title': 'Eid sale',
            'state': 'COUNTERED',
          },
        ],
      },
    ),
    (
      '/market/invites',
      <String, dynamic>{
        'items': <J>[_request('in-1', 'PENDING')],
      },
    ),
    (
      '/market/applications',
      <String, dynamic>{
        'items': <J>[_request('ap-1', 'PENDING')],
      },
    ),
    (
      '/market/sample-requests',
      <String, dynamic>{
        'items': <J>[_request('sa-1', 'APPROVED')],
      },
    ),
    ('/network/access', _access(verified: verified)),
    (
      '/hire-settings',
      <String, dynamic>{'availability_status': 'OPEN', 'max_active_hires': 3},
    ),
    (
      '/account/notification-preferences',
      <String, dynamic>{
        'topics': <String>[
          'MONEY_AVAILABLE',
          'WITHDRAWAL',
          'WITHDRAW_AGAIN',
          'BRAND',
          'DRAFT_DUE',
          'NEW_WORK',
        ],
        'muted_topics': <String>['NEW_WORK'],
      },
    ),
    (
      '/market/threads/th-1/messages',
      <String, dynamic>{
        'thread': <String, dynamic>{
          'id': 'th-1',
          'subject': 'Winter saree short video',
          'counterpart': <String, dynamic>{'name': 'Test Boutique'},
          'unread': 0,
          'hire_id': 'h-draft',
        },
        'masking': false,
        'mask_notice': <String, dynamic>{'en': 'n', 'bn': 'n'},
        'items': <J>[
          <String, dynamic>{
            'id': 'm1',
            'kind': 'TEXT',
            'from': 'SELLER',
            'mine': false,
            'body': 'When can we see the draft?',
          },
        ],
      },
    ),
  ]) {
    api.onJson('GET', path, body);
  }
}

Future<FakeApiAdapter> _open(
  WidgetTester tester,
  Widget screen, {
  AppLocale locale = AppLocale.en,
  double scale = 1,
  bool held = true,
  bool verified = false,
  bool jobs = true,
  void Function(FakeApiAdapter api)? routes,
}) async {
  final api = await pumpV2(
    tester,
    screen,
    locale: locale,
    scale: scale,
    profile: profileJson(kind: 'CREATOR'),
    overrides: <Override>[
      creatorHireProvider.overrideWithValue(jobs),
      creatorProfileProvider.overrideWith(
        (ref) async => const CreatorProfile(
          displayName: 'Rima Test',
          handle: 'rimatest',
          nextStep: CreatorStep.done,
          termsVersion: 'v1',
        ),
      ),
    ],
    routes: (api) {
      _serve(api, held: held, verified: verified);
      routes?.call(api);
    },
  );
  await rest(tester);
  return api;
}

/// The whole page is drawn and every sentence has its words and its numbers.
Future<Iterable<String>> _reads(
  WidgetTester tester,
  String name,
  List<String> keys,
) async {
  final texts = await walk(tester, keys);
  final bare = RegExp(r'^(wd|pm|gv|su|se|pf|wk|ms|sg|sh2)\.\w');
  expect(texts.where(bare.hasMatch), isEmpty, reason: name);
  expect(texts.where((text) => text.contains('{')), isEmpty, reason: name);
  return texts;
}

Widget _page(Widget view) => SingleChildScrollView(child: view);

void main() {
  for (final locale in AppLocale.values) {
    for (final scale in <double>[1, 1.3]) {
      final how = '${locale.name} $scale';

      testWidgets('Earnings, every tab ($how)', (tester) async {
        for (final (tab, keys) in <(EarningsTab, List<String>)>[
          (
            EarningsTab.overview,
            <String>[
              'money-card-COOLDOWN',
              'step-way',
              'step-hold',
              'step-paid',
              'earnings-performance',
              'earnings-next',
            ],
          ),
          (
            EarningsTab.withdrawals,
            <String>['withdraw-tracker', 'withdraw-history'],
          ),
          (EarningsTab.statements, <String>[]),
          (EarningsTab.links, <String>['studio-links', 'studio-orders']),
        ]) {
          await _open(
            tester,
            _page(EarningsView(first: tab)),
            locale: locale,
            scale: scale,
          );
          await _reads(tester, 'earnings-${tab.name}', keys);
          await leave(tester);
        }
      });

      testWidgets('Earnings while shops pay straight ($how)', (tester) async {
        await _open(
          tester,
          _page(const EarningsView()),
          locale: locale,
          scale: scale,
          held: false,
        );
        expect(byKey('earnings-withdrawals'), findsNothing);
        await _reads(tester, 'earnings-direct', <String>['money-card-DIRECT']);
        expect(byKey('money-act'), findsNothing);
        await leave(tester);
      });

      testWidgets('My work, every tab ($how)', (tester) async {
        await _open(
          tester,
          _page(const WorkView()),
          locale: locale,
          scale: scale,
        );
        await _reads(tester, 'work-hires', <String>[
          'work-h-draft',
          'work-h-watch',
        ]);
        for (final tab in WorkTab.values.skip(1)) {
          await press(tester, 'work-${tab.name}');
          await _reads(tester, 'work-${tab.name}', <String>[]);
        }
        await leave(tester);
      });

      testWidgets('Settings, get verified, payout method ($how)', (
        tester,
      ) async {
        await _open(
          tester,
          const StudioSettingsScreen(),
          locale: locale,
          scale: scale,
        );
        await _reads(tester, 'settings', <String>[
          'set-verify',
          'set-method',
          'tell-me',
        ]);
        await leave(tester);
        await _open(tester, const VerifyScreen(), locale: locale, scale: scale);
        await _reads(tester, 'verify', <String>[
          'verify-channel',
          'verify-receive_method',
        ]);
        await leave(tester);
        for (final kind in <String>['NAGAD', 'BANK']) {
          await _open(
            tester,
            const PayoutMethodScreen(),
            locale: locale,
            scale: scale,
          );
          await press(tester, 'payout-kind-$kind');
          await _reads(tester, 'payout-$kind', <String>[]);
          await leave(tester);
        }
      });

      testWidgets('A chat about a job ($how)', (tester) async {
        await _open(
          tester,
          const ThreadScreen(threadId: 'th-1'),
          locale: locale,
          scale: scale,
        );
        await _reads(tester, 'chat', <String>['chat-head', 'quick-answers']);
        await leave(tester);
      });

      testWidgets('Home with the setup line and paid campaigns ($how)', (
        tester,
      ) async {
        await _open(
          tester,
          StudioPhoneHome(onNavigate: (_) {}),
          locale: locale,
          scale: scale,
        );
        final texts = await _reads(tester, 'home', <String>[
          'setup-line',
          'home-campaigns',
        ]);
        // What is asked for comes from the brief itself, as the list sends it.
        expect(texts, contains(locale == AppLocale.en ? 'Reel' : 'রিল'));
        await leave(tester);
      });
    }
  }

  testWidgets('a quick answer only fills the box', (tester) async {
    final api = await _open(tester, const ThreadScreen(threadId: 'th-1'));
    final answer = find.descendant(
      of: byKey('quick-answers'),
      matching: find.byType(MvChip),
    );
    await tester.ensureVisible(answer.first);
    await settle(tester, frames: 3);
    await tester.tap(answer.first);
    await rest(tester);
    final box = tester.widget<TextField>(find.byType(TextField).first);
    expect(box.controller!.text, isNotEmpty);
    expect(api.to('POST', '/market/threads/th-1/messages'), isEmpty);
    await leave(tester);
  });

  testWidgets('a topic is switched off, and back when the API says no', (
    tester,
  ) async {
    var works = true;
    final api = await _open(
      tester,
      const StudioSettingsScreen(),
      routes: (api) => api.on(
        'PATCH',
        '/account/notification-preferences',
        (_) => works
            ? const FakeReply(<String, dynamic>{})
            : const FakeReply(<String, dynamic>{
                'code': 'UNAVAILABLE',
                'message_en': 'Try again',
                'message_bn': 'আবার চেষ্টা করুন',
                'retryable': true,
              }, statusCode: 503),
      ),
    );
    bool on(String topic) => tester.widget<Switch>(byKey('topic-$topic')).value;
    await bring(tester, 'topic-BRAND');
    expect((on('BRAND'), on('NEW_WORK')), (true, false));
    await press(tester, 'topic-BRAND');
    expect(
      api
          .to('PATCH', '/account/notification-preferences')
          .single
          .jsonBody['muted_topics'],
      <String>['NEW_WORK', 'BRAND'],
    );
    expect(on('BRAND'), isFalse);
    works = false;
    await press(tester, 'topic-DRAFT_DUE');
    expect(on('DRAFT_DUE'), isTrue);
    await leave(tester);
  });

  testWidgets('no withdrawal notices to switch while shops pay straight', (
    tester,
  ) async {
    await _open(tester, const StudioSettingsScreen(), held: false);
    await bring(tester, 'topic-MONEY_AVAILABLE');
    expect(byKey('topic-WITHDRAWAL'), findsNothing);
    expect(byKey('topic-WITHDRAW_AGAIN'), findsNothing);
    await leave(tester);
  });

  testWidgets('a payout number is saved, and an odd one never sent', (
    tester,
  ) async {
    final api = await _open(
      tester,
      const PayoutMethodScreen(),
      routes: (api) =>
          api.onJson('PUT', '/market/creator/receive-method', <String, dynamic>{
            'set': true,
            'kind': 'NAGAD',
            'masked': 'NAGAD 01700••••11',
          }),
    );
    await press(tester, 'payout-kind-NAGAD');
    await tester.enterText(byKey('payout-number'), '0121');
    await tester.enterText(byKey('payout-account_name'), 'Rima Test');
    await press(tester, 'payout-save');
    expect(api.to('PUT', '/market/creator/receive-method'), isEmpty);
    await tester.enterText(byKey('payout-number'), '01700-000011');
    await press(tester, 'payout-save');
    expect(
      api.to('PUT', '/market/creator/receive-method').single.jsonBody,
      <String, dynamic>{
        'kind': 'NAGAD',
        'number': '01700000011',
        'account_name': 'Rima Test',
      },
    );
    await leave(tester);
  });

  testWidgets('without paid jobs, My work starts at the links', (tester) async {
    final api = await _open(tester, _page(const WorkView()), jobs: false);
    expect(byKey('work-hires'), findsNothing);
    expect(api.to('GET', '/hires'), isEmpty);
    expect(api.to('GET', '/opportunities/bids/mine'), isEmpty);
    await leave(tester);
  });

  testWidgets('the setup line goes away for a week', (tester) async {
    await _open(tester, StudioPhoneHome(onNavigate: (_) {}));
    expect(byKey('setup-line'), findsOneWidget);
    await press(tester, 'setup-hide');
    expect(byKey('setup-line'), findsNothing);
    await leave(tester);
  });
}
