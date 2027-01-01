/// Listings (L-4): the phone's "Post a listing" draft, its API payloads, the
/// seller's listing page data (B4/B5), and what a creator earns per order.
///
/// Same numbers as the web's `lib/listings.ts`: the creator's rate applies to
/// the price after the buyer discount; every estimate is labelled on screen.
library;

import 'dart:convert';

import 'package:dio/dio.dart' show MultipartFile;
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import 'commission.dart';

const listingPlatforms = <String>[
  'FACEBOOK',
  'INSTAGRAM',
  'TIKTOK',
  'YOUTUBE',
  'WHATSAPP',
];

/// The seller's answers so far.
class ListingDraft {
  ListingDraft();

  /// A listing that exists, for editing it. What the phone has no field for (steps, a cap,
  /// a bonus, a minimum level, an end date) is kept and goes back as it came (QA-03).
  factory ListingDraft.of(Map<String, dynamic> listing) {
    final rule = _map(listing['auto_approve']);
    final brief = _map(listing['brief']);
    final points = _words(brief['points']);
    final d = ListingDraft()
      ..listingId = listing['id'] as String?
      ..productId = listing['product_id'] as String?
      ..productName = listing['title_en'] as String? ?? ''
      ..productPricePaisa =
          (listing['display_price_paisa'] as num?)?.toInt() ?? 0
      ..join = listing['deal_mode'] == 'APPROVAL' ? 'APPROVAL' : 'OPEN'
      ..niches = _words(rule['niches'])
      ..platforms = _words(rule['platforms'])
      ..minFollowers = (rule['min_followers'] as num?)?.toInt() ?? 0
      ..minLevel = (rule['min_level'] as num?)?.toInt() ?? 1
      ..maxCreators = (listing['max_creators'] as num?)?.toInt() ?? 0
      ..destination = listing['destination'] as String? ?? 'FORM'
      ..destinationUrl = listing['destination_url'] as String? ?? ''
      ..points = <String>[
        for (var i = 0; i < 3; i++) i < points.length ? points[i] : '',
      ]
      ..doText = brief['do'] as String? ?? ''
      ..dontText = brief['dont'] as String? ?? ''
      ..hashtags = _words(brief['hashtags']).join(' ')
      ..useTerms(_map(listing['terms']));
    return d
      ..baseTerms = listing['terms'] is Map<String, dynamic>
          ? _map(listing['terms'])
          : null
      .._wasPatch = listingPatch(d)
      .._wasTerms = termsPayload(d);
  }

  /// The terms of the shop's own defaults, or of a saved listing.
  void useTerms(Map<String, dynamic> terms) {
    if (terms['basis'] == null) return;
    basis = terms['basis'] == 'FIXED' ? 'FIXED' : 'PERCENT';
    if (terms['rate_bps'] case final num bps when bps > 0) {
      ratePct = _whole(bps / 100);
    }
    if (terms['fixed_paisa_per_unit'] case final num paisa when paisa > 0) {
      fixedTaka = paisa ~/ 100;
    }
    discountPct = _whole(((terms['customer_discount_bps'] as num?) ?? 0) / 100);
    samples = terms['samples_allowed'] == true;
  }

  String? listingId;

  /// The terms as they are saved now; `null` for a new listing.
  Map<String, dynamic>? baseTerms;
  Map<String, dynamic>? _wasPatch;
  Map<String, dynamic>? _wasTerms;
  int minLevel = 1;

  /// What of the page after the product has to be sent: all of a new listing, only what
  /// was edited of a saved one.
  Map<String, dynamic> get patch {
    final all = listingPatch(this);
    final was = _wasPatch;
    return was == null ? all : _edited(all, was);
  }

  /// The whole terms to send, or `null` when none of them was edited.
  Map<String, dynamic>? get terms {
    final now = termsPayload(this);
    final base = baseTerms;
    final was = _wasTerms;
    if (base == null || was == null) return now;
    final edited = _edited(now, was);
    if (edited.isEmpty && now.length == was.length) return null;
    final paid = <String>[
      'basis',
      'rate_bps',
      'fixed_paisa_per_unit',
    ].any((key) => jsonEncode(now[key]) != jsonEncode(was[key]));
    return <String, dynamic>{
      ...base,
      ...edited,
      if (paid) ...<String, dynamic>{
        'basis': now['basis'],
        'rate_bps': now['rate_bps'],
        'fixed_paisa_per_unit': now['fixed_paisa_per_unit'],
        if (now['basis'] == 'FIXED') 'tiers': const <dynamic>[],
      },
    };
  }

  String goal = 'sell';
  String? productId;
  String productName = '';
  int productPricePaisa = 0;
  bool newProduct = false;
  String newName = '';
  String newPrice = '';
  String? newCategory;
  String newDescription = '';
  String basis = 'PERCENT';

  /// Whole on the slider; a saved listing may have 12.5.
  num ratePct = 12;
  int fixedTaka = 100;
  num discountPct = 0;
  bool samples = false;
  String join = 'OPEN';
  List<String> niches = <String>[];
  List<String> platforms = <String>[];
  int minFollowers = 0;
  int maxCreators = 0;
  String destination = 'FORM';
  String destinationUrl = '';
  List<String> points = <String>['', '', ''];
  String doText = '';
  String dontText = '';
  String hashtags = '';

  int get pricePaisa => newProduct ? takaToPaisa(newPrice) : productPricePaisa;
}

Map<String, dynamic> _map(Object? json) =>
    json is Map<String, dynamic> ? json : const <String, dynamic>{};

List<String> _words(Object? json) => <String>[
  for (final one in json is List<dynamic> ? json : const <dynamic>[]) '$one',
];

/// 12, not 12.0; 12.5 stays.
num _whole(num value) => value == value.roundToDouble() ? value.toInt() : value;

Map<String, dynamic> _edited(
  Map<String, dynamic> now,
  Map<String, dynamic> was,
) => <String, dynamic>{
  for (final MapEntry(:key, :value) in now.entries)
    if (jsonEncode(value) != jsonEncode(was[key])) key: value,
};

int takaToPaisa(String text) {
  const bn = '০১২৩৪৫৬৭৮৯';
  final ascii = text.split('').map((c) {
    final i = bn.indexOf(c);
    return i >= 0 ? '$i' : c;
  }).join();
  final value = double.tryParse(ascii.replaceAll(',', '').trim());
  return value == null || value <= 0 ? 0 : (value * 100).round();
}

/// The price with the buyer's code, as the settlement rounds it.
int buyerPricePaisa(int pricePaisa, int discountBps) =>
    pricePaisa - buyerDiscountPaisa(pricePaisa, discountBps);

/// What a creator earns on one delivered order (before tiers and bonus).
int earnPerOrderPaisa({
  required String basis,
  required int pricePaisa,
  required num discountPct,
  required num ratePct,
  required int fixedTaka,
}) {
  return estimateCommission(<String, dynamic>{
    'basis': basis,
    'rate_bps': (ratePct * 100).round(),
    'fixed_paisa_per_unit': fixedTaka * 100,
    'customer_discount_bps': (discountPct * 100).round(),
  }, pricePaisa).commissionPaisa;
}

int draftEarnPaisa(ListingDraft d) => earnPerOrderPaisa(
  basis: d.basis,
  pricePaisa: d.pricePaisa,
  discountPct: d.discountPct,
  ratePct: d.ratePct,
  fixedTaka: d.fixedTaka,
);

/// From the API's terms (`/market/listings/{id}/me`, feed `commission`).
int earnFromTerms(Map<String, dynamic>? terms, int pricePaisa) {
  if (terms == null || terms['basis'] == null) return 0;
  return estimateCommission(terms, pricePaisa).commissionPaisa;
}

bool httpsUrlOk(String url) => RegExp(
  r'^https://[a-z0-9.-]+\.[a-z]{2,}(?::\d{2,5})?(?:[/?#]\S*)?$',
  caseSensitive: false,
).hasMatch(url.trim());

/// The first thing that still needs an answer, as its string key.
String? firstProblem(ListingDraft d) {
  if (d.newProduct && d.listingId == null) {
    if (d.newName.trim().length < 3) return 'ls.err.name';
    if (takaToPaisa(d.newPrice) <= 0) return 'ls.err.price';
    if (d.newCategory == null) return 'ls.err.category';
  } else if (d.productId == null && d.listingId == null) {
    return 'ls.err.product';
  } else if (d.productPricePaisa <= 0) {
    return 'ls.err.noPrice';
  }
  if (d.basis == 'PERCENT' && (d.ratePct < 5 || d.ratePct > 50)) {
    return 'ls.err.rate';
  }
  if (d.basis == 'FIXED' && d.fixedTaka < 30) return 'ls.err.fixed';
  if (d.destination == 'WEBSITE' && !httpsUrlOk(d.destinationUrl)) {
    return 'ls.err.url';
  }
  return null;
}

Map<String, dynamic> termsPayload(ListingDraft d) => <String, dynamic>{
  'basis': d.basis,
  if (d.basis == 'PERCENT') 'rate_bps': (d.ratePct * 100).round(),
  if (d.basis == 'FIXED') 'fixed_paisa_per_unit': d.fixedTaka * 100,
  'customer_discount_bps': (d.discountPct * 100).round(),
  'samples_allowed': d.samples,
};

List<String> hashtagList(String text) => <String>[
  for (final raw in text.split(RegExp(r'[\s,]+')))
    if (raw.replaceAll('#', '').trim().isNotEmpty)
      '#${raw.replaceAll('#', '').trim()}',
].take(10).toList();

Map<String, dynamic>? briefPayload(ListingDraft d) {
  final points = <String>[
    for (final p in d.points)
      if (p.trim().isNotEmpty) p.trim(),
  ];
  final tags = hashtagList(d.hashtags);
  if (points.isEmpty &&
      d.doText.trim().isEmpty &&
      d.dontText.trim().isEmpty &&
      tags.isEmpty) {
    return null;
  }
  return <String, dynamic>{
    'points': points,
    'do': d.doText.trim().isEmpty ? null : d.doText.trim(),
    'dont': d.dontText.trim().isEmpty ? null : d.dontText.trim(),
    'hashtags': tags,
  };
}

Map<String, dynamic> listingPatch(ListingDraft d) => <String, dynamic>{
  'deal_mode': d.join,
  'auto_approve': <String, dynamic>{
    if (d.niches.isNotEmpty) 'niches': d.niches,
    if (d.platforms.isNotEmpty) 'platforms': d.platforms,
    if (d.minFollowers > 0) 'min_followers': d.minFollowers,
    if (d.minLevel > 1) 'min_level': d.minLevel,
  },
  'max_creators': d.maxCreators > 0 ? d.maxCreators : null,
  'destination': d.destination,
  'destination_url': d.destination == 'WEBSITE'
      ? d.destinationUrl.trim()
      : null,
  'brief': briefPayload(d),
};

@immutable
class ListingCreator {
  const ListingCreator({
    required this.name,
    required this.handle,
    required this.status,
    required this.orders,
    required this.delivered,
    required this.earnedPaisa,
  });

  factory ListingCreator.fromJson(Map<String, dynamic> json) {
    final other = json['counterpart'] as Map<String, dynamic>? ?? const {};
    final stats = json['stats'] as Map<String, dynamic>? ?? const {};
    return ListingCreator(
      name: '${other['name'] ?? other['display_name'] ?? ''}',
      handle: '${other['handle'] ?? ''}',
      status: json['status'] as String? ?? '',
      orders: (stats['orders'] as num?)?.toInt() ?? 0,
      delivered: (stats['delivered'] as num?)?.toInt() ?? 0,
      earnedPaisa: (stats['earned_paisa'] as num?)?.toInt() ?? 0,
    );
  }

  final String name;
  final String handle;
  final String status;
  final int orders;
  final int delivered;
  final int earnedPaisa;
}

@immutable
class ListingTotals {
  const ListingTotals({
    required this.clicks,
    required this.orders,
    required this.delivered,
    required this.earnedPaisa,
  });

  factory ListingTotals.fromJson(Map<String, dynamic> json) {
    final t = json['totals'] as Map<String, dynamic>? ?? const {};
    return ListingTotals(
      clicks: (t['clicks_30d'] as num?)?.toInt() ?? 0,
      orders: (t['orders'] as num?)?.toInt() ?? 0,
      delivered: (t['delivered'] as num?)?.toInt() ?? 0,
      earnedPaisa: (t['earned_paisa'] as num?)?.toInt() ?? 0,
    );
  }

  final int clicks;
  final int orders;
  final int delivered;
  final int earnedPaisa;

  /// Clicks that became orders, or null with no clicks (never a made-up 0 %).
  String? get conversion =>
      clicks == 0 ? null : '${(orders * 1000 / clicks).round() / 10}%';
}

@immutable
class SellerListing {
  const SellerListing({
    required this.id,
    required this.slug,
    required this.title,
    required this.status,
    required this.pricePaisa,
    required this.terms,
    required this.dealMode,
  });

  factory SellerListing.fromJson(Map<String, dynamic> json) => SellerListing(
    id: json['id'] as String,
    slug: json['slug'] as String? ?? '',
    title: json['title_en'] as String? ?? '',
    status: json['status'] as String? ?? 'DRAFT',
    pricePaisa: (json['display_price_paisa'] as num?)?.toInt() ?? 0,
    terms: json['terms'] as Map<String, dynamic>?,
    dealMode: json['deal_mode'] as String? ?? 'OPEN',
  );

  final String id;
  final String slug;
  final String title;
  final String status;
  final int pricePaisa;
  final Map<String, dynamic>? terms;
  final String dealMode;

  String get dealPageUrl => 'https://ecomsbd.com/deals/$slug';
}

class ListingsRepository {
  const ListingsRepository(this._api);

  final ApiClient _api;

  /// B1: a new product, its photos and its listing in one call.
  Future<Map<String, dynamic>> withProduct({
    required String name,
    required int pricePaisa,
    required String category,
    String? description,
    List<Uint8List> photos = const <Uint8List>[],
  }) => _api.postForm(
    '/market/listings/with-product',
    fields: <String, dynamic>{
      'data': jsonEncode(<String, dynamic>{
        'name': name,
        'price_paisa': pricePaisa,
        'category': category,
        if (description != null && description.isNotEmpty)
          'description_en': description,
      }),
      if (photos.isNotEmpty)
        'images': <MultipartFile>[
          for (final (i, photo) in photos.indexed)
            MultipartFile.fromBytes(photo, filename: 'photo-${i + 1}.jpg'),
        ],
    },
  );

  Future<Map<String, dynamic>> fromProduct(String productId) => _api.post(
    '/market/listings/from-product',
    body: <String, dynamic>{'product_id': productId},
  );

  /// Saves what was edited, and only that.
  Future<void> save(String id, ListingDraft d) async {
    final patch = d.patch;
    if (patch.isNotEmpty) {
      await _api.patch('/market/listings/$id', body: patch);
    }
    final terms = d.terms;
    if (terms != null) {
      await _api.put('/market/listings/$id/terms', body: terms);
    }
  }

  Future<Map<String, dynamic>> raw(String id) =>
      _api.get('/market/listings/$id');

  /// What these terms do to the creators who sell it now: the rule that saving applies.
  Future<Map<String, dynamic>> effect(String id, Map<String, dynamic> terms) =>
      _api.post('/market/listings/$id/terms/preview', body: terms);

  Future<SellerListing> publish(String id) async =>
      SellerListing.fromJson(await _api.post('/market/listings/$id/publish'));

  Future<SellerListing> listing(String id) async =>
      SellerListing.fromJson(await _api.get('/market/listings/$id'));

  Future<List<ListingCreator>> creators(String id) async {
    final json = await _api.get('/market/listings/$id/creators');
    return <ListingCreator>[
      for (final row in (json['items'] as List<dynamic>? ?? const <dynamic>[]))
        ListingCreator.fromJson(row as Map<String, dynamic>),
    ];
  }

  Future<ListingTotals> performance(String id) async => ListingTotals.fromJson(
    await _api.get(
      '/market/listings/$id/performance',
      query: <String, dynamic>{'weeks': 4},
    ),
  );
}

final listingsRepositoryProvider = Provider<ListingsRepository>((ref) {
  return ListingsRepository(ref.watch(apiClientProvider));
});

final sellerListingProvider = FutureProvider.autoDispose
    .family<SellerListing, String>(
      (ref, id) => ref.watch(listingsRepositoryProvider).listing(id),
    );

final listingCreatorsProvider = FutureProvider.autoDispose
    .family<List<ListingCreator>, String>(
      (ref, id) => ref.watch(listingsRepositoryProvider).creators(id),
    );

final listingTotalsProvider = FutureProvider.autoDispose
    .family<ListingTotals, String>(
      (ref, id) => ref.watch(listingsRepositoryProvider).performance(id),
    );
