import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';

/// V6 seller Explore and shortlists (spec §3.2, WP-H1.4). Mirrors
/// `/v1/creators/explore`, `/v1/creators/compare` and `/v1/shortlists`.
@immutable
class ChannelStat {
  const ChannelStat({
    required this.platform,
    required this.source,
    this.followers,
    this.medianViews,
  });

  factory ChannelStat.fromJson(Map<String, dynamic> json) => ChannelStat(
    platform: json['platform'] as String,
    source: json['source'] as String? ?? 'L0',
    followers: json['followers'] as int?,
    medianViews: json['median_views'] as int?,
  );

  final String platform;

  /// `L1`/`L2` = read from the platform's API; anything else is not verified.
  final String source;
  final int? followers;
  final int? medianViews;

  bool get verified => source == 'L1' || source == 'L2';
}

@immutable
class ExploreCreator {
  const ExploreCreator({
    required this.handle,
    required this.displayName,
    required this.stats,
    required this.reasons,
    required this.availability,
    this.rateFromPaisa,
    this.rating,
    this.ratingAvg,
    this.reviews = 0,
    this.badges = const <String>[],
  });

  factory ExploreCreator.fromJson(Map<String, dynamic> json) => ExploreCreator(
    handle: json['handle'] as String,
    displayName: json['display_name'] as String,
    stats: <ChannelStat>[
      for (final s in json['stats'] as List<dynamic>? ?? const <dynamic>[])
        ChannelStat.fromJson(s as Map<String, dynamic>),
    ],
    reasons: <String>[
      for (final r in json['reasons'] as List<dynamic>? ?? const <dynamic>[])
        r as String,
    ],
    availability:
        (json['availability'] as Map<String, dynamic>?)?['status'] as String? ??
        'OPEN',
    rateFromPaisa: json['rate_from_paisa'] as int?,
    rating: json['rating'] as String?,
    ratingAvg: json['rating_avg'] as String?,
    reviews: (json['reviews'] as num?)?.toInt() ?? 0,
    badges: <String>[
      for (final b in json['badges'] as List<dynamic>? ?? const <dynamic>[])
        b as String,
    ],
  );

  final String handle;
  final String displayName;
  final List<ChannelStat> stats;
  final List<String> reasons;
  final String availability;
  final int? rateFromPaisa;
  final String? rating;

  /// The plain average and its count: what the card shows.
  final String? ratingAvg;
  final int reviews;

  /// H4: earned badges (`creator_profiles/growth.py`).
  final List<String> badges;

  /// Proven channels first, then the most typical views: never the biggest claim.
  ChannelStat? get lead {
    if (stats.isEmpty) return null;
    final sorted = <ChannelStat>[...stats]
      ..sort((a, b) {
        final proven = (b.verified ? 1 : 0) - (a.verified ? 1 : 0);
        if (proven != 0) return proven;
        final views = (b.medianViews ?? -1).compareTo(a.medianViews ?? -1);
        return views != 0
            ? views
            : (b.followers ?? 0).compareTo(a.followers ?? 0);
      });
    return sorted.first;
  }
}

@immutable
class ExploreFilter {
  const ExploreFilter({
    this.q = '',
    this.platform,
    this.verified = false,
    this.available = false,
    this.sort = 'recommended',
  });

  final String q;
  final String? platform;
  final bool verified;
  final bool available;
  final String sort;

  Map<String, dynamic> get query => <String, dynamic>{
    if (q.trim().isNotEmpty) 'q': q.trim(),
    if (platform != null) 'platform': platform,
    if (verified) 'verified': true,
    if (available) 'available': true,
    'sort': sort,
    'limit': 48,
  };

  ExploreFilter copyWith({
    String? q,
    String? Function()? platform,
    bool? verified,
    bool? available,
    String? sort,
  }) => ExploreFilter(
    q: q ?? this.q,
    platform: platform == null ? this.platform : platform(),
    verified: verified ?? this.verified,
    available: available ?? this.available,
    sort: sort ?? this.sort,
  );

  @override
  bool operator ==(Object other) =>
      other is ExploreFilter && mapEquals(other.query, query);

  @override
  int get hashCode =>
      Object.hash(q.trim(), platform, verified, available, sort);
}

const exploreSorts = <String>[
  'recommended',
  'best_value',
  'most_views',
  'top_rated',
  'new',
];
const exploreReasons = <String>[
  'NICHE_MATCH',
  'VERIFIED_CHANNEL',
  'TOP_RATED',
  'OPEN_FOR_WORK',
];

/// The most creators one comparison holds (spec §3.2).
const maxCompare = 4;

@immutable
class Shortlist {
  const Shortlist({
    required this.id,
    required this.name,
    required this.handles,
  });

  factory Shortlist.fromJson(Map<String, dynamic> json) => Shortlist(
    id: json['id'] as String,
    name: json['name'] as String,
    handles: <String>{
      for (final i in json['items'] as List<dynamic>? ?? const <dynamic>[])
        if ((i as Map<String, dynamic>)['creator'] != null)
          (i['creator'] as Map<String, dynamic>)['handle'] as String,
    },
  );

  final String id;
  final String name;
  final Set<String> handles;
}

class ExploreRepository {
  const ExploreRepository(this._api);

  final ApiClient _api;

  List<ExploreCreator> _cards(Map<String, dynamic> json) => <ExploreCreator>[
    for (final item in json['items'] as List<dynamic>? ?? const <dynamic>[])
      ExploreCreator.fromJson(item as Map<String, dynamic>),
  ];

  Future<List<ExploreCreator>> explore(ExploreFilter filter) async =>
      _cards(await _api.get('/creators/explore', query: filter.query));

  Future<List<ExploreCreator>> compare(List<String> handles) async => _cards(
    await _api.get(
      '/creators/compare',
      query: <String, dynamic>{'ids': handles.join(',')},
    ),
  );

  Future<List<Shortlist>> shortlists() async {
    final json = await _api.get('/shortlists');
    return <Shortlist>[
      for (final item in json['items'] as List<dynamic>? ?? const <dynamic>[])
        Shortlist.fromJson(item as Map<String, dynamic>),
    ];
  }

  Future<Shortlist> createShortlist(String name) async => Shortlist.fromJson(
    await _api.post('/shortlists', body: <String, dynamic>{'name': name}),
  );

  Future<void> save(String shortlistId, String handle) => _api.post(
    '/shortlists/$shortlistId/items',
    body: <String, dynamic>{'handle': handle},
  );
}

final exploreRepositoryProvider = Provider<ExploreRepository>((ref) {
  return ExploreRepository(ref.watch(apiClientProvider));
});

final exploreProvider = FutureProvider.autoDispose
    .family<List<ExploreCreator>, ExploreFilter>((ref, filter) {
      return ref.watch(exploreRepositoryProvider).explore(filter);
    });

final shortlistsProvider = FutureProvider.autoDispose<List<Shortlist>>((ref) {
  return ref.watch(exploreRepositoryProvider).shortlists();
});

/// V6 is on for the workspace and the signed-in role may run hires.
final hireAvailableProvider = Provider.autoDispose<bool>((ref) {
  final profile = ref.watch(authControllerProvider).profile;
  return profile != null &&
      profile.hireAvailable &&
      profile.permissions.contains('hire.manage');
});
