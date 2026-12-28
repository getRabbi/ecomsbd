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
const replyMax = 300;

/// From this many reviews a rating is no longer "New" (`PUBLIC_MIN_REVIEWS`).
const settledReviews = 5;

/// `ReportReason` in `backend/app/reviews/models.py`.
const reportReasons = <String>['ABUSE', 'PRIVATE_INFO', 'FAKE', 'WRONG_DEAL'];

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
    this.moderation = 'VISIBLE',
    this.reply,
    this.replyMasked = false,
    this.canReply = false,
    this.canReport = false,
    this.reported = false,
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
    // Absent from an API older than this build.
    moderation: json['moderation'] as String? ?? 'VISIBLE',
    reply: (json['reply'] as Map<String, dynamic>?)?['text'] as String?,
    replyMasked:
        (json['reply'] as Map<String, dynamic>?)?['text_masked'] as bool? ??
        false,
    canReply: json['can_reply'] as bool? ?? false,
    canReport: json['can_report'] as bool? ?? false,
    reported: json['reported'] as bool? ?? false,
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

  /// VISIBLE, TEXT_HIDDEN or REMOVED (staff); [text] is null unless VISIBLE.
  final String moderation;
  final String? reply;
  final bool replyMasked;
  final bool canReply;
  final bool canReport;
  final bool reported;
}

@immutable
class PendingReview {
  const PendingReview({
    required this.id,
    required this.hire,
    required this.title,
    required this.counterpart,
    this.closesAt,
  });

  factory PendingReview.deal(Map<String, dynamic> json) => PendingReview(
    id: json['contract_id'] as String,
    hire: false,
    title: _deal(json['deal']),
    counterpart: _counterpart(json['counterpart']),
    closesAt: _at(json['closes_at']),
  );

  factory PendingReview.hire(Map<String, dynamic> json) => PendingReview(
    id: json['hire_id'] as String,
    hire: true,
    title: json['title'] as String? ?? '',
    counterpart: _counterpart(json['counterpart']),
    closesAt: _at(json['closes_at']),
  );

  /// The deal's contract, or the hire.
  final String id;
  final bool hire;
  final String title;
  final String counterpart;
  final DateTime? closesAt;
}

@immutable
class PendingReviews {
  const PendingReviews({required this.enabled, required this.items});

  /// Deals (`items`) and hires (`hire_items`, absent from an older API), the
  /// soonest to close first.
  factory PendingReviews.fromJson(Map<String, dynamic> json) => PendingReviews(
    enabled: json['enabled'] as bool? ?? false,
    items: <PendingReview>[
      for (final row in _items(json)) PendingReview.deal(row),
      for (final row in _items(<String, dynamic>{'items': json['hire_items']}))
        PendingReview.hire(row),
    ]..sort((a, b) => (a.closesAt ?? _never).compareTo(b.closesAt ?? _never)),
  );

  static final _never = DateTime.utc(9999);

  final bool enabled;
  final List<PendingReview> items;
}

/// One review as other people read it: no name, job, id or day.
@immutable
class ReaderReview {
  const ReaderReview({
    required this.stars,
    required this.tags,
    required this.month,
    required this.byShop,
    this.category,
    this.text,
    this.textHidden = false,
    this.reply,
  });

  factory ReaderReview.fromJson(Map<String, dynamic> json) {
    final author = json['author_kind'] as Map<String, dynamic>? ?? const {};
    return ReaderReview(
      stars: _int(json['stars']),
      tags: <String>[
        for (final tag in json['tags'] as List<dynamic>? ?? const <dynamic>[])
          tag as String,
      ],
      month: DateTime.parse('${json['month']}-15'),
      byShop: author['side'] == 'SELLER',
      category: author['category'] as String?,
      text: json['text'] as String?,
      textHidden: json['text_hidden'] as bool? ?? false,
      reply: json['reply'] as String?,
    );
  }

  final int stars;
  final List<String> tags;
  final DateTime month;
  final bool byShop;
  final String? category;
  final String? text;
  final bool textHidden;
  final String? reply;
}

/// Ten reviews about one creator or shop, and the numbers of all that count.
@immutable
class ReaderPage {
  const ReaderPage({
    required this.count,
    required this.bars,
    required this.topTags,
    required this.items,
    this.average,
    this.next,
    this.tagCounts = const <String, int>{},
  });

  factory ReaderPage.fromJson(Map<String, dynamic> json) {
    final summary = json['summary'] as Map<String, dynamic>? ?? const {};
    final bars = summary['bars'] as Map<String, dynamic>? ?? const {};
    return ReaderPage(
      average: summary['rating_avg'] as String?,
      count: _int(summary['count']),
      bars: <int, int>{
        for (var stars = 5; stars >= 1; stars -= 1) stars: _int(bars['$stars']),
      },
      topTags: <String>[
        for (final row in _items(<String, dynamic>{
          'items': summary['top_tags'],
        }))
          row['tag'] as String,
      ],
      items: <ReaderReview>[
        for (final row in _items(json)) ReaderReview.fromJson(row),
      ],
      next: json['next_cursor'] as String?,
      tagCounts: <String, int>{
        for (final row in _items(<String, dynamic>{
          'items': summary['top_tags'],
        }))
          row['tag'] as String: _int(row['count']),
      },
    );
  }

  /// How many reviews carry each of [topTags].
  final Map<String, int> tagCounts;

  final String? average;
  final int count;
  final Map<int, int> bars;
  final List<String> topTags;
  final List<ReaderReview> items;
  final String? next;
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
    this.place,
  });

  factory Trust.fromJson(Map<String, dynamic> json) {
    final progress = json['progress'] as Map<String, dynamic>? ?? const {};
    final next = progress['next'] as Map<String, dynamic>?;
    final creator = json['kind'] == 'CREATOR';
    final board = json['leaderboard'] as Map<String, dynamic>?;
    return Trust(
      kind: json['kind'] as String? ?? 'SELLER',
      // The plain average; an older API has only the other one.
      rating: (json['rating_avg'] ?? json['rating']) as String?,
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
      place: board == null
          ? null
          : (
              month: board['month'] as String? ?? '',
              rank: _int(board['rank']),
              of: _int(board['of']),
            ),
    );
  }

  /// The creator's own place on the month's list ("2026-12"), when they joined it.
  final ({String month, int rank, int of})? place;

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

  Future<PendingReviews> pending() async =>
      PendingReviews.fromJson(await _api.get('/market/reviews/pending'));

  /// How many reviews this workspace still has to write.
  Future<int> pendingCount() async =>
      _int((await _api.get('/market/reviews/count'))['pending']);

  /// What others wrote: `/network/creators/{handle}/reviews` or
  /// `/network/brands/{shop}/reviews`.
  Future<ReaderPage> about(String path, {String? cursor}) async =>
      ReaderPage.fromJson(
        await _api.get(
          path,
          query: <String, dynamic>{if (cursor != null) 'cursor': cursor},
        ),
      );

  /// Where a deal's two reviews stand; the same shape as a hire's `review`.
  Future<Map<String, dynamic>> dealReview(String contractId) =>
      _api.get('/market/contracts/$contractId/review');

  Future<void> reply(String reviewId, String text) async {
    await _api.post(
      '/market/reviews/$reviewId/reply',
      body: <String, dynamic>{'text': text.trim()},
    );
  }

  Future<void> report(String reviewId, String reason, String note) async {
    await _api.post(
      '/market/reviews/$reviewId/report',
      body: <String, dynamic>{
        'reason': reason,
        'note': note.trim().isEmpty ? null : note.trim(),
      },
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

final reviewCountProvider = FutureProvider.autoDispose<int>((ref) {
  return ref.watch(trustRepositoryProvider).pendingCount();
});

final dealReviewProvider = FutureProvider.autoDispose
    .family<Map<String, dynamic>, String>((ref, contractId) {
      return ref.watch(trustRepositoryProvider).dealReview(contractId);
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
