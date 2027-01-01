import 'dart:convert';
import 'dart:ui' as ui;

import 'package:ecomsbd/core/photo.dart';
import 'package:ecomsbd/data/hire/explore.dart';
import 'package:ecomsbd/data/market/deals.dart';
import 'package:ecomsbd/data/market/market_v2.dart';
import 'package:ecomsbd/data/market/market_v2_api.dart';
import 'package:ecomsbd/l10n/hire_strings.dart';
import 'package:ecomsbd/l10n/market_v2_strings.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:image/image.dart' as img;

/// The rules of Marketplace V2 that no screen may bend: what is shown, what is left out.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  String key(String key, [Map<String, Object?>? vars]) =>
      <Object>[key, ...?vars?.values.map((v) => '$v')].join('|');

  test('every string has English and Bangla, with the same values in it', () {
    final value = RegExp(r'\{(\w+)');
    for (final (en, bn) in <(Map<String, String>, Map<String, String>)>[
      (marketV2En, marketV2Bn),
      (hireEn, hireBn),
    ]) {
      expect(bn.keys.toSet(), en.keys.toSet());
      for (final entry in en.entries) {
        expect(bn[entry.key]!.trim(), isNotEmpty, reason: entry.key);
      }
    }
    for (final entry in marketV2En.entries) {
      Set<String?> values(String text) => <String?>{
        for (final match in value.allMatches(text)) match[1],
      };
      expect(
        values(entry.value).containsAll(values(marketV2Bn[entry.key]!)),
        isTrue,
        reason: entry.key,
      );
    }
    for (final reason in exploreReasons) {
      expect(hireEn['hire.ex.reason.$reason'], isNotNull, reason: reason);
    }
  });

  test('numbers in short form, and Bangla digits', () {
    expect(shortCount(999, bangla: false), '999');
    expect(shortCount(42600, bangla: false), '42.6K');
    expect(shortCount(999950, bangla: false), '1M');
    expect(shortCount(128400, bangla: true), '১.২৮ লাখ');
    expect(shortCount(42000, bangla: true), '৪২ হাজার');
    expect(percentText(680, bangla: false), '6.8%');
    expect(percentText(9600, bangla: true), '৯৬%');
  });

  test('a card leads with a checked channel; a missing value stays out', () {
    final creator = CreatorModel.fromExplore(const <String, dynamic>{
      'handle': 'rima',
      'display_name': 'Rima Looks',
      'stats': <Map<String, dynamic>>[
        <String, dynamic>{
          'platform': 'tiktok',
          'source': 'L0',
          'median_views': 900000,
        },
        <String, dynamic>{
          'platform': 'youtube',
          'source': 'L1',
          'median_views': 4000,
        },
      ],
      'reviews': 0,
    });
    expect(creator.platform, 'youtube');
    expect(creator.verified, isTrue);
    expect(creator.followers, isNull);
    expect(creator.band, isNull);
    expect(shownPrice(creator), isNull);
  });

  test('the price: the picked format, the reel, else the cheapest', () {
    CreatorModel priced(Map<String, int> prices, {int? from}) =>
        CreatorModel(handle: 'a', name: 'A', prices: prices, fromPaisa: from);
    final two = priced(<String, int>{'SHORT_VIDEO': 500, 'STORY_SET': 200});
    expect(shownPrice(two), (format: 'SHORT_VIDEO', paisa: 500));
    expect(shownPrice(two, format: 'STORY_SET'), (
      format: 'STORY_SET',
      paisa: 200,
    ));
    // Not offered, and never another format's price instead.
    expect(shownPrice(two, format: 'LIVE_SELLING'), (
      format: 'LIVE_SELLING',
      paisa: null,
    ));
    expect(shownPrice(priced(<String, int>{'STORY_SET': 200})), (
      format: 'STORY_SET',
      paisa: 200,
    ));
    expect(shownPrice(priced(<String, int>{}, from: 90)), (
      format: null,
      paisa: 90,
    ));
  });

  test('the usual price: no range, no word', () {
    const range = PriceRange(known: true, lowPaisa: 100, highPaisa: 300);
    expect(fairMark(200, null), isNull);
    expect(fairMark(200, const PriceRange(known: false)), isNull);
    expect(fairMark(120, range), (at: 10, word: 'mv.fair.low'));
    expect(fairMark(200, range), (at: 50, word: 'mv.fair.ok'));
    expect(fairMark(900, range), (at: 100, word: 'mv.fair.high'));
  });

  test('Today: one card says nothing about today, own cards go first', () {
    TodayCard card(String id, {bool mine = false}) =>
        TodayCard.fromJson(<String, dynamic>{
          'id': id,
          'mine': mine,
          'by': const <String, dynamic>{},
        });
    expect(railCards(<TodayCard>[card('a')]), isEmpty);
    expect(railCards(<TodayCard>[card('me', mine: true)]), hasLength(1));
    expect(
      railCards(<TodayCard>[
        card('a'),
        card('me', mine: true),
      ]).map((c) => c.id),
      <String>['me', 'a'],
    );
  });

  test('an automatic card gets its words from the app, a band and no name', () {
    final words = cardWords(
      TodayCard.fromJson(const <String, dynamic>{
        'source': 'AUTO',
        'kind': 'SOLD',
        'params': <String, dynamic>{
          'band': '20+',
          'days': 7,
          'platform': 'FACEBOOK',
        },
      }),
      key,
      bangla: false,
    );
    expect(words.line, 'mv.auto.SOLD|20+');
    expect(words.text, 'mv.auto.SOLD.text|Facebook|7');
  });

  test(
    'seen cards are kept 14 days on this phone; broken storage is empty',
    () {
      final now = DateTime(2026, 12, 28);
      final raw = markSeen(null, 'a', now: now);
      expect(
        readSeen(raw, now: now.add(const Duration(days: 13))).keys,
        <String>['a'],
      );
      expect(readSeen(raw, now: now.add(const Duration(days: 15))), isEmpty);
      expect(readSeen('not json'), isEmpty);
      expect(jsonDecode(markSeen(raw, 'b', now: now)), hasLength(2));
    },
  );

  test('the next set comes at a time of the day, never as a countdown', () {
    final nine = DateTime.utc(2026, 12, 28, 3);
    expect(nextTime(nine, bangla: false), '9 AM');
    expect(nextTime(nine, bangla: true), 'সকাল ৯টা');
    expect(nextIsToday(nine, now: DateTime.utc(2026, 12, 27, 19)), isTrue);
    expect(nextIsToday(nine, now: DateTime.utc(2026, 12, 27, 17)), isFalse);
  });

  test('compare: the better number, none when they are equal', () {
    CompareCard card(int price, int views) => CompareCard(<String, dynamic>{
      'handle': '$price',
      'stats': <Map<String, dynamic>>[
        <String, dynamic>{'platform': 'tiktok', 'followers': price * 10},
      ],
      'median_views': views,
      'deals': <String, dynamic>{
        'SHORT_VIDEO': <String, dynamic>{'total_paisa': price},
      },
    });
    final cards = <CompareCard>[card(500, 10), card(400, 10)];
    final rows = compareRows(cards, compareFormat(cards, null));
    expect(rows.map((r) => r.key), <CompareKey>[
      CompareKey.price,
      CompareKey.followers,
      CompareKey.views,
    ]);
    expect(rows.first.best, <bool>[false, true]);
    expect(rows[1].values, <int>[5000, 4000]);
    expect(rows[1].best, <bool>[true, false]);
    expect(rows.last.best, <bool>[false, false]);
  });

  test('the jobs of both Homes: only real ones, in the order to do them', () {
    expect(sellerNeeds(const <String, dynamic>{}), isEmpty);
    expect(
      sellerNeeds(
        <String, dynamic>{'to_ship': 3, 'unread': 2, 'to_check': 0},
        statementsDue: 1,
        toReview: 4,
      ),
      <OpenJob>[
        (key: 'ship', count: 3),
        (key: 'statement', count: 1),
        (key: 'messages', count: 2),
        (key: 'reviews', count: 4),
      ],
    );
    expect(
      creatorJobs(<String, dynamic>{
        'invites': 1,
        'drafts': 2,
      }, toReview: 1).map((job) => job.key),
      <String>['draft', 'invite', 'review'],
    );
  });

  test('a draft is late, today, tomorrow or on a day, as it is in Dhaka', () {
    final now = DateTime.utc(2026, 12, 28, 10);
    expect(draftDue(null, now), 'open');
    expect(draftDue(now.subtract(const Duration(hours: 1)), now), 'late');
    expect(draftDue(DateTime.utc(2026, 12, 28, 17, 59), now), 'today');
    expect(draftDue(DateTime.utc(2026, 12, 28, 18, 1), now), 'tomorrow');
    expect(draftDue(DateTime.utc(2026, 12, 30, 1), now), 'on');
  });

  test('the money: the step nearest to the creator leads', () {
    final now = DateTime.utc(2026, 12, 28);
    EarningsSummary money(Map<String, List<int>> buckets) =>
        EarningsSummary.fromJson(<String, dynamic>{
          'buckets': <String, dynamic>{
            for (final MapEntry(:key, :value) in buckets.entries)
              key: <String, dynamic>{
                'count': value.first,
                'amount_paisa': value.last,
              },
          },
          'next_releases': const <Map<String, dynamic>>[
            <String, dynamic>{
              'hold_until': '2026-12-30T01:00:00Z',
              'amount_paisa': 1,
            },
          ],
        });
    expect(
      currentStep(moneyPipeline(money(const <String, List<int>>{}), now)),
      isNull,
    );
    final held = moneyPipeline(
      money(const <String, List<int>>{
        'on_hold': <int>[2, 700],
        'paid': <int>[5, 900],
      }),
      now,
    );
    expect(currentStep(held)!.step, MoneyStep.hold);
    expect(currentStep(held)!.safeInDays, 3);
  });

  test("with escrow Home shows the balance, not the orders' sums", () {
    final now = DateTime.utc(2026, 12, 27, 12);
    EarningsSummary money(String mode, int available) =>
        EarningsSummary.fromJson(<String, dynamic>{
          'settlement_mode': mode,
          'buckets': const <String, dynamic>{
            'due': <String, dynamic>{'count': 3, 'amount_paisa': 9000},
            'on_hold': <String, dynamic>{'count': 1, 'amount_paisa': 700},
          },
          'balance': <String, dynamic>{
            'available_paisa': available,
            'paid_total_paisa': 550100,
          },
        });
    final held = homeSteps(money('ESCROW', 376420), now);
    expect(held.map((s) => s.paisa), <int>[0, 700, 376420, 550100]);
    expect(currentStep(held)!.step, MoneyStep.due);
    // Nothing to withdraw: the money on hold leads.
    expect(
      currentStep(homeSteps(money('ESCROW', 0), now))!.step,
      MoneyStep.hold,
    );
    // Shops pay straight: the balance is not looked at.
    final direct = homeSteps(money('DIRECT', 376420), now);
    expect(direct.map((s) => s.paisa), <int>[0, 700, 9000, 0]);
    expect(direct.any((s) => s.held), isFalse);
  });

  test('the search asks only for what was picked; money goes in paisa', () {
    expect(const CreatorSearch().query, <String, dynamic>{
      'sort': 'recommended',
      'limit': 24,
    });
    expect(
      const CreatorSearch(
        q: ' rima ',
        verified: true,
        maxPriceTaka: 5000,
        priceFormat: 'STORY_SET',
      ).query,
      <String, dynamic>{
        'q': 'rima',
        'verified': true,
        'sort': 'recommended',
        'max_price_paisa': 500000,
        'limit': 24,
      },
    );
    expect(const CreatorSearch(niche: 'beauty').plain, isFalse);
  });

  test('the words a creator posts carry the link and the code', () {
    expect(
      shareCaption('Saree', 'mim1', promo: 'MIM5', bangla: false),
      'Saree — order here: https://ecomsbd.com/go/mim1 · Code: MIM5',
    );
    expect(
      shareCaption('শাড়ি', 'mim1', promo: null, bangla: true),
      'শাড়ি — অর্ডার করুন এখানে: https://ecomsbd.com/go/mim1',
    );
  });

  testWidgets('a photo is redrawn to fit, without where it was taken', (
    tester,
  ) async {
    await tester.runAsync(() async {
      final source = img.Image(width: 1600, height: 1000)
        ..clear(img.ColorRgb8(200, 40, 40))
        ..exif.imageIfd['Make'] = 'Test camera';
      final bytes = img.encodeJpg(source);
      expect(latin1.decode(bytes), contains('Test camera'));

      final made = (await redrawPhoto(bytes))!;
      expect(made.length, lessThanOrEqualTo(maxPhotoBytes));
      expect(latin1.decode(made), isNot(contains('Test camera')));
      final codec = await ui.instantiateImageCodec(made);
      final image = (await codec.getNextFrame()).image;
      expect((image.width, image.height), (1080, 675));

      expect(await redrawPhoto(Uint8List.fromList(<int>[1, 2, 3])), isNull);
    });
  });
}
