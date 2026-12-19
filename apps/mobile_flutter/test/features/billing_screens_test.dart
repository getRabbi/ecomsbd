import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/core/env.dart';
import 'package:ecomsbd/data/account/apple_deletion_authorization.dart';
import 'package:ecomsbd/features/settings/account_security_screen.dart';
import 'package:ecomsbd/features/settings/data_privacy_screen.dart';
import 'package:ecomsbd/features/settings/notification_settings_screen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import 'commerce_harness.dart';

/// The account, notification and privacy screens, against a fake server.
void main() {
  group('Devices screen', () {
    testWidgets('marks this device and offers to sign out the others', (
      tester,
    ) async {
      final harness = CommerceHarness()
        ..adapter.onJson('GET', '/account/devices', <Map<String, dynamic>>[
          _deviceJson(isCurrent: true, model: 'Redmi Note 12'),
          _deviceJson(
            id: '22222222-2222-4222-8222-222222222222',
            model: 'Galaxy A14',
          ),
        ]);
      await pumpCommerceScreen(
        tester,
        const AccountSecurityScreen(),
        harness: harness,
      );

      expect(find.text('This device'), findsOneWidget);
      // Exactly one sign-out button: the current device does not get one, so a
      // seller cannot lock themselves out by tapping the wrong row.
      expect(find.widgetWithText(TextButton, 'Sign out'), findsOneWidget);
      expectNoOverflow(tester);
    });

    testWidgets('signing out every other device is confirmed first', (
      tester,
    ) async {
      final harness = CommerceHarness()
        ..adapter.onJson('GET', '/account/devices', <Map<String, dynamic>>[
          _deviceJson(isCurrent: true),
        ]);
      await pumpCommerceScreen(
        tester,
        const AccountSecurityScreen(),
        harness: harness,
      );

      await tester.tap(find.text('Sign out every other device'));
      await settle(tester);

      expect(find.text('Sign out every other device?'), findsOneWidget);
      expect(find.textContaining('This phone stays signed in'), findsOneWidget);
    });
  });

  group('Notification settings', () {
    testWidgets('a transport that does not exist is shown as unavailable', (
      tester,
    ) async {
      final harness = CommerceHarness()
        ..adapter.onJson(
          'GET',
          '/account/notification-preferences',
          _preferencesJson(),
        );
      await pumpCommerceScreen(
        tester,
        const NotificationSettingsScreen(),
        harness: harness,
      );

      // Better than a switch that silently changes nothing.
      expect(find.text('Not switched on yet in this app'), findsOneWidget);
      expect(
        find.text('Not switched on yet — no SMS provider is connected'),
        findsOneWidget,
      );
    });

    testWidgets('says the centre keeps everything regardless', (tester) async {
      final harness = CommerceHarness()
        ..adapter.onJson(
          'GET',
          '/account/notification-preferences',
          _preferencesJson(),
        );
      await pumpCommerceScreen(
        tester,
        const NotificationSettingsScreen(),
        harness: harness,
      );

      // Section 94: push is a second copy. A seller turning it off should know
      // they are not turning off the information.
      expect(
        find.textContaining('always in your notification centre'),
        findsOneWidget,
      );
    });

    testWidgets('routine tracking push is off by default', (tester) async {
      final harness = CommerceHarness()
        ..adapter.onJson(
          'GET',
          '/account/notification-preferences',
          _preferencesJson(),
        );
      await pumpCommerceScreen(
        tester,
        const NotificationSettingsScreen(),
        harness: harness,
      );

      expect(find.text('Every tracking update'), findsOneWidget);
      expect(find.textContaining('one push per scan is noise'), findsOneWidget);
    });
  });

  group('Data and privacy', () {
    testWidgets('says what is removed and what is kept', (tester) async {
      final harness = CommerceHarness(extraOverrides: [_testAuth()])
        ..adapter.onJson('GET', '/account/privacy', _privacyJson())
        ..adapter.onJson('GET', '/exports', <Map<String, dynamic>>[]);
      await pumpCommerceScreen(
        tester,
        const DataPrivacyScreen(),
        harness: harness,
      );
      await tester.drag(find.byType(ListView), const Offset(0, -600));
      await settle(tester);

      // Section 100. Both halves, in the server's own words.
      expect(find.text('Permanently removed'), findsOneWidget);
      expect(find.text('Kept, with names and numbers removed'), findsOneWidget);
      expect(find.textContaining('Customer names'), findsOneWidget);
      expect(find.textContaining('financial ledger'), findsOneWidget);
    });

    testWidgets('the privacy policy link names the public host', (
      tester,
    ) async {
      final harness = CommerceHarness(extraOverrides: [_testAuth()])
        ..adapter.onJson('GET', '/account/privacy', _privacyJson())
        ..adapter.onJson('GET', '/exports', <Map<String, dynamic>>[]);
      await pumpCommerceScreen(
        tester,
        const DataPrivacyScreen(),
        harness: harness,
      );

      // Legal pages live on the apex, the workspace on app. (2026-11 move);
      // the old scalemyprints.com pages are gone.
      expect(Env.legalPagesHost, 'ecomsbd.com');
      expect(Env.webDashboardHost, 'app.ecomsbd.com');
      expect(
        find.text('ecomsbd.com/privacy-policy', skipOffstage: false),
        findsOneWidget,
      );
    });

    testWidgets('closing the account needs the word typed', (tester) async {
      final harness = CommerceHarness(extraOverrides: [_testAuth()])
        ..adapter.onJson('GET', '/account/privacy', _privacyJson())
        ..adapter.onJson('GET', '/exports', <Map<String, dynamic>>[]);
      await pumpCommerceScreen(
        tester,
        const DataPrivacyScreen(),
        harness: harness,
      );
      await tester.drag(find.byType(ListView), const Offset(0, -900));
      await settle(tester);

      await tester.tap(find.text('Close my account'));
      await settle(tester);

      expect(find.text('Close this shop?'), findsOneWidget);
      // The confirm button stays disabled until CLOSE is typed: this is the one
      // action a seller cannot undo by tapping again.
      final confirm = tester.widget<FilledButton>(
        find.widgetWithText(FilledButton, 'Close my account'),
      );
      expect(confirm.onPressed, isNull);
    });

    testWidgets('an Apple seller sends a fresh code with the request', (
      tester,
    ) async {
      final harness = _deletionHarness(() async => 'apple-code');
      await _closeAccount(tester, harness);

      final sent = harness.adapter.to('POST', '/account/delete');
      expect(sent, hasLength(1));
      expect(sent.single.jsonBody, <String, dynamic>{
        'confirm': 'CLOSE',
        'apple_authorization_code': 'apple-code',
      });
    });

    testWidgets('dismissing the Apple sheet closes nothing', (tester) async {
      final harness = _deletionHarness(
        () async => throw const AppleDeletionCancelled(),
      );
      await _closeAccount(tester, harness);

      expect(harness.adapter.to('POST', '/account/delete'), isEmpty);
    });

    testWidgets('other sellers send no Apple code', (tester) async {
      final harness = _deletionHarness(() async => null);
      await _closeAccount(tester, harness);

      expect(
        harness.adapter.to('POST', '/account/delete').single.jsonBody,
        <String, dynamic>{'confirm': 'CLOSE'},
      );
    });

    testWidgets('a scheduled deletion offers to keep the account', (
      tester,
    ) async {
      final harness = CommerceHarness(extraOverrides: [_testAuth()])
        ..adapter.onJson(
          'GET',
          '/account/privacy',
          _privacyJson(requested: true, scheduledFor: '2026-09-24T00:00:00Z'),
        )
        ..adapter.onJson('GET', '/exports', <Map<String, dynamic>>[]);
      await pumpCommerceScreen(
        tester,
        const DataPrivacyScreen(),
        harness: harness,
      );
      await tester.drag(find.byType(ListView), const Offset(0, -600));
      await settle(tester);

      expect(find.text('Your account will close'), findsOneWidget);
      expect(find.text('Keep my account'), findsOneWidget);
      expect(find.textContaining('you can change your mind'), findsOneWidget);
    });
  });
}

// --------------------------------------------------------------------------- //
// Fixtures
// --------------------------------------------------------------------------- //

Map<String, dynamic> _deviceJson({
  String id = '11111111-1111-4111-8111-111111111111',
  String model = 'Redmi Note 12',
  bool isCurrent = false,
}) {
  return <String, dynamic>{
    'id': id,
    'platform': 'ANDROID',
    'app_version': '0.1.0',
    'os_version': 'Android 13',
    'model': model,
    'last_seen_at': '2026-09-10T09:00:00Z',
    'created_at': '2026-09-01T09:00:00Z',
    'revoked': false,
    'is_current': isCurrent,
    'push_enabled': false,
  };
}

Map<String, dynamic> _preferencesJson() {
  return <String, dynamic>{
    'push_enabled': true,
    'sms_enabled': false,
    'muted_kinds': <String>[],
    'routine_tracking_push': false,
    'quiet_hours_start': null,
    'quiet_hours_end': null,
    // The shipped state: no transport is configured in this deployment.
    'push_transport_available': false,
    'sms_transport_available': false,
  };
}

/// Data and privacy reads the signed-in profile (creator wording), so its
/// tests need an auth controller that never touches Supabase.instance.
Override _testAuth() {
  final auth = AuthHarness();
  addTearDown(auth.dispose);
  return authControllerProvider.overrideWith((ref) => auth.controller);
}

CommerceHarness _deletionHarness(AppleDeletionAuthorizer apple) {
  return CommerceHarness(
      extraOverrides: [
        _testAuth(),
        appleDeletionAuthorizerProvider.overrideWithValue(apple),
      ],
    )
    ..adapter.onJson('GET', '/account/privacy', _privacyJson())
    ..adapter.onJson('GET', '/exports', <Map<String, dynamic>>[])
    ..adapter.onJson('POST', '/account/delete', <String, dynamic>{
      'status': 'SCHEDULED',
      'scheduled_for': '2026-10-14T00:00:00Z',
      'grace_days': 14,
      'retention_note': 'Kept in anonymised form.',
    });
}

/// Types the confirmation and closes the account.
Future<void> _closeAccount(WidgetTester tester, CommerceHarness harness) async {
  await pumpCommerceScreen(tester, const DataPrivacyScreen(), harness: harness);
  await tester.drag(find.byType(ListView), const Offset(0, -900));
  await settle(tester);
  await tester.tap(find.text('Close my account'));
  await settle(tester);
  await tester.enterText(find.byType(TextField), 'CLOSE');
  await settle(tester);
  await tester.tap(find.widgetWithText(FilledButton, 'Close my account'));
  await settle(tester);
}

Map<String, dynamic> _privacyJson({
  bool requested = false,
  String? scheduledFor,
}) {
  return <String, dynamic>{
    'retention_note':
        'Your customers’ names, phone numbers and addresses are permanently '
        'anonymised. Your money records are kept in anonymised form.',
    'grace_days': 14,
    'deletion_requested': requested,
    'scheduled_for': scheduledFor,
    'anonymised_on_deletion': <String>[
      'Customer names, phone numbers and addresses',
      'Your own name and contact number',
    ],
    'retained_after_deletion': <String>[
      'The financial ledger, in anonymised form',
      'COD receivables and payouts, in anonymised form',
    ],
  };
}
