import 'package:ecomsbd/features/creator_studio/profile_card.dart';
import 'package:ecomsbd/features/market_v2/creator_profile_screen.dart';
import 'package:ecomsbd/features/market_v2/profile_parts.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/market_v2_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'commerce_harness.dart';
import 'market_v2_harness.dart';

/// A creator's intro video on the phone, a YouTube link: what is sent, what the creator
/// reads, the block a shop sees, and that a tap opens YouTube.

const String _path = '/market/creator/profile/intro';
const String _vid = 'dQw4w9WgXcQ';

/// What the phone is asked to open; [opens] is what it answers.
List<String> _browser({bool opens = true}) {
  const channel = MethodChannel('plugins.flutter.io/url_launcher');
  final asked = <String>[];
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        ..setMockMethodCallHandler(channel, (call) async {
          if (call.method == 'launch') {
            asked.add((call.arguments as Map)['url'] as String);
          }
          return opens;
        });
  addTearDown(() => messenger.setMockMethodCallHandler(channel, null));
  return asked;
}

J _profile({J? intro, bool enabled = true}) => <String, dynamic>{
  'handle': 'rima',
  'display_name': 'Rima Styles and Everyday Fashion',
  'niches': <String>['kids'],
  'audience_districts': <String>['Dhaka'],
  'next_step': 'DONE',
  'terms_version': 'v1',
  'intro': intro,
  'intro_enabled': enabled,
};

J _own(String state) => <String, dynamic>{
  'youtube_id': state == 'REMOVED' ? null : _vid,
  'state': state,
};

void main() {
  Future<FakeApiAdapter> card(
    WidgetTester tester,
    J profile, {
    AppLocale locale = AppLocale.en,
    double scale = 1,
  }) => pumpV2(
    tester,
    Scaffold(body: ListView(children: const <Widget>[CreatorProfileCard()])),
    locale: locale,
    scale: scale,
    profile: profileJson(kind: 'CREATOR'),
    routes: (api) => api.onJson('GET', '/market/creator/profile', profile),
  );

  Future<void> tap(WidgetTester tester, String key) async {
    await tester.ensureVisible(byKey(key));
    await tester.tap(byKey(key));
    await settle(tester);
  }

  for (final locale in AppLocale.values) {
    final words = locale == AppLocale.bn ? marketV2Bn : marketV2En;
    for (final scale in <double>[1, 1.35]) {
      final name = '${locale.name}, text × $scale';

      testWidgets('the creator reads what became of it ($name)', (
        tester,
      ) async {
        for (final state in <String?>[null, 'LIVE', 'HELD', 'REMOVED']) {
          await card(
            tester,
            _profile(intro: state == null ? null : _own(state)),
            locale: locale,
            scale: scale,
          );
          expect(tester.takeException(), isNull);
          final shown = state == 'LIVE' || state == 'HELD';
          if (state != null) {
            expect(find.text(words['mv.intro.$state']!), findsOneWidget);
          }
          expect(byKey('intro-video'), shown ? findsOneWidget : findsNothing);
          expect(byKey('intro-remove'), shown ? findsOneWidget : findsNothing);
          expect(find.text(words['mv.intro.warn']!), findsOneWidget);
          expect(byKey('intro-change'), shown ? findsOneWidget : findsNothing);
          expect(byKey('intro-url'), shown ? findsNothing : findsOneWidget);
          if (shown) {
            await tap(tester, 'intro-change');
            expect(tester.takeException(), isNull);
          }
          for (final step in <String>['step1', 'step2', 'step3']) {
            expect(
              find.textContaining(words['mv.intro.$step']!),
              findsOneWidget,
            );
          }
          expect(find.text(words['mv.intro.link']!), findsOneWidget);
          expect(find.text(words['mv.intro.save']!), findsOneWidget);
          await leave(tester);
        }
      });

      testWidgets('a shop sees the block and can report it ($name)', (
        tester,
      ) async {
        final api = await pumpV2(
          tester,
          const CreatorProfileScreen(handle: 'mimdrapes'),
          locale: locale,
          scale: scale,
          routes: (api) => api
            ..onJson('GET', '/network/creators/mimdrapes', <String, dynamic>{
              ...creatorPageJson(),
              'intro': <String, dynamic>{'youtube_id': _vid},
            })
            ..onJson(
              'POST',
              '/network/creators/mimdrapes/intro/report',
              <String, dynamic>{},
            ),
        );
        final asked = _browser();
        await bring(tester, 'intro-report');
        expect(byKey('go-meet'), findsOneWidget);
        expect(find.text(words['mv.intro.watch']!), findsOneWidget);
        await press(tester, 'intro-video');
        expect(asked, <String>['https://www.youtube.com/watch?v=$_vid']);
        expect(byKey('intro-not-opened'), findsNothing);
        await press(tester, 'intro-report');
        expect(tester.takeException(), isNull);
        await press(tester, 'intro-report-FAKE');
        expect(
          api
              .to('POST', '/network/creators/mimdrapes/intro/report')
              .single
              .jsonBody,
          <String, dynamic>{'reason': 'FAKE'},
        );
        expect(byKey('creator-intro'), findsNothing);
        await leave(tester);
      });
    }
  }

  testWidgets('no video: no block and no place for it in the menu', (
    tester,
  ) async {
    for (final intro in <J?>[
      null,
      // From the time of uploads, and an id that is not one.
      <String, dynamic>{'url': 'https://files.test/a.mp4', 'seconds': 42},
      <String, dynamic>{'youtube_id': 'x/../evil.com'},
    ]) {
      await pumpV2(
        tester,
        const CreatorProfileScreen(handle: 'mimdrapes'),
        routes: (api) => api.onJson(
          'GET',
          '/network/creators/mimdrapes',
          <String, dynamic>{...creatorPageJson(), 'intro': intro},
        ),
      );
      // The menu is there once the page is scrolled to its first part.
      await bring(tester, 'creator-rates');
      expect(byKey('go-rates'), findsOneWidget);
      expect(byKey('creator-intro'), findsNothing);
      expect(byKey('go-meet'), findsNothing);
      await leave(tester);
    }
  });

  testWidgets('switched off: nothing to add, an old one can still go', (
    tester,
  ) async {
    await card(tester, _profile(enabled: false));
    expect(byKey('intro-part'), findsNothing);
    await leave(tester);

    final api = await card(
      tester,
      _profile(intro: _own('LIVE'), enabled: false),
    );
    api.onJson('DELETE', _path, <String, dynamic>{});
    expect(find.text(marketV2En['mv.intro.off']!), findsOneWidget);
    expect(byKey('intro-url'), findsNothing);
    expect(byKey('intro-change'), findsNothing);
    await tap(tester, 'intro-remove');
    // Asked once more before it goes.
    expect(api.to('DELETE', _path), isEmpty);
    api.onJson('GET', '/market/creator/profile', _profile(enabled: false));
    await tap(tester, 'intro-remove-yes');
    expect(api.to('DELETE', _path), hasLength(1));
    expect(byKey('intro-part'), findsNothing);
    await leave(tester);
  });

  testWidgets('a pasted link is sent, and then the video is there', (
    tester,
  ) async {
    final api = await card(tester, _profile());
    api
      ..onJson('PUT', _path, <String, dynamic>{})
      ..onJson('GET', '/market/creator/profile', _profile(intro: _own('HELD')));
    // Nothing typed, nothing sent.
    await tap(tester, 'intro-save');
    expect(api.to('PUT', _path), isEmpty);
    await tester.enterText(byKey('intro-url'), ' https://youtu.be/$_vid?si=a ');
    await tap(tester, 'intro-save');
    expect(api.to('PUT', _path).single.jsonBody, <String, dynamic>{
      'url': 'https://youtu.be/$_vid?si=a',
    });
    expect(find.text(marketV2En['mv.intro.HELD']!), findsOneWidget);
    expect(byKey('intro-video'), findsOneWidget);
    expect(byKey('intro-url'), findsNothing);
    await leave(tester);
  });

  testWidgets('a refused link stays, with what the API says about it', (
    tester,
  ) async {
    for (final locale in AppLocale.values) {
      final api = await card(tester, _profile(), locale: locale);
      const refusal = <String, dynamic>{
        'code': 'VALIDATION_ERROR',
        'message_en': 'Turn on Allow embedding',
        'message_bn': 'Allow embedding চালু করুন',
        'reference_id': 'r1',
        'retryable': false,
        'details': <String, dynamic>{'field': 'url', 'reason': 'embed'},
      };
      api.on('PUT', _path, (_) => const FakeReply(refusal, statusCode: 422));
      await tester.enterText(byKey('intro-url'), 'https://youtu.be/$_vid');
      await tap(tester, 'intro-save');
      expect(byKey('intro-problem'), findsOneWidget);
      expect(
        find.text(
          locale == AppLocale.bn
              ? 'Allow embedding চালু করুন'
              : 'Turn on Allow embedding',
        ),
        findsOneWidget,
      );
      expect(find.text('https://youtu.be/$_vid'), findsOneWidget);
      expect(byKey('intro-save'), findsOneWidget);
      await leave(tester);
    }
  });

  testWidgets('a phone that cannot open YouTube says so', (tester) async {
    await card(tester, _profile(intro: _own('LIVE')));
    final asked = _browser(opens: false);
    await tap(tester, 'intro-video');
    expect(asked, hasLength(1));
    expect(find.text(marketV2En['mv.intro.noYoutube']!), findsOneWidget);
    await leave(tester);
  });

  test('only an id of eleven characters is one', () {
    expect(IntroPoster.valid(_vid), isTrue);
    for (final wrong in <Object?>[
      null,
      '',
      7,
      'short',
      '${_vid}x',
      '$_vid\n',
      'https://a.b',
    ]) {
      expect(IntroPoster.valid(wrong), isFalse, reason: '$wrong');
    }
  });
}
