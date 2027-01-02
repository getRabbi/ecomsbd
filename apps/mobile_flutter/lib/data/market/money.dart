import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_client.dart';
import 'withdraw.dart';

/// V5 Phase M4 on the phone: weekly statements (DIRECT), fee invoices, the
/// creator's receive method and disputes (mirrors
/// `backend/app/api/v1/market_money.py`).
///
/// A seller sees the creator's receive number only on its own unpaid
/// statement (`pay_to`, §3.13); a creator never sees the platform fee.

List<Map<String, dynamic>> _items(Map<String, dynamic> json) =>
    <Map<String, dynamic>>[
      for (final row in (json['items'] as List<dynamic>? ?? const <dynamic>[]))
        row as Map<String, dynamic>,
    ];

DateTime? _at(Object? raw) => raw is String ? DateTime.parse(raw) : null;

int _paisa(Object? raw) => (raw as num?)?.toInt() ?? 0;

/// The seller still has to pay these.
bool canMarkPaid(String state) => state == 'OPEN' || state == 'OVERDUE';

/// The creator can say Received / Not received.
bool canConfirm(String state) =>
    state == 'OPEN' || state == 'OVERDUE' || state == 'PAID_MARKED';

/// Where a seller sends the money, as one line.
String payToLine(Map<String, dynamic>? payTo) {
  if (payTo == null) return '';
  if (payTo['kind'] == 'BANK') {
    return <Object?>[
      payTo['bank_name'],
      payTo['account_name'],
      payTo['account_number'],
      payTo['branch'],
    ].whereType<String>().where((part) => part.isNotEmpty).join(' · ');
  }
  final label = payTo['kind'] == 'NAGAD' ? 'Nagad' : 'bKash';
  return '$label ${payTo['number'] ?? ''}'.trim();
}

/// How a payment was sent, and the name written before its reference (the
/// same names on the web, `lib/market-money.ts`).
const payMethods = <String, String>{
  'BKASH': 'bKash',
  'NAGAD': 'Nagad',
  'ROCKET': 'Rocket',
  'BANK': 'Bank',
  'CASH': 'Cash',
};

/// What the payee checks later: "bKash 8N7A2X". The column holds 40 characters.
String? paidRef(String? method, String reference) {
  final ref = reference.trim().replaceAll(RegExp(r'\s+'), ' ');
  final text = <String>[?payMethods[method], if (ref.isNotEmpty) ref].join(' ');
  if (text.isEmpty) return null;
  return text.length > 40 ? text.substring(0, 40) : text;
}

/// "bKash · TrxID: 8N7A2X"; a bare reference reads "TrxID: 8N7A2X".
String paidLine(String trxRef) {
  final how = payMethods.values
      .where((label) => trxRef == label || trxRef.startsWith('$label '))
      .firstOrNull;
  final ref = how == null ? trxRef : trxRef.substring(how.length).trim();
  return <String>[?how, if (ref.isNotEmpty) 'TrxID: $ref'].join(' · ');
}

@immutable
class Statement {
  const Statement({
    required this.id,
    required this.state,
    required this.amountPaisa,
    required this.grossPaisa,
    required this.clawbackPaisa,
    required this.creditPaisa,
    required this.periodEnd,
    required this.dueAt,
    required this.counterpart,
    this.feePaisa,
    this.trxRef,
    this.settledReason,
    this.checkUntil,
    this.proofUrl,
    this.payTo,
    this.orders = const <String>[],
  });

  factory Statement.fromJson(Map<String, dynamic> json) => Statement(
    id: json['id'] as String,
    state: json['state'] as String? ?? 'OPEN',
    amountPaisa: _paisa(json['amount_paisa']),
    grossPaisa: _paisa(json['gross_paisa']),
    clawbackPaisa: _paisa(json['clawback_paisa']),
    creditPaisa: _paisa(json['credit_paisa']),
    periodEnd: _at(json['period_end']),
    dueAt: _at(json['due_at']),
    counterpart: json['counterpart'] as String? ?? '',
    feePaisa: (json['fee_paisa'] as num?)?.toInt(),
    trxRef: json['trx_ref'] as String?,
    settledReason: json['settled_reason'] as String?,
    checkUntil: _at(json['check_until']),
    proofUrl: json['proof_url'] as String?,
    payTo: json['pay_to'] as Map<String, dynamic>?,
    orders: <String>[
      for (final row
          in (json['commissions'] as List<dynamic>? ?? const <dynamic>[]))
        (row as Map<String, dynamic>)['order_number'] as String? ?? '—',
    ],
  );

  final String id;
  final String state;
  final int amountPaisa;
  final int grossPaisa;
  final int clawbackPaisa;
  final int creditPaisa;
  final DateTime? periodEnd;
  final DateTime? dueAt;
  final String counterpart;
  final int? feePaisa;
  final String? trxRef;
  final String? settledReason;

  /// Said nothing by then: it counts as received. `null`: it waits for an answer.
  final DateTime? checkUntil;

  /// The shop's screenshot of the payment.
  final String? proofUrl;
  final Map<String, dynamic>? payTo;
  final List<String> orders;
}

@immutable
class FeeInvoice {
  const FeeInvoice({
    required this.id,
    required this.month,
    required this.amountPaisa,
    required this.state,
    this.dueAt,
  });

  factory FeeInvoice.fromJson(Map<String, dynamic> json) => FeeInvoice(
    id: json['id'] as String,
    month: json['month'] as String? ?? '',
    amountPaisa: _paisa(json['amount_paisa']),
    state: json['state'] as String? ?? 'OPEN',
    dueAt: _at(json['due_at']),
  );

  final String id;
  final String month;
  final int amountPaisa;
  final String state;
  final DateTime? dueAt;
}

@immutable
class MoneySummary {
  const MoneySummary({
    required this.mode,
    required this.disputesEnabled,
    this.overdue = false,
    this.receiveSet = false,
    this.receiveMasked,
    this.availablePaisa = 0,
    this.payoutFeeBps = 0,
    this.payoutFeePaisa = 0,
    this.balance,
  });

  factory MoneySummary.fromJson(Map<String, dynamic> json) {
    final receive = json['receive_method'] as Map<String, dynamic>?;
    final balance = json['balance'] as Map<String, dynamic>?;
    return MoneySummary(
      mode: json['settlement_mode'] as String? ?? 'DIRECT',
      disputesEnabled: json['disputes_enabled'] as bool? ?? false,
      overdue: json['overdue'] as bool? ?? false,
      receiveSet: receive?['set'] as bool? ?? false,
      receiveMasked: receive?['masked'] as String?,
      availablePaisa: _paisa(balance?['available_paisa']),
      payoutFeeBps: _paisa(balance?['payout_fee_bps']),
      payoutFeePaisa: _paisa(balance?['payout_fee_paisa']),
      balance: balance == null ? null : CreatorBalance.fromJson(balance),
    );
  }

  final String mode;
  final bool disputesEnabled;
  final bool overdue;
  final bool receiveSet;
  final String? receiveMasked;
  final int availablePaisa;

  /// The withdrawal fee today, on the whole available balance.
  final int payoutFeeBps;
  final int payoutFeePaisa;

  /// What the creator may take out, with its state; `null` for a shop.
  final CreatorBalance? balance;

  /// ecomsbd holds the money, so it can be taken out here. Otherwise the shops pay the
  /// creator themselves and no screen offers a withdrawal.
  bool get held => mode == 'ESCROW' && balance != null;
}

/// Where the creator's money goes: the number itself never comes back, only its dots.
@immutable
class ReceiveMethod {
  const ReceiveMethod({
    this.set = false,
    this.kind,
    this.masked,
    this.changedAt,
  });

  factory ReceiveMethod.fromJson(Map<String, dynamic> json) => ReceiveMethod(
    set: json['set'] as bool? ?? false,
    kind: json['kind'] as String?,
    masked: json['masked'] as String?,
    changedAt: _at(json['changed_at']),
  );

  final bool set;
  final String? kind;
  final String? masked;
  final DateTime? changedAt;
}

@immutable
class Dispute {
  const Dispute({
    required this.id,
    required this.kind,
    required this.state,
    required this.summary,
    this.outcome,
  });

  factory Dispute.fromJson(Map<String, dynamic> json) => Dispute(
    id: json['id'] as String,
    kind: json['kind'] as String? ?? '',
    state: json['state'] as String? ?? 'OPEN',
    summary: json['summary'] as String? ?? '',
    outcome: json['outcome'] as String?,
  );

  final String id;
  final String kind;
  final String state;
  final String summary;
  final String? outcome;
}

class MoneyRepository {
  const MoneyRepository(this._api);

  final ApiClient _api;

  Future<MoneySummary> summary() async =>
      MoneySummary.fromJson(await _api.get('/market/money/summary'));

  Future<List<Statement>> statements() async => <Statement>[
    for (final row in _items(await _api.get('/market/statements')))
      Statement.fromJson(row),
  ];

  Future<Statement> statement(String id) async =>
      Statement.fromJson(await _api.get('/market/statements/$id'));

  Future<void> markPaid(String id, {String? trxRef}) async {
    await _api.post(
      '/market/statements/$id/mark-paid',
      body: <String, dynamic>{'trx_ref': trxRef},
    );
  }

  Future<void> received(String id) async {
    await _api.post('/market/statements/$id/received');
  }

  Future<void> notReceived(String id, String summary) async {
    await _api.post(
      '/market/statements/$id/not-received',
      body: <String, dynamic>{'summary': summary},
    );
  }

  Future<List<FeeInvoice>> feeInvoices() async => <FeeInvoice>[
    for (final row in _items(await _api.get('/market/fee-invoices')))
      FeeInvoice.fromJson(row),
  ];

  Future<void> payFee(
    String id, {
    required String method,
    required String payerNumber,
    required String trxId,
  }) async {
    await _api.post(
      '/market/fee-invoices/$id/pay',
      body: <String, dynamic>{
        'method': method,
        'payer_number': payerNumber,
        'trx_id': trxId,
      },
    );
  }

  Future<ReceiveMethod> receiveMethod() async =>
      ReceiveMethod.fromJson(await _api.get('/market/creator/receive-method'));

  Future<ReceiveMethod> saveReceiveMethod(Map<String, dynamic> body) async =>
      ReceiveMethod.fromJson(
        await _api.put('/market/creator/receive-method', body: body),
      );

  Future<List<RailOperation>> railOperations() async => <RailOperation>[
    for (final row in _items(await _api.get('/market/rail-operations')))
      RailOperation.fromJson(row),
  ];

  /// Takes [amountPaisa] out. [key] is one per intent: the same key again is the same
  /// request. The API refuses when its fee is not [feePaisa], and sends the new one.
  Future<RailOperation> withdraw({
    required int amountPaisa,
    required int feePaisa,
    required String key,
  }) async => RailOperation.fromJson(
    await _api.post(
      '/market/payout-requests',
      body: <String, dynamic>{
        'amount_paisa': amountPaisa,
        'request_key': key,
        'expected_fee_paisa': feePaisa,
      },
    ),
  );

  Future<List<Dispute>> disputes() async => <Dispute>[
    for (final row in _items(await _api.get('/market/disputes')))
      Dispute.fromJson(row),
  ];

  Future<void> openDispute({
    required String kind,
    required String summary,
    String? commissionId,
    String? contractId,
  }) async {
    await _api.post(
      '/market/disputes',
      body: <String, dynamic>{
        'kind': kind,
        'summary': summary,
        'commission_id': commissionId,
        'contract_id': contractId,
      },
    );
  }
}

final moneyRepositoryProvider = Provider<MoneyRepository>((ref) {
  return MoneyRepository(ref.watch(apiClientProvider));
});

final moneySummaryProvider = FutureProvider.autoDispose<MoneySummary>((ref) {
  return ref.watch(moneyRepositoryProvider).summary();
});

final receiveMethodProvider = FutureProvider.autoDispose<ReceiveMethod>((ref) {
  return ref.watch(moneyRepositoryProvider).receiveMethod();
});

final railOperationsProvider = FutureProvider.autoDispose<List<RailOperation>>((
  ref,
) {
  return ref.watch(moneyRepositoryProvider).railOperations();
});

final statementsProvider = FutureProvider.autoDispose<List<Statement>>((ref) {
  return ref.watch(moneyRepositoryProvider).statements();
});

final feeInvoicesProvider = FutureProvider.autoDispose<List<FeeInvoice>>((ref) {
  return ref.watch(moneyRepositoryProvider).feeInvoices();
});

final disputesProvider = FutureProvider.autoDispose<List<Dispute>>((ref) {
  return ref.watch(moneyRepositoryProvider).disputes();
});
