import 'dart:convert';
import 'dart:io';

import 'package:ecomsbd/data/market/commission.dart';
import 'package:ecomsbd/data/market/deals.dart';
import 'package:ecomsbd/data/market/listings.dart';
import 'package:ecomsbd/data/market/market.dart';
import 'package:flutter_test/flutter_test.dart';

/// QA-02 and QA-06 on the phone: the same money cases as the settlement engine's, and a
/// percent that is offered and shown exactly as typed.
void main() {
  final file = File('../../backend/tests/fixtures/commission_estimates.json');
  final json = jsonDecode(file.readAsStringSync()) as Map<String, dynamic>;
  for (final row in json['cases'] as List<dynamic>) {
    final c = row as Map<String, dynamic>;
    test('QA-02: ${c['name']}', () {
      final expected = c['expect'] as Map<String, dynamic>;
      final out = estimateCommission(
        c['terms'] as Map<String, dynamic>,
        c['price_paisa'] as int,
        units: c['units'] as int? ?? 1,
        deliveredBefore: c['delivered_before'] as int? ?? 0,
        newCustomer: c['new_customer'] as bool? ?? false,
        feeBps: c['fee_bps'] as int? ?? 0,
        priceIsDiscounted: c['price_is_discounted'] as bool? ?? false,
      );
      final commission = expected['commission'] as int;
      final bonus = expected['bonus'] as int? ?? 0;
      expect(out.basePaisa, expected['base']);
      expect(out.commissionPaisa, commission);
      expect(out.bonusPaisa, bonus);
      expect(out.feePaisa, expected['fee'] ?? 0);
      expect(
        out.sellerCostPaisa,
        expected['seller_cost'] ?? commission + bonus,
      );
    });
  }

  test('QA-02: lists, cards and the posting form say the same amounts', () {
    const rows = <(Map<String, dynamic>, int)>[
      (<String, dynamic>{'basis': 'PERCENT', 'rate_bps': 1000}, 10000),
      (
        <String, dynamic>{
          'basis': 'PERCENT',
          'rate_bps': 1000,
          'customer_discount_bps': 1000,
        },
        9000,
      ),
      (
        <String, dynamic>{
          'basis': 'PERCENT',
          'rate_bps': 1000,
          'cap_paisa_per_order': 7000,
        },
        7000,
      ),
      (<String, dynamic>{'basis': 'PERCENT', 'rate_bps': 1250}, 12500),
      (<String, dynamic>{'basis': 'FIXED', 'fixed_paisa_per_unit': 6500}, 6500),
    ];
    for (final (terms, paisa) in rows) {
      expect(earnFromTerms(terms, 100000), paisa);
      final listing = <String, dynamic>{
        'id': 'l1',
        'display_price_paisa': 100000,
        'terms': terms,
      };
      // An older API sends no sum of its own; a newer one's is what is shown.
      expect(MarketListing.fromJson(listing).perDeliveredPaisa, paisa);
      expect(
        MarketListing.fromJson(<String, dynamic>{
          ...listing,
          'per_delivered_paisa': 4321,
        }).perDeliveredPaisa,
        4321,
      );
    }
    expect(
      earnPerOrderPaisa(
        basis: 'PERCENT',
        pricePaisa: 100000,
        discountPct: 10,
        ratePct: 10,
        fixedTaka: 0,
      ),
      9000,
    );
  });

  test('QA-06: the whole text is the percent, to two decimals', () {
    const good = <String, int>{
      '12.5': 1250,
      '১২.৫': 1250,
      '12,5': 1250,
      ' 12.50 ': 1250,
      '12.34': 1234,
      '5': 500,
      '50': 5000,
    };
    for (final MapEntry(key: text, value: bps) in good.entries) {
      expect(percentOffer(text)?['rate_bps'], bps, reason: text);
    }
    for (final text in const <String>[
      '', '12abc', '12.5.6', '0.001', '0', '-5', '1,2.5', '12.', '.5', '12%', //
      '1e1', '4.99', '50.01', '150', '1,250',
    ]) {
      expect(percentOffer(text), isNull, reason: text);
    }
    expect(percentOffer('4', bounds: (min: 300, max: 5000)), isNotNull);
    String shown(int bps) =>
        rateLabel(<String, dynamic>{'basis': 'PERCENT', 'rate_bps': bps});
    expect(shown(1234), '12.34%');
    expect(shown(1205), '12.05%');
    expect(shown(1200), '12%');
  });
}
