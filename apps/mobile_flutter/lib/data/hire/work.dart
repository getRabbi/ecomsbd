import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import '../auth/auth_models.dart';
import 'placements.dart';

/// V6 WP-H2.5 on the phone: campaigns, bids and hires (spec §7). Mirrors
/// `/v1/hire/campaigns`, `/v1/opportunities` and `/v1/hires`; the rules match
/// the web's `lib/hire-work.ts`.

typedef Json = Map<String, dynamic>;

List<Json> _items(Json json) => <Json>[
  for (final item in json['items'] as List<dynamic>? ?? const <dynamic>[])
    item as Json,
];

/// The answer of `/opportunities`.
List<Json> opportunitiesOf(Json json) => _items(json);

int _int(Object? value) => (value as num?)?.toInt() ?? 0;

const hireStates = <String>[
  'OFFERED',
  'ACCEPTED',
  'FUNDED',
  'CONFIRMED',
  'IN_PROGRESS',
  'DRAFT_SUBMITTED',
  'REVISION_REQUESTED',
  'DRAFT_APPROVED',
  'PUBLISHED',
  'MEASURING',
  'SETTLED',
  'DECLINED',
  'EXPIRED',
  'CANCELLED',
  'DISPUTED',
  'RESOLVED',
];
const _beforeDraft = <String>['ACCEPTED', 'FUNDED', 'CONFIRMED', 'IN_PROGRESS'];
const openBids = <String>['SUBMITTED', 'SHORTLISTED', 'COUNTERED'];
const hireGroups = <String>['offers', 'starting', 'working', 'live', 'ended'];

String hireGroup(String state) {
  if (state == 'OFFERED') return 'offers';
  if (state == 'ACCEPTED') return 'starting';
  if (const <String>[
    'FUNDED',
    'CONFIRMED',
    'IN_PROGRESS',
    'DRAFT_SUBMITTED',
    'REVISION_REQUESTED',
    'DRAFT_APPROVED',
  ].contains(state)) {
    return 'working';
  }
  if (const <String>['PUBLISHED', 'MEASURING', 'DISPUTED'].contains(state)) {
    return 'live';
  }
  return 'ended';
}

/// The buttons a side gets on a hire (milestones have their own).
List<String> hireActions(
  String state, {
  required bool seller,
  required String protection,
}) {
  if (state == 'OFFERED') {
    return seller
        ? const <String>['withdraw']
        : const <String>['accept', 'decline'];
  }
  return <String>[
    if (seller && state == 'ACCEPTED' && protection == 'ESCROW') 'fund',
    if (_beforeDraft.contains(state)) 'cancel',
  ];
}

List<String> milestoneActions(String state, {required bool iPay}) {
  if (iPay) return state == 'DUE' ? const <String>['paid'] : const <String>[];
  return state == 'MARKED'
      ? const <String>['received', 'notReceived']
      : const <String>[];
}

/// The seller's buttons on one bid.
List<String> bidActions(Json bid) {
  final state = bid['state'] as String? ?? '';
  return <String>[
    if (state == 'SUBMITTED') 'shortlist',
    if (bid['kind'] == 'BID' && openBids.contains(state)) 'counter',
    if (state == 'SUBMITTED' || state == 'SHORTLISTED') 'hire',
    if (openBids.contains(state)) 'decline',
  ];
}

List<String> myBidActions(Json bid) {
  final state = bid['state'] as String? ?? '';
  return <String>[
    if (state == 'COUNTERED' && bid['counter'] != null) ...<String>[
      'acceptCounter',
      'declineCounter',
    ],
    if (openBids.contains(state)) 'withdraw',
  ];
}

/// "৳1,500 flat", "৳150 / 1,000 views up to ৳8,000" and so on.
String termsLine(Json terms, String Function(int) money) {
  int at(String key) => _int(terms[key]);
  switch (terms['model']) {
    case 'FLAT':
      return money(at('price_paisa'));
    case 'CPM':
      return '${money(at('rate_per_1000_paisa'))} / 1000 · ≤ ${money(at('cap_paisa'))}';
    case 'FLAT_PLUS_CPM':
      return '${money(at('base_paisa'))} + ${money(at('rate_per_1000_paisa'))} / 1000';
    case 'CPC':
      return '${money(at('rate_per_click_paisa'))} / click · ≤ ${money(at('cap_paisa'))}';
    default:
      return terms['model'] as String? ?? '';
  }
}

/// What the shop asked for, from either kind of hire.
typedef BriefText = ({
  List<String> lines,
  List<String> dos,
  List<String> donts,
  List<String> references,
});

/// A direct offer's brief is one text (`instructions`), a campaign's is lists.
/// [placed]: the page draws the placement already, so its line is left out.
/// `null`: nothing written.
BriefText? briefText(Object? brief, {bool placed = false}) {
  final row = brief is Map ? brief : const <String, dynamic>{};
  List<String> list(Object? value) => <String>[
    for (final item in value is List ? value : const <dynamic>[])
      if ('$item'.trim().isNotEmpty) '$item'.trim(),
  ];
  final written = row['instructions'];
  final out = (
    lines:
        <String>[
              if (written is String) ...list(written.split('\n')),
              ...list(row['key_messages']),
            ]
            .where((line) => !placed || readPlacement(<String>[line]) == null)
            .toList(),
    dos: list(row['dos']),
    donts: list(row['donts']),
    references: list(row['references'])
        .where(
          (url) => RegExp('^https?://', caseSensitive: false).hasMatch(url),
        )
        .toList(),
  );
  return out.lines.isEmpty &&
          out.dos.isEmpty &&
          out.donts.isEmpty &&
          out.references.isEmpty
      ? null
      : out;
}

@immutable
class HireRow {
  const HireRow(this.json);

  final Json json;

  String get id => json['id'] as String;
  String get state => json['state'] as String? ?? '';
  String get title => json['title'] as String? ?? '';
  String get format => json['format'] as String? ?? '';
  String? get platform => json['platform'] as String?;

  /// What the creator hands in (WP-H3.1); `null` before the first draft.
  Json? get deliverable => json['deliverable'] as Json?;

  /// The post's newest API reading (WP-H3.3); `null` before publishing.
  Json? get metrics => json['metrics'] as Json?;

  /// What `settle()` decided, as this side sees it (WP-H3.4).
  Json? get settlement => json['settlement'] as Json?;

  /// The hire's dispute (WP-H3.5), if one was opened.
  Json? get dispute => json['dispute'] as Json?;
  bool get seller => json['side'] != 'CREATOR';
  String get protection => json['protection'] as String? ?? 'ESCROW';
  bool get unprotected => json['unprotected'] == true;
  Json get terms => json['terms'] as Json? ?? const <String, dynamic>{};
  int get fundingPaisa => _int(json['funding_paisa']);
  int get feePaisa => _int(json['seller_fee_paisa']);
  int get feeDiscountPaisa => _int(json['fee_discount_paisa']);
  String? get promotionId => json['promotion_id'] as String?;
  int get totalPaisa => _int(json['total_paisa']);
  int get netMaxPaisa => _int(json['net_max_paisa']);
  String? get respondBy => json['respond_by'] as String?;
  String? get fundBy => json['fund_by'] as String?;
  String get draftDueAt => json['draft_due_at'] as String? ?? '';

  /// The brief's publishing days; none on a direct offer.
  String? get publishFrom => json['publish_from'] as String?;
  String? get publishBy => json['publish_by'] as String?;
  String? get endReason => json['end_reason'] as String?;

  /// The money waits at ecomsbd; otherwise the two sides pay each other.
  bool get held => protection == 'ESCROW';

  /// A shop that owes money now, and may pay: [payTo] says where (`null`: the
  /// creator has no number yet).
  bool get asksToPay => json.containsKey('pay_to');
  Json? get payTo => json['pay_to'] as Json?;
  String? get linkCode => json['link_code'] as String?;
  String? get promoCode => json['promo_code'] as String?;
  String get counterpart {
    final c = json['counterpart'] as Json? ?? const <String, dynamic>{};
    return (c['display_name'] ?? c['name'] ?? '') as String;
  }

  List<Json> get milestones => <Json>[
    for (final m in json['milestones'] as List<dynamic>? ?? const <dynamic>[])
      m as Json,
  ];
  List<Json> get timeline => <Json>[
    for (final e in json['timeline'] as List<dynamic>? ?? const <dynamic>[])
      e as Json,
  ];
  List<String> get actions =>
      hireActions(state, seller: seller, protection: protection);
}

class HireWorkRepository {
  const HireWorkRepository(this._api);

  final ApiClient _api;

  // seller
  Future<List<Json>> campaigns() async =>
      _items(await _api.get('/hire/campaigns'));
  Future<Json> campaign(String id) => _api.get('/hire/campaigns/$id');

  /// Whether this shop may hire for paid work now, and from when.
  Future<Json> hiring() => _api.get('/hire/campaigns/hiring');
  Future<List<Json>> templates() async =>
      _items(await _api.get('/hire/campaigns/templates'));
  Future<List<Json>> formats() async =>
      _items(await _api.get('/hire/campaigns/formats'));
  Future<List<Json>> categories() async =>
      _items(await _api.get('/market/categories'));
  Future<Json> createCampaign(Json brief) =>
      _api.post('/hire/campaigns', body: brief);
  Future<Json> campaignStep(String id, String step) =>
      _api.post('/hire/campaigns/$id/$step');
  Future<List<Json>> bids(String campaignId, {String sort = 'newest'}) async =>
      _items(
        await _api.get(
          '/hire/campaigns/$campaignId/bids',
          query: <String, dynamic>{'sort': sort},
        ),
      );
  Future<Json> bidStep(String bidId, String step, {Json? body, Json? query}) =>
      _api.post(
        '/hire/bids/$bidId/$step',
        body: body ?? const <String, dynamic>{},
        query: query,
      );
  Future<Json> quote(String bidId) => _api.get('/hire/bids/$bidId/quote');
  Future<Json> dashboard(String campaignId) =>
      _api.get('/hire/campaigns/$campaignId/dashboard');

  // both
  Future<List<HireRow>> hires() async => <HireRow>[
    for (final row in _items(await _api.get('/hires'))) HireRow(row),
  ];
  Future<HireRow> hire(String id) async =>
      HireRow(await _api.get('/hires/$id'));
  Future<HireRow> hireStep(
    String id,
    String step, [
    Json body = const <String, dynamic>{},
  ]) async => HireRow(await _api.post('/hires/$id/$step', body: body));

  // creator
  Future<List<Json>> opportunities() async =>
      opportunitiesOf(await _api.get('/opportunities'));
  Future<Json> opportunity(String id) => _api.get('/opportunities/$id');
  Future<Json> submitBid(String campaignId, Json body) =>
      _api.post('/opportunities/$campaignId/bids', body: body);
  Future<Json> myBidStep(
    String bidId,
    String step, [
    Json body = const <String, dynamic>{},
  ]) => _api.post('/opportunities/bids/$bidId/$step', body: body);
  Future<Json> aiPitch(String campaignId, String? itemId) => _api.post(
    '/ai/pitch',
    body: <String, dynamic>{'campaign_id': campaignId, 'item_id': itemId},
  );
}

final hireWorkRepositoryProvider = Provider<HireWorkRepository>((ref) {
  return HireWorkRepository(ref.watch(apiClientProvider));
});

final hireCampaignsProvider = FutureProvider.autoDispose<List<Json>>((ref) {
  return ref.watch(hireWorkRepositoryProvider).campaigns();
});

final hiringProvider = FutureProvider.autoDispose<Json>((ref) {
  return ref.watch(hireWorkRepositoryProvider).hiring();
});

final hireListProvider = FutureProvider.autoDispose<List<HireRow>>((ref) {
  return ref.watch(hireWorkRepositoryProvider).hires();
});

final opportunitiesProvider = FutureProvider.autoDispose<List<Json>>((ref) {
  return ref.watch(hireWorkRepositoryProvider).opportunities();
});

/// V6 is on for this creator workspace (Opportunities, My hires).
final creatorHireProvider = Provider.autoDispose<bool>((ref) {
  final profile = ref.watch(authControllerProvider).profile;
  return profile != null &&
      profile.hireAvailable &&
      profile.activeTenant?.kind == WorkspaceKind.creator;
});
