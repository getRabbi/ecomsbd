import 'dart:async';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';
import 'package:flutter/foundation.dart';

import 'foreground_push.dart';

bool get _isIos => !kIsWeb && defaultTargetPlatform == TargetPlatform.iOS;

/// Firebase reads android/app/google-services.json on Android and the
/// GoogleService-Info.plist bundled into the iOS Runner on iOS.
///
/// FCM shows a push only while the app is in the background; one that arrives
/// while the seller has the app open is shown by [ForegroundPush] on Android
/// and by the presentation options on iOS.
Future<void> initializePush() async {
  if (!kIsWeb &&
      (defaultTargetPlatform == TargetPlatform.android ||
          defaultTargetPlatform == TargetPlatform.iOS)) {
    await Firebase.initializeApp();
    if (_isIos) {
      await FirebaseMessaging.instance
          .setForegroundNotificationPresentationOptions(
            alert: true,
            badge: true,
            sound: true,
          );
    } else {
      ForegroundPush.instance.listen(FirebaseMessaging.onMessage);
    }
  }
}

class PushRegistration {
  StreamSubscription<String>? _subscription;
  bool get _available => Firebase.apps.isNotEmpty;

  Future<String?> token() async {
    if (!_available) return null;
    try {
      final messaging = FirebaseMessaging.instance;
      final permission = await messaging.requestPermission();
      if (permission.authorizationStatus == AuthorizationStatus.denied) {
        return null;
      }
      // iOS mints an FCM token only once APNs has issued the device token,
      // and asking before that throws. If APNs is slow, onTokenRefresh
      // delivers the token when it arrives.
      if (_isIos && !await _apnsTokenReady(messaging)) return null;
      return await messaging.getToken();
    } on FirebaseException {
      // Push is optional; the authenticated notification centre remains available.
      return null;
    }
  }

  static Future<bool> _apnsTokenReady(FirebaseMessaging messaging) async {
    for (var attempt = 0; attempt < 10; attempt++) {
      if (await messaging.getAPNSToken() != null) return true;
      await Future<void>.delayed(const Duration(milliseconds: 500));
    }
    return false;
  }

  void listen(Future<void> Function(String) register) {
    if (!_available || _subscription != null) return;
    _subscription = FirebaseMessaging.instance.onTokenRefresh.listen((token) {
      unawaited(register(token));
    }, onError: (Object _) {});
  }

  Future<void> clear() async {
    if (!_available) return;
    try {
      await FirebaseMessaging.instance.deleteToken();
    } on FirebaseException {
      // Backend logout also clears the associated device token.
    }
  }

  void dispose() => unawaited(_subscription?.cancel());
}

/// The data of each notification the seller tapped: one FCM showed while the
/// app was in the background, or one [ForegroundPush] showed while it was
/// open. Empty where push is not set up (tests, the web).
Stream<Map<String, dynamic>> pushTaps() {
  try {
    if (Firebase.apps.isEmpty) {
      return const Stream<Map<String, dynamic>>.empty();
    }
    return _merge(<Stream<Map<String, dynamic>>>[
      FirebaseMessaging.onMessageOpenedApp.map((message) => message.data),
      ForegroundPush.instance.taps,
    ]);
  } on Object {
    return const Stream<Map<String, dynamic>>.empty();
  }
}

/// The data of the notification whose tap launched the app, if one did.
Future<Map<String, dynamic>?> initialPushTap() async {
  try {
    if (Firebase.apps.isEmpty) return null;
    final message = await FirebaseMessaging.instance.getInitialMessage();
    return message?.data ?? await ForegroundPush.instance.initialTap();
  } on Object {
    return null;
  }
}

Stream<T> _merge<T>(List<Stream<T>> sources) {
  final subscriptions = <StreamSubscription<T>>[];
  late final StreamController<T> merged;
  merged = StreamController<T>(
    onListen: () {
      for (final source in sources) {
        subscriptions.add(source.listen(merged.add, onError: (Object _) {}));
      }
    },
    onCancel: () async {
      for (final subscription in subscriptions) {
        await subscription.cancel();
      }
    },
  );
  return merged.stream;
}
