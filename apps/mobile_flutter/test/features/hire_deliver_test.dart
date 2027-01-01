import 'dart:io';

import 'package:ecomsbd/data/hire/deliver.dart';
import 'package:ecomsbd/data/hire/work.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/hire/hire_screens.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/hire_deliver_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// V6 WP-H3.1 on the phone: the creator sends a draft with its timestamps, the
/// seller asks for changes or approves, the creator publishes only after the
/// disclosure tick; 360×800 in English and Bangla.

const _future = '2099-01-01T00:00:00+06:00';

Map<String, dynamic> _hire({
  String state = 'FUNDED',
  String side = 'CREATOR',
  String format = 'OVERLAY_LOWER_THIRD',
  Map<String, dynamic>? deliverable,
}) => <String, dynamic>{
  'id': 'h1',
  'state': state,
  'side': side,
  'title': 'Eid panjabi review videos for the whole family',
  'format': format,
  'platform': 'youtube',
  'terms': <String, dynamic>{'model': 'FLAT', 'price_paisa': 300000},
  'funding_paisa': 300000,
  'seller_fee_paisa': 30000,
  'total_paisa': 330000,
  'net_max_paisa': 285000,
  'protection': 'ESCROW',
  'unprotected': false,
  'respond_by': null,
  'fund_by': null,
  'draft_due_at': _future,
  'counterpart': <String, dynamic>{'name': 'Noor Fashion House'},
  'milestones': <dynamic>[],
  'timeline': <dynamic>[],
  'version': state.length,
  'deliverable': deliverable,
};

Map<String, dynamic> _work(String state, {Map<String, dynamic>? more}) =>
    <String, dynamic>{
      'id': 'd1',
      'state': state,
      'draft_url': 'https://drive.google.com/file/d/abc/view',
      'revision_count': 0,
      'revisions_left': 2,
      'revision_note': null,
      'review_due_at': _future,
      'publish_due_at': _future,
      'timestamps': <dynamic>[
        <String, dynamic>{'start_s': 65, 'end_s': 80, 'label': 'bar'},
      ],
      'seller_confirm_due_at': null,
      'seller_confirmed_at': null,
      'late_cancel_from': null,
      ...?more,
    };

Future<AuthHarness> _pump(
  WidgetTester tester,
  AppLocale locale,
  void Function(AuthHarness) routes,
) async {
  final auth = AuthHarness();
  routes(auth);
  tester.view.physicalSize = referencePhone * 3;
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  addTearDown(() async {
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump();
    auth.dispose();
    activeAppLocale = AppLocale.en;
  });
  activeAppLocale = locale;
  await tester.pumpWidget(
    ProviderScope(
      overrides: <Override>[
        effectsModeProvider.overrideWith((ref) => EffectsMode.reduced),
        hireWorkRepositoryProvider.overrideWithValue(
          HireWorkRepository(auth.repository.api),
        ),
        creatorHireProvider.overrideWithValue(true),
      ],
      child: MaterialApp(
        theme: buildEcomsbdTheme(),
        locale: locale.locale,
        supportedLocales: const <Locale>[Locale('bn'), Locale('en')],
        localizationsDelegates: const <LocalizationsDelegate<Object>>[
          AppStrings.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
        ],
        home: const HireScreen(hireId: 'h1'),
      ),
    ),
  );
  await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
  return auth;
}

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await scrollTo(tester, finder);
  await tester.ensureVisible(finder);
  await settle(tester);
  await tester.tap(finder);
  await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
}

/// Taps an address in the middle of the screen, clear of the bar on top.
Future<void> _tapLink(WidgetTester tester, String url) async {
  final link = find.text(url);
  await scrollTo(tester, link);
  await Scrollable.ensureVisible(tester.element(link), alignment: 0.5);
  await settle(tester);
  await tester.tap(link);
  await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
}

Future<void> _type(WidgetTester tester, String key, String text) async {
  final field = find.byKey(ValueKey<String>(key));
  await scrollTo(tester, field);
  await tester.ensureVisible(field);
  await tester.enterText(field, text);
  await settle(tester);
}

void main() {
  test('strings, states and buttons match the API and the web', () {
    expect(hireDeliverBn.keys.toSet(), hireDeliverEn.keys.toSet());
    final web = File('../web/lib/hire-deliver.ts').readAsStringSync();
    final webKeys = RegExp(r"^  '(hire\.d\.[^']+)':", multiLine: true)
        .allMatches(web.substring(0, web.indexOf('export const deliverBn')))
        .map((m) => m.group(1))
        .toSet();
    expect(hireDeliverEn.keys.toSet(), webKeys);
    // §2.9: the same help page per platform as the web, and steps for each.
    final helpBlock = RegExp(
      r'DISCLOSURE_HELP: Record<string, string> = \{([\s\S]*?)\};',
    ).firstMatch(web)!.group(1)!;
    expect(disclosureHelp, <String, String>{
      for (final m in RegExp(
        r"^  (\w+): '([^']+)',",
        multiLine: true,
      ).allMatches(helpBlock))
        m.group(1)!: m.group(2)!,
    });
    for (final platform in <String?>[
      ...disclosureHelp.keys,
      'whatsapp',
      null,
    ]) {
      expect(
        hireDeliverEn['hire.d.disclosureSteps.${disclosureSteps(platform)}'],
        isNotNull,
        reason: '$platform',
      );
    }
    final models = File('../../backend/app/hires/models.py').readAsStringSync();
    final body = RegExp(
      r'class DeliverableState\(StrEnum\):([\s\S]*?)\n\n\n',
    ).firstMatch(models)!.group(1)!;
    expect(
      RegExp(
        r'^ {4}([A-Z_]+) = "',
        multiLine: true,
      ).allMatches(body).map((m) => m.group(1)),
      deliverableStates,
    );
    for (final state in deliverableStates) {
      expect(hireDeliverEn['hire.d.dState.$state'], isNotNull, reason: state);
    }

    Map<String, dynamic> work(String state, [Map<String, dynamic>? more]) =>
        _work(state, more: more);
    expect(
      deliverActions('FUNDED', seller: false, format: 'SHORT_VIDEO'),
      <String>['draft'],
    );
    expect(
      deliverActions(
        'DRAFT_APPROVED',
        seller: false,
        format: 'UGC_ASSET',
        work: work('APPROVED'),
      ),
      <String>['files'],
    );
    expect(
      deliverActions(
        'PUBLISHED',
        seller: false,
        format: 'SHORT_VIDEO',
        work: work('FIX_NEEDED'),
      ),
      <String>['publish'],
    );
    expect(
      deliverActions(
        'DRAFT_SUBMITTED',
        seller: true,
        format: 'SHORT_VIDEO',
        work: work('IN_REVIEW', <String, dynamic>{'revisions_left': 0}),
      ),
      <String>['approve', 'reject'],
    );
    expect(
      deliverActions(
        'PUBLISHED',
        seller: true,
        format: 'SHORT_VIDEO',
        work: work('PUBLISHED', <String, dynamic>{
          'seller_confirm_due_at': _future,
        }),
      ),
      <String>['confirm'],
    );
    expect(
      deliverActions(
        'DRAFT_APPROVED',
        seller: true,
        format: 'SHORT_VIDEO',
        work: work('APPROVED', <String, dynamic>{
          'late_cancel_from': '2027-01-09T00:00:00Z',
        }),
        now: DateTime.utc(2027, 1, 10),
      ),
      <String>['lateCancel'],
    );
    expect(parseClock('1:05'), 65);
    expect(parseClock('x'), isNull);
    expect(clock(65), '1:05');
    expect(deliverPath('revise', 'd1'), 'drafts/d1/request-revision');
    expect(disputeKinds('MEASURING', seller: true, open: false), <String>[
      'DELIVERABLE_QUALITY',
      'METRICS',
    ]);
    expect(disputeKinds('MEASURING', seller: false, open: false), <String>[
      'METRICS',
    ]);
    expect(disputeKinds('MEASURING', seller: true, open: true), isEmpty);
    expect(disputeKinds('PUBLISHED', seller: false, open: false), isEmpty);
  });

  for (final locale in AppLocale.values) {
    testWidgets('a creator sends a draft with its times (${locale.name})', (
      tester,
    ) async {
      final auth = await _pump(tester, locale, (auth) {
        auth.adapter
          ..onJson('GET', '/hires/h1', _hire())
          ..onJson(
            'POST',
            '/hires/h1/drafts',
            _hire(state: 'DRAFT_SUBMITTED', deliverable: _work('IN_REVIEW')),
          );
      });
      expectNoOverflow(tester);
      await _type(tester, 'deliver-url', 'https://drive.google.com/d/x');
      await _tap(tester, find.byKey(const ValueKey<String>('stamp-add')));
      await _type(tester, 'stamp-from-0', '1:05');
      await _type(tester, 'stamp-to-0', '1:20');
      await _tap(tester, find.byKey(const ValueKey<String>('deliver-draft')));
      final sent = auth.adapter.requests.firstWhere(
        (r) => r.path == '/hires/h1/drafts',
      );
      expect(sent.jsonBody['url'], 'https://drive.google.com/d/x');
      expect(sent.jsonBody['timestamps'], <dynamic>[
        <String, dynamic>{'start_s': 65, 'end_s': 80, 'label': null},
      ]);
      expect(
        find.text(context(tester).tr('hire.d.dState.IN_REVIEW')),
        findsOneWidget,
      );
      expectNoOverflow(tester);
    });

    testWidgets('the seller asks for changes (${locale.name})', (tester) async {
      final auth = await _pump(tester, locale, (auth) {
        auth.adapter
          ..onJson(
            'GET',
            '/hires/h1',
            _hire(
              state: 'DRAFT_SUBMITTED',
              side: 'SELLER',
              deliverable: _work('IN_REVIEW'),
            ),
          )
          ..onJson(
            'POST',
            '/hires/h1/drafts/d1/request-revision',
            _hire(
              state: 'REVISION_REQUESTED',
              side: 'SELLER',
              deliverable: _work('CHANGES_REQUESTED'),
            ),
          );
      });
      expectNoOverflow(tester);
      await scrollTo(
        tester,
        find.byKey(const ValueKey<String>('deliver-approve')),
      );
      expect(
        find.byKey(const ValueKey<String>('deliver-approve')),
        findsOneWidget,
      );
      await _type(tester, 'deliver-revise-note', 'Show the collar closer');
      await _tap(tester, find.byKey(const ValueKey<String>('deliver-revise')));
      final sent = auth.adapter.requests.firstWhere(
        (r) => r.path == '/hires/h1/drafts/d1/request-revision',
      );
      expect(sent.jsonBody, <String, dynamic>{
        'note': 'Show the collar closer',
      });
      expectNoOverflow(tester);
    });

    testWidgets('a tap opens the draft, the files and the post, and copies the '
        'link to share (${locale.name})', (tester) async {
      const launcher = MethodChannel('plugins.flutter.io/url_launcher');
      final messenger = tester.binding.defaultBinaryMessenger;
      final opened = <String>[];
      final copied = <String>[];
      var browser = true;
      messenger
        ..setMockMethodCallHandler(launcher, (call) async {
          if (!browser) throw PlatformException(code: 'ACTIVITY_NOT_FOUND');
          final args = call.arguments as Map<Object?, Object?>;
          expect(args['useWebView'], isFalse);
          opened.add(args['url']! as String);
          return true;
        })
        ..setMockMethodCallHandler(SystemChannels.platform, (call) async {
          if (call.method == 'Clipboard.setData') {
            copied.add(
              (call.arguments as Map<Object?, Object?>)['text']! as String,
            );
          }
          return null;
        });
      addTearDown(() {
        messenger
          ..setMockMethodCallHandler(launcher, null)
          ..setMockMethodCallHandler(SystemChannels.platform, null);
      });
      const draft = 'https://drive.google.com/file/d/abc/view';
      const files = 'https://drive.google.com/drive/folders/final-files';
      const post = 'https://www.youtube.com/watch?v=abcdefghijk';
      await _pump(tester, locale, (auth) {
        auth.adapter.onJson('GET', '/hires/h1', <String, dynamic>{
          ..._hire(
            state: 'MEASURING',
            side: 'SELLER',
            deliverable: _work(
              'LIVE',
              more: <String, dynamic>{
                'files_url': files,
                'published_url': post,
              },
            ),
          ),
          'link_code': 'AB12CD3',
        });
      });
      for (final url in <String>[draft, files, post]) {
        await _tapLink(tester, url);
      }
      expect(opened, <String>[draft, files, post]);
      expectNoOverflow(tester);

      // Opening the tracked link would count as a click.
      await _tapLink(tester, 'https://ecomsbd.com/go/AB12CD3');
      expect(find.byIcon(Icons.copy), findsOneWidget);
      expect(copied, <String>['https://ecomsbd.com/go/AB12CD3']);
      expect(opened, hasLength(3));
      expect(
        find.text(locale == AppLocale.bn ? 'লিংক কপি হয়েছে' : 'Link copied'),
        findsOneWidget,
      );

      // Nothing on the phone opens it: the address is said.
      browser = false;
      await tester.scrollUntilVisible(
        find.text(draft),
        -200,
        scrollable: find.byType(Scrollable).first,
      );
      await _tapLink(tester, draft);
      expect(tester.takeException(), isNull);
      expect(
        find.descendant(
          of: find.byType(SnackBar),
          matching: find.textContaining(draft),
        ),
        findsOneWidget,
      );
      expectNoOverflow(tester);
    });

    testWidgets(
      'an address that is no web page stays closed (${locale.name})',
      (tester) async {
        const launcher = MethodChannel('plugins.flutter.io/url_launcher');
        final messenger = tester.binding.defaultBinaryMessenger;
        final opened = <Object?>[];
        messenger.setMockMethodCallHandler(launcher, (call) async {
          opened.add(call.arguments);
          return true;
        });
        addTearDown(() => messenger.setMockMethodCallHandler(launcher, null));
        await _pump(tester, locale, (auth) {
          auth.adapter.onJson(
            'GET',
            '/hires/h1',
            _hire(
              state: 'DRAFT_SUBMITTED',
              side: 'SELLER',
              deliverable: _work(
                'IN_REVIEW',
                more: <String, dynamic>{'draft_url': 'tel:01700000099'},
              ),
            ),
          );
        });
        await _tapLink(tester, 'tel:01700000099');
        expect(opened, isEmpty);
        expect(find.byType(SnackBar), findsOneWidget);
      },
    );

    testWidgets('publishing needs the disclosure tick (${locale.name})', (
      tester,
    ) async {
      final auth = await _pump(tester, locale, (auth) {
        auth.adapter
          ..onJson(
            'GET',
            '/hires/h1',
            _hire(state: 'DRAFT_APPROVED', deliverable: _work('APPROVED')),
          )
          ..onJson(
            'POST',
            '/hires/h1/publish',
            _hire(state: 'PUBLISHED', deliverable: _work('PUBLISHED')),
          );
      });
      expectNoOverflow(tester);
      await _type(tester, 'deliver-url', 'https://youtu.be/abcdefghijk');
      final steps = find.byKey(
        const ValueKey<String>('deliver-disclosure-steps'),
      );
      await scrollTo(tester, steps);
      expect(tester.widget<Text>(steps).data, contains('YouTube Studio'));
      expect(
        find.byKey(const ValueKey<String>('deliver-disclosure-help')),
        findsOneWidget,
      );
      final publish = find.byKey(const ValueKey<String>('deliver-publish'));
      await scrollTo(tester, publish);
      expect(tester.widget<FilledButton>(publish).onPressed, isNull);
      await _tap(
        tester,
        find.byKey(const ValueKey<String>('deliver-disclosure')),
      );
      await _tap(tester, publish);
      final sent = auth.adapter.requests.firstWhere(
        (r) => r.path == '/hires/h1/publish',
      );
      expect(sent.jsonBody['disclosure'], true);
      expect(sent.jsonBody['timestamps'], <dynamic>[
        <String, dynamic>{'start_s': 65, 'end_s': 80, 'label': 'bar'},
      ]);
      expectNoOverflow(tester);
    });

    testWidgets(
      'verified views and a review show on the hire (${locale.name})',
      (tester) async {
        await _pump(tester, locale, (auth) {
          auth.adapter.onJson('GET', '/hires/h1', <String, dynamic>{
            ..._hire(state: 'MEASURING', deliverable: _work('LIVE')),
            'metrics': <String, dynamic>{
              'readings': 3,
              'latest': <String, dynamic>{
                'read_at': _future,
                'views': 4200,
                'available': true,
                'verified': true,
              },
              'missing_since': null,
              'removed_at': null,
              'under_review': true,
            },
          });
        });
        expectNoOverflow(tester);
        final strings = context(tester);
        final views = find.text(
          strings.tr('hire.d.views', <String, Object?>{'n': 4200}),
        );
        await scrollTo(tester, views);
        expect(views, findsOneWidget);
        expect(find.text(strings.tr('hire.d.verified')), findsOneWidget);
        expect(find.text(strings.tr('hire.d.underReview')), findsOneWidget);
        expect(find.text(strings.tr('hire.d.testViews')), findsNothing);
        expectNoOverflow(tester);
      },
    );

    testWidgets(
      'TikTok test numbers say so, with their time (${locale.name})',
      (tester) async {
        await _pump(tester, locale, (auth) {
          auth.adapter.onJson('GET', '/hires/h1', <String, dynamic>{
            ..._hire(state: 'MEASURING', deliverable: _work('LIVE')),
            'metrics': <String, dynamic>{
              'readings': 1,
              'latest': <String, dynamic>{
                'read_at': '2026-12-29T09:05:00Z',
                'views': 4200,
                'likes': 40,
                'comments': null,
                'shares': 3,
                'available': true,
                'verified': false,
                'level': 'T2',
              },
              'missing_since': null,
              'removed_at': null,
              'under_review': false,
            },
          });
        });
        final strings = context(tester);
        final label = find.text(strings.tr('hire.d.testViews'));
        await scrollTo(tester, label);
        expect(label, findsOneWidget);
        expect(find.text(strings.tr('hire.d.verified')), findsNothing);
        expect(
          find.text(
            strings.tr('hire.d.counts', <String, Object?>{
              'likes': 40,
              'comments': '—',
              'shares': 3,
            }),
          ),
          findsOneWidget,
        );
        expect(find.textContaining('15:05'), findsOneWidget);
        expectNoOverflow(tester);
      },
    );

    testWidgets('a refused draft says so and keeps the link (${locale.name})', (
      tester,
    ) async {
      await _pump(tester, locale, (auth) {
        auth.adapter
          ..onJson('GET', '/hires/h1', _hire(format: 'SHORT_VIDEO'))
          ..on(
            'POST',
            '/hires/h1/drafts',
            (_) => const FakeReply(<String, dynamic>{
              'code': 'validation_failed',
              'message_en': 'The link does not open',
              'message_bn': 'লিংকটি খোলে না',
            }, statusCode: 422),
          );
      });
      await _type(tester, 'deliver-url', 'https://drive.google.com/d/x');
      await _tap(tester, find.byKey(const ValueKey<String>('deliver-draft')));
      expect(
        find.descendant(
          of: find.byType(SnackBar),
          matching: find.text(
            '${context(tester).tr('common.notDone')} '
            '${locale == AppLocale.bn ? 'লিংকটি খোলে না' : 'The link does not open'}',
          ),
        ),
        findsOneWidget,
      );
      expect(
        tester
            .widget<TextField>(
              find.byKey(const ValueKey<String>('deliver-url')),
            )
            .controller!
            .text,
        'https://drive.google.com/d/x',
      );
      expectNoOverflow(tester);
    });

    testWidgets('paid directly: no money is said to be held (${locale.name})', (
      tester,
    ) async {
      Map<String, dynamic> settled(String protection) => <String, dynamic>{
        ..._hire(state: 'SETTLED', side: 'SELLER', deliverable: _work('LIVE')),
        'protection': protection,
        'settlement': <String, dynamic>{
          'kind': 'FULL',
          'gross_paisa': 300000,
          'net_now_paisa': 285000,
          'fee_paisa': 30000,
          'refund_paisa': 5000,
        },
      };
      for (final (protection, held) in <(String, bool)>[
        ('DIRECT_UNPROTECTED', false),
        ('ESCROW', true),
      ]) {
        await _pump(
          tester,
          locale,
          (auth) =>
              auth.adapter.onJson('GET', '/hires/h1', settled(protection)),
        );
        final strings = context(tester);
        await scrollTo(tester, find.text(strings.tr('hire.d.settled')));
        final shown = held ? findsOneWidget : findsNothing;
        expect(find.text(strings.tr('hire.d.paidNow')), shown);
        expect(find.text(strings.tr('hire.d.refund')), shown);
        final hint = find.text(
          strings.tr(held ? 'hire.d.disputeHint' : 'hire.d.disputeHintDirect'),
        );
        await scrollTo(tester, hint);
        expect(hint, findsOneWidget);
        expectNoOverflow(tester);
        await tester.pumpWidget(const SizedBox.shrink());
      }
    });

    testWidgets('approved work says from when to publish (${locale.name})', (
      tester,
    ) async {
      await _pump(tester, locale, (auth) {
        auth.adapter.onJson('GET', '/hires/h1', <String, dynamic>{
          ..._hire(
            state: 'DRAFT_APPROVED',
            deliverable: _work(
              'APPROVED',
              more: <String, dynamic>{
                'late_cancel_from': '2099-02-03T00:00:00+06:00',
              },
            ),
          ),
          'publish_from': '2099-01-02T00:00:00+06:00',
          'publish_by': '2099-01-09T00:00:00+06:00',
        });
      });
      final strings = context(tester);
      final from = find.text(
        strings.tr('hire.d.publishFrom', <String, Object?>{
          'date': '2099-01-02',
        }),
      );
      await scrollTo(tester, from);
      expect(from, findsOneWidget);
      expect(find.textContaining('2099-02-03'), findsOneWidget);
      expectNoOverflow(tester);
    });

    testWidgets('a seller opens a dispute about the post (${locale.name})', (
      tester,
    ) async {
      final auth = await _pump(tester, locale, (auth) {
        auth.adapter
          ..onJson(
            'GET',
            '/hires/h1',
            _hire(
              state: 'MEASURING',
              side: 'SELLER',
              deliverable: _work('LIVE'),
            ),
          )
          ..onJson('POST', '/hires/h1/disputes', <String, dynamic>{
            ..._hire(
              state: 'DISPUTED',
              side: 'SELLER',
              deliverable: _work('LIVE'),
            ),
            'dispute': <String, dynamic>{
              'id': 'x1',
              'kind': 'DELIVERABLE_QUALITY',
              'state': 'OPEN',
              'summary': 'The segment is 5 seconds, not 30',
              'respond_by': _future,
              'outcome': null,
            },
          });
      });
      expectNoOverflow(tester);
      await _tap(
        tester,
        find.byKey(const ValueKey<String>('dispute-DELIVERABLE_QUALITY')),
      );
      await _type(
        tester,
        'dispute-summary',
        'The segment is 5 seconds, not 30',
      );
      await _tap(tester, find.byKey(const ValueKey<String>('dispute-send')));
      final sent = auth.adapter.requests.firstWhere(
        (r) => r.path == '/hires/h1/disputes',
      );
      expect(sent.jsonBody, <String, dynamic>{
        'kind': 'DELIVERABLE_QUALITY',
        'summary': 'The segment is 5 seconds, not 30',
      });
      expectNoOverflow(tester);
    });
  }
}

BuildContext context(WidgetTester tester) =>
    tester.element(find.byType(HireScreen));
