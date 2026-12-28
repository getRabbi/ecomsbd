import 'dart:ui' show Rect;

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import 'deals.dart';

/// V5 Phase M5 on the phone: the discovery engine's feeds, search, saves,
/// hides, follows and the seller's recommended creators (mirrors
/// `backend/app/api/v1/discovery.py`).
///
/// Impressions are the one signal the app produces itself: a card counts once
/// per feed response when at least half of it stays on screen for a second
/// (§4.3). Events go to the API in batches (every 15 s, at 20 events, when the
/// feed closes); a failed send is dropped, never retried into the way.

List<Map<String, dynamic>> _items(Map<String, dynamic> json) =>
    <Map<String, dynamic>>[
      for (final row in (json['items'] as List<dynamic>? ?? const <dynamic>[]))
        row as Map<String, dynamic>,
    ];

const List<String> feedSurfaces = <String>[
  'for_you',
  'trending',
  'new',
  'following',
];

const List<String> hideReasons = <String>[
  'NOT_MY_NICHE',
  'COMMISSION_LOW',
  'SELLER_TRUST',
  'ALREADY_PROMOTED',
];

/// §4.3: a card is seen when ≥ 50% of it is visible for ≥ 1 s.
const double visibleRatio = 0.5;
const Duration visibleFor = Duration(seconds: 1);
const int eventBatchSize = 20;
const Duration eventFlushEvery = Duration(seconds: 15);

@immutable
class ReasonChip {
  const ReasonChip({required this.code, required this.en, required this.bn});

  factory ReasonChip.fromJson(Map<String, dynamic> json) => ReasonChip(
    code: json['code'] as String? ?? '',
    en: json['en'] as String? ?? '',
    bn: json['bn'] as String? ?? '',
  );

  final String code;
  final String en;
  final String bn;

  String text({required bool bangla}) => bangla && bn.isNotEmpty ? bn : en;
}

List<ReasonChip> _chips(Object? raw) => <ReasonChip>[
  for (final row in (raw as List<dynamic>? ?? const <dynamic>[]))
    ReasonChip.fromJson(row as Map<String, dynamic>),
];

/// Where a card was served; sent back with impressions, take and apply.
@immutable
class FeedPosition {
  const FeedPosition({
    required this.surface,
    required this.requestId,
    required this.position,
  });

  final String surface;
  final String requestId;
  final int position;

  Map<String, dynamic> toJson() => <String, dynamic>{
    'surface': surface,
    'request_id': requestId,
    'position': position,
  };
}

@immutable
class DiscoveryDeal {
  const DiscoveryDeal({
    required this.deal,
    required this.category,
    required this.position,
    required this.source,
    required this.chips,
    required this.explore,
    required this.saved,
    this.itemKind = 'listing',
  });

  factory DiscoveryDeal.fromJson(Map<String, dynamic> json) => DiscoveryDeal(
    itemKind: json['item_kind'] as String? ?? 'listing',
    deal: FeedDeal.fromJson(json),
    category: json['category'] as String? ?? '',
    position: (json['position'] as num?)?.toInt() ?? 0,
    source: json['source'] as String? ?? '',
    chips: _chips(json['reason_chips']),
    explore: json['explore'] as bool? ?? false,
    saved: json['saved'] as bool? ?? false,
  );

  final FeedDeal deal;
  final String category;
  final int position;
  final String source;
  final List<ReasonChip> chips;
  final bool explore;
  final bool saved;

  /// Analytics M2: `listing` or `new_from_followed` (a followed shop's new deal).
  final String itemKind;

  String get id => deal.id;
}

/// M2: the creator feed's non-deal cards: a "Shops you may like" carousel or paid work.
const Set<String> _dealKinds = <String>{'listing', 'new_from_followed'};

@immutable
class DiscoveryPage {
  const DiscoveryPage({
    required this.requestId,
    required this.surface,
    required this.items,
    this.extras = const <Map<String, dynamic>>[],
    this.nextCursor,
  });

  factory DiscoveryPage.fromJson(Map<String, dynamic> json) => DiscoveryPage(
    requestId: json['request_id'] as String? ?? '',
    surface: json['surface'] as String? ?? 'other',
    items: <DiscoveryDeal>[
      for (final row in _items(json))
        if (_dealKinds.contains(row['item_kind'] ?? 'listing'))
          DiscoveryDeal.fromJson(row),
    ],
    extras: <Map<String, dynamic>>[
      for (final row in _items(json))
        if (!_dealKinds.contains(row['item_kind'] ?? 'listing')) row,
    ],
    nextCursor: json['next_cursor'] as String?,
  );

  final String requestId;
  final String surface;
  final List<DiscoveryDeal> items;

  /// Shop carousels and paid-work cards, each with its `position`.
  final List<Map<String, dynamic>> extras;
  final String? nextCursor;

  FeedPosition where(DiscoveryDeal item) => FeedPosition(
    surface: surface,
    requestId: requestId,
    position: item.position,
  );
}

@immutable
class DiscoveryPreferences {
  const DiscoveryPreferences({
    required this.mutedCategories,
    required this.digestOff,
  });

  factory DiscoveryPreferences.fromJson(Map<String, dynamic> json) =>
      DiscoveryPreferences(
        mutedCategories: <String>[
          for (final slug
              in (json['muted_categories'] as List<dynamic>? ??
                  const <dynamic>[]))
            slug as String,
        ],
        digestOff: json['digest_off'] as bool? ?? false,
      );

  final List<String> mutedCategories;
  final bool digestOff;
}

@immutable
class RecommendedCreator {
  const RecommendedCreator({
    required this.handle,
    required this.name,
    required this.level,
    required this.niches,
    required this.chips,
    required this.inviteCapped,
  });

  factory RecommendedCreator.fromJson(Map<String, dynamic> json) =>
      RecommendedCreator(
        handle: json['handle'] as String? ?? '',
        name: json['name'] as String? ?? '',
        level: (json['level'] as num?)?.toInt() ?? 1,
        niches: <String>[
          for (final niche
              in (json['niches'] as List<dynamic>? ?? const <dynamic>[]))
            niche as String,
        ],
        chips: _chips(json['reason_chips']),
        inviteCapped: json['invite_capped'] as bool? ?? false,
      );

  final String handle;
  final String name;
  final int level;
  final List<String> niches;
  final List<ReasonChip> chips;
  final bool inviteCapped;
}

@immutable
class FollowedSeller {
  const FollowedSeller({required this.id, required this.sellerName});

  factory FollowedSeller.fromJson(Map<String, dynamic> json) => FollowedSeller(
    id: json['id'] as String,
    sellerName: json['seller_name'] as String? ?? '',
  );

  final String id;
  final String sellerName;
}

@immutable
class InviteTopResult {
  const InviteTopResult({required this.sent, required this.remainingToday});

  factory InviteTopResult.fromJson(Map<String, dynamic> json) =>
      InviteTopResult(
        sent: (json['sent'] as num?)?.toInt() ?? 0,
        remainingToday: (json['remaining_today'] as num?)?.toInt() ?? 0,
      );

  final int sent;
  final int remainingToday;
}

// ------------------------------------------------------------ helpers ---

/// The share of [item] inside [viewport] (0–1), by height: a feed scrolls one
/// way, so a card half above the fold is half seen.
double visibleShare(Rect item, Rect viewport) {
  if (item.height <= 0) return 0;
  final top = item.top > viewport.top ? item.top : viewport.top;
  final bottom = item.bottom < viewport.bottom ? item.bottom : viewport.bottom;
  if (bottom <= top) return 0;
  return (bottom - top) / item.height;
}

/// Seen once per (feed response, listing): a card scrolled past twice is one
/// impression.
class ImpressionLedger {
  final Set<String> _counted = <String>{};

  bool seen(String requestId, String listingId) =>
      _counted.add('$requestId:$listingId');
}

/// The outgoing batch: [add] returns the events to send once 20 wait.
class EventBatch {
  final List<Map<String, dynamic>> _queue = <Map<String, dynamic>>[];

  int get length => _queue.length;

  List<Map<String, dynamic>>? add(Map<String, dynamic> event) {
    _queue.add(event);
    return _queue.length >= eventBatchSize ? drain() : null;
  }

  List<Map<String, dynamic>> drain() {
    final out = List<Map<String, dynamic>>.of(_queue);
    _queue.clear();
    return out;
  }
}

int _eventCounter = 0;

/// A unique client event id (the API drops repeats of the same id).
String eventId([DateTime? now]) {
  _eventCounter = (_eventCounter + 1) % 1000000;
  final stamp = (now ?? DateTime.now()).microsecondsSinceEpoch.toRadixString(
    36,
  );
  return '$stamp-${_eventCounter.toRadixString(36)}';
}

/// Dwell on a deal page, in the buckets the API accepts.
String dwellBucket(Duration dwell) {
  final seconds = dwell.inMilliseconds / 1000;
  if (seconds < 2) return '0-2';
  if (seconds < 5) return '2-5';
  if (seconds < 15) return '5-15';
  if (seconds < 60) return '15-60';
  return '60+';
}

/// A search is counted by a hash of its text, never the text (FNV-1a, 32-bit,
/// hex) — the same function as the web, so both group the same searches.
String queryHash(String query) {
  var hash = 0x811c9dc5;
  for (final rune in query.trim().toLowerCase().runes) {
    hash ^= rune;
    hash = (hash * 0x01000193) & 0xffffffff;
  }
  return hash.toRadixString(16).padLeft(8, '0');
}

// ---------------------------------------------------------- repository ---

class DiscoveryRepository {
  const DiscoveryRepository(this._api);

  final ApiClient _api;

  Future<DiscoveryPage> feed(String surface, {String? cursor}) async =>
      DiscoveryPage.fromJson(
        await _api.get(
          '/discovery/feed',
          query: <String, dynamic>{
            'surface': surface,
            'platform': defaultTargetPlatform == TargetPlatform.iOS
                ? 'ios'
                : 'android',
            'cursor': ?cursor,
          },
        ),
      );

  Future<DiscoveryPage> search(String query, {String? cursor}) async =>
      DiscoveryPage.fromJson(
        await _api.get(
          '/discovery/search',
          query: <String, dynamic>{'q': query, 'cursor': ?cursor},
        ),
      );

  Future<DiscoveryPage> similar(String listingId) async =>
      DiscoveryPage.fromJson(await _api.get('/discovery/similar/$listingId'));

  Future<void> events(List<Map<String, dynamic>> events) async {
    if (events.isEmpty) return;
    await _api.post(
      '/discovery/events',
      body: <String, dynamic>{'events': events},
    );
  }

  Future<void> save(String listingId, {FeedPosition? where}) async {
    await _api.post('/market/listings/$listingId/save', body: where?.toJson());
  }

  Future<void> unsave(String listingId) async {
    await _api.delete('/market/listings/$listingId/save');
  }

  Future<List<DiscoveryDeal>> saved() async => <DiscoveryDeal>[
    for (final row in _items(await _api.get('/market/saved')))
      DiscoveryDeal.fromJson(row),
  ];

  Future<void> hide(
    String listingId,
    String? reason, {
    FeedPosition? where,
  }) async {
    await _api.post(
      '/market/listings/$listingId/hide',
      body: <String, dynamic>{'reason': ?reason, ...?where?.toJson()},
    );
  }

  /// Analytics M6: Undo of "Not for me" (the deal can come back).
  Future<void> unhide(String listingId) async {
    await _api.delete('/market/listings/$listingId/hide');
  }

  /// Analytics M2: the "Early access" paid-work card records interest only.
  Future<void> paidInterest() async {
    await _api.post(
      '/market/paid-work/interest',
      body: <String, dynamic>{'surface': 'paid_work'},
    );
  }

  Future<void> follow(String listingId) async {
    await _api.post(
      '/market/follows',
      body: <String, dynamic>{'listing_id': listingId},
    );
  }

  Future<List<FollowedSeller>> follows() async => <FollowedSeller>[
    for (final row in _items(await _api.get('/market/follows')))
      FollowedSeller.fromJson(row),
  ];

  Future<void> unfollow(String followId) async {
    await _api.delete('/market/follows/$followId');
  }

  Future<DiscoveryPreferences> preferences() async =>
      DiscoveryPreferences.fromJson(await _api.get('/discovery/preferences'));

  Future<DiscoveryPreferences> savePreferences({
    List<String>? mutedCategories,
    bool? digestOff,
  }) async => DiscoveryPreferences.fromJson(
    await _api.patch(
      '/discovery/preferences',
      body: <String, dynamic>{
        'muted_categories': ?mutedCategories,
        'digest_off': ?digestOff,
      },
    ),
  );

  Future<List<RecommendedCreator>> recommended(String listingId) async =>
      <RecommendedCreator>[
        for (final row in _items(
          await _api.get(
            '/discovery/creators/recommended',
            query: <String, dynamic>{'listing_id': listingId},
          ),
        ))
          RecommendedCreator.fromJson(row),
      ];

  Future<List<RecommendedCreator>> lookalike() async => <RecommendedCreator>[
    for (final row in _items(await _api.get('/discovery/creators/lookalike')))
      RecommendedCreator.fromJson(row),
  ];

  Future<void> invite(String listingId, String handle) async {
    await _api.post(
      '/market/invites',
      body: <String, dynamic>{'listing_id': listingId, 'handle': handle},
    );
  }

  Future<InviteTopResult> inviteTop(String listingId, {int count = 10}) async =>
      InviteTopResult.fromJson(
        await _api.post(
          '/discovery/creators/invite-top',
          body: <String, dynamic>{'listing_id': listingId, 'count': count},
        ),
      );
}

final discoveryRepositoryProvider = Provider<DiscoveryRepository>((ref) {
  return DiscoveryRepository(ref.watch(apiClientProvider));
});

final discoveryPreferencesProvider =
    FutureProvider.autoDispose<DiscoveryPreferences>((ref) {
      return ref.watch(discoveryRepositoryProvider).preferences();
    });

final similarDealsProvider = FutureProvider.autoDispose
    .family<DiscoveryPage, String>((ref, listingId) {
      return ref.watch(discoveryRepositoryProvider).similar(listingId);
    });

final followsProvider = FutureProvider.autoDispose<List<FollowedSeller>>((ref) {
  return ref.watch(discoveryRepositoryProvider).follows();
});

final recommendedCreatorsProvider = FutureProvider.autoDispose
    .family<List<RecommendedCreator>, String>((ref, listingId) {
      return ref.watch(discoveryRepositoryProvider).recommended(listingId);
    });

final lookalikeCreatorsProvider =
    FutureProvider.autoDispose<List<RecommendedCreator>>((ref) {
      return ref.watch(discoveryRepositoryProvider).lookalike();
    });
