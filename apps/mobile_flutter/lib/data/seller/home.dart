import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../market/market_v2.dart';

/// The seller's Home (`GET /market/seller-home`): the first screen in one read. The API
/// sends facts; the words and the order of the first steps are here, by the web's rules
/// (`apps/web/lib/seller-home.ts`, `shop-setup.ts`). Every field is optional.

int? _int(Object? value) => (value as num?)?.toInt();
DateTime? _at(Object? value) =>
    value is String ? DateTime.tryParse(value) : null;

/// The kinds this version of the app has words for; the API may know more later.
const List<String> needKinds = <String>[
  'DRAFT',
  'POST',
  'PROBLEM',
  'PAY',
  'PAY_JOB',
  'PAY_JOBS',
  'BILL',
  'CHECK',
  'CALL',
  'SEND',
  'REQUEST',
  'SAMPLE',
  'BID',
  'MESSAGE',
  'REVIEW',
];

@immutable
class SellerNeed {
  const SellerNeed({
    required this.kind,
    this.count = 1,
    this.titleEn,
    this.titleBn,
    this.amountPaisa,
    this.dueAt,
    this.daysLate = 0,
    this.name,
    this.handle,
    this.photo,
    this.views,
    this.id,
  });

  factory SellerNeed.fromJson(Json json) => SellerNeed(
    kind: json['kind'] as String? ?? '',
    count: _int(json['count']) ?? 1,
    titleEn: json['title_en'] as String?,
    titleBn: json['title_bn'] as String?,
    amountPaisa: _int(json['amount_paisa']),
    dueAt: _at(json['due_at']),
    daysLate: _int(json['days_late']) ?? 0,
    name: json['name'] as String?,
    handle: json['handle'] as String?,
    photo: json['avatar_url'] as String?,
    views: _int(json['views']),
    id: json['id'] as String?,
  );

  final String kind;
  final int count;
  final String? titleEn;
  final String? titleBn;
  final int? amountPaisa;
  final DateTime? dueAt;
  final int daysLate;
  final String? name;
  final String? handle;
  final String? photo;
  final int? views;
  final String? id;
}

/// How a need is said: `t` words, sums and days in the reader's language.
@immutable
class NeedSay {
  const NeedSay({
    required this.t,
    required this.bangla,
    required this.money,
    required this.short,
    required this.day,
    required this.weekday,
    required this.time,
    this.named = _asWritten,
  });

  static String _asWritten(String title) => title;

  final Tr t;
  final bool bangla;
  final String Function(int paisa) money;
  final String Function(int n) short;
  final String Function(DateTime at) day;
  final String Function(DateTime at) weekday;
  final String Function(DateTime at) time;

  /// The title of a job that has no name of its own.
  final String Function(String title) named;
}

typedef NeedWords = ({String title, String detail, String action, bool late});

/// These say something else for one person ("Pay Samira ৳456") than for several.
const Set<String> _many = <String>{'PROBLEM', 'PAY', 'REQUEST', 'SAMPLE'};

/// What a need says: the thing, why now, and its button.
NeedWords needWords(SellerNeed need, NeedSay say, DateTime now) {
  final t = say.t;
  final kind = need.kind;
  final one = need.count == 1 && (need.name ?? '').isNotEmpty;
  final thing = say.named(
    (say.bangla ? need.titleBn : null) ?? need.titleEn ?? '',
  );
  final vars = <String, Object?>{
    'name': need.name ?? '',
    'n': need.count,
    'sum': need.amountPaisa == null ? '' : say.money(need.amountPaisa!),
    'thing': thing,
  };
  final late = need.daysLate > 0;
  final due = need.dueAt;
  final soon = due != null && due.difference(now) < const Duration(days: 1);
  final detail = switch (kind) {
    'DRAFT' || 'POST' || 'PROBLEM' => <String>[
      if (thing.isNotEmpty) thing,
      if (due != null)
        t('s.need.by', <String, Object?>{
          'by': soon ? say.time(due) : say.day(due),
        }),
    ].join('. '),
    'PAY' || 'PAY_JOB' || 'PAY_JOBS' || 'BILL' =>
      late
          ? t('s.need.late', <String, Object?>{'n': need.daysLate})
          : due == null
          ? ''
          : t('s.need.due', <String, Object?>{'day': say.weekday(due)}),
    'REQUEST' || 'SAMPLE' =>
      !one
          ? (need.name ?? '').isEmpty
                ? ''
                : t('s.need.others', vars)
          : (need.views ?? 0) > 0
          ? t('s.need.views', <String, Object?>{
              'views': say.short(need.views!),
            })
          : t('s.need.waits'),
    'MESSAGE' => (need.name ?? '').isEmpty ? '' : t('s.need.from', vars),
    _ => t('s.need.$kind.why'),
  };
  return (
    title: t(
      one && _many.contains(kind) ? 's.need.$kind.one' : 's.need.$kind',
      vars,
    ),
    detail: detail,
    action: t(
      kind == 'PAY' && need.count > 1 ? 's.need.PAY.list' : 's.need.$kind.go',
    ),
    late: late,
  );
}

// ---------------------------------------------------------------- the shop page ---

const List<String> shopStepKeys = <String>[
  'logo',
  'phone',
  'page_or_website',
  'name',
  'category',
  'about',
  'cover',
  'blue_tick',
  'city',
];

@immutable
class ShopStep {
  const ShopStep({
    required this.key,
    this.gain = 0,
    this.done = false,
    this.locked = false,
    this.waiting = false,
  });

  factory ShopStep.fromJson(Json json) => ShopStep(
    key: json['key'] as String? ?? '',
    gain: _int(json['gain']) ?? 0,
    done: json['done'] == true,
    locked: json['locked'] == true,
    waiting: json['waiting'] == true,
  );

  final String key;
  final int gain;
  final bool done;

  /// The blue tick before the things our team checks are there.
  final bool locked;
  final bool waiting;
}

@immutable
class ShopSetup {
  const ShopSetup({
    this.score = 0,
    this.steps = const <ShopStep>[],
    this.status,
    this.decidedAt,
    this.reason,
  });

  factory ShopSetup.fromJson(Json json) => ShopSetup(
    score: (_int(json['score']) ?? 0).clamp(0, 100),
    steps: <ShopStep>[
      for (final row in jsonRows(json['steps']))
        if (shopStepKeys.contains(row['key'])) ShopStep.fromJson(row),
    ],
    status: json['status'] as String?,
    decidedAt: _at(json['decided_at']),
    reason: json['reason'] as String?,
  );

  final int score;
  final List<ShopStep> steps;
  final String? status;
  final DateTime? decidedAt;

  /// What our team asked to change.
  final String? reason;

  ShopStep? step(String key) =>
      steps.where((step) => step.key == key).firstOrNull;

  /// The next thing a shop can do itself; `null`: all done, or our team has the turn.
  ShopStep? get next => steps
      .where((step) => !step.done && !step.locked && !step.waiting)
      .firstOrNull;

  int get left => steps.where((step) => !step.done).length;
  bool get needsChange => status == 'DECLINED';
}

/// One line of the shop page: the logo, the name and the category are one.
const Map<String, List<String>> _parts = <String, List<String>>{
  'who': <String>['logo', 'name', 'category'],
  'phone': <String>['phone'],
  'page': <String>['page_or_website'],
  'cover': <String>['cover'],
  'about': <String>['about'],
  'city': <String>['city'],
  'tick': <String>['blue_tick'],
};

/// Which part of the shop page a step is done in.
String partOf(String step) =>
    _parts.entries
        .where((part) => part.value.contains(step))
        .firstOrNull
        ?.key ??
    'who';

typedef ShopRow = ({
  String part,
  bool done,
  List<String> missing,
  bool locked,
  bool waiting,
});

/// What is left first, then what is done.
List<ShopRow> shopRows(ShopSetup setup) {
  final rows = <ShopRow>[
    for (final part in _parts.entries)
      () {
        final missing = setup.steps
            .where((step) => part.value.contains(step.key) && !step.done)
            .toList();
        return (
          part: part.key,
          done: missing.isEmpty,
          missing: <String>[for (final step in missing) step.key],
          locked: missing.any((step) => step.locked),
          waiting: missing.any((step) => step.waiting),
        );
      }(),
  ];
  return <ShopRow>[
    ...rows.where((row) => !row.done),
    ...rows.where((row) => row.done),
  ];
}

// ------------------------------------------------------------------ the answer ---

@immutable
class HomeTotals {
  const HomeTotals({
    required this.delivered,
    required this.salesPaisa,
    required this.commissionPaisa,
  });

  static HomeTotals? of(Object? value) {
    if (value is! Json) return null;
    return HomeTotals(
      delivered: _int(value['delivered']) ?? 0,
      salesPaisa: _int(value['sales_paisa']) ?? 0,
      commissionPaisa: _int(value['commission_paisa']) ?? 0,
    );
  }

  final int delivered;
  final int salesPaisa;
  final int commissionPaisa;
}

/// The four first steps, in their order.
const List<String> firstSteps = <String>[
  'account',
  'shop_page',
  'product',
  'invites',
];

/// What to do so that a creator can be invited; `live`: nothing, a product is on.
enum SellingState { live, resume, review, draft, post }

@immutable
class SellerHomeAnswer {
  const SellerHomeAnswer({
    this.shopName = '',
    this.category,
    this.setup = const ShopSetup(),
    this.newShop = false,
    this.steps = const <String, bool>{},
    this.invited = 0,
    this.invitesWanted = 3,
    this.needs = const <SellerNeed>[],
    this.selling,
    this.totals,
    this.creators = const <CreatorModel>[],
  });

  factory SellerHomeAnswer.fromJson(Json json) {
    final start = jsonMap(json['start']);
    return SellerHomeAnswer(
      shopName: json['shop_name'] as String? ?? '',
      category: json['category'] as String?,
      setup: ShopSetup.fromJson(jsonMap(json['setup'])),
      newShop: start['new_shop'] == true,
      steps: <String, bool>{
        for (final row in jsonRows(start['steps']))
          if (firstSteps.contains(row['key']))
            row['key'] as String: row['done'] == true,
      },
      invited: _int(start['invited']) ?? 0,
      invitesWanted: _int(start['invites_wanted']) ?? 3,
      needs: <SellerNeed>[
        for (final row in jsonRows(json['needs']))
          if (needKinds.contains(row['kind'])) SellerNeed.fromJson(row),
      ],
      selling: json['selling'] is Json
          ? <String, int>{
              for (final row in (json['selling'] as Json).entries)
                row.key: _int(row.value) ?? 0,
            }
          : null,
      totals: HomeTotals.of(json['totals']),
      creators: <CreatorModel>[
        for (final row in jsonRows(json['creators']))
          CreatorModel.fromExplore(row),
      ],
    );
  }

  final String shopName;
  final String? category;
  final ShopSetup setup;
  final bool newShop;
  final Map<String, bool> steps;
  final int invited;
  final int invitesWanted;
  final List<SellerNeed> needs;

  /// Products by state (`live`, `paused`, `review`, `drafts`); `null` from an older API.
  final Map<String, int>? selling;

  /// Whether the shop has a product to invite creators to now. A step that was done once
  /// stays done; a product that ended or is paused cannot be sold.
  SellingState get sellingNow {
    int of(String key) => selling?[key] ?? 0;
    if (selling == null || of('live') > 0) return SellingState.live;
    if (of('paused') > 0) return SellingState.resume;
    if (of('review') > 0) return SellingState.review;
    return of('drafts') > 0 ? SellingState.draft : SellingState.post;
  }

  /// `null` before the first order through a creator.
  final HomeTotals? totals;
  final List<CreatorModel> creators;
}

/// The shop page step ends with the blue tick: without it nothing can be posted.
enum PageStand { todo, ask, waiting, change, done }

PageStand pageStand(SellerHomeAnswer home) {
  final tick = home.setup.step('blue_tick');
  if (tick == null || tick.done) {
    return home.steps['shop_page'] ?? false ? PageStand.done : PageStand.todo;
  }
  if (tick.waiting) return PageStand.waiting;
  if (tick.locked) return PageStand.todo;
  return home.setup.needsChange ? PageStand.change : PageStand.ask;
}

/// Which of the four steps has the one strong button: the first the shop can do now.
String? mainStep(SellerHomeAnswer home) {
  final step = _firstOpen(home);
  final now = home.sellingNow;
  // Nobody can be invited while no product is live, whatever was posted before.
  if (step != 'invites' || now == SellingState.live) return step;
  return now == SellingState.review ? null : 'product';
}

String? _firstOpen(SellerHomeAnswer home) {
  final page = pageStand(home);
  for (final entry in home.steps.entries) {
    final open = entry.key == 'shop_page'
        ? page != PageStand.done && page != PageStand.waiting
        : !entry.value;
    if (open) return entry.key;
  }
  return null;
}

/// The example of a new shop: a bag, and what its creator gets.
const int examplePricePaisa = 180000;
const int exampleRateBps = 1200;
const int exampleEarnsPaisa = examplePricePaisa * exampleRateBps ~/ 10000;

final sellerFirstProvider = FutureProvider.autoDispose<SellerHomeAnswer>(
  (ref) async => SellerHomeAnswer.fromJson(
    await ref.watch(apiClientProvider).get('/market/seller-home'),
  ),
);

/// What waits for the shop, from `GET /market/seller/counts`: the numbers on the tabs. An
/// older server has no `work` and `payments`.
({int work, int payments, int messages}) tabCounts(Json? counts) => (
  work: _int(counts?['work']) ?? _int(counts?['requests']) ?? 0,
  payments: _int(counts?['payments']) ?? 0,
  messages: _int(counts?['unread']) ?? 0,
);

/// Our fee on the example as the price book has it today; no answer: no number at all.
final exampleFeeProvider = FutureProvider.autoDispose<int?>((ref) async {
  final json = await ref
      .watch(apiClientProvider)
      .get(
        '/fees/quote',
        query: <String, dynamic>{
          'amount': exampleEarnsPaisa,
          'type': 'COMMISSION',
        },
      );
  return _int(json['fee_paisa']);
});
