import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';

/// V5 WP-M6.1 on the phone: double-blind reviews, the creator's level, the
/// seller's badges and the opt-in monthly leaderboard (mirrors
/// `backend/app/api/v1/market_trust.py` and `apps/web/lib/market-trust.ts`).
///
/// Ratings, levels and badges are the nightly numbers. The leaderboard never
/// carries an amount.

/// Tag codes by the author's side (mirrors `app/reviews/trust.py` TAGS).
const reviewTags = <String, List<String>>{
  'SELLER': <String>[
    'GREAT_CONTENT',
    'ON_BRIEF',
    'POSTED_ON_TIME',
    'REAL_BUYERS',
    'EASY_TO_WORK_WITH',
    'SLOW_TO_POST',
    'OFF_BRIEF',
    'LOW_EFFORT',
  ],
  'CREATOR': <String>[
    'PAYS_ON_TIME',
    'GOOD_PRODUCT',
    'FAST_REPLY',
    'CLEAR_TERMS',
    'FAST_SHIPPING',
    'LATE_PAYMENT',
    'SLOW_REPLY',
    'MANY_RETURNS',
  ],
};
const sellerBadges = <String>['PAYS_ON_TIME', 'HIGH_DELIVERY', 'FAST_REPLY'];
const maxReviewTags = 5;
const reviewTextMax = 500;

/// `★★★★☆` for 4 of 5.
String starLine(int stars) {
  final n = stars.clamp(0, 5);
  return '${'★' * n}${'☆' * (5 - n)}';
}

/// Toggle a tag, keeping at most [maxReviewTags]; another side's tag is ignored.
List<String> toggleTag(String side, List<String> picked, String tag) =>
    toggleTagOf(reviewTags[side] ?? const <String>[], picked, tag);

/// The same for any list of tags (a V6 hire has its own).
List<String> toggleTagOf(
  List<String> allowed,
  List<String> picked,
  String tag,
) {
  if (!allowed.contains(tag)) return List<String>.of(picked);
  if (picked.contains(tag)) return <String>[...picked.where((t) => t != tag)];
  if (picked.length >= maxReviewTags) return List<String>.of(picked);
  return <String>[...picked, tag];
}

/// 0.0-1.0 towards the next level's delivered orders (1.0 at the top).
double levelShare(int delivered, int? nextMinDelivered) {
  if (nextMinDelivered == null || nextMinDelivered <= 0) return 1;
  return (delivered / nextMinDelivered).clamp(0, 1).toDouble();
}

/// Days left (rounded up) before a review window closes; 0 once closed.
int daysLeft(DateTime? closesAt, {DateTime? now}) {
  if (closesAt == null) return 0;
  final left = closesAt.difference(now ?? DateTime.now());
  if (left <= Duration.zero) return 0;
  return (left.inSeconds / 86400).ceil();
}

List<Map<String, dynamic>> _items(Map<String, dynamic> json) =>
    <Map<String, dynamic>>[
      for (final row in (json['items'] as List<dynamic>? ?? const <dynamic>[]))
        row as Map<String, dynamic>,
    ];

DateTime? _at(Object? raw) => raw is String ? DateTime.parse(raw) : null;

int _int(Object? raw) => (raw as num?)?.toInt() ?? 0;

String _counterpart(Object? raw) {
  final card = raw as Map<String, dynamic>? ?? const <String, dynamic>{};
  final name = card['name'] as String? ?? '';
  final handle = card['handle'] as String?;
  return handle == null ? name : '$name (@$handle)';
}

String _deal(Object? raw) {
  final deal = raw as Map<String, dynamic>? ?? const <String, dynamic>{};
  return deal['title_en'] as String? ?? '';
}

@immutable
class TrustReview {
  const TrustReview({
    required this.id,
    required this.authorSide,
    required this.stars,
    required this.tags,
    required this.revealed,
    this.text,
    this.textMasked = false,
    this.submittedAt,
    this.deal = '',
    this.counterpart = '',
  });

  factory TrustReview.fromJson(Map<String, dynamic> json) => TrustReview(
    id: json['id'] as String,
    authorSide: json['author_side'] as String? ?? 'SELLER',
    stars: _int(json['stars']),
    tags: <String>[
      for (final tag in json['tags'] as List<dynamic>? ?? const <dynamic>[])
        tag as String,
    ],
    revealed: json['revealed'] as bool? ?? false,
    text: json['text'] as String?,
    textMasked: json['text_masked'] as bool? ?? false,
    submittedAt: _at(json['submitted_at']),
    deal: _deal(json['deal']),
    counterpart: _counterpart(json['counterpart']),
  );

  final String id;
  final String authorSide;
  final int stars;
  final List<String> tags;
  final bool revealed;
  final String? text;
  final bool textMasked;
  final DateTime? submittedAt;
  final String deal;
  final String counterpart;
}

@immutable
class PendingReview {
  const PendingReview({
    required this.contractId,
    required this.deal,
    required this.counterpart,
    this.closesAt,
  });

  factory PendingReview.fromJson(Map<String, dynamic> json) => PendingReview(
    contractId: json['contract_id'] as String,
    deal: _deal(json['deal']),
    counterpart: _counterpart(json['counterpart']),
    closesAt: _at(json['closes_at']),
  );

  final String contractId;
  final String deal;
  final String counterpart;
  final DateTime? closesAt;
}

@immutable
class PendingReviews {
  const PendingReviews({required this.enabled, required this.items});

  final bool enabled;
  final List<PendingReview> items;
}

/// `/market/trust` for either kind. Creator fields are empty for a seller and
/// the other way round.
@immutable
class Trust {
  const Trust({
    required this.kind,
    required this.reviews,
    required this.computed,
    required this.reviewsEnabled,
    this.rating,
    this.level = 1,
    this.levelName = 'NEW',
    this.delivered = 0,
    this.failed = 0,
    this.upheld = 0,
    this.nextLevel,
    this.nextLevelName,
    this.nextMinDelivered,
    this.deliveredToGo = 0,
    this.history = const <(int, int)>[],
    this.leaderboardOptIn = false,
    this.badges = const <String>[],
    this.badgeProgress = const <String, Map<String, dynamic>>{},
    this.deliveredRateBand,
  });

  factory Trust.fromJson(Map<String, dynamic> json) {
    final progress = json['progress'] as Map<String, dynamic>? ?? const {};
    final next = progress['next'] as Map<String, dynamic>?;
    final creator = json['kind'] == 'CREATOR';
    return Trust(
      kind: json['kind'] as String? ?? 'SELLER',
      rating: json['rating'] as String?,
      reviews: _int(json['reviews']),
      computed: json['computed'] as bool? ?? false,
      reviewsEnabled: json['reviews_enabled'] as bool? ?? false,
      level: creator ? _int(json['level']) : 1,
      levelName: json['level_name'] as String? ?? 'NEW',
      delivered: creator ? _int(progress['delivered']) : 0,
      failed: creator ? _int(progress['failed']) : 0,
      upheld: creator ? _int(progress['upheld_disputes']) : 0,
      nextLevel: (next?['level'] as num?)?.toInt(),
      nextLevelName: next?['name'] as String?,
      nextMinDelivered: (next?['min_delivered'] as num?)?.toInt(),
      deliveredToGo: _int(next?['delivered_to_go']),
      history: <(int, int)>[
        for (final row
            in json['history'] as List<dynamic>? ?? const <dynamic>[])
          (_int((row as Map<String, dynamic>)['from']), _int(row['to'])),
      ],
      leaderboardOptIn: json['leaderboard_opt_in'] as bool? ?? false,
      badges: <String>[
        for (final badge
            in json['badges'] as List<dynamic>? ?? const <dynamic>[])
          badge as String,
      ],
      badgeProgress: creator
          ? const <String, Map<String, dynamic>>{}
          : <String, Map<String, dynamic>>{
              for (final entry in progress.entries)
                if (entry.value is Map<String, dynamic>)
                  entry.key: entry.value as Map<String, dynamic>,
            },
      deliveredRateBand: json['delivered_rate_band'] as String?,
    );
  }

  final String kind;
  final String? rating;
  final int reviews;
  final bool computed;
  final bool reviewsEnabled;
  final int level;
  final String levelName;
  final int delivered;
  final int failed;
  final int upheld;
  final int? nextLevel;
  final String? nextLevelName;
  final int? nextMinDelivered;
  final int deliveredToGo;
  final List<(int, int)> history;
  final bool leaderboardOptIn;
  final List<String> badges;
  final Map<String, Map<String, dynamic>> badgeProgress;
  final String? deliveredRateBand;
}

@immutable
class LeaderboardEntry {
  const LeaderboardEntry({
    required this.rank,
    required this.handle,
    required this.displayName,
    required this.level,
    this.ordersBand,
  });

  factory LeaderboardEntry.fromJson(Map<String, dynamic> json) =>
      LeaderboardEntry(
        rank: _int(json['rank']),
        handle: json['handle'] as String? ?? '',
        displayName: json['display_name'] as String? ?? '',
        level: _int(json['level']),
        ordersBand: json['orders_band'] as String?,
      );

  final int rank;
  final String handle;
  final String displayName;
  final int level;
  final String? ordersBand;
}

@immutable
class Leaderboard {
  const Leaderboard({
    required this.month,
    required this.entries,
    required this.optedIn,
    this.myRank,
    this.of,
  });

  factory Leaderboard.fromJson(Map<String, dynamic> json) {
    final me = json['me'] as Map<String, dynamic>?;
    return Leaderboard(
      month: json['month'] as String? ?? '',
      entries: <LeaderboardEntry>[
        for (final row in _items(<String, dynamic>{'items': json['entries']}))
          LeaderboardEntry.fromJson(row),
      ],
      optedIn: json['opted_in'] as bool? ?? false,
      myRank: (me?['rank'] as num?)?.toInt(),
      of: (me?['of'] as num?)?.toInt(),
    );
  }

  final String month;
  final List<LeaderboardEntry> entries;
  final bool optedIn;
  final int? myRank;
  final int? of;
}

class TrustRepository {
  const TrustRepository(this._api);

  final ApiClient _api;

  Future<Trust> trust() async =>
      Trust.fromJson(await _api.get('/market/trust'));

  Future<PendingReviews> pending() async {
    final json = await _api.get('/market/reviews/pending');
    return PendingReviews(
      enabled: json['enabled'] as bool? ?? false,
      items: <PendingReview>[
        for (final row in _items(json)) PendingReview.fromJson(row),
      ],
    );
  }

  Future<List<TrustReview>> reviews(String scope) async => <TrustReview>[
    for (final row in _items(
      await _api.get(
        '/market/reviews',
        query: <String, dynamic>{'scope': scope},
      ),
    ))
      TrustReview.fromJson(row),
  ];

  Future<void> write({
    required String contractId,
    required int stars,
    required List<String> tags,
    String? text,
  }) async {
    await _api.post(
      '/market/reviews',
      body: <String, dynamic>{
        'contract_id': contractId,
        'stars': stars,
        'tags': tags,
        'text': (text ?? '').trim().isEmpty ? null : text!.trim(),
      },
    );
  }

  Future<Leaderboard> leaderboard() async =>
      Leaderboard.fromJson(await _api.get('/market/leaderboard'));

  /// WP-M6.3: the creator's invite link, boost and referred creators.
  Future<Referrals> referrals() async =>
      Referrals.fromJson(await _api.get('/market/creator/referrals'));

  Future<void> setLeaderboardOptIn({required bool optIn}) async {
    await _api.patch(
      '/market/creator/profile',
      body: <String, dynamic>{'leaderboard_opt_in': optIn},
    );
  }
}

final trustRepositoryProvider = Provider<TrustRepository>((ref) {
  return TrustRepository(ref.watch(apiClientProvider));
});

final trustProvider = FutureProvider.autoDispose<Trust>((ref) {
  return ref.watch(trustRepositoryProvider).trust();
});

final pendingReviewsProvider = FutureProvider.autoDispose<PendingReviews>((
  ref,
) {
  return ref.watch(trustRepositoryProvider).pending();
});

final reviewsProvider = FutureProvider.autoDispose
    .family<List<TrustReview>, String>((ref, scope) {
      return ref.watch(trustRepositoryProvider).reviews(scope);
    });

final leaderboardProvider = FutureProvider.autoDispose<Leaderboard>((ref) {
  return ref.watch(trustRepositoryProvider).leaderboard();
});

/// WP-M6.3: one creator who joined from the referrer's link.
@immutable
class ReferredCreator {
  const ReferredCreator({required this.id, required this.state, this.handle});

  factory ReferredCreator.fromJson(Map<String, dynamic> json) =>
      ReferredCreator(
        id: json['id'] as String? ?? '',
        state: json['state'] as String? ?? 'PENDING',
        handle: json['handle'] as String?,
      );

  final String id;

  /// PENDING / QUALIFIED / REWARDED / VOID.
  final String state;

  /// Shown once that creator finished onboarding (handles are public).
  final String? handle;
}

/// `GET /v1/market/creator/referrals`: the invite link and its boost.
@immutable
class Referrals {
  const Referrals({
    required this.items,
    required this.boostDays,
    this.code,
    this.boostUntil,
  });

  factory Referrals.fromJson(Map<String, dynamic> json) => Referrals(
    code: json['code'] as String?,
    boostUntil: DateTime.tryParse(json['boost_until'] as String? ?? ''),
    boostDays: (json['boost_days'] as num?)?.toInt() ?? 30,
    items: <ReferredCreator>[
      for (final row in _items(json)) ReferredCreator.fromJson(row),
    ],
  );

  final String? code;
  final DateTime? boostUntil;
  final int boostDays;
  final List<ReferredCreator> items;

  /// The link a creator shares (decision M12: the public network host).
  String? get url => code == null ? null : 'https://ecomsbd.com/earn?ref=$code';

  bool boostActive([DateTime? now]) =>
      boostUntil != null && boostUntil!.isAfter(now ?? DateTime.now());
}

final referralsProvider = FutureProvider.autoDispose<Referrals>((ref) {
  return ref.watch(trustRepositoryProvider).referrals();
});
