import 'dart:async';

import 'package:ecomsbd/data/notifications/foreground_push.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

/// The FCM `onMessage` handler: a push that arrives while the app is open is
/// posted as a local notification by the native side (`PushChannel.kt`).
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final messenger =
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;

  late MethodChannel channel;
  late List<MethodCall> calls;
  late Object? Function(MethodCall) reply;
  var name = 0;

  setUp(() {
    // A fresh channel per test: a MethodChannel keeps one Dart handler.
    channel = MethodChannel('test/push/${name++}');
    calls = <MethodCall>[];
    reply = (_) => true;
    messenger.setMockMethodCallHandler(channel, (call) async {
      calls.add(call);
      return reply(call);
    });
  });

  tearDown(() => messenger.setMockMethodCallHandler(channel, null));

  RemoteMessage push({
    String? title = 'Customer did not answer',
    String? body = 'CP-20261129-0001 needs you',
    Map<String, dynamic> data = const <String, dynamic>{
      'kind': 'CONFIRMATION_NEEDS_ATTENTION',
      'route': 'orders',
    },
  }) => RemoteMessage(
    messageId: '0:1700000000000000%abc',
    data: data,
    notification: title == null && body == null
        ? null
        : RemoteNotification(title: title, body: body),
  );

  test('a foreground push is posted with its title, body and data', () async {
    final shown = await ForegroundPush(
      channel: channel,
      android: true,
    ).show(push());

    expect(shown, isTrue);
    expect(calls.single.method, 'show');
    expect(calls.single.arguments, <String, Object?>{
      'id': '0:1700000000000000%abc',
      'title': 'Customer did not answer',
      'body': 'CP-20261129-0001 needs you',
      'data': <String, String>{
        'kind': 'CONFIRMATION_NEEDS_ATTENTION',
        'route': 'orders',
      },
    });
  });

  test('listen shows every message of the stream, once per message', () async {
    final messages = StreamController<RemoteMessage>();
    ForegroundPush(channel: channel, android: true)
      ..listen(messages.stream)
      ..listen(messages.stream); // a second listen is ignored

    messages
      ..add(push())
      ..add(push(title: 'Low stock'));
    await pumpEventQueue();

    expect(calls.map((c) => (c.arguments as Map)['title']), <String>[
      'Customer did not answer',
      'Low stock',
    ]);
    await messages.close();
  });

  test('a data-only or untitled message is not shown', () async {
    final foreground = ForegroundPush(channel: channel, android: true);

    expect(await foreground.show(push(title: null, body: null)), isFalse);
    expect(await foreground.show(push(title: '   ')), isFalse);
    expect(calls, isEmpty);
  });

  test('off Android nothing is posted (iOS shows it itself)', () async {
    final foreground = ForegroundPush(channel: channel, android: false);

    expect(await foreground.show(push()), isFalse);
    expect(await foreground.initialTap(), isNull);
    expect(calls, isEmpty);
  });

  test('a native failure never reaches the seller', () async {
    reply = (_) => throw PlatformException(code: 'boom');
    expect(
      await ForegroundPush(channel: channel, android: true).show(push()),
      isFalse,
    );

    messenger.setMockMethodCallHandler(channel, null); // no native side at all
    expect(
      await ForegroundPush(channel: channel, android: true).show(push()),
      isFalse,
    );
  });

  test('a tap on a shown push comes back with its data', () async {
    final foreground = ForegroundPush(channel: channel, android: true);
    final taps = <Map<String, dynamic>>[];
    final subscription = foreground.taps.listen(taps.add);

    await messenger.handlePlatformMessage(
      channel.name,
      channel.codec.encodeMethodCall(
        const MethodCall('tapped', <String, String>{'route': 'inbox'}),
      ),
      (_) {},
    );
    await pumpEventQueue();

    expect(taps, <Map<String, dynamic>>[
      <String, dynamic>{'route': 'inbox'},
    ]);
    await subscription.cancel();
  });

  test('the tap that cold-started the app is read once', () async {
    reply = (call) => call.method == 'initialTap'
        ? <String, String>{'kind': 'CHAT_ORDER_READY'}
        : null;

    final data = await ForegroundPush(
      channel: channel,
      android: true,
    ).initialTap();

    expect(data, <String, dynamic>{'kind': 'CHAT_ORDER_READY'});
    expect(calls.single.method, 'initialTap');
  });
}
