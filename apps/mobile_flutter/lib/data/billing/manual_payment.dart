/// A TrxID from bKash / Nagad for an SMS or call pack (V4 WP2.5, fees program P3).
///
/// The server says whether packs are on sale and how this build may pay
/// (`GET /v1/billing/packs`), and re-checks everything on submit. A store build never
/// gets the form: the API client tells the server it is one (`Env.directBuild`,
/// master spec §27.1).
library;

import '../../core/money.dart';

class ManualPaymentSubmission {
  const ManualPaymentSubmission({
    required this.id,
    required this.amount,
    required this.method,
    required this.trxId,
    required this.state,
    this.reason,
    this.refundedAt,
  });

  factory ManualPaymentSubmission.fromJson(Map<String, dynamic> json) =>
      ManualPaymentSubmission(
        id: json['id'] as String,
        amount: Money.fromJson(json['amount'] as Map<String, dynamic>),
        method: json['method'] as String,
        trxId: json['trx_id'] as String,
        state: json['state'] as String,
        reason: json['reason'] as String?,
        refundedAt: json['refunded_at'] as String?,
      );

  final String id;
  final Money amount;
  final String method;
  final String trxId;
  final String state;
  final String? reason;

  /// Set when an online payment was sent back in full.
  final String? refundedAt;
}

/// What the server will store: upper-case, Bangla digits folded, no spaces
/// or dashes.
String cleanTrxId(String raw) =>
    normalizeDigits(raw).replaceAll(RegExp(r'[\s-]+'), '').toUpperCase();

bool isTrxId(String raw) =>
    RegExp(r'^[A-Z0-9]{6,20}$').hasMatch(cleanTrxId(raw));

bool isBdMobile(String raw) => RegExp(
  r'^(?:\+?88)?01[3-9]\d{8}$',
).hasMatch(normalizeDigits(raw).replaceAll(RegExp(r'[\s-]'), ''));

/// The copy key for a refused submit, from the API's `details.code`.
String? manualPaymentRefusalKey(Map<String, dynamic>? details) =>
    switch (details?['code']) {
      'TRX_ID_ALREADY_USED' => 'mp.errUsed',
      'TRX_ID_INVALID' => 'mp.errTrx',
      'MANUAL_PAYMENT_UNAVAILABLE' => 'mp.errUnavailable',
      _ => null,
    };

/// The copy key for how a payment was made. A method this build does not know
/// is never called bKash.
String manualPaymentMethodKey(String method) => switch (method) {
  'BKASH' => 'mp.bkash',
  'NAGAD' => 'mp.nagad',
  'EPS' => 'mp.eps',
  _ => 'mp.other',
};
