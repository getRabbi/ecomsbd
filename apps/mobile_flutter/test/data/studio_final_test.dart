import 'package:ecomsbd/data/hire/studio_work.dart';
import 'package:ecomsbd/data/hire/work.dart';
import 'package:ecomsbd/data/market/earnings_series.dart';
import 'package:ecomsbd/data/market/money.dart';
import 'package:ecomsbd/data/market/setup_line.dart';
import 'package:ecomsbd/data/market/withdraw.dart';
import 'package:ecomsbd/l10n/studio_final_strings.dart';
import 'package:flutter_test/flutter_test.dart';

/// The Creator Studio's rules on the phone. The same cases as the web's
/// `withdraw`, `earnings-chart`, `setup-line` and `studio-work` tests.
void main() {
  final now = DateTime.utc(2027, 1, 6, 6);

  CreatorBalance balance(
    String? state, {
    int available = 1845000,
    int days = 7,
    bool paused = false,
    Duration next = const Duration(days: 3),
  }) => CreatorBalance(
    availablePaisa: available,
    minPaisa: 100000,
    feeBps: 150,
    state: state,
    cooldownDays: days,
    nextAt: now.add(next),
    methodReadyAt: now.add(const Duration(hours: 20)),
    paused: paused,
  );

  CardView view(CreatorBalance b, {bool method = true}) =>
      cardView(b, hasMethod: method, now: now);

  group('taking money out', () {
    test('the fee is the API\'s: half up, whole paisa', () {
      expect(feeOf(100000, 150), 1500);
      expect(feeOf(50020, 250), 1251);
      expect(feeOf(33, 150), 0);
      expect(feeOf(-5, 150), 0);
    });

    test('each state has one button, and only READY withdraws', () {
      final acts = <String, CardAct?>{
        'READY': CardAct.withdraw,
        'BELOW_MIN': null,
        'COOLDOWN': null,
        'IN_PROGRESS': CardAct.follow,
        'NO_METHOD': CardAct.method,
        'METHOD_WAIT': null,
        'FAILED': CardAct.method,
        'NOT_VERIFIED': CardAct.verify,
      };
      expect(acts.keys.toSet(), payoutStates.toSet());
      for (final entry in acts.entries) {
        expect(view(balance(entry.key)).act, entry.value, reason: entry.key);
      }
      expect(view(balance('FAILED')).again, isTrue);
      expect(view(balance('FAILED', available: 500)).again, isFalse);
    });

    test('the wait is said in days, near the end in hours', () {
      final days = view(balance('COOLDOWN'));
      expect((days.button, days.n), ('opensDays', 3));
      expect(days.strip, (done: 4, of: 7));
      final hours = view(
        balance('COOLDOWN', next: const Duration(hours: 5, minutes: 1)),
      );
      expect((hours.button, hours.n), ('opensHours', 6));
      expect(view(balance('METHOD_WAIT')).n, 20);
    });

    test('paused by staff: the sum stays, the button is shut', () {
      final shut = view(balance('READY', paused: true));
      expect((shut.line, shut.act, shut.strip), ('paused', null, null));
    });

    test('an older server without a state still gets the right button', () {
      expect(view(balance(null)).act, CardAct.withdraw);
      expect(view(balance(null), method: false).state, 'NO_METHOD');
      expect(view(balance(null, available: 99999)).state, 'BELOW_MIN');
      expect(view(balance('SOMETHING_NEW')).state, 'READY');
    });

    test('typed sums: Bangla digits, separators, two decimals', () {
      expect(cleanAmount('১,০০০.৫০৯'), '1000.50');
      expect(cleanAmount('007'), '7');
      expect(cleanAmount('.5'), '0.5');
      expect(takaToPaisa('১০০০'), 100000);
      expect(takaToPaisa('1000.5'), 100050);
      expect(takaToPaisa('0'), isNull);
      expect(takaToPaisa('12.'), isNull);
      expect(amountText(100050), '1000.50');
      final b = balance('READY');
      expect(checkAmount(null, b), AmountCheck.empty);
      expect(checkAmount(99999, b), AmountCheck.low);
      expect(checkAmount(1845001, b), AmountCheck.high);
      expect(checkAmount(1845000, b), AmountCheck.ok);
      expect(quickPicks(b).map((pick) => pick.paisa), <int>[
        100000,
        500000,
        1845000,
      ]);
      expect(quickPicks(balance('READY', available: 100000)).length, 1);
    });

    test('the way of a withdrawal; a failed one stops at Sending', () {
      RailOperation op(String status) =>
          RailOperation.fromJson(<String, dynamic>{
            'id': 'op',
            'status': status,
            'amount_paisa': 100000,
            'fee_paisa': 1500,
            'created_at': '2027-01-06T05:00:00Z',
            'completed_at': '2027-01-06T09:00:00Z',
          });
      List<TrackState> states(String status) => <TrackState>[
        for (final step in trackSteps(op(status))) step.state,
      ];
      expect(op('REQUESTED').netPaisa, 98500);
      expect(states('REQUESTED').first, TrackState.done);
      expect(states('REQUESTED')[1], TrackState.now);
      expect(states('PROCESSING')[2], TrackState.now);
      expect(states('FAILED')[2], TrackState.failed);
      expect(states('SUCCEEDED'), everyElement(TrackState.done));
      expect(trackSteps(op('SUCCEEDED')).last.at, isNotNull);
      expect(trackSteps(op('REQUESTED')).last.at, isNull);
    });

    test('a changed fee is read from the refusal only', () {
      expect(
        changedFeeBps(<String, dynamic>{
          'reason': 'fee_changed',
          'fee_bps': 200,
        }),
        200,
      );
      expect(changedFeeBps(<String, dynamic>{'fee_bps': 200}), isNull);
      expect(changedFeeBps(null), isNull);
    });

    test('money that shops pay straight is never offered to withdraw', () {
      MoneySummary of(Map<String, dynamic> json) => MoneySummary.fromJson(json);
      const some = <String, dynamic>{'available_paisa': 5000};
      expect(
        of(<String, dynamic>{
          'settlement_mode': 'DIRECT',
          'balance': some,
        }).held,
        isFalse,
      );
      expect(of(<String, dynamic>{'settlement_mode': 'ESCROW'}).held, isFalse);
      final held = of(<String, dynamic>{
        'settlement_mode': 'ESCROW',
        'balance': some,
      });
      expect(held.held, isTrue);
      expect(held.balance!.state, isNull);
      expect(held.balance!.cooldownDays, 0);
    });
  });

  group('payout method', () {
    test('numbers as people type them', () {
      expect(mobileOf('+880 1712-345678'), '01712345678');
      expect(mobileOf('০১৭১২৩৪৫৬৭৮'), '01712345678');
      expect(mobileOf('01212345678'), isNull);
      expect(accountOf('1234 5678-90'), '1234567890');
      expect(accountOf('12345'), isNull);
      expect(sameName('Maya Rahman', 'maya  rahman.'), isTrue);
      expect(sameName('', ''), isFalse);
    });

    test('only the fields of the chosen kind are asked for and sent', () {
      expect(payProblems('BKASH', <String, String>{}), <String>[
        'number',
        'account_name',
      ]);
      expect(payProblems('BANK', <String, String>{}), <String>[
        'bank_name',
        'account_number',
        'account_name',
      ]);
      final form = <String, String>{
        'number': '01712 345678',
        'account_name': ' Maya ',
        'bank_name': 'Test Bank',
        'account_number': '123 456',
      };
      expect(payBody('NAGAD', form), <String, dynamic>{
        'kind': 'NAGAD',
        'number': '01712345678',
        'account_name': 'Maya',
      });
      expect(payBody('BANK', form)['branch'], isNull);
      expect(payBody('BANK', form).containsKey('number'), isFalse);
    });

    test('a saved method in the reader\'s words', () {
      expect(
        methodText('Bkash 01700••••98', bangla: false),
        'bKash 01700••••98',
      );
      expect(methodText('NAGAD 01700••••98', bangla: true), 'নগদ ০১৭০০••••৯৮');
      expect(methodText(null, bangla: true), isNull);
    });
  });

  group('the chart', () {
    EarnPoint point(int campaign, int commission) => EarnPoint(
      date: '2027-01-01',
      until: '2027-01-01',
      campaignPaisa: campaign,
      commissionPaisa: commission,
    );

    test('a running total and a readable scale', () {
      expect(
        running(<EarnPoint>[point(100, 50), point(0, 0), point(0, -20)]),
        <int>[150, 150, 130],
      );
      expect(scaleOf(0), <int>[0, 50000, 100000]);
      expect(scaleOf(1840000).last, 2000000);
      expect(scaleOf(1840000).length, lessThanOrEqualTo(5));
      expect(axisNumber(250000), (n: '2,500', unit: ''));
      expect(axisNumber(1250000), (n: '12.5', unit: 'k'));
      expect(axisNumber(20000000), (n: '2', unit: 'l'));
    });

    test('a finger reads the nearest point; first and last have a date', () {
      expect(nearest(0.52, 30), 15);
      expect(nearest(-1, 30), 0);
      expect(nearest(2, 30), 29);
      expect(nearest(0.5, 1), 0);
      expect(labelled(30, 3), <int>[0, 15, 29]);
      expect(labelled(2, 3), <int>[0, 1]);
    });

    test('two parts make 100, none disappears', () {
      EarnTotals totals(int a, int b) =>
          EarnTotals(campaignPaisa: a, commissionPaisa: b);
      expect(splitOf(totals(0, 0)), isNull);
      expect(splitOf(totals(1, 100000)), (campaign: 1, commission: 99));
      expect(splitOf(totals(5, 0)), (campaign: 100, commission: 0));
    });

    test('no comparison without money before', () {
      EarningsSeries series(Object? previous) =>
          EarningsSeries.fromJson(<String, dynamic>{
            'points': const <dynamic>[],
            'totals': const <String, dynamic>{'commission_paisa': 1500},
            'previous': previous,
          });
      Map<String, dynamic> before(int paisa) => <String, dynamic>{
        'totals': <String, dynamic>{'commission_paisa': paisa},
      };
      expect(series(null).change, isNull);
      expect(series(before(0)).change, isNull);
      expect(series(before(1000)).change, 50);
    });

    test('what comes next is one line per Dhaka day', () {
      final days = releaseDays(<(DateTime, int)>[
        (DateTime.utc(2027, 1, 7, 17), 100),
        // 01:00 of the 8th in Dhaka.
        (DateTime.utc(2027, 1, 7, 19), 50),
        (DateTime.utc(2027, 1, 7, 4), 25),
      ]);
      expect(
        <(int, int)>[for (final day in days) (day.paisa, day.count)],
        <(int, int)>[(125, 2), (50, 1)],
      );
    });
  });

  group('the setup line', () {
    Setup setup(List<Map<String, dynamic>> steps) => Setup.of(<String, dynamic>{
      'setup': <String, dynamic>{'score': 50, 'steps': steps},
    })!;

    test(
      'the first thing that can be done leads, the locked tick is named',
      () {
        final line = setupLine(
          setup(<Map<String, dynamic>>[
            <String, dynamic>{'key': 'blue_tick', 'gain': 15, 'locked': true},
            <String, dynamic>{'key': 'channel', 'gain': 15},
            <String, dynamic>{'key': 'bio', 'gain': 5, 'done': true},
            <String, dynamic>{'key': 'from_a_newer_server', 'gain': 5},
          ]),
        );
        expect(line.kind, SetupKind.todo);
        expect(line.main!.key, 'channel');
        expect(line.small.map((step) => step.key), <String>['blue_tick']);
        expect(line.left, 2);
      },
    );

    test('hidden for a week, back for a change, complete said once', () {
      final line = setupLine(
        setup(<Map<String, dynamic>>[
          <String, dynamic>{'key': 'channel'},
        ]),
      );
      bool shown(String? pref, {bool change = false, SetupLine? of}) =>
          showSetup(of ?? line, pref, needsChange: change, now: now);
      expect(shown(null), isTrue);
      expect(shown(hideUntil(now)), isFalse);
      expect(shown(hideUntil(now), change: true), isTrue);
      expect(shown(hideUntil(now.subtract(const Duration(days: 8)))), isTrue);
      final done = setupLine(setup(<Map<String, dynamic>>[]));
      expect(done.kind, SetupKind.complete);
      expect(shown(null, of: done), isTrue);
      expect(shown(setupSaid, of: done), isFalse);
    });

    test('an older server: no line, and the tick from the status alone', () {
      expect(Setup.of(<String, dynamic>{'status': 'NONE'}), isNull);
      expect(Setup.of(null), isNull);
      expect(
        verificationState(<String, dynamic>{'status': 'REQUESTED'}),
        'IN_REVIEW',
      );
      expect(verificationMissing(<String, dynamic>{}), isEmpty);
    });
  });

  group('my work', () {
    HireRow hire(String state, [Map<String, dynamic>? more]) =>
        HireRow(<String, dynamic>{
          'id': state,
          'state': state,
          'side': 'CREATOR',
          'format': 'SHORT_VIDEO',
          ...?more,
        });

    test('every state of a hire has a line and a button with words', () {
      for (final state in hireStates) {
        for (final format in const <String>['SHORT_VIDEO', 'UGC_ASSET']) {
          final next = workNow(
            hire(state, <String, dynamic>{'format': format}),
            now,
          );
          expect(studioFinalEn, contains('wk.l.${next.line}'));
          expect(studioFinalBn, contains('wk.do.${next.act}'));
        }
      }
    });

    test('a date that passed says late; my turn comes first', () {
      final late = hire('IN_PROGRESS', <String, dynamic>{
        'draft_due_at': '2027-01-05T06:00:00Z',
      });
      expect(workNow(late, now).line, 'draftLate');
      final sorted = sortHires(<HireRow>[
        hire('DRAFT_SUBMITTED'),
        hire('OFFERED'),
        hire('SETTLED'),
        late,
      ], now);
      expect(sorted.running.map((row) => row.state), <String>[
        'IN_PROGRESS',
        'DRAFT_SUBMITTED',
      ]);
      expect(sorted.offers.length, 1);
      expect(sorted.ended.length, 1);
    });

    test('days by the calendar in Dhaka', () {
      final evening = DateTime.utc(2027, 1, 6, 17, 30); // 23:30 in Dhaka
      expect(dueDay(DateTime.utc(2027, 1, 6, 18, 30), evening), 'tomorrow');
      expect(dueDay(DateTime.utc(2027, 1, 6, 3), evening), 'today');
      expect(dueDay(DateTime.utc(2027, 1, 5, 3), evening), 'late');
      expect(dueDay(DateTime.utc(2027, 1, 9), evening), 'on');
    });

    test('quick answers fit the state and have words', () {
      expect(answersFor(null, contract: true), 'deal');
      expect(answersFor(null, contract: false), 'ask');
      expect(answersFor('REVISION_REQUESTED', contract: false), 'change');
      expect(answersFor('SETTLED', contract: false), isNull);
      for (final entry in quickAnswers.entries) {
        for (var i = 1; i <= entry.value; i++) {
          expect(studioFinalEn, contains('ms.q.${entry.key}$i'));
          expect(studioFinalBn, contains('ms.q.${entry.key}$i'));
        }
      }
    });
  });

  test('both languages have the same words with the same gaps', () {
    expect(studioFinalBn.keys.toSet(), studioFinalEn.keys.toSet());
    final gap = RegExp(r'\{(\w+)');
    Set<String> gaps(String text) =>
        gap.allMatches(text).map((m) => m[1]!).toSet();
    for (final key in studioFinalEn.keys) {
      expect(gaps(studioFinalBn[key]!), gaps(studioFinalEn[key]!), reason: key);
      expect(studioFinalBn[key]!.trim(), isNotEmpty, reason: key);
    }
  });
}
