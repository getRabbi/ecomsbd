import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:ecomsbd/core/video.dart';
import 'package:ecomsbd/data/market/market.dart';
import 'package:ecomsbd/features/creator_studio/profile_card.dart';
import 'package:ecomsbd/features/market_v2/creator_profile_screen.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/market_v2_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'commerce_harness.dart';
import 'market_v2_harness.dart';

/// A creator's intro video on the phone: what leaves the phone, where it goes, what the
/// creator reads, and the block a shop sees.

/// The web's own test videos: a real MP4 that says where it was filmed.
String _fixture(String name) => '../web/tests/fixtures/$name.mp4';

const String _path = '/market/creator/profile/intro';

/// The storage behind the signed link.
class _Storage implements HttpClientAdapter {
  Map<String, dynamic> headers = <String, dynamic>{};
  String? url;
  final BytesBuilder body = BytesBuilder();
  int status = 200;

  /// Set: the upload waits for it, or for a cancel.
  Completer<void>? hold;

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    url = '${options.method} ${options.uri}';
    headers = <String, dynamic>{
      for (final entry in options.headers.entries)
        entry.key.toLowerCase(): entry.value,
    };
    if (hold case final Completer<void> hold) {
      await Future.any(<Future<void>>[hold.future, ?cancelFuture]);
    }
    await for (final part in requestStream!) {
      body.add(part);
    }
    return ResponseBody.fromString('', status);
  }

  @override
  void close({bool force = false}) {}
}

class _Picker extends VideoPicker {
  _Picker(this.path);

  final String? path;
  int forgotten = 0;

  @override
  Future<String?> pick() async => path;

  @override
  Future<void> forget() async => forgotten += 1;
}

void _serveUpload(FakeApiAdapter api) => api
  ..onJson('POST', _path, <String, dynamic>{
    'upload_id': 'u1',
    'url': 'https://bucket.test/put?signed=1',
    'headers': <String, dynamic>{'Content-Type': 'video/mp4'},
  })
  ..onJson('POST', '$_path/confirm', <String, dynamic>{});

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
  'url': state == 'REMOVED' ? null : 'https://files.test/a.mp4',
  'seconds': 20,
  'state': state,
};

void main() {
  late Directory temp;
  setUp(() => temp = Directory.systemTemp.createTempSync('intro'));
  tearDown(() => temp.deleteSync(recursive: true));

  /// A changed copy of the test video.
  String changed(void Function(Uint8List bytes) change) {
    final bytes = File(_fixture('place-last')).readAsBytesSync();
    change(bytes);
    return (File('${temp.path}/v.mp4')..writeAsBytesSync(bytes)).path;
  }

  /// The last one: the first box names the codec too, and the index is behind it.
  int find4(Uint8List bytes, String kind) =>
      String.fromCharCodes(bytes).lastIndexOf(kind);

  group('the file', () {
    for (final name in <String>['place-last', 'place-first']) {
      test('$name goes without where it was filmed, else unchanged', () async {
        final before = File(_fixture(name)).readAsBytesSync();
        expect(String.fromCharCodes(before), contains('+00.0000+000.0000/'));
        final video = (await PhoneVideo.open(_fixture(name)))!;
        expect(video.problem, isNull);
        expect(video.seconds, closeTo(2, 0.2));
        final after = Uint8List.fromList(<int>[
          await for (final part in video.read()) ...part,
        ]);
        expect(after.length, before.length);
        expect(video.size, before.length);
        final text = String.fromCharCodes(after);
        for (final word in <String>[
          '+00.0000+000.0000/',
          'Filmed here',
          'track words',
          'udta',
          'meta',
          'loci',
        ]) {
          expect(text.contains(word), isFalse, reason: word);
        }
        // What changed is now nothing, or the name of an empty box.
        final was = String.fromCharCodes(before);
        for (var i = 0; i < before.length; i += 1) {
          if (before[i] == after[i] || after[i] == 0) continue;
          final box = <int>[
            for (var at = i - 3; at <= i; at += 1)
              if (text.startsWith('free', at) &&
                  RegExp('udta|meta').matchAsPrefix(was, at) != null)
                at,
          ];
          expect(box, isNotEmpty, reason: 'byte $i');
        }
      });
    }

    test('what the API would refuse is said before it is sent', () async {
      Future<VideoProblem?> of(String path) async =>
          (await PhoneVideo.open(path))!.problem;
      expect(
        await of(changed((b) => b.setAll(find4(b, 'avc1'), 'hvc1'.codeUnits))),
        VideoProblem.type,
      );
      expect(
        await of(
          changed((b) {
            // The film's header: its time scale, then its length in that scale.
            final header = ByteData.sublistView(b, find4(b, 'mvhd') + 4);
            header.setUint32(16, header.getUint32(12) * 61);
          }),
        ),
        VideoProblem.length,
      );
      final big = changed((_) {});
      File(big).openSync(mode: FileMode.append)
        ..truncateSync(maxIntroBytes + 1)
        ..closeSync();
      expect(await of(big), VideoProblem.size);
      for (final content in <String>['', 'RIFF....WEBP', 'x' * 40]) {
        final other = File('${temp.path}/o.mp4')..writeAsStringSync(content);
        expect(await PhoneVideo.open(other.path), isNull);
      }
    });

    test('it goes to the signed link without our sign-in', () async {
      final api = buildFakeApi();
      _serveUpload(api.adapter);
      final storage = _Storage();
      final sent = <int>[];
      final video = (await PhoneVideo.open(_fixture('place-last')))!;
      await MarketRepository(api.client).sendIntro(
        video,
        storage: Dio()..httpClientAdapter = storage,
        cancel: CancelToken(),
        onSent: sent.add,
      );
      expect(storage.url, 'PUT https://bucket.test/put?signed=1');
      expect(storage.headers.keys, isNot(contains('authorization')));
      expect(storage.headers.keys.where((k) => k.startsWith('x-')), isEmpty);
      expect('${storage.headers['content-type']}', 'video/mp4');
      expect('${storage.headers['content-length']}', '${video.size}');
      expect(storage.body.length, video.size);
      expect(sent.last, 100);
      // Our own API still knows who asks.
      final start = api.adapter.to('POST', _path).single;
      expect(start.headers['authorization'], 'Bearer access');
      expect(start.jsonBody, <String, dynamic>{
        'size': video.size,
        'content_type': 'video/mp4',
      });
      expect(
        api.adapter.to('POST', '$_path/confirm').single.jsonBody,
        <String, dynamic>{'upload_id': 'u1'},
      );
    });

    test('a file that did not arrive is not confirmed', () async {
      final api = buildFakeApi();
      _serveUpload(api.adapter);
      await expectLater(
        MarketRepository(api.client).sendIntro(
          (await PhoneVideo.open(_fixture('place-last')))!,
          storage: Dio()..httpClientAdapter = (_Storage()..status = 403),
          cancel: CancelToken(),
          onSent: (_) {},
        ),
        throwsA(isA<DioException>()),
      );
      expect(api.adapter.to('POST', '$_path/confirm'), isEmpty);
    });
  });

  Future<FakeApiAdapter> card(
    WidgetTester tester,
    J profile, {
    AppLocale locale = AppLocale.en,
    double scale = 1,
    List<Override> overrides = const <Override>[],
  }) => pumpV2(
    tester,
    Scaffold(body: ListView(children: const <Widget>[CreatorProfileCard()])),
    locale: locale,
    scale: scale,
    profile: profileJson(kind: 'CREATOR'),
    overrides: overrides,
    routes: (api) {
      api.onJson('GET', '/market/creator/profile', profile);
      _serveUpload(api);
    },
  );

  /// Lets the real file and stream work go on between frames, a step at a time, until
  /// [done].
  Future<void> work(WidgetTester tester, bool Function() done) async {
    for (var i = 0; i < 400 && !done(); i += 1) {
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 2)),
      );
      await tester.pump(const Duration(milliseconds: 10));
    }
    expect(done(), isTrue, reason: 'the work did not end');
    await settle(tester);
  }

  bool idle() => byKey('intro-pick').evaluate().isNotEmpty;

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
          expect(
            find.text(words[shown ? 'mv.intro.replace' : 'mv.intro.pick']!),
            findsOneWidget,
          );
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
              'intro': <String, dynamic>{
                'url': 'https://files.test/a.mp4',
                'seconds': 42,
              },
            })
            ..onJson(
              'POST',
              '/network/creators/mimdrapes/intro/report',
              <String, dynamic>{},
            ),
        );
        await bring(tester, 'intro-report');
        expect(byKey('go-meet'), findsOneWidget);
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
    await pumpV2(tester, const CreatorProfileScreen(handle: 'mimdrapes'));
    // The menu is there once the page is scrolled to its first part.
    await bring(tester, 'creator-rates');
    expect(byKey('go-rates'), findsOneWidget);
    expect(byKey('creator-intro'), findsNothing);
    expect(byKey('go-meet'), findsNothing);
    await leave(tester);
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
    expect(byKey('intro-pick'), findsNothing);
    await tester.ensureVisible(byKey('intro-remove'));
    await tester.tap(byKey('intro-remove'));
    await settle(tester);
    // Asked once more before it goes.
    expect(api.to('DELETE', _path), isEmpty);
    api.onJson('GET', '/market/creator/profile', _profile(enabled: false));
    await tester.ensureVisible(byKey('intro-remove-yes'));
    await tester.tap(byKey('intro-remove-yes'));
    await settle(tester);
    expect(api.to('DELETE', _path), hasLength(1));
    expect(byKey('intro-part'), findsNothing);
    await leave(tester);
  });

  testWidgets('a picked video is sent and then shown', (tester) async {
    final storage = _Storage();
    final picker = _Picker(_fixture('place-last'));
    final api = await card(
      tester,
      _profile(),
      overrides: <Override>[
        videoPickerProvider.overrideWithValue(picker),
        storageDioProvider.overrideWithValue(
          Dio()..httpClientAdapter = storage,
        ),
      ],
    );
    api.onJson('GET', '/market/creator/profile', _profile(intro: _own('HELD')));
    await tester.ensureVisible(byKey('intro-pick'));
    await tester.tap(byKey('intro-pick'));
    await tester.pump();
    await work(tester, idle);
    expect(api.to('POST', '$_path/confirm'), hasLength(1));
    expect(storage.body.length, File(_fixture('place-last')).lengthSync());
    expect(find.text(marketV2En['mv.intro.HELD']!), findsOneWidget);
    expect(picker.forgotten, 1);
    await leave(tester);
  });

  testWidgets('a wrong file and a failed upload say what to do', (
    tester,
  ) async {
    final storage = _Storage()..status = 500;
    for (final (path, said) in <(String, String)>[
      (changed((b) => b.setAll(find4(b, 'avc1'), 'hvc1'.codeUnits)), 'type'),
      (_fixture('place-last'), 'upload'),
    ]) {
      final api = await card(
        tester,
        _profile(),
        overrides: <Override>[
          videoPickerProvider.overrideWithValue(_Picker(path)),
          storageDioProvider.overrideWithValue(
            Dio()..httpClientAdapter = storage,
          ),
        ],
      );
      await tester.ensureVisible(byKey('intro-pick'));
      await tester.tap(byKey('intro-pick'));
      await tester.pump();
      await work(tester, idle);
      expect(find.text(marketV2En['mv.intro.err.$said']!), findsOneWidget);
      expect(api.to('POST', '$_path/confirm'), isEmpty);
      expect(byKey('intro-pick'), findsOneWidget);
      await leave(tester);
    }
  });

  testWidgets('cancel stops the upload without an error', (tester) async {
    final storage = _Storage()..hold = Completer<void>();
    final api = await card(
      tester,
      _profile(),
      overrides: <Override>[
        videoPickerProvider.overrideWithValue(_Picker(_fixture('place-last'))),
        storageDioProvider.overrideWithValue(
          Dio()..httpClientAdapter = storage,
        ),
      ],
    );
    await tester.ensureVisible(byKey('intro-pick'));
    await tester.tap(byKey('intro-pick'));
    // The upload is on its way.
    await work(tester, () => storage.url != null);
    final cancel = byKey('intro-cancel');
    expect(cancel, findsOneWidget);
    await tester.ensureVisible(cancel);
    await tester.tap(cancel);
    await tester.pump();
    await work(tester, idle);
    expect(api.to('POST', '$_path/confirm'), isEmpty);
    expect(byKey('intro-problem'), findsNothing);
    expect(byKey('intro-pick'), findsOneWidget);
    await leave(tester);
  });
}
