import 'dart:async';

import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

/// Shows a push that arrives while the app is open.
///
/// FCM draws a notification message itself only while the app is in the
/// background. In the foreground it hands the message to `onMessage` and shows
/// nothing, so a seller looking at the app missed the alert. On Android the
/// native side (`PushChannel.kt`, MethodChannel `ecomsbd/push`) posts it as a
/// local notification on the channel FCM uses for background pushes, so one
/// set of channel settings covers both. A tap on it comes back through [taps]
/// (or [initialTap] after a cold start) with the push's data, like a tapped
/// FCM push. iOS shows foreground pushes itself (presentation options).
class ForegroundPush {
  ForegroundPush({MethodChannel? channel, bool? android})
    : _channel = channel ?? const MethodChannel(channelName),
      _android =
          android ??
          (!kIsWeb && defaultTargetPlatform == TargetPlatform.android);

  static const channelName = 'ecomsbd/push';

  /// The app's one instance: a MethodChannel has a single Dart handler.
  static final instance = ForegroundPush();

  final MethodChannel _channel;
  final bool _android;
  final _taps = StreamController<Map<String, dynamic>>.broadcast();
  StreamSubscription<RemoteMessage>? _subscription;
  bool _handling = false;

  /// Shows every notification message of [messages] (`FirebaseMessaging.onMessage`).
  void listen(Stream<RemoteMessage> messages) {
    if (_subscription != null) return;
    _subscription = messages.listen(
      (message) => unawaited(show(message)),
      onError: (Object _) {},
    );
  }

  /// Posts [message] as a local notification; whether one was posted.
  ///
  /// A data-only message (no title) is not meant for the shade, and a failure
  /// on the native side never reaches the seller: the alert is still in the
  /// notification centre.
  Future<bool> show(RemoteMessage message) async {
    if (!_android) return false;
    final notification = message.notification;
    final title = notification?.title?.trim() ?? '';
    if (title.isEmpty) return false;
    _handleTaps();
    try {
      final shown = await _channel.invokeMethod<bool>('show', <String, Object?>{
        'id': message.messageId ?? '',
        'title': title,
        'body': notification?.body ?? '',
        'data': <String, String>{
          for (final entry in message.data.entries) entry.key: '${entry.value}',
        },
      });
      return shown ?? false;
    } on PlatformException {
      return false;
    } on MissingPluginException {
      return false;
    }
  }

  /// The data of each shown notification the seller tapped.
  Stream<Map<String, dynamic>> get taps {
    _handleTaps();
    return _taps.stream;
  }

  /// The data of the shown notification whose tap launched the app, if one did.
  Future<Map<String, dynamic>?> initialTap() async {
    if (!_android) return null;
    try {
      return _data(await _channel.invokeMethod<Object?>('initialTap'));
    } on PlatformException {
      return null;
    } on MissingPluginException {
      return null;
    }
  }

  void _handleTaps() {
    if (_handling || !_android) return;
    _handling = true;
    _channel.setMethodCallHandler((call) async {
      if (call.method == 'tapped') {
        final data = _data(call.arguments);
        if (data != null) _taps.add(data);
      }
      return null;
    });
  }

  static Map<String, dynamic>? _data(Object? raw) {
    if (raw is! Map) return null;
    return <String, dynamic>{
      for (final entry in raw.entries)
        if (entry.key is String && entry.value is String)
          entry.key as String: entry.value,
    };
  }
}
