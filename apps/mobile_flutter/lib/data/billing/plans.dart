/// Plans, Free's fee and SMS / call credit as the seller sees them (PLANS_PROMPT.md Q3).
///
/// Same meaning and math as the web's `apps/web/lib/plans.ts`. Every number comes from the
/// API (the Pricing Book); this file only compares them.
library;

import 'package:flutter/foundation.dart';

int _int(Object? value) => value is num ? value.toInt() : 0;

/// ৳10,000: the calculator's start when a shop has no deal in 30 days (decision Q-D3).
const int calcDefaultPaisa = 1000000;

/// `amount × bps / 10000`, half up: the API's rounding.
int feeOfPaisa(int paisa, int bps) => (paisa * bps + 5000) ~/ 10000;

/// One plan of the Pricing Book (`PlanTerms`). `starter` is shown as Growth.
@immutable
class Plan {
  const Plan({
    required this.code,
    required this.nameEn,
    required this.nameBn,
    required this.monthlyPaisa,
    required this.yearlyPaisa,
    required this.feeBps,
    required this.sms,
    required this.calls,
    required this.aiParse,
    required this.prioritySupport,
    required this.trialDays,
    required this.onSale,
  });

  static Plan? maybe(Object? json) {
    if (json is! Map<String, dynamic>) return null;
    final code = json['code'];
    if (code is! String ||
        !const <String>{'free', 'starter', 'pro'}.contains(code)) {
      return null;
    }
    return Plan(
      code: code,
      nameEn: json['name_en'] as String? ?? code,
      nameBn: json['name_bn'] as String? ?? code,
      monthlyPaisa: _int(json['price_monthly_paisa']),
      yearlyPaisa: _int(json['price_yearly_paisa']),
      feeBps: _int(json['seller_fee_bps']),
      sms: _int(json['sms_segments']),
      calls: _int(json['auto_calls']),
      aiParse: _int(json['ai_parse_monthly']),
      prioritySupport: json['priority_support'] == true,
      trialDays: _int(json['trial_days']),
      onSale: json['on_sale'] == true,
    );
  }

  static List<Plan> list(Object? json) => <Plan>[
    if (json is List)
      for (final row in json)
        if (Plan.maybe(row) case final Plan plan) plan,
  ];

  final String code;
  final String nameEn;
  final String nameBn;
  final int monthlyPaisa;
  final int yearlyPaisa;
  final int feeBps;
  final int sms;
  final int calls;
  final int aiParse;
  final bool prioritySupport;
  final int trialDays;
  final bool onSale;

  bool get free => code == 'free';
  String name({required bool bangla}) => bangla ? nameBn : nameEn;

  /// A month on this plan for a seller with [dealsPaisa] of creator deals: price + fee.
  int month(int dealsPaisa) => monthlyPaisa + feeOfPaisa(dealsPaisa, feeBps);
}

/// Free and every plan on sale, cheapest first.
List<Plan> choosable(List<Plan> plans) =>
    plans.where((plan) => plan.free || plan.onSale).toList()
      ..sort((a, b) => a.monthlyPaisa.compareTo(b.monthlyPaisa));

/// The plan with the lowest month; on a tie the cheaper one (never an upsell).
Plan? bestPlan(List<Plan> plans, int dealsPaisa) {
  Plan? best;
  for (final plan in choosable(plans)) {
    if (best == null || plan.month(dealsPaisa) < best.month(dealsPaisa)) {
      best = plan;
    }
  }
  return best;
}

/// From which monthly deal value (paisa, rounded up) [dearer] costs less than [cheaper].
int? breakEven(Plan cheaper, Plan dearer) {
  final saved = cheaper.feeBps - dearer.feeBps;
  if (saved <= 0) return null;
  final extra = (dearer.monthlyPaisa - cheaper.monthlyPaisa) * 10000;
  return (extra + saved - 1) ~/ saved;
}

/// What the plan page says at a monthly sum: the cheapest plan, what it saves against
/// Free, and from which sum the next one is cheaper (whole taka, rounded up).
({
  Plan best,
  ({int paisa, Plan than})? saves,
  ({Plan plan, int fromPaisa})? next,
})?
planAdvice(List<Plan> plans, int dealsPaisa) {
  final list = choosable(plans);
  final best = bestPlan(list, dealsPaisa);
  if (best == null) return null;
  final free = list.first;
  final saved = free.month(dealsPaisa) - best.month(dealsPaisa);
  final dearer = list.skip(list.indexOf(best) + 1).firstOrNull;
  final from = dearer == null ? null : breakEven(best, dearer);
  return (
    best: best,
    saves: saved > 0 ? (paisa: saved, than: free) : null,
    next: dearer == null || from == null
        ? null
        : (plan: dearer, fromPaisa: (from + 99) ~/ 100 * 100),
  );
}

/// The save line under a deal's fee: the first plan above the shop's that charges less on
/// this deal than it pays now ([paidPaisa], after any offer). `null` = no line.
({Plan plan, int feePaisa, int savePaisa})? planSaving(
  List<Plan> plans,
  String current,
  int dealPaisa, {
  int? paidPaisa,
}) {
  final list = choosable(plans);
  if (list.isEmpty || dealPaisa <= 0) return null;
  final mine = list.firstWhere(
    (plan) => plan.code == current,
    orElse: () => list.first,
  );
  final now = paidPaisa ?? feeOfPaisa(dealPaisa, mine.feeBps);
  for (final plan in list) {
    if (plan.monthlyPaisa <= mine.monthlyPaisa || plan.feeBps >= mine.feeBps) {
      continue;
    }
    final fee = feeOfPaisa(dealPaisa, plan.feeBps);
    if (now - fee > 0) return (plan: plan, feePaisa: fee, savePaisa: now - fee);
  }
  return null;
}

/// The version that waits for its day: the "From {date}" banner.
@immutable
class PlanNext {
  const PlanNext({
    required this.effectiveFrom,
    required this.feeBps,
    required this.plans,
  });

  static PlanNext? maybe(Object? json) {
    if (json is! Map<String, dynamic>) return null;
    final from = DateTime.tryParse(json['effective_from'] as String? ?? '');
    if (from == null) return null;
    return PlanNext(
      effectiveFrom: from,
      feeBps: _int(json['seller_fee_bps']),
      plans: Plan.list(json['plans']),
    );
  }

  final DateTime effectiveFrom;
  final int feeBps;
  final List<Plan> plans;
}

/// "From {date} the Free fee is 15 % — Growth keeps it at 7 %": only before that day, only
/// when Free's fee goes up, and only while a lower-fee plan is on sale then.
({DateTime date, int freeBps, Plan plan})? feeChange(
  PlanNext? next,
  int nowFreeBps,
  DateTime now,
) {
  if (next == null || !next.effectiveFrom.isAfter(now)) return null;
  final free = next.plans.where((plan) => plan.free).firstOrNull;
  final freeBps = free?.feeBps ?? next.feeBps;
  if (freeBps <= nowFreeBps) return null;
  final plan = choosable(
    next.plans,
  ).where((item) => !item.free && item.feeBps < freeBps).firstOrNull;
  return plan == null
      ? null
      : (date: next.effectiveFrom, freeBps: freeBps, plan: plan);
}

/// `GET /billing/plan-options`.
@immutable
class PlanOptions {
  const PlanOptions({
    required this.plans,
    required this.current,
    required this.status,
    required this.onTrial,
    required this.periodEnd,
    required this.graceUntil,
    required this.source,
    required this.trialReason,
    required this.trialAvailable,
    required this.trialPlan,
    required this.trialDays,
    required this.payWith,
    required this.available,
    required this.accounts,
    required this.dealValue30dPaisa,
    required this.next,
    this.callsOpen = true,
    this.aiOpen = true,
  });

  factory PlanOptions.fromJson(Map<String, dynamic> json) {
    final current = json['current'] as Map<String, dynamic>? ?? const {};
    final trial = json['trial'] as Map<String, dynamic>? ?? const {};
    final features = json['features'] as Map<String, dynamic>? ?? const {};
    return PlanOptions(
      plans: Plan.list(json['plans']),
      current: current['plan'] as String? ?? 'free',
      status: current['status'] as String? ?? 'none',
      onTrial: current['trial'] == true,
      periodEnd: DateTime.tryParse(
        current['period_end'] as String? ?? '',
      )?.toLocal(),
      graceUntil: DateTime.tryParse(
        current['grace_until'] as String? ?? '',
      )?.toLocal(),
      source: current['source'] as String?,
      trialReason: trial['reason'] as String?,
      trialAvailable: trial['available'] == true,
      trialPlan: trial['plan'] as String? ?? 'starter',
      trialDays: _int(trial['days']),
      payWith: json['pay_with'] as String? ?? 'WEB_ONLY',
      available: json['available'] == true,
      accounts: <({String method, String number, String label})>[
        for (final row in json['accounts'] as List? ?? const <dynamic>[])
          if (row is Map<String, dynamic>)
            (
              method: row['method'] as String? ?? '',
              number: row['number'] as String? ?? '',
              label: row['label'] as String? ?? '',
            ),
      ],
      dealValue30dPaisa: _int(json['deal_value_30d_paisa']),
      next: PlanNext.maybe(json['next']),
      callsOpen: features['auto_calls'] != false,
      aiOpen: features['ai_parse'] != false,
    );
  }

  final List<Plan> plans;
  final String current;
  final String status;
  final bool onTrial;
  final DateTime? periodEnd;
  final DateTime? graceUntil;
  final String? source;

  /// NO_TRIAL, ON_PLAN, USED, PHONE or null (it can start now).
  final String? trialReason;
  final bool trialAvailable;
  final String trialPlan;
  final int trialDays;

  /// TRX_ID (direct builds), PLAY (when Play subscriptions work) or WEB_ONLY.
  final String payWith;
  final bool available;
  final List<({String method, String number, String label})> accounts;
  final int dealValue30dPaisa;
  final PlanNext? next;

  /// Whether automatic calls and AI order reading run for this shop today; if not, a
  /// plan's line says "Soon". An older API says nothing, which is not a no.
  final bool callsOpen;
  final bool aiOpen;
}

/// One row of `GET /billing/credits`.
@immutable
class CreditBalance {
  const CreditBalance({
    required this.kind,
    required this.metered,
    required this.planLeft,
    required this.adBonus,
    required this.grants,
    required this.bought,
    required this.totalLeft,
    required this.totalMonth,
    required this.daysLeft,
  });

  factory CreditBalance.fromJson(Map<String, dynamic> json) {
    final sources = json['sources'] as Map<String, dynamic>? ?? const {};
    final plan = sources['plan'] as Map<String, dynamic>? ?? const {};
    return CreditBalance(
      kind: json['kind'] as String? ?? 'SMS',
      metered: json['metered'] == true,
      planLeft: _int(plan['left']),
      adBonus: _int(sources['ad_bonus']),
      grants: _int(sources['grants']),
      bought: _int(sources['bought']),
      totalLeft: json['total_left'] == null ? null : _int(json['total_left']),
      totalMonth: json['total_month'] == null
          ? null
          : _int(json['total_month']),
      daysLeft: json['days_left'] == null ? null : _int(json['days_left']),
    );
  }

  final String kind;
  final bool metered;
  final int planLeft;
  final int adBonus;
  final int grants;
  final int bought;
  final int? totalLeft;
  final int? totalMonth;
  final int? daysLeft;

  bool get sms => kind == 'SMS';

  /// Each source's units left, in the order they are used.
  List<({String source, int units})> get bars => <({String source, int units})>[
    for (final (source, units) in <(String, int)>[
      ('plan', planLeft),
      ('ad_bonus', adBonus),
      ('grants', grants),
      ('bought', bought),
    ])
      if (units > 0) (source: source, units: units),
  ];

  /// free (not counted), empty, low (at or under [lowPct] of the month) or ok.
  String level(int lowPct) {
    final left = totalLeft;
    if (!metered || left == null) return 'free';
    if (left <= 0) return 'empty';
    final month = totalMonth ?? 0;
    if (month > 0 && left * 100 <= lowPct * month) return 'low';
    return 'ok';
  }
}

/// `GET /billing/credits`.
@immutable
class Credits {
  const Credits({required this.lowPct, required this.rows});

  factory Credits.fromJson(Map<String, dynamic> json) => Credits(
    lowPct: _int(json['low_balance_pct']),
    rows: <CreditBalance>[
      for (final row in json['credits'] as List? ?? const <dynamic>[])
        if (row is Map<String, dynamic>) CreditBalance.fromJson(row),
    ],
  );

  final int lowPct;
  final List<CreditBalance> rows;
}
