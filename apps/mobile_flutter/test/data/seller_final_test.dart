import 'dart:io';

import 'package:ecomsbd/core/money.dart';
import 'package:ecomsbd/data/billing/plans.dart';
import 'package:ecomsbd/data/hire/work.dart';
import 'package:ecomsbd/data/market/analytics.dart';
import 'package:ecomsbd/data/market/listings.dart';
import 'package:ecomsbd/data/market/market_v2.dart';
import 'package:ecomsbd/data/market/market_v2_api.dart';
import 'package:ecomsbd/data/seller/analytics.dart';
import 'package:ecomsbd/data/seller/chats.dart';
import 'package:ecomsbd/data/seller/creators.dart';
import 'package:ecomsbd/data/seller/home.dart';
import 'package:ecomsbd/data/seller/jobs.dart';
import 'package:ecomsbd/data/seller/orders.dart';
import 'package:ecomsbd/data/seller/payments.dart';
import 'package:ecomsbd/data/seller/post.dart';
import 'package:ecomsbd/data/seller/settings.dart';
import 'package:ecomsbd/features/seller/find_filters.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/app_strings_data.dart';
import 'package:ecomsbd/l10n/seller_final_strings.dart';
import 'package:flutter_test/flutter_test.dart';

/// Seller app final on the phone: the rules behind the screens, the same cases as the web's
/// `tests/seller-*.test.mjs`. All names are made up.

typedef J = Map<String, dynamic>;

final DateTime _now = DateTime.utc(2027, 1, 1, 6);
const String _later = '2027-01-03T12:00:00Z';
const String _before = '2026-12-30T12:00:00Z';

/// The app's own `mv`, without a screen.
Tr _tr(AppLocale locale) => (key, [vars]) {
  final bangla = locale == AppLocale.bn;
  return AppStrings(locale).t(key, <String, Object?>{
    for (final MapEntry(:key, :value)
        in (vars ?? const <String, Object?>{}).entries)
      key: bangla && value is num ? inDigits(value, bangla: true) : value,
  });
};

String _taka(int paisa, AppLocale locale) =>
    inDigits(Money(paisa).format(), bangla: locale == AppLocale.bn);

String _day(DateTime at, AppLocale locale) =>
    inDigits(at.toUtc().day, bangla: locale == AppLocale.bn);

/// Words without a hole, a bare key, or Latin digits in Bangla.
void _said(String text, AppLocale locale, String what) {
  expect(text, isNotEmpty, reason: '$what ${locale.name}');
  expect(text, isNot(matches(RegExp(r'[{}]|\bs\.\w+\.'))), reason: what);
  if (locale == AppLocale.bn) {
    expect(text, isNot(matches(RegExp('[0-9]'))), reason: '$what: $text');
  }
}

// ---------------------------------------------------------------------- jobs ---

HireRow _job(String state, [J more = const <String, dynamic>{}]) =>
    HireRow(<String, dynamic>{
      'id': state,
      'state': state,
      'format': 'SHORT_VIDEO',
      'protection': 'DIRECT_UNPROTECTED',
      'draft_due_at': _later,
      ...more,
    });

J _owed(String kind, {String state = 'DUE', String due = _later}) =>
    <String, dynamic>{
      'owed': <String, dynamic>{
        'kind': kind,
        'amount_paisa': 100000,
        'state': state,
        'due_at': due,
      },
    };

// ------------------------------------------------------------------ payments ---

PayRow _pay({
  J more = const <String, dynamic>{},
  String? kind = 'BKASH',
  String name = 'Nodi',
}) => PayRow.fromJson(<String, dynamic>{
  'kind': 'WEEK',
  'id': 'a',
  'orders': 2,
  'creator': <String, dynamic>{
    'name': name,
    'handle': name.toLowerCase(),
    'pay_to_kind': kind,
  },
  'gross_paisa': 60000,
  'credit_paisa': 0,
  'taken_off_paisa': 0,
  'amount_paisa': 60000,
  'state': 'DUE',
  'due_at': '2027-01-08T06:00:00Z',
  'days_late': 0,
  ...more,
});

PaySay _paySay(AppLocale locale) => PaySay(
  t: _tr(locale),
  money: (paisa) => _taka(paisa, locale),
  day: (at) => _day(at, locale),
);

void main() {
  group('jobs', () {
    test('every state is on one step with one thing to do', () {
      final cases = <(String, J, int?, String, String, bool)>[
        (
          'OFFERED',
          <String, dynamic>{'respond_by': _later},
          0,
          'offer',
          'open',
          false,
        ),
        (
          'ACCEPTED',
          <String, dynamic>{'protection': 'ESCROW', 'fund_by': _later},
          0,
          'fund',
          'fund',
          true,
        ),
        ('ACCEPTED', _owed('ADVANCE'), 0, 'advance', 'pay', true),
        (
          'ACCEPTED',
          _owed('ADVANCE', state: 'MARKED'),
          0,
          'advanceSent',
          'message',
          false,
        ),
        ('ACCEPTED', <String, dynamic>{}, 1, 'start', 'message', false),
        ('FUNDED', <String, dynamic>{}, 1, 'draft', 'message', false),
        ('CONFIRMED', <String, dynamic>{}, 1, 'draft', 'message', false),
        (
          'IN_PROGRESS',
          <String, dynamic>{'draft_due_at': _before},
          1,
          'draftLate',
          'message',
          false,
        ),
        (
          'REVISION_REQUESTED',
          <String, dynamic>{},
          1,
          'change',
          'message',
          false,
        ),
        (
          'DRAFT_SUBMITTED',
          <String, dynamic>{'review_due_at': _later},
          2,
          'review',
          'watch',
          true,
        ),
        (
          'DRAFT_APPROVED',
          <String, dynamic>{'publish_due_at': _later},
          3,
          'post',
          'message',
          false,
        ),
        (
          'DRAFT_APPROVED',
          <String, dynamic>{'publish_due_at': _before},
          3,
          'postLate',
          'message',
          false,
        ),
        (
          'DRAFT_APPROVED',
          <String, dynamic>{},
          3,
          'postSoon',
          'message',
          false,
        ),
        (
          'DRAFT_APPROVED',
          <String, dynamic>{'deliverable_state': 'FILES_DELIVERED'},
          3,
          'filesIn',
          'open',
          false,
        ),
        (
          'PUBLISHED',
          <String, dynamic>{'deliverable_state': 'FIX_NEEDED'},
          3,
          'fix',
          'message',
          false,
        ),
        (
          'PUBLISHED',
          <String, dynamic>{'seller_confirm_due_at': _later},
          3,
          'check',
          'check',
          true,
        ),
        ('PUBLISHED', <String, dynamic>{}, 3, 'live', 'open', false),
        ('MEASURING', <String, dynamic>{}, 4, 'count', 'open', false),
        (
          'MEASURING',
          <String, dynamic>{'settles_at': _later},
          4,
          'countTo',
          'open',
          false,
        ),
        ('DISPUTED', <String, dynamic>{}, 4, 'dispute', 'open', false),
        ('SETTLED', _owed('FINAL'), 4, 'pay', 'pay', true),
        ('SETTLED', _owed('FINAL', due: _before), 4, 'payLate', 'pay', true),
        (
          'SETTLED',
          _owed('FINAL', state: 'MARKED'),
          4,
          'paySent',
          'open',
          false,
        ),
        ('SETTLED', <String, dynamic>{}, 5, 'done', 'open', false),
        ('RESOLVED', <String, dynamic>{}, 5, 'done', 'open', false),
        ('DECLINED', <String, dynamic>{}, null, 'declined', 'open', false),
        ('EXPIRED', <String, dynamic>{}, null, 'expired', 'open', false),
        ('CANCELLED', <String, dynamic>{}, null, 'cancelled', 'open', false),
        // Called off after an approved draft: what is owed still stands on the list.
        ('CANCELLED', _owed('FINAL'), 4, 'pay', 'pay', true),
      ];
      for (final (state, more, at, line, act, mine) in cases) {
        final now = jobNow(_job(state, more), _now);
        expect(
          (now.at, now.line, now.act, now.mine),
          (at, line, act, mine),
          reason: '$state $more',
        );
        for (final key in <String>['s.job.line.$line', 's.job.do.$act']) {
          expect(englishStrings[key], isNotNull, reason: key);
          expect(banglaStrings[key], isNotNull, reason: key);
        }
        // A sentence with a day in it always has one.
        if (englishStrings['s.job.line.$line']!.contains('{when}')) {
          expect(now.due, isNotNull, reason: state);
        }
      }
      expect(jobSteps, hasLength(5));
    });

    test("the shop's turn comes first, then the nearest day", () {
      final sorted = sortJobs(<HireRow>[
        _job('SETTLED'),
        _job('IN_PROGRESS'),
        _job('DRAFT_SUBMITTED', <String, dynamic>{'review_due_at': _later}),
        _job('CANCELLED', <String, dynamic>{
          'id': 'owes',
          ..._owed('FINAL', due: _before),
        }),
        _job('DECLINED'),
      ], _now);
      expect(sorted.running.map((job) => job.hire.id), <String>[
        'owes',
        'DRAFT_SUBMITTED',
        'IN_PROGRESS',
      ]);
      expect(sorted.finished.map((job) => job.hire.id), <String>[
        'SETTLED',
        'DECLINED',
      ]);
    });

    test('notes stand in the order of the video and go along', () {
      DraftNote note(
        String id,
        int? at, {
        int round = 1,
        String side = 'SELLER',
      }) => DraftNote.fromJson(<String, dynamic>{
        'id': id,
        'round': round,
        'at_seconds': at,
        'body': id,
        'side': side,
        'created_at': _before,
      });
      final notes = notesOf(<DraftNote>[
        note('end', null),
        note('late', 40),
        note('early', 5),
        note('old', 1, round: 0),
        note('theirs', 6, side: 'CREATOR'),
      ], 1);
      expect(notes.map((one) => one.id), <String>[
        'early',
        'theirs',
        'late',
        'end',
      ]);
      expect(
        changeText(notes, ' And louder '),
        '0:05 early\n0:40 late\nend\nAnd louder',
      );
      expect(changeText(const <DraftNote>[], 'a' * 1200), hasLength(1000));
      expect(
        <String>['0:12', '12', '1:05', '1:75', 'x', ''].map(secondsOf),
        <int?>[12, 12, 65, null, null, null],
      );
    });

    test('a draft plays only from a place the app knows', () {
      for (final url in <String>[
        'https://www.youtube.com/shorts/abcdefghijk',
        'https://youtu.be/abcdefghijk?t=3',
        'https://m.youtube.com/watch?v=abcdefghijk',
      ]) {
        expect(playable(url).youtube, 'abcdefghijk', reason: url);
      }
      expect(playable('https://files.example.com/draft.mp4').file, isTrue);
      for (final no in <String?>[
        null,
        '',
        'nonsense',
        'http://youtu.be/abcdefghijk',
        'javascript:alert(1)',
        'https://drive.google.com/file/d/1/view',
        'https://youtube.com.evil.example/watch?v=abcdefghijk',
      ]) {
        expect(playable(no), (youtube: null, file: false), reason: '$no');
      }
    });

    test(
      'products: a live one that runs out says so; ended ones stand last',
      () {
        J item(String status, [int? stock]) => <String, dynamic>{
          'status': status,
          'results': <String, dynamic>{'stock': ?stock},
        };
        expect(
          <J>[
            item('ACTIVE'),
            item('ACTIVE', 6),
            item('ACTIVE', 5),
            item('ACTIVE', 0),
            item('PAUSED', 0),
            item('ENDED'),
          ].map(productState),
          <String>['on', 'on', 'low', 'out', 'paused', 'ended'],
        );
        expect(
          sortProducts(<J>[
            item('ENDED'),
            item('PAUSED'),
            item('ACTIVE'),
          ]).map((one) => one['status']),
          <String>['ACTIVE', 'PAUSED', 'ENDED'],
        );
      },
    );
  });

  group('payments', () {
    test('every state says who, what and when', () {
      final rows = <PayState, PayRow>{
        PayState.due: _pay(),
        PayState.late: _pay(more: <String, dynamic>{'days_late': 3}),
        PayState.sent: _pay(
          more: <String, dynamic>{
            'state': 'SENT',
            'check_until': '2027-01-09T06:00:00Z',
          },
        ),
        PayState.got: _pay(
          more: <String, dynamic>{
            'state': 'GOT',
            'confirmed_at': '2027-01-07T06:00:00Z',
          },
        ),
        PayState.refused: _pay(
          more: <String, dynamic>{
            'state': 'REFUSED',
            'refused': true,
            'answer_by': '2027-01-06T06:00:00Z',
          },
        ),
        PayState.noNumber: _pay(kind: null),
        PayState.cameBack: _pay(
          more: <String, dynamic>{
            'taken_off_paisa': 12000,
            'amount_paisa': 48000,
          },
        ),
      };
      expect(rows.keys.toSet(), PayState.values.toSet());
      for (final MapEntry(key: state, value: row) in rows.entries) {
        expect(payState(row), state);
        for (final locale in AppLocale.values) {
          final words = payWords(row, _paySay(locale));
          _said(words.title, locale, state.name);
          _said(words.line, locale, state.name);
        }
      }
      String line(PayState state, AppLocale locale) =>
          payWords(rows[state]!, _paySay(locale)).line;
      expect(
        line(PayState.late, AppLocale.en),
        contains('3 days late. New creators cannot join'),
      );
      expect(line(PayState.late, AppLocale.bn), contains('৩ দিন দেরি'));
      expect(
        line(PayState.cameBack, AppLocale.en),
        contains('৳600 minus ৳120'),
      );
      expect(line(PayState.cameBack, AppLocale.bn), contains('৳৬০০ থেকে ৳১২০'));
    });

    test(
      'a job payment stops nobody and is paid again when it did not come',
      () {
        J part([J more = const <String, dynamic>{}]) => <String, dynamic>{
          'kind': 'JOB',
          'title': 'A reel',
          'part': 'FINAL',
          'orders': 0,
          ...more,
        };
        String line(J more) =>
            payWords(_pay(more: more), _paySay(AppLocale.en)).line;
        expect(
          line(part(<String, dynamic>{'days_late': 2})),
          isNot(contains('New creators')),
        );
        expect(
          line(part(<String, dynamic>{'state': 'SENT'})),
          englishStrings['s.pay.on.sentJob']!.replaceAll('{name}', 'Nodi'),
        );
        expect(
          line(part(<String, dynamic>{'refused': true})),
          contains('pay it again'),
        );
        expect(
          line(<String, dynamic>{
            'state': 'GOT',
            'auto_confirmed': true,
            'confirmed_at': '2027-01-07T06:00:00Z',
          }),
          contains('No answer in 7 days'),
        );
      },
    );

    test('the block says why, and paying the last late one lifts it', () {
      final late = _pay(more: <String, dynamic>{'id': 'late', 'days_late': 3});
      final other = _pay(
        name: 'Rima',
        more: <String, dynamic>{
          'id': 'other',
          'days_late': 1,
          'amount_paisa': 40000,
        },
      );
      SellerPayments data(List<PayRow> rows, {int billLate = 0}) =>
          SellerPayments(
            toPay: rows,
            billMonth: billLate > 0 ? '2026-11-01' : null,
            billPaisa: billLate > 0 ? 75000 : 0,
            billDaysLate: billLate,
          );
      String words(SellerPayments data, [AppLocale locale = AppLocale.en]) =>
          blockWords(blockedBy(data)!, _paySay(locale));
      expect(blockedBy(data(<PayRow>[_pay()])), isNull);
      expect(
        blockedBy(
          data(<PayRow>[
            _pay(more: <String, dynamic>{'kind': 'JOB', 'days_late': 9}),
          ]),
        ),
        isNull,
      );
      expect(
        words(data(<PayRow>[late])),
        'New creators cannot join your products until Nodi’s ৳600 is paid.',
      );
      expect(
        words(data(<PayRow>[late, other])),
        endsWith('the 2 late payments, ৳1,000, are paid.'),
      );
      expect(
        words(data(const <PayRow>[], billLate: 16)),
        endsWith('until the ecomsbd bill of ৳750 is paid.'),
      );
      expect(
        words(data(<PayRow>[late], billLate: 16)),
        endsWith('Nodi’s ৳600 is paid and the ecomsbd bill of ৳750 is paid.'),
      );
      _said(
        words(data(<PayRow>[late, other], billLate: 16), AppLocale.bn),
        AppLocale.bn,
        'block',
      );
      expect(blockedBy(data(<PayRow>[late]), without: 'late'), isNull);
      expect(
        blockedBy(data(<PayRow>[late, other]), without: 'late')!.paisa,
        40000,
      );
      final noNumber = _pay(kind: null, more: <String, dynamic>{'id': 'x'});
      expect(nextToPay(<PayRow>[late, noNumber, other], 'late')!.id, 'other');
      expect(nextToPay(<PayRow>[late], 'late'), isNull);
    });

    test('the TrxID by method, typed in Bangla or pasted with spaces', () {
      expect(trxText('BKASH', ' ৯hk4 t7q2lm '), '9HK4T7Q2LM');
      expect(trxText('BANK', 'ft-2701 0055'), 'FT-27010055');
      for (final method in <String>['BKASH', 'NAGAD']) {
        expect(
          <String>[
            '',
            '9HK4',
            '9HK4T7Q2LM',
          ].map((text) => trxNote(method, text)),
          <String>['hint', 'wrong', 'ok'],
        );
        expect(trxOk(method, 'FT-27010055'), isFalse);
      }
      expect(trxOk('BANK', 'FT-27010055'), isTrue);
      expect(trxNote('BANK', 'FT'), 'wrongBank');
      expect(trxOk('CASH', ''), isTrue);
      expect(referenceOf('CASH', 'X'), 'Cash');
      expect(referenceOf('BKASH', '9HK4T7Q2LM'), 'bKash 9HK4T7Q2LM');
      expect(phoneText('01800000412'), '01800 000 412');
      expect(phoneText('1234-5678'), '1234-5678');
    });
  });

  group('home', () {
    NeedSay say(AppLocale locale) => NeedSay(
      t: _tr(locale),
      bangla: locale == AppLocale.bn,
      money: (paisa) => _taka(paisa, locale),
      short: (n) => shortCount(n, bangla: locale == AppLocale.bn),
      day: (at) => _day(at, locale),
      weekday: (at) => _day(at, locale),
      time: (at) => _day(at, locale),
    );

    test('every need says what, why now and what to do', () {
      for (final locale in AppLocale.values) {
        for (final kind in needKinds) {
          for (final count in <int>[1, 3]) {
            final words = needWords(
              SellerNeed(
                kind: kind,
                count: count,
                titleEn: 'Saree',
                titleBn: 'শাড়ি',
                amountPaisa: 45600,
                dueAt: DateTime.utc(2027, 1, 4),
                name: 'Samira',
                views: 41000,
              ),
              say(locale),
              _now,
            );
            for (final text in <String>[
              words.title,
              words.detail,
              words.action,
            ]) {
              _said(text, locale, '$kind × $count');
            }
            expect(words.late, isFalse);
          }
        }
      }
      final late = needWords(
        const SellerNeed(
          kind: 'PAY',
          name: 'Samira',
          amountPaisa: 45600,
          daysLate: 3,
        ),
        say(AppLocale.en),
        _now,
      );
      expect(late.title, 'Pay Samira ৳456');
      expect(late.detail, '3 days late');
      expect(late.late, isTrue);
    });

    test('a shop page: one next step, what is left stands first', () {
      final setup = ShopSetup.fromJson(<String, dynamic>{
        'score': 70,
        'steps': <J>[
          for (final key in shopStepKeys)
            <String, dynamic>{
              'key': key,
              'gain': 10,
              'done': key != 'cover' && key != 'blue_tick',
              'locked': key == 'blue_tick',
            },
          const <String, dynamic>{'key': 'from_a_newer_api', 'done': false},
        ],
      });
      expect(setup.steps, hasLength(shopStepKeys.length));
      expect(setup.next!.key, 'cover');
      expect(setup.left, 2);
      expect(shopRows(setup).take(2).map((row) => row.part), <String>[
        'cover',
        'tick',
      ]);
      expect(
        <String>['logo', 'page_or_website', 'blue_tick'].map(partOf),
        <String>['who', 'page', 'tick'],
      );
    });

    test('the first steps: one strong button, and the tick decides', () {
      SellerHomeAnswer home({
        bool page = false,
        bool product = false,
        J tick = const <String, dynamic>{},
        String? status,
        J? selling,
      }) => SellerHomeAnswer.fromJson(<String, dynamic>{
        'selling': ?selling,
        'setup': <String, dynamic>{
          'status': status,
          'steps': <J>[
            <String, dynamic>{'key': 'blue_tick', ...tick},
          ],
        },
        'start': <String, dynamic>{
          'new_shop': true,
          'steps': <J>[
            const <String, dynamic>{'key': 'account', 'done': true},
            <String, dynamic>{'key': 'shop_page', 'done': page},
            <String, dynamic>{'key': 'product', 'done': product},
            const <String, dynamic>{'key': 'invites', 'done': false},
          ],
        },
      });
      const ticked = <String, dynamic>{'done': true};
      const locked = <String, dynamic>{'locked': true};
      const waiting = <String, dynamic>{'waiting': true};
      expect(pageStand(home(tick: locked)), PageStand.todo);
      expect(pageStand(home()), PageStand.ask);
      expect(pageStand(home(status: 'DECLINED')), PageStand.change);
      expect(pageStand(home(tick: waiting)), PageStand.waiting);
      expect(pageStand(home(page: true, tick: ticked)), PageStand.done);
      expect(mainStep(home(tick: locked)), 'shop_page');
      expect(mainStep(home(tick: waiting)), 'product');
      expect(
        mainStep(home(page: true, tick: ticked, product: true)),
        'invites',
      );

      // A product that ended keeps its step, and no creator can be invited to it.
      SellerHomeAnswer posted(J selling) =>
          home(page: true, tick: ticked, product: true, selling: selling);
      for (final (J selling, SellingState now, String? step)
          in <(J, SellingState, String?)>[
            (<String, dynamic>{'live': 1}, SellingState.live, 'invites'),
            (<String, dynamic>{'paused': 1}, SellingState.resume, 'product'),
            (<String, dynamic>{'review': 1}, SellingState.review, null),
            (<String, dynamic>{'drafts': 2}, SellingState.draft, 'product'),
            (<String, dynamic>{'live': 0}, SellingState.post, 'product'),
          ]) {
        expect(posted(selling).sellingNow, now);
        expect(mainStep(posted(selling)), step);
        expect(posted(selling).steps['product'], isTrue);
      }
    });

    test('the numbers on the tabs, also from an older API', () {
      expect(tabCounts(null), (work: 0, payments: 0, messages: 0));
      expect(tabCounts(<String, dynamic>{'requests': 2, 'unread': 3}), (
        work: 2,
        payments: 0,
        messages: 3,
      ));
      expect(
        tabCounts(<String, dynamic>{'work': 4, 'requests': 2, 'payments': 1}),
        (work: 4, payments: 1, messages: 0),
      );
    });
  });

  group('creators', () {
    test('D8: the goal decides the price, the order and the filters', () {
      const asked = CreatorSearch(
        q: 'saree',
        niche: 'beauty',
        sort: 'lowest_price',
        maxPriceTaka: 2200,
        minFollowers: 1000,
      );
      final sell = findSearch(asked, goal: sellGoal, tab: 'you').query;
      expect(sell['sort'], 'recommended');
      for (final key in <String>[
        'format',
        'price_format',
        'max_price_paisa',
        'working',
        'new',
      ]) {
        expect(sell, isNot(contains(key)));
      }
      expect(sell['min_followers'], 1000);
      final paid = findSearch(asked, goal: 'SHORT_VIDEO', tab: 'working').query;
      expect(paid, containsPair('sort', 'lowest_price'));
      expect(paid, containsPair('price_format', 'SHORT_VIDEO'));
      expect(paid, containsPair('format', 'SHORT_VIDEO'));
      expect(paid, containsPair('max_price_paisa', 220000));
      expect(paid, containsPair('working', true));
      expect(
        findSearch(asked, goal: sellGoal, tab: 'new').query,
        containsPair('new', true),
      );
      expect(filtersOn(asked), 4);
      expect(filtersOn(const CreatorSearch(sort: 'new')), 0);
      expect(withWords(asked, '').q, isEmpty);
      expect(withWords(asked, '').niche, 'beauty');
      for (final sort in sortsFor('SHORT_VIDEO')) {
        expect(englishStrings[findSorts[sort]], isNotNull, reason: sort);
      }
    });

    OfferQuote quote([J more = const <String, dynamic>{}]) =>
        OfferQuote(<String, dynamic>{
          'funding_paisa': 200000,
          'total_paisa': 214000,
          'max_advance_paisa': 100000,
          'protection': 'DIRECT_UNPROTECTED',
          ...more,
        });

    test('D11: what is sent is what is shown', () {
      const offer = JobOffer(
        packageId: 'p1',
        words: '  Show the border ',
        advanceBps: 2500,
        consent: true,
      );
      expect(
        offerBody(
          'nodi',
          offer,
          quote(),
          days: 4,
          now: DateTime.utc(2026, 12, 31, 20),
        ),
        <String, dynamic>{
          'creator_handle': 'nodi',
          'package_id': 'p1',
          'rush': false,
          'instructions': 'Show the border',
          // 31 December 20:00 UTC is already 1 January in Dhaka.
          'draft_due': '2027-01-05',
          'listing_id': null,
          'accept_unprotected': true,
          'advance_bps': 2500,
          'total_paisa': 214000,
        },
      );
      expect(quote().part(2500), 50000);
      final held = quote(<String, dynamic>{
        'protection': 'ESCROW',
        'max_advance_paisa': 0,
      });
      expect(
        offerBody('nodi', offer, held, days: 4, now: _now)['advance_bps'],
        0,
      );
    });

    test('an offer says what it still lacks', () {
      const offer = JobOffer(packageId: 'p1');
      OfferLacks? lacks(
        JobOffer offer,
        OfferQuote? quote, {
        bool product = false,
      }) => missingIn(offer, quote, needsProduct: product);
      expect(lacks(offer, null), OfferLacks.price);
      expect(lacks(offer, null, product: true), OfferLacks.product);
      expect(lacks(offer, quote()), OfferLacks.consent);
      expect(lacks(offer.copyWith(consent: true), quote()), isNull);
      expect(
        lacks(
          offer.copyWith(consent: true),
          quote(<String, dynamic>{'problem': 'PLAN'}),
        ),
        OfferLacks.price,
      );
      expect(
        lacks(offer, quote(<String, dynamic>{'protection': 'ESCROW'})),
        isNull,
      );
    });
  });

  group('posting', () {
    test('usual commission: low, good, high, or nothing to say', () {
      const usual = UsualRate(<String, dynamic>{
        'low_bps': 800,
        'high_bps': 1250,
      });
      expect(
        <num>[7.9, 8, 12.5, 13].map((rate) => rateAdvice(rate, usual)),
        <String>['low', 'good', 'good', 'high'],
      );
      expect(rateAdvice(10, const UsualRate(<String, dynamic>{})), isNull);
      expect(rateAdvice(10, null), isNull);
    });

    test('one text box is three points, and nothing that fits is lost', () {
      expect(sayPoints('a\n\n b \n'), <String>['a', 'b', '']);
      expect(sayPoints('a\nb\nc\nd'), <String>['a', 'b', 'c d']);
      expect(sayText(<String>['a', 'b', '']), 'a\nb');
      final long = List<String>.filled(60, 'saree').join(' ');
      final points = sayPoints(long);
      expect(points.every((point) => point.length <= pointLength), isTrue);
      expect(points.where((p) => p.isNotEmpty).join(' '), long);
    });

    test(
      'QA-03: only what was edited is sent; the rest goes back as it came',
      () {
        final saved = <String, dynamic>{
          'id': 'l1',
          'product_id': 'p1',
          'title_en': 'Saree',
          'display_price_paisa': 125000,
          'deal_mode': 'OPEN',
          'destination': 'FORM',
          'terms': <String, dynamic>{
            'basis': 'PERCENT',
            'rate_bps': 1250,
            'customer_discount_bps': 500,
            'samples_allowed': false,
            'cap_paisa_per_order': 20000,
            'eligibility': <String, dynamic>{'min_level': 2},
          },
        };
        final draft = ListingDraft.of(saved);
        expect(draft.ratePct, 12.5);
        expect(draft.patch, isEmpty);
        expect(draft.terms, isNull);
        draft.ratePct = 15;
        expect(draft.terms, containsPair('rate_bps', 1500));
        expect(draft.terms, containsPair('cap_paisa_per_order', 20000));
        expect(draft.terms!['eligibility'], <String, dynamic>{'min_level': 2});
        expect(draft.patch, isEmpty);
        draft
          ..ratePct = 12.5
          ..join = 'APPROVAL';
        expect(draft.terms, isNull);
        expect(draft.patch.keys, contains('deal_mode'));
        expect(keptParts(saved['terms'] as J), <String>['cap', 'level']);
        expect(keptParts(null), isEmpty);
      },
    );

    test('QA-04: what a change does, one sentence each', () {
      List<String> lines(AppLocale locale, J effect) =>
          effectLines(effect, say: _tr(locale), day: (at) => _day(at, locale));
      for (final locale in AppLocale.values) {
        final all = <String>[
          ...lines(locale, <String, dynamic>{'same': true}),
          ...lines(locale, <String, dynamic>{
            'change': 'REDUCTION',
            'worse': <String>['commission'],
            'better': <String>['bonus'],
            'creators_waiting': 3,
            'creators_now': 1,
            'creators_private': 2,
            'notice_days': 7,
            'effective_at': '2027-01-08T06:00:00Z',
          }),
          ...lines(locale, <String, dynamic>{
            'change': 'IMPROVEMENT',
            'better': <String>['window'],
          }),
          ...lines(locale, <String, dynamic>{'change': 'NEUTRAL'}),
        ];
        expect(all.length, 10);
        for (final line in all) {
          _said(line, locale, 'effect');
        }
      }
    });
  });

  group('sales', () {
    AnalyticsReport report(
      List<(int, int)> days, {
      List<(int, int)> before = const <(int, int)>[],
    }) {
      List<J> rows(List<(int, int)> values) => <J>[
        for (final (i, (sales, orders)) in values.indexed)
          <String, dynamic>{
            'day': '2027-01-${'${i + 1}'.padLeft(2, '0')}',
            'sales_paisa': sales,
            'orders': orders,
            'commission_paisa': sales ~/ 10,
          },
      ];
      return AnalyticsReport(<String, dynamic>{
        'daily': rows(days),
        'daily_before': rows(before),
      });
    }

    List<(int, int?)> points(
      AnalyticsReport report,
      int days,
      String metric, {
      required bool total,
    }) => <(int, int?)>[
      for (final point in salesPoints(report, days, metric, total: total))
        (point.value, point.before),
    ];

    test('empty, one point, a zero day', () {
      expect(
        points(report(const <(int, int)>[]), 7, 'sales', total: true),
        isEmpty,
      );
      expect(
        points(report(<(int, int)>[(500, 1)]), 7, 'orders', total: false),
        <(int, int?)>[(1, null)],
      );
      final three = report(
        <(int, int)>[(500, 1), (0, 0), (700, 2)],
        before: <(int, int)>[(100, 1), (100, 1), (100, 1)],
      );
      expect(points(three, 7, 'sales', total: true), <(int, int?)>[
        (500, 100),
        (500, 200),
        (1200, 300),
      ]);
      expect(points(three, 7, 'sales', total: false), <(int, int?)>[
        (500, null),
        (0, null),
        (700, null),
      ]);
      expect(points(three, 7, 'commission', total: true).last, (120, 30));
    });

    test(
      '90 days are weeks; the last one may be short, and nothing is lost',
      () {
        final rows = stepsOf(
          report(List<(int, int)>.filled(90, (100, 1))).days,
          90,
        );
        expect(rows, hasLength(13));
        expect(rows.first.orders, 7);
        expect(rows.last.orders, 6);
        expect(rows.fold<int>(0, (sum, row) => sum + row.sales), 9000);
      },
    );

    test('the axis ends above the line, with few steps', () {
      for (final money in <bool>[true, false]) {
        for (final most in <int>[0, 1, 5, 9, 123456]) {
          final scale = salesScale(most, money: money);
          expect(scale.first, 0, reason: '$most');
          expect(scale.last, greaterThanOrEqualTo(most), reason: '$most');
          expect(scale.last, greaterThan(0), reason: '$most');
          expect(scale.length, lessThanOrEqualTo(6), reason: '$most');
        }
      }
      expect(movedPct(150, 100), 50);
      expect(movedPct(150, 0), isNull);
      expect(barShare(1, 1000), 0.02);
      expect(barShare(0, 1000), 0);
      expect(<int>[0, 1, 5, 10].map((n) => heatOf(n, 10)), <int>[0, 1, 3, 5]);
    });
  });

  test('D19: the cheapest plan at ৳0, ৳6,237, ৳6,238, ৳50,000 and ৳50,001', () {
    final plans = Plan.list(<J>[
      for (final (code, month, bps) in <(String, int, int)>[
        ('free', 0, 1500),
        ('starter', 49900, 700),
        ('pro', 149900, 500),
      ])
        <String, dynamic>{
          'code': code,
          'name_en': code,
          'name_bn': code,
          'price_monthly_paisa': month,
          'price_yearly_paisa': month * 10,
          'seller_fee_bps': bps,
          'on_sale': true,
        },
    ]);
    expect(
      <int>[
        0,
        6237,
        6238,
        50000,
        50001,
      ].map((taka) => planAdvice(plans, taka * 100)!.best.code),
      <String>['free', 'free', 'starter', 'starter', 'pro'],
    );
    final none = planAdvice(plans, 0)!;
    expect(none.saves, isNull);
    expect(none.next!.fromPaisa, 623800);
    expect(planAdvice(plans, 623800)!.saves!.than.code, 'free');
    expect(planAdvice(plans, 5000100)!.next, isNull);
  });

  test('the chats: short answers fit the work, an offer reads as terms', () {
    String quick(String? line, int? at, {required bool sells}) =>
        quickFor(line == null ? null : JobNow(at, line), sells: sells);
    expect(quick('review', 2, sells: true), 'watch');
    expect(quick('draft', 1, sells: true), 'making');
    expect(quick('done', 5, sells: true), 'sells');
    expect(quick(null, null, sells: false), 'new');
    for (final set in <String>['watch', 'making', 'sells', 'new']) {
      for (var n = 1; n <= quickAnswers; n++) {
        expect(englishStrings['s.msg.q.$set$n'], isNotNull, reason: '$set$n');
        expect(banglaStrings['s.msg.q.$set$n'], isNotNull, reason: '$set$n');
      }
    }
    expect(offerTermsOf('OFFER PERCENT 1200'), <String, dynamic>{
      'basis': 'PERCENT',
      'rate_bps': 1200,
    });
    expect(offerTermsOf('OFFER FIXED 9000'), <String, dynamic>{
      'basis': 'FIXED',
      'fixed_paisa_per_unit': 9000,
    });
    expect(offerTermsOf('I OFFER PERCENT 1200'), isNull);
    expect(offerTermsOf(null), isNull);
  });

  test('orders: the place once, who brought it, a parcel by hand', () {
    BroughtOrder order(J more) =>
        BroughtOrder(<String, dynamic>{'id': 'o1', ...more});
    expect(
      order(<String, dynamic>{'area': 'Dhaka', 'district': 'Dhaka'}).place,
      'Dhaka',
    );
    expect(
      order(<String, dynamic>{'area': 'Mirpur', 'district': 'Dhaka'}).place,
      'Mirpur, Dhaka',
    );
    expect(
      order(<String, dynamic>{
        'creator': <String, dynamic>{'name': 'Nodi Test', 'handle': 'nodi'},
      }).by,
      'Nodi',
    );
    expect(
      order(<String, dynamic>{
        'creator': <String, dynamic>{'handle': 'nodi'},
      }).by,
      '@nodi',
    );
    expect(
      order(<String, dynamic>{'step': 'way', 'courier': 'manual'}).byHand,
      isTrue,
    );
    expect(
      order(<String, dynamic>{'step': 'way', 'courier': 'pathao'}).byHand,
      isFalse,
    );
    for (final step in orderSteps) {
      expect(englishStrings['s.ord.is.$step'], isNotNull, reason: step);
      expect(banglaStrings['s.ord.is.$step'], isNotNull, reason: step);
    }
  });

  test('notices go off and on alone; the clock has twelve hours', () {
    expect(mutedAfter(<String>['a'], 'b', on: false), <String>['a', 'b']);
    expect(mutedAfter(<String>['a', 'b'], 'b', on: true), <String>['a']);
    expect(mutedAfter(<String>['a'], 'a', on: false), <String>['a']);
    expect(
      <int>[0, 4, 8, 12, 14, 17, 19, 22].map(hourOf),
      <({int hour, String part})>[
        (hour: 12, part: 'night'),
        (hour: 4, part: 'night'),
        (hour: 8, part: 'morning'),
        (hour: 12, part: 'noon'),
        (hour: 2, part: 'noon'),
        (hour: 5, part: 'afternoon'),
        (hour: 7, part: 'evening'),
        (hour: 10, part: 'night'),
      ],
    );
  });

  group('words', () {
    test('every sentence is there in both languages, with the same holes', () {
      expect(sellerFinalBn.keys.toSet(), sellerFinalEn.keys.toSet());
      Set<String> holes(String text) => <String>{
        for (final hole in RegExp(r'\{(\w+)\}').allMatches(text)) hole[1]!,
      };
      for (final MapEntry(:key, :value) in sellerFinalBn.entries) {
        expect(value.trim(), isNotEmpty, reason: key);
        final extra = holes(value).difference(holes(sellerFinalEn[key]!))
          // "{n|order|orders}" has its number inside in English.
          ..removeWhere((hole) => sellerFinalEn[key]!.contains('{$hole|'));
        expect(extra, isEmpty, reason: key);
      }
    });

    test('they are the words of the web', () {
      final file = File('../web/lib/seller-strings.ts').readAsStringSync();
      final half = file.indexOf('export const sellerBn');
      expect(half, greaterThan(0));
      Map<String, String> read(String text) => <String, String>{
        for (final line in RegExp(
          r'''^\s*'([\w.-]+)':\s*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")''',
          multiLine: true,
        ).allMatches(text))
          line[1]!: (line[2] ?? line[3]!)
              .replaceAll(r'\n', '\n')
              .replaceAllMapped(RegExp(r'\\(.)'), (m) => m[1]!),
      };
      for (final (web, app) in <(Map<String, String>, Map<String, String>)>[
        (read(file.substring(0, half)), sellerFinalEn),
        (read(file.substring(half)), sellerFinalBn),
      ]) {
        final own = app.keys.where((key) => key.startsWith('s.')).toList();
        expect(own.length, greaterThan(300));
        for (final key in own) {
          expect(app[key], web[key], reason: key);
        }
      }
    });
  });
}
