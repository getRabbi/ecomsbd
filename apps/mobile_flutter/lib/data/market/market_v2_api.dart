import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import '../../core/api/api_error.dart';
import '../hire/explore.dart';
import 'analytics.dart';
import 'market_v2.dart';

/// Marketplace V2: every read and action of the five screens (`/v1`). A block whose route
/// an older API does not know is left out by its screen, never shown as an error.
class MarketV2Repository {
  const MarketV2Repository(this._api);

  final ApiClient _api;

  // ---------------------------------------------------------------- Today ---

  Future<TodayAnswer> today() async =>
      TodayAnswer(await _api.get('/market/today'));

  /// The new card; HELD: it waits for a check first.
  Future<TodayCard> postToday({
    required Uint8List photo,
    required String kind,
    required String line,
    String? text,
    String? packageId,
    String? listingId,
  }) async => TodayCard.fromJson(
    await _api.postForm(
      '/market/today',
      fields: <String, dynamic>{
        'image': MultipartFile.fromBytes(photo, filename: 'today.jpg'),
        'kind': kind,
        'line': line,
        'text': ?text,
        'package_id': ?packageId,
        'listing_id': ?listingId,
      },
    ),
  );

  Future<void> endToday(String id) async {
    await _api.post('/market/today/$id/end');
  }

  Future<void> reportToday(String id, String reason) async {
    await _api.post(
      '/market/today/$id/report',
      body: <String, dynamic>{'reason': reason},
    );
  }

  // ------------------------------------------------------------- creators ---

  Future<ExplorePage> explore(CreatorSearch search) async =>
      ExplorePage(await _api.get('/creators/explore', query: search.query));

  Future<List<BudgetRow>> budget(int amountPaisa) async => <BudgetRow>[
    for (final row in jsonRows(
      (await _api.get(
        '/creators/budget',
        query: <String, dynamic>{'amount_paisa': amountPaisa},
      ))['items'],
    ))
      BudgetRow(row),
  ];

  Future<PriceRange> priceRange(PriceRangeKey key) async => PriceRange.fromJson(
    await _api.get(
      '/creators/price-range',
      query: <String, dynamic>{
        'format': key.format,
        'platform': ?key.platform,
        'handle': ?key.handle,
        'niche': ?key.niche,
      },
    ),
  );

  Future<List<CompareCard>> compare(List<String> handles) async =>
      <CompareCard>[
        for (final row in jsonRows(
          (await _api.get(
            '/creators/compare',
            query: <String, dynamic>{'ids': handles.join(',')},
          ))['items'],
        ))
          CompareCard(row),
      ];

  Future<List<CreatorModel>> similar(String handle) async => <CreatorModel>[
    for (final row in jsonRows(
      (await _api.get(
        '/creators/${Uri.encodeComponent(handle)}/similar',
      ))['items'],
    ))
      CreatorModel.fromExplore(row),
  ];

  /// The shop that reports a creator's intro video no longer sees it.
  Future<void> reportIntro(String handle, String reason) async {
    await _api.post(
      '/network/creators/${Uri.encodeComponent(handle)}/intro/report',
      body: <String, dynamic>{'reason': reason},
    );
  }

  Future<Json> creatorPage(String handle) =>
      _api.get('/network/creators/${Uri.encodeComponent(handle)}');

  // --------------------------------------------------------------- prices ---

  Future<FeeQuote> dealQuote(int amountPaisa) async => FeeQuote.deal(
    await _api.get(
      '/promotions/quote',
      query: <String, dynamic>{'type': 'HIRE', 'amount': amountPaisa},
    ),
  );

  Future<FeeQuote> hireQuote(
    String handle,
    String packageId, {
    required bool rush,
  }) async => FeeQuote.hire(
    await _api.post(
      '/hires/quote',
      body: <String, dynamic>{
        'creator_handle': handle,
        'package_id': packageId,
        'rush': rush,
      },
    ),
  );

  // ---------------------------------------------------------- saves, invites ---

  /// Every shortlist, as they are now.
  Future<List<Shortlist>> shortlists() => ExploreRepository(_api).shortlists();

  /// Puts a creator back in the list they were taken out of, with the shop's note.
  Future<void> addToList(String listId, String handle, {String? note}) async {
    await _api.post(
      '/shortlists/$listId/items',
      body: <String, dynamic>{'handle': handle, 'note': ?note},
    );
  }

  /// Saves outside the matching: into the first of [lists], or a new one named [listName].
  Future<void> saveToShortlist(
    String handle, {
    required List<Shortlist> lists,
    required String listName,
  }) async {
    if (lists.isEmpty) {
      // A first save makes the list and the item in one request.
      await _api.post(
        '/shortlists',
        body: <String, dynamic>{'name': listName, 'handle': handle},
      );
    } else {
      await _api.post(
        '/shortlists/${lists.first.id}/items',
        body: <String, dynamic>{'handle': handle},
      );
    }
  }

  Future<void> deleteList(String listId) async {
    await _api.delete('/shortlists/$listId');
  }

  Future<void> removeFromList(String listId, String itemId) async {
    await _api.delete('/shortlists/$listId/items/$itemId');
  }

  /// The shop's listings a creator can be invited to, or show in a Today card.
  Future<List<Json>> liveListings() async => jsonRows(
    (await _api.get(
      '/market/listings',
      query: <String, dynamic>{'status': 'ACTIVE'},
    ))['items'],
  );

  Future<List<Json>> listings() async =>
      jsonRows((await _api.get('/market/listings'))['items']);

  Future<void> invite(String listingId, String handle) async {
    await _api.post(
      '/market/invites',
      body: <String, dynamic>{'listing_id': listingId, 'handle': handle},
    );
  }

  /// The creator's own packages, for a Today card.
  Future<List<RatePackage>> myPackages() async => <RatePackage>[
    for (final row in jsonRows((await _api.get('/rate-card'))['packages']))
      RatePackage(row),
  ];

  // ----------------------------------------------------------------- shops ---

  Future<ShopPage> shop(String id) async =>
      ShopPage(await _api.get('/network/brands/$id'));

  /// The shop's own page, as creators see it.
  Future<ShopPage> myShop() async =>
      ShopPage(await _api.get('/network/my-shop'));

  Future<Json> profileViews() => _api.get('/network/profile-views');

  // ----------------------------------------------------------------- Homes ---

  Future<Json> sellerCounts() => _api.get('/market/seller/counts');

  Future<Json> sellerOverview() => _api.get(
    '/market/seller/overview',
    query: const <String, dynamic>{'days': 7},
  );

  Future<Json> moneySummary() => _api.get('/market/money/summary');

  Future<Json> creatorCounts() => _api.get('/market/creator/counts');

  Future<Json> creatorFeed() => _api.get(
    '/discovery/feed',
    query: <String, dynamic>{
      'surface': 'home',
      'platform': defaultTargetPlatform == TargetPlatform.iOS
          ? 'ios'
          : 'android',
    },
  );

  Future<void> setProfilePhoto(Uint8List photo) async {
    await _api.postForm(
      '/market/creator/profile/photo',
      fields: <String, dynamic>{
        'image': MultipartFile.fromBytes(photo, filename: 'photo.jpg'),
      },
    );
  }
}

// ------------------------------------------------------------- the search ---

/// What the Creators page looks for: the filters, the order and the page.
@immutable
class CreatorSearch {
  const CreatorSearch({
    this.q = '',
    this.platform,
    this.niche,
    this.verified = false,
    this.available = false,
    this.sort = 'recommended',
    this.priceFormat,
    this.minFollowers,
    this.minViews,
    this.maxPriceTaka,
    this.format,
    this.offset = 0,
    this.limit = 24,
  });

  final String q;
  final String? platform;
  final String? niche;
  final bool verified;
  final bool available;
  final String sort;

  /// The format "Lowest price" is about.
  final String? priceFormat;

  /// Only where the plan has the exact filters (`advanced_filters`).
  final int? minFollowers;
  final int? minViews;
  final int? maxPriceTaka;
  final String? format;
  final int offset;
  final int limit;

  bool get narrowed =>
      q.trim().isNotEmpty ||
      platform != null ||
      verified ||
      available ||
      minFollowers != null ||
      minViews != null ||
      maxPriceTaka != null ||
      format != null;

  /// Nothing picked: the matching decides, or the plain search.
  bool get plain => !narrowed && niche == null && sort == 'recommended';

  Map<String, dynamic> get query => <String, dynamic>{
    if (q.trim().isNotEmpty) 'q': q.trim(),
    'platform': ?platform,
    'niche': ?niche,
    if (verified) 'verified': true,
    if (available) 'available': true,
    'sort': sort,
    if (sort == 'lowest_price') 'price_format': ?priceFormat,
    'min_followers': ?minFollowers,
    'min_median_views': ?minViews,
    if (maxPriceTaka != null) 'max_price_paisa': maxPriceTaka! * 100,
    'format': ?format,
    'limit': limit,
    if (offset > 0) 'offset': offset,
  };

  CreatorSearch copyWith({
    String? Function()? niche,
    String? sort,
    int? offset,
    String? Function()? priceFormat,
  }) => CreatorSearch(
    q: q,
    platform: platform,
    niche: niche == null ? this.niche : niche(),
    verified: verified,
    available: available,
    sort: sort ?? this.sort,
    priceFormat: priceFormat == null ? this.priceFormat : priceFormat(),
    minFollowers: minFollowers,
    minViews: minViews,
    maxPriceTaka: maxPriceTaka,
    format: format,
    offset: offset ?? this.offset,
    limit: limit,
  );

  @override
  bool operator ==(Object other) =>
      other is CreatorSearch && mapEquals(other.query, query);

  @override
  int get hashCode => Object.hash(q.trim(), platform, niche, sort, offset);
}

typedef ExploreRow = ({CreatorModel creator, String? reason});

@immutable
class ExplorePage {
  const ExplorePage(this.json);

  final Json json;

  int get total => (json['total'] as num?)?.toInt() ?? items.length;
  int? get nextOffset => (json['next_offset'] as num?)?.toInt();
  String get requestId => json['request_id'] as String? ?? '';
  bool get advancedFilters => json['advanced_filters'] == true;

  /// The lowest price of each format over all creators; `null` from an older API.
  Map<String, int>? get formatPrices => json['format_prices'] is Json
      ? <String, int>{
          for (final entry in jsonMap(json['format_prices']).entries)
            if (entry.value is num) entry.key: (entry.value as num).toInt(),
        }
      : null;

  List<ExploreRow> get items => <ExploreRow>[
    for (final row in jsonRows(json['items']))
      (
        creator: CreatorModel.fromExplore(row),
        reason: jsonStrings(
          row['reasons'],
        ).where(exploreReasons.contains).firstOrNull,
      ),
  ];
}

/// One row of "What can your budget get?": the price is the API's, fee included.
@immutable
class BudgetRow {
  const BudgetRow(this.json);

  final Json json;

  CreatorModel get creator =>
      CreatorModel.fromExplore(jsonMap(json['creator']));
  RatePackage get package => RatePackage(jsonMap(json['package']));
  int? get views => (json['median_views'] as num?)?.toInt();
  int get totalPaisa =>
      (jsonMap(json['quote'])['seller_total_paisa'] as num?)?.toInt() ?? 0;
}

typedef PriceRangeKey = ({
  String format,
  String? platform,
  String? handle,
  String? niche,
});

// -------------------------------------------------------------- providers ---

final marketV2RepositoryProvider = Provider<MarketV2Repository>(
  (ref) => MarketV2Repository(ref.watch(apiClientProvider)),
);

/// The one read a Home adds before its first scroll (D13).
final todayProvider = FutureProvider.autoDispose<TodayAnswer>(
  (ref) => ref.watch(marketV2RepositoryProvider).today(),
);

final creatorSearchProvider = FutureProvider.autoDispose
    .family<ExplorePage, CreatorSearch>(
      (ref, search) => ref.watch(marketV2RepositoryProvider).explore(search),
    );

final priceRangeProvider = FutureProvider.autoDispose
    .family<PriceRange, PriceRangeKey>(
      (ref, key) => ref.watch(marketV2RepositoryProvider).priceRange(key),
    );

final budgetProvider = FutureProvider.autoDispose.family<List<BudgetRow>, int>(
  (ref, paisa) => ref.watch(marketV2RepositoryProvider).budget(paisa),
);

final creatorPageProvider = FutureProvider.autoDispose.family<Json, String>(
  (ref, handle) => ref.watch(marketV2RepositoryProvider).creatorPage(handle),
);

final similarCreatorsProvider = FutureProvider.autoDispose
    .family<List<CreatorModel>, String>(
      (ref, handle) => ref.watch(marketV2RepositoryProvider).similar(handle),
    );

final dealQuoteProvider = FutureProvider.autoDispose.family<FeeQuote, int>(
  (ref, paisa) => ref.watch(marketV2RepositoryProvider).dealQuote(paisa),
);

final hireQuoteProvider = FutureProvider.autoDispose
    .family<FeeQuote, ({String handle, String packageId, bool rush})>(
      (ref, key) => ref
          .watch(marketV2RepositoryProvider)
          .hireQuote(key.handle, key.packageId, rush: key.rush),
    );

final compareProvider = FutureProvider.autoDispose
    .family<List<CompareCard>, String>(
      (ref, handles) =>
          ref.watch(marketV2RepositoryProvider).compare(handles.split(',')),
    );

/// A shop's page as a creator reads it; no id: the shop's own.
final shopPageProvider = FutureProvider.autoDispose.family<ShopPage, String?>((
  ref,
  id,
) {
  final repository = ref.watch(marketV2RepositoryProvider);
  return id == null ? repository.myShop() : repository.shop(id);
});

/// The shop's matched feed as Home shows it.
final sellerHomeFeedProvider = FutureProvider.autoDispose<SellerFeedPage>(
  (ref) => ref.watch(analyticsRepositoryProvider).sellerFeed('home'),
);

final sellerCountsProvider = FutureProvider.autoDispose<Json>(
  (ref) => ref.watch(marketV2RepositoryProvider).sellerCounts(),
);

final sellerOverviewProvider = FutureProvider.autoDispose<Json>(
  (ref) => ref.watch(marketV2RepositoryProvider).sellerOverview(),
);

/// How many statements the shop has to pay; 0 where the role may not see them.
final statementsDueProvider = FutureProvider.autoDispose<int>((ref) async {
  try {
    final summary = await ref.watch(marketV2RepositoryProvider).moneySummary();
    final statements = jsonMap(summary['statements']);
    int count(String state) =>
        (jsonMap(statements[state])['count'] as num?)?.toInt() ?? 0;
    return count('OPEN') + count('OVERDUE');
  } on ApiError {
    return 0;
  }
});

final myListingsProvider = FutureProvider.autoDispose<List<Json>>(
  (ref) => ref.watch(marketV2RepositoryProvider).listings(),
);

final creatorCountsProvider = FutureProvider.autoDispose<Json>(
  (ref) => ref.watch(marketV2RepositoryProvider).creatorCounts(),
);

final creatorHomeFeedProvider = FutureProvider.autoDispose<Json>(
  (ref) => ref.watch(marketV2RepositoryProvider).creatorFeed(),
);

final profileViewsProvider = FutureProvider.autoDispose<Json>(
  (ref) => ref.watch(marketV2RepositoryProvider).profileViews(),
);
