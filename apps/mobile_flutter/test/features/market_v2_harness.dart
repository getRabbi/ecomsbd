import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/data/auth/auth_controller.dart';
import 'package:ecomsbd/data/auth/auth_models.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/creator_studio/discovery_feed.dart';
import 'package:ecomsbd/features/hire/hire_seen.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// Marketplace V2 on the phone: a signed-in shop or creator, and a fake API that answers
/// every read of the five screens in the shape of `backend/app/api/v1`. All names are made up.

typedef J = Map<String, dynamic>;

class _Profiled extends AuthController {
  _Profiled(super.repository, AccountProfile profile)
    : super(providerSignIn: FakeProviderSignIn()) {
    state = AuthState(stage: AuthStage.ready, profile: profile);
  }
}

J profileJson({
  String kind = 'SELLER',
  String network = 'APPROVED',
  bool hire = false,
  bool workstation = false,
  Map<String, String>? features,
  List<String>? permissions,
}) => <String, dynamic>{
  'user_id': 'user-1',
  'session_id': 'session-1',
  'masked_phone': null,
  'locale': 'en',
  'tenant_id': 'ws-1',
  'role': 'OWNER',
  'permissions':
      permissions ??
      <String>[
        'market.view',
        'market.manage',
        'money.view',
        if (hire) 'hire.manage',
      ],
  'needs_onboarding': false,
  'market_available': true,
  'network_status': network,
  'workstation_used': workstation,
  'network_features':
      features ??
      <String, String>{
        'explore': 'OPEN',
        'deals': 'OPEN',
        'direct_hire': hire ? 'OPEN' : 'COMING_SOON',
      },
  'tenants': <J>[
    <String, dynamic>{
      'id': 'ws-1',
      'name': kind == 'SELLER' ? 'Test Boutique' : 'Rima Test',
      'role': 'OWNER',
      'onboarding_complete': true,
      'kind': kind,
    },
  ],
};

/// [screen] at [size] for a signed-in workspace; [scale] is the phone's text size.
Future<FakeApiAdapter> pumpV2(
  WidgetTester tester,
  Widget screen, {
  AppLocale locale = AppLocale.en,
  double scale = 1,
  Size size = referencePhone,
  J? profile,
  void Function(FakeApiAdapter api)? routes,
  List<Override> overrides = const <Override>[],
}) async {
  SharedPreferences.setMockInitialValues(<String, Object>{});
  await tester.runAsync(_loadFonts);
  final commerce = CommerceHarness();
  serveV2(commerce.adapter);
  routes?.call(commerce.adapter);
  final auth = AuthHarness();
  final controller = _Profiled(
    auth.repository,
    AccountProfile.fromJson(profile ?? profileJson()),
  );
  tester.view.physicalSize = size * 3;
  tester.view.devicePixelRatio = 3;
  activeAppLocale = locale;
  addTearDown(tester.view.reset);
  addTearDown(() async {
    await settle(tester, frames: 3);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump();
    await commerce.dispose();
    if (controller.mounted) controller.dispose();
    auth.dispose();
    activeAppLocale = AppLocale.en;
  });
  await tester.pumpWidget(
    ProviderScope(
      key: UniqueKey(),
      overrides: <Override>[
        effectsModeProvider.overrideWith((ref) => EffectsMode.reduced),
        ...commerce.overrides,
        authControllerProvider.overrideWith((ref) => controller),
        // The real one sends on close, after the test's last frame.
        hireEventsProvider.overrideWith((ref) {
          final events = DiscoveryEvents.to((batch) async {});
          ref.onDispose(events.dispose);
          return events;
        }),
        ...overrides,
      ],
      child: MaterialApp(
        theme: buildEcomsbdTheme(),
        locale: locale.locale,
        debugShowCheckedModeBanner: false,
        supportedLocales: const <Locale>[Locale('bn'), Locale('en')],
        localizationsDelegates: const <LocalizationsDelegate<Object>>[
          AppStrings.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
        ],
        builder: (context, child) => MediaQuery(
          data: MediaQuery.of(
            context,
          ).copyWith(textScaler: TextScaler.linear(scale)),
          child: child!,
        ),
        home: Scaffold(body: screen),
      ),
    ),
  );
  await rest(tester);
  return commerce.adapter;
}

/// Long enough for a page or a sheet to open or go.
Future<void> rest(WidgetTester tester) =>
    settle(tester, frames: 12, step: const Duration(milliseconds: 80));

bool _fonts = false;

/// The app's own letters: the test font draws every one as a full square, so words would be
/// about twice as wide as on a phone.
Future<void> _loadFonts() async {
  if (_fonts) return;
  _fonts = true;
  for (final (family, file, weights) in const <(String, String, List<int>)>[
    ('RedditSans', 'RedditSans', <int>[400, 500, 600, 700, 800]),
    ('NotoSansBengali', 'NotoSansBengali', <int>[400, 600, 700]),
  ]) {
    final loader = FontLoader(family);
    for (final weight in weights) {
      loader.addFont(rootBundle.load('assets/fonts/$file-$weight.ttf'));
    }
    await loader.load();
  }
}

/// Closes the page inside the test: some screens send a last event when they go.
Future<void> leave(WidgetTester tester) async {
  await tester.pumpWidget(const SizedBox.shrink());
  await rest(tester);
}

Finder byKey(String key) => find.byKey(ValueKey<String>(key));

Finder get _page => find
    .byWidgetPredicate(
      (widget) =>
          widget is Scrollable && widget.axisDirection == AxisDirection.down,
    )
    .first;

/// Scrolls the open page until [key] is on the screen.
Future<void> bring(WidgetTester tester, String key) async {
  await tester.scrollUntilVisible(
    byKey(key),
    220,
    scrollable: _page,
    maxScrolls: 80,
  );
  await tester.ensureVisible(byKey(key));
  await settle(tester, frames: 4);
}

Future<void> press(WidgetTester tester, String key) async {
  await tester.ensureVisible(byKey(key));
  await settle(tester, frames: 3);
  await tester.tap(byKey(key));
  await rest(tester);
}

/// From the top to the end, a screen at a time: nothing may overflow or throw, and every
/// one of [keys] must have been drawn, in this order. Returns the texts it saw.
Future<Set<String>> walk(WidgetTester tester, List<String> keys) async {
  final order = <String>[];
  final texts = <String>{};
  final position = tester.state<ScrollableState>(_page).position;
  void look() {
    final overflow = tester.takeException();
    expect(overflow, isNull, reason: 'at ${position.pixels.round()} px');
    final fresh = <String, double>{
      for (final key in keys)
        if (!order.contains(key) && byKey(key).evaluate().isNotEmpty)
          key: tester.getTopLeft(byKey(key).first).dy,
    };
    order.addAll(
      fresh.keys.toList()..sort((a, b) => fresh[a]!.compareTo(fresh[b]!)),
    );
    for (final element in find.byType(RichText).evaluate()) {
      texts.add((element.widget as RichText).text.toPlainText());
    }
  }

  look();
  for (var i = 0; i < 120; i += 1) {
    if (position.pixels >= position.maxScrollExtent) break;
    position.jumpTo((position.pixels + 450).clamp(0, position.maxScrollExtent));
    await settle(tester, frames: 4, step: const Duration(milliseconds: 50));
    look();
  }
  expect(order, keys);
  return texts;
}

// ------------------------------------------------------------------ fixtures ---

String ago(Duration time) =>
    DateTime.now().toUtc().subtract(time).toIso8601String();
String ahead(Duration time) =>
    DateTime.now().toUtc().add(time).toIso8601String();

J stat({
  String platform = 'youtube',
  String source = 'L1',
  int followers = 128400,
  int views = 42600,
}) => <String, dynamic>{
  'platform': platform,
  'source': source,
  'followers': followers,
  'median_views': views,
  'engagement_bps': 680,
  'url': 'https://youtube.com/@test',
  'read_at': '2026-12-20T03:00:00Z',
};

J exploreCreator(
  String handle,
  String name, {
  int reel = 450000,
  List<String> niches = const <String>['womens-fashion', 'beauty'],
  bool hireOpen = false,
}) => <String, dynamic>{
  'handle': handle,
  'display_name': name,
  'avatar_urls': <String>[],
  'level': 3,
  'niches': niches,
  'districts': <String>['Dhaka', 'Gazipur'],
  'stats': <J>[stat()],
  'reasons': <String>['NICHE_MATCH'],
  'availability': <String, dynamic>{'status': 'OPEN'},
  'prices': <String, dynamic>{'SHORT_VIDEO': reel, 'STORY_SET': 200000},
  'rate_from_paisa': 200000,
  'hire_open': hireOpen,
  'delivered_band': '100+',
  'on_time_bps': 9600,
  'rating': '4.8',
  'rating_avg': '4.7',
  'reviews': 12,
  'badges': <String>[],
  'review': <String, dynamic>{
    'text': 'Posted on the day we agreed, and the sound was clear.',
    'month': '2026-12',
    'author_kind': <String, dynamic>{
      'side': 'SELLER',
      'category': 'womens-fashion',
    },
  },
};

J feedCreator(String id, String handle, String name) => <String, dynamic>{
  'creator_tenant_id': id,
  'handle': handle,
  'name': name,
  'avatar_url': null,
  'level': 2,
  'niches': <String>['womens-fashion', 'home-decor'],
  'audience_districts': <String>['Dhaka', 'Cumilla'],
  'stats': <J>[stat(platform: 'facebook', followers: 88000, views: 21000)],
  'prices': <String, dynamic>{'SHORT_VIDEO': 350000},
  'rate_from_paisa': 350000,
  'hire_open': false,
  'delivered_band': '50+',
  'on_time_bps': 9400,
  'rating_avg': '4.9',
  'reviews': 6,
};

const J matchWhy = <String, dynamic>{
  'code': 'MATCH',
  'params': <String, dynamic>{'pct': 82},
};
const J districtsWhy = <String, dynamic>{
  'code': 'DISTRICTS',
  'params': <String, dynamic>{
    'districts': <String>['Dhaka'],
  },
};

J sellerFeedJson() => <String, dynamic>{
  'request_id': 'sreq-1',
  'event_surface': 'seller_home',
  'next_cursor': null,
  'has_listing': true,
  'followers': 2,
  'completeness': <String, dynamic>{
    'done': 4,
    'total': 6,
    'missing': <String>['cover', 'city'],
  },
  'items': <J>[
    for (final (i, (id, handle, name)) in const <(String, String, String)>[
      ('cr-1', 'mimdrapes', 'Mim Drapes'),
      ('cr-2', 'tanistyle', 'Tani Style with a fairly long creator name'),
      ('cr-3', 'homewithlia', 'Lia'),
    ].indexed)
      <String, dynamic>{
        'kind': 'CREATOR',
        'position': i + 1,
        'creator': feedCreator(id, handle, name),
        'invite_listing_id': 'listing-1',
        'params': <String, dynamic>{'listing_title': 'Cotton saree'},
        'why': <J>[matchWhy, districtsWhy],
        'saved': false,
        'following': false,
      },
  ],
};

J packageJson(
  String id,
  String format,
  int paisa, {
  String? title,
  Map<String, dynamic>? terms,
  int? rush,
}) => <String, dynamic>{
  'id': id,
  'title': title,
  'format': format,
  'platform': 'youtube',
  'delivery_days': 4,
  'revisions': 2,
  'terms': terms ?? <String, dynamic>{'model': 'FLAT', 'price_paisa': paisa},
  'extras': <String, dynamic>{
    if (rush != null) 'rush_paisa': rush,
    if (rush != null) 'rush_days': 2,
  },
};

J creatorPageJson({bool hire = false}) => <String, dynamic>{
  'handle': 'mimdrapes',
  'display_name': 'Mim Drapes',
  'avatar_urls': <String>[],
  'level': 3,
  'niches': <String>['womens-fashion', 'beauty'],
  'bio_en': 'Sarees and drapes, shown the way people wear them.',
  'bio_bn': 'শাড়ি আর ড্রেপ, যেভাবে মানুষ পরে সেভাবেই দেখাই।',
  'hire_open': hire,
  'delivered_band': '100+',
  'rating_avg': '4.7',
  'reviews': 12,
  'badges': <String>['TOP_RATED', 'ON_TIME_PRO'],
  'profile': <String, dynamic>{
    'stats': <J>[
      stat(),
      stat(platform: 'facebook', source: 'L0', followers: 64000, views: 9000),
    ],
    'availability': <String, dynamic>{'status': 'OPEN'},
    'hire_record': <String, dynamic>{
      'on_time_bps': 9600,
      'finished_band': '10+',
    },
    'rate_from_paisa': 200000,
    'rate_card': <String, dynamic>{
      'packages': <J>[
        packageJson('p-reel', 'SHORT_VIDEO', 450000, rush: 100000),
        packageJson('p-story', 'STORY_SET', 200000, title: 'Five stories'),
        packageJson(
          'p-views',
          'DEDICATED_VIDEO',
          0,
          terms: <String, dynamic>{
            'model': 'CPM',
            'rate_per_1000_paisa': 12000,
            'cap_paisa': 900000,
          },
        ),
        packageJson(
          'p-sale',
          'LIVE_SELLING',
          0,
          terms: <String, dynamic>{'model': 'COMMISSION_ONLY'},
        ),
      ],
    },
    'videos': <J>[
      for (var i = 1; i < 4; i += 1)
        <String, dynamic>{
          'title': 'Three ways to wear one cotton saree, part $i',
          'url': 'https://youtube.com/watch?v=test$i',
          'platform': 'youtube',
          'views': 42000 * i,
          'sponsored': i == 2,
        },
    ],
    'video_count': 3,
    'about': <String, dynamic>{
      'districts': <String>['Dhaka', 'Gazipur'],
      'languages': <String>['bn'],
    },
  },
};

J reviewsJson() => <String, dynamic>{
  'summary': <String, dynamic>{
    'rating_avg': '4.7',
    'count': 12,
    'bars': <String, dynamic>{'5': 9, '4': 2, '3': 1, '2': 0, '1': 0},
    'top_tags': <J>[
      <String, dynamic>{'tag': 'ON_TIME', 'count': 7},
    ],
  },
  'items': <J>[
    <String, dynamic>{
      'id': 'rev-1',
      'stars': 5,
      'text': 'Good light, and every message was answered the same day.',
      'tags': <String>[],
      'month': '2026-12',
      'author_kind': <String, dynamic>{
        'side': 'SELLER',
        'category': 'womens-fashion',
      },
    },
  ],
  'next_cursor': null,
};

J dealJson(
  String id, {
  String title = 'Hand-loom cotton saree with matching blouse piece',
  String? mode,
  int pay = 12500,
}) => <String, dynamic>{
  'id': id,
  'slug': 'deal-$id',
  'title_en': title,
  'title_bn': 'হাতে বোনা সুতি শাড়ি, সাথে ব্লাউজ পিস',
  'category': 'womens-fashion',
  'seller_name': 'Test Boutique',
  'image_urls': <String>[],
  'display_price_paisa': 125000,
  'per_delivered_paisa': pay,
  'commission': <String, dynamic>{
    'basis': 'PERCENT',
    'rate_bps': pay * 10000 ~/ 125000,
  },
  'badges': <String>['PAYS_ON_TIME'],
  'deal_mode': ?mode,
};

J shopChip() => <String, dynamic>{
  'id': 'shop-1',
  'city': 'Dhaka',
  'category': 'womens-fashion',
  'rating_avg': '4.6',
  'reviews': 9,
};

const J reasonChip = <String, dynamic>{
  'code': 'YOUR_NICHE',
  'en': 'Fits your niche',
  'bn': 'আপনার বিষয়ের সাথে মেলে',
};

J shopPageJson({String id = 'shop-1'}) => <String, dynamic>{
  'id': id,
  'name': 'Test Boutique',
  'shop_category': 'womens-fashion',
  'city': 'Dhaka',
  'since': '2025-03',
  'rating_avg': '4.6',
  'reviews': 9,
  'pays_on_time': true,
  'delivered_band': '90%+',
  'payment_strip': <bool>[true, true, false, true, true, true],
  'following': false,
  'badges': <String>['PAYS_ON_TIME'],
  'about_en': 'Hand-loom sarees from Tangail.',
  'about_bn': 'টাঙ্গাইলের তাঁতের শাড়ি।',
  'website': 'https://example.com',
  'deals': <J>[
    dealJson('d-1'),
    dealJson('d-2', title: 'Block-print kurti', mode: 'APPLY', pay: 9000),
  ],
  'campaigns': <J>[],
};

J face({required bool seller, String? handle, String name = 'Mim Drapes'}) =>
    <String, dynamic>{
      'id': seller ? 'shop-1' : 'cr-1',
      'side': seller ? 'SELLER' : 'CREATOR',
      'name': name,
      'handle': handle,
      'image_url': null,
      'category': 'womens-fashion',
      'hire_open': false,
    };

J todayJson({required bool seller, bool held = true}) => <String, dynamic>{
  'enabled': true,
  'can_post': true,
  'kinds': seller
      ? <String>['NEW_PRODUCT', 'NEED_CREATORS', 'BACK_IN_STOCK', 'OFFER']
      : <String>['FREE_TODAY', 'NEW_WORK', 'OFFER'],
  'max_live': 3,
  'cards': <J>[
    // Seen from the other side: a shop reads creators' cards, a creator shops'.
    <String, dynamic>{
      'id': 't-user',
      'source': 'USER',
      'kind': seller ? 'FREE_TODAY' : 'NEW_PRODUCT',
      'line': 'Free today and tomorrow for a saree video',
      'text': 'Studio light, and I can shoot at your shop in Dhaka.',
      'at': ago(const Duration(hours: 2)),
      'image_url': null,
      'by': face(
        seller: !seller,
        handle: seller ? 'mimdrapes' : null,
        name: seller ? 'Mim Drapes' : 'Test Boutique',
      ),
      'attachment': seller
          ? <String, dynamic>{
              'type': 'PACKAGE',
              ...packageJson('p-reel', 'SHORT_VIDEO', 450000),
            }
          : <String, dynamic>{'type': 'LISTING', ...dealJson('d-1')},
    },
    <String, dynamic>{
      'id': 't-auto',
      'source': 'AUTO',
      'kind': seller ? 'SOLD' : 'NEW_LISTING',
      'params': <String, dynamic>{
        'band': '20+',
        'days': 7,
        'platform': 'FACEBOOK',
      },
      'at': ago(const Duration(minutes: 20)),
      'by': face(
        seller: !seller,
        handle: seller ? 'tanistyle' : null,
        name: 'Tani Style',
      ),
    },
    if (held)
      <String, dynamic>{
        'id': 't-mine',
        'source': 'USER',
        'kind': seller ? 'OFFER' : 'NEW_WORK',
        'line': 'New work is up',
        'at': ago(const Duration(minutes: 5)),
        'by': face(seller: seller),
        'mine': true,
        'state': 'HELD',
      },
  ],
  'matches': <String, dynamic>{
    'next_at': ahead(const Duration(hours: 9)),
    'event_surface': seller ? 'seller_matches' : 'matches',
    'items': seller
        ? <J>[
            for (final (id, handle, name) in const <(String, String, String)>[
              ('cr-7', 'nilasews', 'Nila Sews'),
              ('cr-8', 'joyadaily', 'Joya'),
            ])
              <String, dynamic>{
                'creator': feedCreator(id, handle, name),
                'invite_listing_id': 'listing-1',
                'params': <String, dynamic>{'listing_title': 'Cotton saree'},
                'why': <J>[matchWhy, districtsWhy],
                'request_id': 'mreq-1',
              },
          ]
        : <J>[
            for (final (id, mode) in const <(String, String?)>[
              ('m-1', null),
              ('m-2', 'APPLY'),
            ])
              <String, dynamic>{
                'deal': dealJson(id, mode: mode),
                'shop': shopChip(),
                'reason_chips': <J>[reasonChip],
                'request_id': 'mreq-2',
              },
          ],
  },
  if (seller)
    'sold': <J>[
      <String, dynamic>{
        'creator': face(seller: false, handle: 'mimdrapes'),
        'platform': 'FACEBOOK',
        'band': '20+',
        'days': 7,
      },
      <String, dynamic>{
        'creator': face(seller: false, handle: 'tanistyle', name: 'Tani'),
        'platform': 'YOUTUBE',
        'band': '10+',
        'days': 7,
      },
    ],
};

J sellerCountsJson() => <String, dynamic>{
  'invites': 4,
  'requests': 2,
  'creators': 3,
  'contracts': 3,
  'hires': 0,
  'listings': 2,
  'to_check': 1,
  'to_ship': 5,
  'unread': 0,
};

J overviewJson() => <String, dynamic>{
  'days': 7,
  'current': <String, dynamic>{
    'orders': 42,
    'delivered': 31,
    'delivery_rate_bps': 8900,
  },
  'to_pay_paisa': 387500,
  'series': <J>[
    for (final n in <int>[3, 5, 4, 8, 6, 9, 7]) <String, dynamic>{'orders': n},
  ],
  'best': <String, dynamic>{
    'handle': 'mimdrapes',
    'name': 'Mim Drapes',
    'orders': 19,
  },
};

J listingRow(String id, String status, String title) => <String, dynamic>{
  'id': id,
  'status': status,
  'title_en': title,
  'title_bn': 'তাঁতের শাড়ি',
  'category': 'womens-fashion',
  'image_urls': <String>[],
  'display_price_paisa': 125000,
  'terms': <String, dynamic>{'basis': 'PERCENT', 'rate_bps': 1000},
};

J creatorCountsJson() => <String, dynamic>{
  'contracts': 2,
  'hires': 1,
  'orders_week': 6,
  'drafts': 2,
  'draft_due_at': ago(const Duration(hours: 3)),
  'draft_title': 'Saree reel',
  'unread': 3,
  'unread_from': 'Test Boutique',
  'invites': 1,
};

J contractJson(String id, String title) => <String, dynamic>{
  'id': id,
  'listing_id': 'd-1',
  'status': 'ACTIVE',
  'listing': <String, dynamic>{
    'title_en': title,
    'title_bn': 'তাঁতের শাড়ি',
    'status': 'ACTIVE',
  },
  'counterpart': <String, dynamic>{'name': 'Test Boutique'},
  'terms': <String, dynamic>{
    'basis': 'PERCENT',
    'rate_bps': 1000,
    'customer_discount_bps': 500,
  },
  'per_delivered_paisa': 12500,
  'clicks': <String, dynamic>{'human': 210},
  'orders': 9,
  'delivered': 7,
  'links': <J>[
    <String, dynamic>{'code': 'mim$id', 'active': true},
  ],
  'promo_code': <String, dynamic>{'code': 'MIM5', 'active': true},
};

J _summary({bool money = true}) {
  J bucket(int count, int paisa) => <String, dynamic>{
    'count': count,
    'amount_paisa': paisa,
  };
  return <String, dynamic>{
    'settlement_mode': 'DIRECT',
    'buckets': <String, dynamic>{
      if (money) ...<String, dynamic>{
        'tracked': bucket(2, 25000),
        'pending': bucket(1, 12500),
        'on_hold': bucket(3, 37500),
        'due': bucket(4, 50000),
        'paid': bucket(9, 112500),
      },
    },
    'months': <J>[],
    'next_releases': <J>[
      <String, dynamic>{
        'hold_until': ahead(const Duration(days: 2, hours: 3)),
        'amount_paisa': 12500,
      },
    ],
  };
}

J exploreJson(RecordedRequest request) {
  final all = <J>[
    exploreCreator('rimalooks', 'Rima Looks'),
    exploreCreator('taniacooks', 'Tania Cooks', reel: 380000),
    exploreCreator('sadiahome', 'Sadia at Home', reel: 520000),
    exploreCreator('nusratreads', 'Nusrat'),
    exploreCreator('farahdiy', 'Farah'),
  ];
  final limit = int.tryParse('${request.query['limit']}') ?? 24;
  final offset = int.tryParse('${request.query['offset'] ?? 0}') ?? 0;
  final rows = all.skip(offset).take(limit).toList();
  return <String, dynamic>{
    'items': rows,
    'total': all.length,
    'next_offset': offset + rows.length < all.length
        ? offset + rows.length
        : null,
    'request_id': 'ex-1',
    'advanced_filters': true,
    'format_prices': <String, dynamic>{
      'SHORT_VIDEO': 150000,
      'STORY_SET': 80000,
      'LIVE_SELLING': 500000,
    },
  };
}

/// Every read of the five screens, and the actions, answered as the API does.
void serveV2(FakeApiAdapter api) {
  for (final (path, body) in <(String, J)>[
    ('/market/today', todayJson(seller: true)),
    ('/market/seller/counts', sellerCountsJson()),
    ('/market/seller/overview', overviewJson()),
    (
      '/market/money/summary',
      <String, dynamic>{
        'statements': <String, dynamic>{
          'OPEN': <String, dynamic>{'count': 1},
        },
      },
    ),
    ('/market/reviews/count', <String, dynamic>{'pending': 1}),
    ('/discovery/seller/feed', sellerFeedJson()),
    (
      '/market/listings',
      <String, dynamic>{
        'items': <J>[
          listingRow('listing-0', 'DRAFT', 'Winter shawl'),
          listingRow('listing-1', 'ACTIVE', 'Cotton saree'),
          listingRow('listing-2', 'ENDED', 'Old offer'),
        ],
      },
    ),
    ('/shortlists', <String, dynamic>{'items': <J>[]}),
    (
      '/creators/budget',
      <String, dynamic>{
        'items': <J>[
          <String, dynamic>{
            'creator': exploreCreator('taniacooks', 'Tania Cooks'),
            'package': packageJson('p-1', 'SHORT_VIDEO', 380000),
            'median_views': 21000,
            'quote': <String, dynamic>{'seller_total_paisa': 418000},
          },
          <String, dynamic>{
            'creator': exploreCreator('rimalooks', 'Rima Looks'),
            'package': packageJson('p-2', 'STORY_SET', 200000),
            'median_views': null,
            'quote': <String, dynamic>{'seller_total_paisa': 220000},
          },
        ],
      },
    ),
    (
      '/creators/price-range',
      <String, dynamic>{
        'status': 'OK',
        'low_paisa': 300000,
        'high_paisa': 700000,
      },
    ),
    (
      '/creators/compare',
      <String, dynamic>{
        'items': <J>[
          <String, dynamic>{
            ...exploreCreator('rimalooks', 'Rima Looks'),
            'median_views': 42600,
            'deals': <String, dynamic>{
              'SHORT_VIDEO': <String, dynamic>{
                'total_paisa': 495000,
                'per_1000_views_paisa': 11620,
              },
            },
          },
          <String, dynamic>{
            ...exploreCreator('taniacooks', 'Tania Cooks'),
            'median_views': 30000,
            'deals': <String, dynamic>{
              'SHORT_VIDEO': <String, dynamic>{
                'total_paisa': 418000,
                'per_1000_views_paisa': 13933,
              },
            },
          },
        ],
      },
    ),
    ('/network/creators/mimdrapes', creatorPageJson()),
    ('/network/creators/mimdrapes/reviews', reviewsJson()),
    (
      '/creators/mimdrapes/similar',
      <String, dynamic>{
        'items': <J>[
          exploreCreator('rimalooks', 'Rima Looks'),
          exploreCreator('taniacooks', 'Tania Cooks'),
        ],
      },
    ),
    ('/network/brands/shop-1', shopPageJson()),
    ('/network/brands/shop-1/reviews', reviewsJson()),
    ('/network/my-shop', shopPageJson(id: 'ws-1')),
    ('/market/creator/counts', creatorCountsJson()),
    ('/market/earnings/summary', _summary()),
    (
      '/market/contracts',
      <String, dynamic>{
        'items': <J>[
          contractJson('c1', 'Cotton saree'),
          contractJson('c2', 'Block-print kurti'),
        ],
      },
    ),
    (
      '/discovery/feed',
      <String, dynamic>{
        'request_id': 'feed-1',
        'items': <J>[
          for (final (i, id) in const <String>['f-1', 'f-2'].indexed)
            <String, dynamic>{
              ...dealJson(id, mode: i == 1 ? 'APPLY' : null),
              'position': i + 1,
              'shop': i == 0 ? shopChip() : null,
              'reason_chips': <J>[reasonChip],
            },
        ],
      },
    ),
    (
      '/market/trust',
      <String, dynamic>{
        'kind': 'CREATOR',
        'level': 2,
        'level_name': 'RISING',
        'progress': <String, dynamic>{
          'delivered': 32,
          'next': <String, dynamic>{
            'level': 3,
            'name': 'TRUSTED',
            'min_delivered': 50,
            'delivered_to_go': 18,
          },
        },
      },
    ),
    ('/network/profile-views', <String, dynamic>{'shops': 14, 'days': 7}),
    (
      '/network/access',
      <String, dynamic>{
        'status': 'APPROVED',
        'strength': <String, dynamic>{
          'missing': <String>['photo'],
        },
      },
    ),
    (
      '/rate-card',
      <String, dynamic>{
        'packages': <J>[packageJson('p-reel', 'SHORT_VIDEO', 450000)],
      },
    ),
  ]) {
    api.onJson('GET', path, body);
  }
  api
    ..on('GET', '/creators/explore', (r) => FakeReply(exploreJson(r)))
    // The fee is the API's: 10 % here, only so that the test can see it is used.
    ..on('GET', '/promotions/quote', (r) {
      final amount = int.parse('${r.query['amount']}');
      return FakeReply(<String, dynamic>{
        'creator_paisa': amount,
        'seller_fee_bps': 1000,
        'fee_gross_paisa': amount ~/ 10,
        'discount_paisa': 0,
        'seller_total_paisa': amount + amount ~/ 10,
      });
    });
  for (final path in const <String>[
    '/discovery/seller/actions',
    '/discovery/seller/events',
    '/discovery/events',
    '/market/invites',
    '/market/today/t-user/report',
    '/market/today/t-mine/end',
    '/shortlists/list-1/items',
    '/network/brands/shop-1/follow',
  ]) {
    api.onJson('POST', path, <String, dynamic>{'ok': true});
  }
  api
    ..onJson('POST', '/shortlists', <String, dynamic>{
      'id': 'list-1',
      'name': 'Shortlist',
      'items': <J>[],
    })
    ..onJson('POST', '/market/today', <String, dynamic>{
      'id': 't-new',
      'source': 'USER',
      'kind': 'NEW_PRODUCT',
      'line': 'New saree in',
      'at': ago(Duration.zero),
      'by': face(seller: true),
      'mine': true,
      'state': 'HELD',
    });
}
