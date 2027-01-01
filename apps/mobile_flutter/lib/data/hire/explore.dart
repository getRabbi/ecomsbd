import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';

/// V6 (spec §3.2, WP-H1.4): a creator's channel numbers and the shop's shortlists
/// (`/v1/shortlists`). The search and the comparison are Marketplace V2's
/// (`market_v2_api.dart`).
@immutable
class ChannelStat {
  const ChannelStat({
    required this.platform,
    required this.source,
    this.followers,
    this.medianViews,
    this.engagementBps,
    this.url,
    this.readAt,
  });

  factory ChannelStat.fromJson(Map<String, dynamic> json) => ChannelStat(
    platform: json['platform'] as String,
    source: json['source'] as String? ?? 'L0',
    followers: json['followers'] as int?,
    medianViews: json['median_views'] as int?,
    engagementBps: (json['engagement_bps'] as num?)?.toInt(),
    url: json['url'] as String?,
    readAt: json['read_at'] as String?,
  );

  final String platform;

  /// `L1`/`L2` = read from the platform's API; anything else is not verified.
  final String source;
  final int? followers;
  final int? medianViews;
  final int? engagementBps;
  final String? url;

  /// When ecomsbd read the numbers itself.
  final String? readAt;

  bool get verified => source == 'L1' || source == 'L2';
}

const exploreReasons = <String>[
  'NICHE_MATCH',
  'VERIFIED_CHANNEL',
  'TOP_RATED',
  'OPEN_FOR_WORK',
];

@immutable
class Shortlist {
  const Shortlist({
    required this.id,
    required this.name,
    required this.handles,
    this.items = const <Map<String, dynamic>>[],
  });

  factory Shortlist.fromJson(Map<String, dynamic> json) => Shortlist(
    id: json['id'] as String,
    name: json['name'] as String,
    handles: <String>{
      for (final i in json['items'] as List<dynamic>? ?? const <dynamic>[])
        if ((i as Map<String, dynamic>)['creator'] != null)
          (i['creator'] as Map<String, dynamic>)['handle'] as String,
    },
    items: <Map<String, dynamic>>[
      for (final i in json['items'] as List<dynamic>? ?? const <dynamic>[])
        i as Map<String, dynamic>,
    ],
  );

  final String id;
  final String name;
  final Set<String> handles;

  /// The row of a creator in this list, with the shop's note; `null`: not in it.
  Map<String, dynamic>? itemOf(String handle) => items
      .where(
        (i) => (i['creator'] as Map<String, dynamic>?)?['handle'] == handle,
      )
      .firstOrNull;

  /// Each `{id, creator}`; no creator: they left ecomsbd Network.
  final List<Map<String, dynamic>> items;
}

/// `GET /shortlists`: the shop's own lists, and who it saved from the matches (an older
/// API sends only the lists).
@immutable
class SavedCreators {
  const SavedCreators({
    this.lists = const <Shortlist>[],
    this.saved = const <Map<String, dynamic>>[],
  });

  final List<Shortlist> lists;
  final List<Map<String, dynamic>> saved;
}

class ExploreRepository {
  const ExploreRepository(this._api);

  final ApiClient _api;

  Future<SavedCreators> saved() async {
    final json = await _api.get('/shortlists');
    return SavedCreators(
      lists: <Shortlist>[
        for (final item in json['items'] as List<dynamic>? ?? const <dynamic>[])
          Shortlist.fromJson(item as Map<String, dynamic>),
      ],
      saved: <Map<String, dynamic>>[
        for (final row in json['saved'] as List<dynamic>? ?? const <dynamic>[])
          row as Map<String, dynamic>,
      ],
    );
  }

  Future<List<Shortlist>> shortlists() async => (await saved()).lists;

  Future<Shortlist> createShortlist(String name) async => Shortlist.fromJson(
    await _api.post('/shortlists', body: <String, dynamic>{'name': name}),
  );
}

final exploreRepositoryProvider = Provider<ExploreRepository>((ref) {
  return ExploreRepository(ref.watch(apiClientProvider));
});

final savedCreatorsProvider = FutureProvider.autoDispose<SavedCreators>((ref) {
  return ref.watch(exploreRepositoryProvider).saved();
});

/// Read again with `ref.invalidate(savedCreatorsProvider)`.
final shortlistsProvider = FutureProvider.autoDispose<List<Shortlist>>((
  ref,
) async {
  return (await ref.watch(savedCreatorsProvider.future)).lists;
});
