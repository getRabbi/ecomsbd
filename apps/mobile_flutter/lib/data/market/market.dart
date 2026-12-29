import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import '../../core/video.dart';
import 'commission.dart';

/// V5 Creator Marketplace, Phase M1: the seller's deals and the creator's
/// profile (mirrors `backend/app/api/v1/market.py`).
///
/// Not cached: a deal's status and a creator's onboarding step are read fresh
/// each time a screen opens, so the phone and the web never disagree.

// --------------------------------------------------------------- seller ---

@immutable
class MarketSettings {
  const MarketSettings({required this.joined, required this.termsVersion});

  factory MarketSettings.fromJson(Map<String, dynamic> json) => MarketSettings(
    joined: json['joined'] as bool? ?? false,
    termsVersion: json['terms_version'] as String? ?? '',
  );

  final bool joined;
  final String termsVersion;
}

@immutable
class MarketListing {
  const MarketListing({
    required this.id,
    required this.titleEn,
    required this.status,
    required this.displayPricePaisa,
    this.titleBn,
    this.descriptionEn,
    this.descriptionBn,
    this.category = '',
    this.tags = const <String>[],
    this.rateBps,
    this.perDeliveredPaisa = 0,
    this.moderationReason,
  });

  factory MarketListing.fromJson(Map<String, dynamic> json) {
    final terms = json['terms'] as Map<String, dynamic>?;
    final pricePaisa = (json['display_price_paisa'] as num?)?.toInt() ?? 0;
    return MarketListing(
      id: json['id'] as String,
      titleEn: json['title_en'] as String? ?? '',
      titleBn: json['title_bn'] as String?,
      descriptionEn: json['description_en'] as String?,
      descriptionBn: json['description_bn'] as String?,
      category: json['category'] as String? ?? '',
      tags: <String>[
        for (final tag in (json['tags'] as List<dynamic>? ?? const <dynamic>[]))
          '$tag',
      ],
      status: json['status'] as String? ?? 'DRAFT',
      displayPricePaisa: pricePaisa,
      rateBps: (terms?['rate_bps'] as num?)?.toInt(),
      perDeliveredPaisa:
          (json['per_delivered_paisa'] as num?)?.toInt() ??
          (terms == null
              ? 0
              : estimateCommission(terms, pricePaisa).commissionPaisa),
      moderationReason: json['moderation_reason'] as String?,
    );
  }

  final String id;
  final String titleEn;
  final String? titleBn;
  final String? descriptionEn;
  final String? descriptionBn;
  final String category;
  final List<String> tags;
  final String status;
  final int displayPricePaisa;
  final int? rateBps;

  /// What a creator earns on one delivered order: the API's own sum, or the same one
  /// worked out here for an older API.
  final int perDeliveredPaisa;
  final String? moderationReason;
}

@immutable
class AdviceInputs {
  const AdviceInputs({
    required this.pricePaisa,
    required this.costPaisa,
    required this.deliveryChargePaisa,
    required this.codFeePaisa,
    required this.returnLossPaisa,
    required this.feeShare,
    required this.estimated,
  });

  factory AdviceInputs.fromJson(Map<String, dynamic> json) => AdviceInputs(
    pricePaisa: (json['price_paisa'] as num).toInt(),
    costPaisa: (json['cost_paisa'] as num).toInt(),
    deliveryChargePaisa: (json['delivery_charge_paisa'] as num).toInt(),
    codFeePaisa: (json['cod_fee_paisa'] as num).toInt(),
    returnLossPaisa: (json['return_loss_paisa'] as num).toInt(),
    feeShare: (json['fee_share'] as num).toDouble(),
    estimated: <String>[
      for (final item
          in (json['estimated'] as List<dynamic>? ?? const <dynamic>[]))
        '$item',
    ],
  );

  final int pricePaisa;
  final int costPaisa;
  final int deliveryChargePaisa;
  final int codFeePaisa;
  final int returnLossPaisa;
  final double feeShare;
  final List<String> estimated;

  /// Seller margin per delivered order (spec Appendix A.1, same as the API).
  int profitAt(int rateBps) {
    final commission = pricePaisa * rateBps ~/ 10000;
    final fee = (commission * feeShare).round();
    return pricePaisa -
        costPaisa -
        commission -
        fee -
        deliveryChargePaisa -
        codFeePaisa;
  }

  /// `d* = r / (Md + r)`; `null` when no delivery rate breaks even.
  double? breakEvenAt(int rateBps) {
    final margin = profitAt(rateBps);
    return margin > 0 ? returnLossPaisa / (margin + returnLossPaisa) : null;
  }
}

@immutable
class Advice {
  const Advice({
    required this.lowBps,
    required this.suggestedBps,
    required this.highBps,
    required this.inputs,
  });

  factory Advice.fromJson(Map<String, dynamic> json) => Advice(
    lowBps: (json['suggested_low_bps'] as num).toInt(),
    suggestedBps: (json['suggested_bps'] as num).toInt(),
    highBps: (json['suggested_high_bps'] as num).toInt(),
    inputs: AdviceInputs.fromJson(json['inputs'] as Map<String, dynamic>),
  );

  final int lowBps;
  final int suggestedBps;
  final int highBps;
  final AdviceInputs inputs;
}

@immutable
class ProductChoice {
  const ProductChoice({
    required this.id,
    required this.name,
    required this.pricePaisa,
  });

  factory ProductChoice.fromJson(Map<String, dynamic> json) => ProductChoice(
    id: json['id'] as String,
    name: json['name'] as String? ?? '',
    pricePaisa: (json['default_selling_price_paisa'] as num?)?.toInt() ?? 0,
  );

  final String id;
  final String name;
  final int pricePaisa;
}

@immutable
class MarketCategory {
  const MarketCategory({
    required this.slug,
    required this.nameEn,
    required this.nameBn,
  });

  factory MarketCategory.fromJson(Map<String, dynamic> json) => MarketCategory(
    slug: json['slug'] as String,
    nameEn: json['name_en'] as String? ?? '',
    nameBn: json['name_bn'] as String? ?? '',
  );

  final String slug;
  final String nameEn;
  final String nameBn;

  String name({required bool bangla}) => bangla ? nameBn : nameEn;
}

/// A category or niche by its name; words a shop typed itself stay as typed.
String categoryText(
  String value,
  List<MarketCategory> categories, {
  required bool bangla,
}) {
  for (final category in categories) {
    if (category.slug == value) return category.name(bangla: bangla);
  }
  return value;
}

// -------------------------------------------------------------- creator ---

/// The onboarding steps, in the order the API names them.
enum CreatorStep {
  handle,
  niches,
  channels,
  districts,
  terms,
  done;

  static CreatorStep parse(String? value) => switch (value) {
    'HANDLE' => CreatorStep.handle,
    'NICHES' => CreatorStep.niches,
    'CHANNELS' => CreatorStep.channels,
    'DISTRICTS' => CreatorStep.districts,
    'TERMS' => CreatorStep.terms,
    _ => CreatorStep.done,
  };
}

@immutable
class CreatorProfile {
  const CreatorProfile({
    required this.displayName,
    required this.nextStep,
    required this.termsVersion,
    this.handle,
    this.niches = const <String>[],
    this.districts = const <String>[],
    this.publicPage = true,
    this.avatarUrl,
    this.intro,
    this.introEnabled = false,
  });

  factory CreatorProfile.fromJson(Map<String, dynamic> json) => CreatorProfile(
    avatarUrl: json['avatar_url'] as String?,
    intro: switch (json['intro']) {
      final Map<String, dynamic> intro => (
        url: intro['url'] as String?,
        state: '${intro['state']}',
      ),
      _ => null,
    },
    introEnabled: json['intro_enabled'] as bool? ?? false,
    handle: json['handle'] as String?,
    publicPage: json['public_page'] as bool? ?? true,
    displayName: json['display_name'] as String? ?? '',
    niches: <String>[
      for (final item
          in (json['niches'] as List<dynamic>? ?? const <dynamic>[]))
        '$item',
    ],
    districts: <String>[
      for (final item
          in (json['audience_districts'] as List<dynamic>? ??
              const <dynamic>[]))
        '$item',
    ],
    nextStep: CreatorStep.parse(json['next_step'] as String?),
    termsVersion: json['terms_version'] as String? ?? '',
  );

  final String? handle;
  final String displayName;
  final List<String> niches;
  final List<String> districts;
  final CreatorStep nextStep;
  final String termsVersion;

  /// `false`: a test account, whose page the public site never shows (QA-11).
  final bool publicPage;
  final String? avatarUrl;

  /// Their own intro video: `LIVE`, `HELD` until staff looked at it, or `REMOVED` by them.
  final ({String? url, String state})? intro;

  /// Whether they may add one now.
  final bool introEnabled;
}

/// Only what the creator changed: a handle changes once in 30 days, and an old
/// profile may have fewer niches than the rule asks today, so an untouched
/// field is never sent (the web's `profileChanges`).
Map<String, dynamic> profileChanges(
  CreatorProfile saved, {
  required String handle,
  required Set<String> niches,
  required Set<String> districts,
}) {
  final name = handle.trim().replaceFirst('@', '').toLowerCase();
  return <String, dynamic>{
    if (name.isNotEmpty && name != (saved.handle ?? '')) 'handle': name,
    if (!setEquals(niches, saved.niches.toSet())) 'niches': niches.toList(),
    if (!setEquals(districts, saved.districts.toSet()))
      'audience_districts': districts.toList(),
  };
}

/// Channel platforms the API accepts.
const List<String> channelPlatforms = <String>[
  'FACEBOOK_PAGE',
  'FACEBOOK_PROFILE',
  'INSTAGRAM',
  'TIKTOK',
  'YOUTUBE',
  'WHATSAPP_CHANNEL',
];

/// Where creators' audiences most often are; the web lists all 64 districts.
const List<String> popularDistricts = <String>[
  'Dhaka',
  'Chattogram',
  'Gazipur',
  'Narayanganj',
  'Sylhet',
  'Khulna',
  'Rajshahi',
  'Cumilla',
  'Mymensingh',
  'Rangpur',
  'Barishal',
  'Bogura',
];

// ---------------------------------------------------------- repository ---

class MarketRepository {
  const MarketRepository(this._api);

  final ApiClient _api;

  // seller
  Future<MarketSettings> settings() async =>
      MarketSettings.fromJson(await _api.get('/market/settings'));

  Future<MarketSettings> join(String version) async => MarketSettings.fromJson(
    await _api.post(
      '/market/settings/join',
      body: <String, dynamic>{'version': version},
    ),
  );

  Future<List<MarketListing>> listings() async {
    final json = await _api.get('/market/listings');
    return <MarketListing>[
      for (final row in (json['items'] as List<dynamic>? ?? const <dynamic>[]))
        MarketListing.fromJson(row as Map<String, dynamic>),
    ];
  }

  Future<List<ProductChoice>> products({String? search}) async {
    final json = await _api.get(
      '/products',
      query: <String, dynamic>{
        'limit': 20,
        if (search != null && search.isNotEmpty) 'search': search,
      },
    );
    return <ProductChoice>[
      for (final row in (json['items'] as List<dynamic>? ?? const <dynamic>[]))
        ProductChoice.fromJson(row as Map<String, dynamic>),
    ];
  }

  Future<List<MarketCategory>> categories() async {
    final json = await _api.get('/market/categories');
    return <MarketCategory>[
      for (final row in (json['items'] as List<dynamic>? ?? const <dynamic>[]))
        MarketCategory.fromJson(row as Map<String, dynamic>),
    ];
  }

  Future<MarketListing> createFromProduct(
    String productId, {
    String? category,
  }) async => MarketListing.fromJson(
    await _api.post(
      '/market/listings/from-product',
      body: <String, dynamic>{
        'product_id': productId,
        if (category != null && category.isNotEmpty) 'category': category,
      },
    ),
  );

  Future<Advice> advice(String listingId) async => Advice.fromJson(
    await _api.get('/market/listings/$listingId/commission-advice'),
  );

  Future<MarketListing> setRate(String listingId, int rateBps) async =>
      MarketListing.fromJson(
        await _api.put(
          '/market/listings/$listingId/terms',
          body: <String, dynamic>{'basis': 'PERCENT', 'rate_bps': rateBps},
        ),
      );

  Future<Map<String, dynamic>?> copilot(String listingId) async {
    final json = await _api.post('/market/listings/$listingId/copilot');
    return json['available'] == true
        ? json['draft'] as Map<String, dynamic>?
        : null;
  }

  Future<MarketListing> update(
    String listingId,
    Map<String, dynamic> changes,
  ) async => MarketListing.fromJson(
    await _api.patch('/market/listings/$listingId', body: changes),
  );

  Future<MarketListing> act(String listingId, String action) async =>
      MarketListing.fromJson(
        await _api.post('/market/listings/$listingId/$action'),
      );

  // creator
  /// [referrerHandle]: WP-M6.3 "invited by" (`@` and case ignored; blank = none).
  Future<String> createCreatorWorkspace(
    String displayName, {
    String? referrerHandle,
  }) async {
    final ref = (referrerHandle ?? '').trim().replaceFirst('@', '');
    final json = await _api.post(
      '/creators',
      body: <String, dynamic>{
        'display_name': displayName,
        if (ref.isNotEmpty) 'referrer_handle': ref.toLowerCase(),
      },
    );
    return json['tenant_id'] as String;
  }

  Future<CreatorProfile> profile() async =>
      CreatorProfile.fromJson(await _api.get('/market/creator/profile'));

  Future<List<MarketCategory>> niches() async {
    final json = await _api.get('/market/creator/onboarding');
    return <MarketCategory>[
      for (final row in (json['niches'] as List<dynamic>? ?? const <dynamic>[]))
        MarketCategory.fromJson(row as Map<String, dynamic>),
    ];
  }

  Future<CreatorProfile> updateProfile(Map<String, dynamic> changes) async =>
      CreatorProfile.fromJson(
        await _api.patch('/market/creator/profile', body: changes),
      );

  /// Sends the creator's intro video to storage, then has the API check it and show it.
  Future<void> sendIntro(
    PhoneVideo video, {
    required Dio storage,
    required CancelToken cancel,
    required void Function(int percent) onSent,
  }) async {
    const path = '/market/creator/profile/intro';
    final start = await _api.post(
      path,
      body: <String, dynamic>{'size': video.size, 'content_type': 'video/mp4'},
    );
    await storage.put<void>(
      start['url'] as String,
      data: video.read(),
      cancelToken: cancel,
      options: Options(
        headers: <String, dynamic>{
          ...?start['headers'] as Map<String, dynamic>?,
          Headers.contentLengthHeader: video.size,
        },
      ),
      onSendProgress: (sent, _) => onSent(sentPercent(sent, video.size)),
    );
    await _api.post(
      '$path/confirm',
      body: <String, dynamic>{'upload_id': start['upload_id']},
    );
  }

  Future<void> removeIntro() async {
    await _api.delete('/market/creator/profile/intro');
  }

  Future<void> addChannel({
    required String platform,
    required String url,
    required int followers,
  }) async {
    await _api.post(
      '/market/creator/channels',
      body: <String, dynamic>{
        'platform': platform,
        'url': url,
        'followers_declared': followers,
      },
    );
  }

  Future<CreatorProfile> acceptTerms(String version) async =>
      CreatorProfile.fromJson(
        await _api.post(
          '/market/creator/terms',
          body: <String, dynamic>{'version': version},
        ),
      );
}

final marketRepositoryProvider = Provider<MarketRepository>((ref) {
  return MarketRepository(ref.watch(apiClientProvider));
});

final marketSettingsProvider = FutureProvider.autoDispose<MarketSettings>((
  ref,
) {
  return ref.watch(marketRepositoryProvider).settings();
});

final marketListingsProvider = FutureProvider.autoDispose<List<MarketListing>>((
  ref,
) {
  return ref.watch(marketRepositoryProvider).listings();
});

final marketCategoriesProvider =
    FutureProvider.autoDispose<List<MarketCategory>>((ref) {
      return ref.watch(marketRepositoryProvider).categories();
    });

final creatorProfileProvider = FutureProvider.autoDispose<CreatorProfile>((
  ref,
) {
  return ref.watch(marketRepositoryProvider).profile();
});

final creatorNichesProvider = FutureProvider.autoDispose<List<MarketCategory>>((
  ref,
) {
  return ref.watch(marketRepositoryProvider).niches();
});
