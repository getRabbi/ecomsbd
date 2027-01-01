import 'package:ecomsbd/core/photo.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'commerce_harness.dart';
import 'market_v2_harness.dart';

/// The shop's own screens (seller final) on the phone: a signed-in shop and a server that
/// answers every read in the shape of `backend/app/api/v1`. All names are made up.

/// The widths the design was drawn for (M2).
const Size narrowPhone = Size(360, 800);
const Size widePhone = Size(412, 915);

const List<String> ownerMay = <String>[
  'market.view',
  'market.manage',
  'market.money',
  'hire.manage',
  'settings.manage',
  'billing.manage',
  'team.manage',
  'order.read',
  'order.write',
  'order.book',
  'customer.export',
];

/// [screen] for a shop's owner; [jobs]: paid jobs are open (D9).
Future<FakeApiAdapter> pumpSeller(
  WidgetTester tester,
  Widget screen, {
  AppLocale locale = AppLocale.en,
  double scale = 1,
  Size size = narrowPhone,
  bool jobs = false,
  List<String> may = ownerMay,
  Map<String, String>? features,
  void Function(FakeApiAdapter api)? routes,
  List<Override> overrides = const <Override>[],
}) {
  // As the shell does for a shop.
  readsAsShop = true;
  addTearDown(() => readsAsShop = false);
  return pumpV2(
    tester,
    screen,
    locale: locale,
    scale: scale,
    size: size,
    profile: profileJson(hire: jobs, permissions: may, features: features),
    overrides: overrides,
    routes: (api) {
      serveSeller(api);
      routes?.call(api);
    },
  );
}

/// The photo picker gives [photo]; nothing is redrawn.
List<Override> photos(Uint8List photo) => <Override>[
  photoPickerProvider.overrideWithValue(() async => photo),
  photoMakerProvider.overrideWithValue((bytes) async => bytes),
];

J creatorFace(String handle, String name) => <String, dynamic>{
  'name': name,
  'handle': handle,
  'avatar_url': null,
  'level': 2,
  'niches': <String>['womens-fashion'],
  'platform': 'youtube',
  'followers': 96000,
  'median_views': 41000,
  'arrive_bps': 8640,
  'arrive_of': '10+',
};

// ---------------------------------------------------------------------- home ---

const List<String> _steps = <String>[
  'logo',
  'phone',
  'page_or_website',
  'name',
  'category',
  'about',
  'cover',
  'blue_tick',
  'city',
];

J setupJson({List<String> missing = const <String>['cover'], String? status}) =>
    <String, dynamic>{
      'score': 100 - missing.length * 10,
      'status': status ?? 'APPROVED',
      'decided_at': '2026-12-29T08:50:15Z',
      'reason': status == 'DECLINED'
          ? 'The phone number on the page is another one.'
          : null,
      'steps': <J>[
        for (final key in _steps)
          <String, dynamic>{
            'key': key,
            'gain': 10,
            'done': !missing.contains(key),
            'locked': key == 'blue_tick' && missing.length > 1,
            'waiting': false,
          },
      ],
    };

J needJson(String kind, {int count = 1, J more = const <String, dynamic>{}}) =>
    <String, dynamic>{
      'kind': kind,
      'count': count,
      'title_en': 'Hand-loom cotton saree with matching blouse piece',
      'title_bn': 'হাতে বোনা সুতি শাড়ি, সাথে ব্লাউজ পিস',
      'amount_paisa': 45600,
      'due_at': '2027-01-04T12:00:00Z',
      'days_late': null,
      'name': count == 1 ? 'Samira Test With A Long Name' : null,
      'handle': 'samiratest',
      'views': 41000,
      'id': count == 1 ? 'need-$kind' : null,
      'avatar_url': null,
      ...more,
    };

J homeJson({
  List<J>? needs,
  bool sold = true,
  List<String> missing = const <String>['cover'],
  String? status,
  Map<String, bool>? start,
  int invited = 0,
  Map<String, int>? selling,
}) => <String, dynamic>{
  'selling': ?selling,
  'shop_name': 'Test Boutique',
  'category': 'womens-fashion',
  'in_market': true,
  'setup': setupJson(missing: missing, status: status),
  'start': <String, dynamic>{
    'new_shop': start != null,
    'steps': <J>[
      for (final key in const <String>[
        'account',
        'shop_page',
        'product',
        'invites',
      ])
        <String, dynamic>{'key': key, 'done': start?[key] ?? true},
    ],
    'invited': invited,
    'invites_wanted': 3,
  },
  'needs':
      needs ??
      <J>[
        needJson('DRAFT'),
        needJson('PAY', count: 2, more: <String, dynamic>{'days_late': 3}),
        needJson('CALL', count: 3),
        needJson('SEND', count: 2),
        needJson('REQUEST'),
        needJson('MESSAGE', count: 4, more: <String, dynamic>{'name': 'Nodi'}),
        needJson('REVIEW'),
      ],
  'totals': sold
      ? <String, dynamic>{
          'days': 30,
          'delivered': 1240,
          'sales_paisa': 148000000,
          'commission_paisa': 17760000,
        }
      : null,
  'creators': <J>[
    exploreCreator('rimalooks', 'Rima Looks'),
    exploreCreator('taniacooks', 'Tania Cooks With A Fairly Long Name'),
  ],
};

// ------------------------------------------------------------------ payments ---

J payJson(
  String id, {
  String kind = 'WEEK',
  String name = 'Samira Test',
  String state = 'DUE',
  int paisa = 45600,
  int late = 0,
  String? payTo = 'BKASH',
  J more = const <String, dynamic>{},
}) => <String, dynamic>{
  'kind': kind,
  'id': id,
  'hire_id': kind == 'JOB' ? 'hire-1' : null,
  'title': kind == 'JOB' ? 'A reel about the saree' : null,
  'part': kind == 'JOB' ? 'FINAL' : null,
  'orders': kind == 'JOB' ? 0 : 3,
  'creator': <String, dynamic>{
    'name': name,
    'handle': name.split(' ').first.toLowerCase(),
    'avatar_url': null,
    'pay_to_kind': payTo,
    'pay_to_masked': payTo == null ? null : 'bKash 01800****12',
  },
  'gross_paisa': paisa,
  'credit_paisa': 0,
  'taken_off_paisa': 0,
  'amount_paisa': paisa,
  'state': state,
  'due_at': '2027-01-08T06:00:00Z',
  'days_late': late,
  'trx_ref': null,
  'sent_at': null,
  'check_until': null,
  'confirmed_at': null,
  'auto_confirmed': false,
  'refused': false,
  'dispute_id': null,
  'answer_by': null,
  'proof_url': null,
  ...more,
};

J _owed(List<J> rows, {required bool late}) {
  final mine = rows
      .where((row) => ((row['days_late'] as int) > 0) == late)
      .toList();
  return <String, dynamic>{
    'count': mine.length,
    'creators': mine.length,
    'amount_paisa': mine.fold<int>(
      0,
      (sum, row) => sum + (row['amount_paisa'] as int),
    ),
    'due_at': mine.isEmpty ? null : mine.first['due_at'],
    'days_late': mine.isEmpty ? 0 : mine.first['days_late'],
  };
}

J paymentsJson({
  List<J>? toPay,
  List<J> problems = const <J>[],
  bool bill = false,
}) {
  final rows =
      toPay ??
      <J>[
        payJson('w1', late: 3),
        payJson('w2', name: 'Nodi With A Long Display Name', paisa: 123450),
        payJson('j1', kind: 'JOB', name: 'Rima Test', paisa: 250000),
        payJson('w3', name: 'Tania Test', payTo: null),
      ];
  return <String, dynamic>{
    'settlement_mode': 'DIRECT',
    'late': _owed(rows, late: true),
    'due': _owed(rows, late: false),
    'to_pay': rows,
    'problems': problems,
    'lately': <J>[],
    'fee_invoice': bill
        ? <String, dynamic>{
            'id': 'bill-1',
            'month': '2026-12',
            'amount_paisa': 75000,
            'state': 'OPEN',
            'due_at': '2027-01-16T04:00:00Z',
            'days_late': 0,
          }
        : null,
    'running': <String, dynamic>{
      'month': '2027-01',
      'amount_paisa': 32000,
      'comes_at': '2027-01-31T18:00:00Z',
      'due_days': 15,
    },
    'fee': <String, dynamic>{'bps': 700, 'plan': 'starter'},
    'next_list_at': '2027-01-08T04:00:00Z',
    'paid': <String, dynamic>{
      'weeks': <J>[
        for (final (i, sum) in const <int>[0, 45000, 0, 180000, 90000].indexed)
          <String, dynamic>{'start': '2026-12-0${i + 1}', 'amount_paisa': sum},
      ],
      'total_paisa': 315000,
      'month_paisa': 90000,
    },
  };
}

J statementJson(String id, {J? payTo = bkash}) => <String, dynamic>{
  'id': id,
  'state': 'OPEN',
  'amount_paisa': 45600,
  'pay_to': payTo,
  'commissions': <J>[
    <String, dynamic>{
      'id': 'c1',
      'order_number': 'TB-0042',
      'net_to_creator_paisa': 15200,
    },
  ],
};

const J bkash = <String, dynamic>{
  'kind': 'BKASH',
  'number': '01800000412',
  'account_name': 'Samira Test',
};

// -------------------------------------------------------------------- orders ---

J broughtJson(String id, String step, {J more = const <String, dynamic>{}}) =>
    <String, dynamic>{
      'id': id,
      'order_number': 'TB-20270101-$id',
      'created_at': '2026-12-31T10:09:24Z',
      'step': step,
      'customer_id': 'buyer-1',
      'buyer': 'Test Buyer With A Long Name',
      'phone_masked': '01707****28',
      'area': 'Mirpur',
      'district': 'Dhaka',
      'product': 'Hand-loom cotton saree with matching blouse piece',
      'quantity': 2,
      'more': 1,
      'image_url': null,
      'price_paisa': 360000,
      'cod_paisa': 360000,
      'creator': creatorFace('rimalooks', 'Rima Looks'),
      'commission_paisa': 36000,
      'courier': step == 'way' ? 'manual' : null,
      'tracking_code': null,
      ...more,
    };

J ordersJson(List<J> rows, {String? next}) => <String, dynamic>{
  'items': rows,
  'next_cursor': next,
  'counts': <String, dynamic>{
    for (final step in const <String>[
      'confirm',
      'ship',
      'way',
      'delivered',
      'returned',
      'cancelled',
    ])
      step: <String, dynamic>{
        'count': rows.where((row) => row['step'] == step).length,
        'sales_paisa': 0,
      },
  },
  'total': rows.length,
  'creators': <J>[
    if (rows.isNotEmpty)
      <String, dynamic>{'handle': 'rimalooks', 'name': 'Rima Looks'},
  ],
};

// ---------------------------------------------------------------------- jobs ---

J hireJson(String id, String state, {J more = const <String, dynamic>{}}) =>
    <String, dynamic>{
      'id': id,
      'state': state,
      'source': 'CUSTOM',
      'title': 'Reel about the hand-loom cotton saree',
      'format': 'SHORT_VIDEO',
      'platform': 'youtube',
      'brief': <String, dynamic>{
        'instructions': 'Show the saree in daylight',
        'references': <String>[],
      },
      'terms': <String, dynamic>{'model': 'FLAT', 'price_paisa': 720000},
      'funding_paisa': 720000,
      'protection': 'DIRECT_UNPROTECTED',
      'unprotected': true,
      'advance_paisa': 180000,
      'revisions_allowed': 2,
      'draft_due_at': ahead(const Duration(days: 4)),
      'thread_id': 'thread-1',
      'counterpart': creatorFace('rimalooks', 'Rima Looks'),
      'side': 'SELLER',
      'seller_fee_paisa': 72000,
      'total_paisa': 792000,
      'timeline': <J>[],
      'milestones': <J>[],
      'owed': null,
      ...more,
    };

J threadJson(String id, String handle, String name, {int unread = 0}) =>
    <String, dynamic>{
      'id': id,
      'listing': <String, dynamic>{
        'title_en': 'Cotton saree',
        'title_bn': 'তাঁতের শাড়ি',
      },
      'subject': null,
      'hire_id': null,
      'counterpart': creatorFace(handle, name),
      'last_message_at': ago(const Duration(hours: 2)),
      'unread': unread,
      'last_message': <String, dynamic>{
        'kind': 'TEXT',
        'body': 'The first draft comes on Saturday, is that fine for you?',
        'created_at': ago(const Duration(hours: 2)),
      },
    };

J planJson(String code, int month, int bps) => <String, dynamic>{
  'code': code,
  'name_en':
      <String, String>{'free': 'Free', 'starter': 'Growth'}[code] ?? 'Pro',
  'name_bn':
      <String, String>{'free': 'ফ্রি', 'starter': 'গ্রোথ'}[code] ?? 'প্রো',
  'price_monthly_paisa': month,
  'price_yearly_paisa': month * 10,
  'seller_fee_bps': bps,
  'sms_segments': 200,
  'auto_calls': 50,
  'ai_parse_monthly': 3000,
  'ai_helpers_monthly': 3000,
  'priority_support': code != 'free',
  'trial_days': 0,
  'on_sale': true,
};

final List<J> plansJson = <J>[
  planJson('free', 0, 1500),
  planJson('starter', 49900, 700),
  planJson('pro', 149900, 500),
];

J reportJson({bool empty = false}) {
  J totals(int orders) => <String, dynamic>{
    'orders': orders,
    'delivered': orders * 8 ~/ 10,
    'returned': orders ~/ 10,
    'cancelled': 0,
    'lost': 0,
    'on_way': orders ~/ 10,
    'finished': orders * 9 ~/ 10,
    'delivery_rate_bps': orders == 0 ? null : 8800,
    'sales_paisa': orders * 120000,
    'commission_paisa': orders * 12000,
    'commission_paid_paisa': 0,
    'commission_due_paisa': orders * 12000,
    'back_per_taka_x100': orders == 0 ? null : 1000,
    'cost_per_delivered_paisa': orders == 0 ? null : 15000,
  };
  List<J> days(String month, int by) => <J>[
    for (var i = 1; i <= 30; i++)
      <String, dynamic>{
        'day': '$month-${'$i'.padLeft(2, '0')}',
        'orders': empty ? 0 : i % by,
        'sales_paisa': empty ? 0 : (i % by) * 120000,
        'commission_paisa': empty ? 0 : (i % by) * 12000,
      },
  ];
  final now = totals(empty ? 0 : 58);
  return <String, dynamic>{
    'days': 30,
    'listing': null,
    'first_day': '2026-12-03',
    'last_day': '2027-01-01',
    'empty': empty,
    'current': now,
    'previous': totals(empty ? 0 : 30),
    'changes': <String, dynamic>{},
    'other_orders_rate_bps': null,
    'series': <J>[],
    'daily': days('2026-12', 5),
    'daily_before': days('2026-11', 3),
    'funnel': <String, dynamic>{
      'people': empty ? 0 : 900,
      'clicks': empty ? 0 : 1200,
      'orders': now['orders'],
      'orders_of_people_bps': empty ? null : 640,
      'delivered': now['delivered'],
      'finished': now['finished'],
      'delivery_rate_bps': now['delivery_rate_bps'],
      'returned': now['returned'],
      'lost': 0,
    },
    'creators': <J>[
      if (!empty)
        <String, dynamic>{
          ...now,
          'creator_tenant_id': 'cr-1',
          'name': 'Mim Drapes With A Fairly Long Creator Name',
          'handle': 'mimdrapes',
          'avatar_url': null,
          'platform': 'FACEBOOK',
          'code': 'MIM10',
          'posts': 3,
          'clicks': 1200,
          'people': 900,
          'click_to_order_bps': 640,
          'chip': 'STAR',
          'previous_orders': 20,
        },
    ],
    'splits': <String, dynamic>{
      'platform': <J>[
        if (!empty) <String, dynamic>{'key': 'FACEBOOK', ...now},
      ],
      'method': <J>[
        if (!empty) <String, dynamic>{'key': 'CODE', ...now},
      ],
      'district': <J>[
        if (!empty) <String, dynamic>{'key': 'Dhaka', ...now},
      ],
      'district_note': null,
    },
    'heatmap': <String, dynamic>{
      'cells': <List<int>>[
        for (var r = 0; r < 5; r++)
          <int>[for (var c = 0; c < 7; c++) empty ? 0 : (r + c) % 4],
      ],
      'best': empty ? null : <String, dynamic>{'weekday': 5, 'slot': 3},
    },
    'listings': <J>[
      if (!empty)
        <String, dynamic>{
          'listing_id': 'listing-1',
          'title': 'Cotton saree',
          'title_bn': null,
          'creators': 1,
          ...now,
        },
    ],
    'insights': <J>[
      if (empty)
        <String, dynamic>{'code': 'TOO_FEW', 'params': <String, dynamic>{}}
      else
        <String, dynamic>{
          'code': 'TOP_SHARE',
          'params': <String, dynamic>{
            'creator': 'Mim Drapes With A Fairly Long Creator Name',
            'share_pct': 62,
          },
          'action': <String, dynamic>{'kind': 'INVITE_SIMILAR'},
        },
    ],
  };
}

J productRow(String id, String status, {int? stock}) => <String, dynamic>{
  ...listingRow(id, status, 'Hand-loom cotton saree with blouse piece'),
  'product_id': 'p-$id',
  'deal_mode': 'OPEN',
  'max_creators': 10,
  'destination': 'FORM',
  'brief': <String, dynamic>{
    'points': <String>['Show the border close up'],
  },
  'terms': <String, dynamic>{
    'basis': 'PERCENT',
    'rate_bps': 1200,
    'customer_discount_bps': 0,
    'samples_allowed': false,
  },
  'results': <String, dynamic>{
    'days': 30,
    'orders': 14,
    'delivered': 11,
    'sales_paisa': 1375000,
    'creators': <J>[creatorFace('rimalooks', 'Rima Looks')],
    'creators_count': 1,
    'stock': stock,
  },
};

J requestJson(String id, String name) => <String, dynamic>{
  'id': id,
  'listing': listingRow('listing-1', 'ACTIVE', 'Cotton saree'),
  'counterpart': creatorFace('priyapicks', name),
  'per_delivered_paisa': 15000,
  'note': 'I post Eid looks every week',
  'state': 'PENDING',
  'created_at': ago(const Duration(hours: 5)),
};

/// Every read of the shop's screens; on top of [serveV2].
void serveSeller(FakeApiAdapter api) {
  for (final (path, body) in <(String, Object)>[
    ('/market/seller-home', homeJson()),
    (
      '/fees/quote',
      <String, dynamic>{'fee_paisa': 3240, 'seller_fee_bps': 1500},
    ),
    (
      '/market/seller/counts',
      <String, dynamic>{
        ...sellerCountsJson(),
        'work': 4,
        'payments': 3,
        'unread': 2,
        'jobs': 2,
        'live': 2,
        'asked': 1,
      },
    ),
    ('/market/seller-payments', paymentsJson()),
    ('/market/seller-payments/w1', payJson('w1', late: 3)),
    (
      '/market/seller-payments/sent',
      <String, dynamic>{
        'items': <J>[
          payJson(
            's1',
            state: 'SENT',
            more: <String, dynamic>{
              'sent_at': '2026-12-31T10:00:00Z',
              'check_until': '2027-01-07T10:00:00Z',
              'trx_ref': 'bKash 9HK4T7Q2LM',
            },
          ),
          payJson(
            's2',
            name: 'Nodi Test',
            state: 'GOT',
            more: <String, dynamic>{
              'sent_at': '2026-12-24T10:00:00Z',
              'confirmed_at': '2026-12-25T10:00:00Z',
            },
          ),
        ],
        'next_cursor': null,
      },
    ),
    for (final id in <String>['w1', 'w2', 's1', 's2'])
      ('/market/statements/$id', statementJson(id)),
    ('/market/statements/w3', statementJson('w3', payTo: null)),
    (
      '/market/fee-invoices',
      <String, dynamic>{
        'items': <J>[
          <String, dynamic>{
            'id': 'bill-1',
            'month': '2026-12',
            'amount_paisa': 75000,
            'state': 'OPEN',
            'due_at': '2027-01-16T04:00:00Z',
          },
        ],
        'running': <String, dynamic>{
          'month': '2027-01',
          'amount_paisa': 32000,
          'comes_at': '2027-01-31T18:00:00Z',
          'due_days': 15,
        },
        'manual': <String, dynamic>{'available': false},
        'online': <String, dynamic>{'available': false},
      },
    ),
    (
      '/market/seller-orders',
      ordersJson(<J>[
        broughtJson('1', 'confirm'),
        broughtJson('2', 'ship'),
        broughtJson('3', 'way'),
        broughtJson('4', 'delivered'),
        broughtJson(
          '5',
          'returned',
          more: <String, dynamic>{'commission_paisa': 0},
        ),
      ]),
    ),
    (
      '/hires',
      <String, dynamic>{
        'items': <J>[
          hireJson(
            'hire-1',
            'DRAFT_SUBMITTED',
            more: <String, dynamic>{
              'review_due_at': ahead(const Duration(hours: 30)),
            },
          ),
          hireJson('hire-2', 'IN_PROGRESS'),
          hireJson('hire-3', 'SETTLED'),
        ],
      },
    ),
    ('/early-access', <String, dynamic>{'items': <J>[]}),
    (
      '/market/listings',
      <String, dynamic>{
        'items': <J>[
          productRow('listing-1', 'ACTIVE', stock: 3),
          productRow('listing-0', 'DRAFT'),
          productRow('listing-2', 'ENDED'),
        ],
      },
    ),
    (
      '/market/applications',
      <String, dynamic>{
        'items': <J>[requestJson('app-1', 'Priya Picks With A Long Name')],
      },
    ),
    (
      '/market/sample-requests',
      <String, dynamic>{
        'items': <J>[requestJson('sample-1', 'Priya Picks')],
      },
    ),
    (
      '/market/attribution-claims',
      <String, dynamic>{
        'items': <J>[
          <String, dynamic>{
            'id': 'claim-1',
            'order_number': 'TB-0042',
            'creator_handle': 'rimalooks',
            'state': 'PENDING',
          },
        ],
      },
    ),
    (
      '/market/invites',
      <String, dynamic>{
        'items': <J>[requestJson('invite-1', 'Priya Picks')],
      },
    ),
    (
      '/market/threads',
      <String, dynamic>{
        'items': <J>[
          threadJson('thread-1', 'rimalooks', 'Rima Looks', unread: 2),
          threadJson('thread-2', 'nodi', 'Nodi With A Long Display Name'),
        ],
      },
    ),
    (
      '/market/threads/thread-1/messages',
      <String, dynamic>{
        'thread': threadJson('thread-1', 'rimalooks', 'Rima Looks'),
        'masking': false,
        'smart_replies': false,
        'sponsored_offers': false,
        'offer_bounds': <String, dynamic>{'min_bps': 500, 'max_bps': 5000},
        'mask_notice': <String, dynamic>{'en': '', 'bn': ''},
        'items': <J>[
          for (final (i, mine) in <bool>[true, false].indexed)
            <String, dynamic>{
              'id': 'm$i',
              'kind': 'TEXT',
              'body': mine
                  ? 'Hello! We sent you two sarees, the red one is for the video.'
                  : 'Got them today. The first draft comes on Saturday.',
              'body_masked': false,
              'from': mine ? 'SELLER' : 'CREATOR',
              'mine': mine,
              'attachment_urls': <String>[],
              'created_at': ago(Duration(hours: 3 - i)),
            },
        ],
      },
    ),
    (
      '/market/threads/thread-1/work',
      <String, dynamic>{
        'jobs': <J>[hireJson('hire-2', 'IN_PROGRESS')],
        'products': 1,
        'days': 30,
        'delivered': 24,
        'payment': <String, dynamic>{
          'amount_paisa': 45600,
          'due_at': '2027-01-08T06:00:00Z',
          'days_late': 0,
        },
      },
    ),
    (
      '/market/settings',
      <String, dynamic>{
        'joined': true,
        'terms_version': 'v1',
        'default_terms': <String, dynamic>{},
        'default_destination': 'FORM',
        'default_deal_mode': 'OPEN',
        'public_name': 'Test Boutique',
        'about_en': 'Hand-loom sarees from Tangail.',
        'about_bn': 'টাঙ্গাইলের তাঁতের শাড়ি।',
        'shop_category': 'womens-fashion',
        'facebook_page': 'https://facebook.com/testboutique',
        'city': 'Dhaka',
        'logo_set': true,
        'cover_set': false,
        'setup': setupJson(),
      },
    ),
    (
      '/market/reviews/pending',
      <String, dynamic>{
        'enabled': true,
        'tags': <String>['GREAT_CONTENT'],
        'items': <J>[],
        'hire_items': <J>[],
      },
    ),
    ('/market/seller/analytics', reportJson()),
    (
      '/market/seller/analytics/creators/cr-1',
      <String, dynamic>{
        'daily': <J>[
          for (var i = 1; i <= 30; i++)
            <String, dynamic>{
              'day': '2026-12-${'$i'.padLeft(2, '0')}',
              'orders': i % 3,
              'posted': i == 4,
            },
        ],
        'story': null,
        'districts': <J>[
          <String, dynamic>{'key': 'Dhaka', 'orders': 9},
        ],
        'methods': <J>[],
      },
    ),
    (
      '/billing/plan-options',
      <String, dynamic>{
        'plans': plansJson,
        'current': <String, dynamic>{
          'plan': 'free',
          'status': 'ACTIVE',
          'trial': false,
          'period_end': null,
          'left_days': <String, dynamic>{},
        },
        'trial': <String, dynamic>{'available': false, 'days': 0},
        'pay_with': 'TRX_ID',
        'available': true,
        'accounts': <J>[],
        'online': <String, dynamic>{'available': false},
        'deal_value_30d_paisa': 623800,
        'features': <String, dynamic>{'auto_calls': false, 'ai_parse': false},
        'next': null,
      },
    ),
    (
      '/billing/credits',
      <String, dynamic>{
        'low_balance_pct': 20,
        'credits': <J>[
          for (final kind in <String>['SMS', 'CALLS'])
            <String, dynamic>{
              'kind': kind,
              'metered': false,
              'sources': <String, dynamic>{
                'plan': <String, dynamic>{
                  'included': null,
                  'used': 0,
                  'left': null,
                },
                'ad_bonus': 0,
                'grants': 0,
                'bought': 0,
              },
              'total_left': null,
              'total_month': null,
              'per_day': 0,
              'days_left': null,
            },
        ],
      },
    ),
    (
      '/public/site-config',
      <String, dynamic>{
        'pricing': <String, dynamic>{
          'plans': plansJson,
          'seller_fee_bps': 1500,
          'benefits': <String, dynamic>{'sms_segments': 50, 'auto_calls': 20},
          'ad_bonus': <String, dynamic>{},
          'packs': <J>[],
          'next': null,
        },
        'offers': <J>[],
      },
    ),
    (
      '/account/notification-preferences',
      <String, dynamic>{
        'push_enabled': true,
        'sms_enabled': false,
        'muted_kinds': <String>[],
        'muted_categories': <String>[],
        'muted_topics': <String>[],
        'topics': <J>[],
        'categories': <String>['MONEY', 'RECONCILIATION'],
        'routine_tracking_push': false,
        'quiet_hours_start': null,
        'quiet_hours_end': null,
        'push_transport_available': true,
        'sms_transport_available': false,
      },
    ),
    (
      '/team',
      <J>[
        <String, dynamic>{
          'user_id': 'user-1',
          'role': 'OWNER',
          'is_active': true,
          'masked_phone': null,
          'display_name': 'Test Owner',
          'joined_at': '2026-12-25T19:32:00Z',
          'permissions': ownerMay,
          'is_self': true,
        },
      ],
    ),
    (
      '/products',
      <String, dynamic>{
        'items': <J>[
          <String, dynamic>{
            'id': 'p1',
            'name': 'Hand-loom cotton saree with matching blouse piece',
            'default_selling_price_paisa': 125000,
            'image_url': null,
          },
        ],
        'next_cursor': null,
      },
    ),
    (
      '/market/categories',
      <String, dynamic>{
        'items': <J>[
          <String, dynamic>{
            'slug': 'womens-fashion',
            'name_en': "Women's fashion",
            'name_bn': 'মেয়েদের ফ্যাশন',
          },
        ],
      },
    ),
    (
      '/market/usual-commission',
      <String, dynamic>{'products': 12, 'low_bps': 800, 'high_bps': 1500},
    ),
  ]) {
    api.onJson('GET', path, body);
  }
  api.on('GET', '/creators/totals', (r) {
    // The fee is the API's: 10 % here, only so that the test can see it is used.
    final amounts = '${r.query['amounts']}'.split(',').map(int.parse);
    return FakeReply(<String, dynamic>{
      'items': <String, int>{
        for (final amount in amounts) '$amount': amount + amount ~/ 10,
      },
    });
  });
  for (final path in const <String>[
    '/market/statements/w1/mark-paid',
    '/market/statements/w2/mark-paid',
    '/market/statements/w1/proof',
  ]) {
    api.onJson('POST', path, <String, dynamic>{'ok': true});
  }
}
