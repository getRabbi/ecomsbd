/// Build-time configuration.
///
/// Supplied with `--dart-define`, never read from a file the app ships, so a
/// debug build cannot accidentally point a release at a development server:
///
/// ```
/// flutter run --dart-define=ECOMSBD_API_BASE_URL=http://10.0.2.2:8000
/// ```
library;

import 'package:flutter/foundation.dart';

class Env {
  const Env._();

  /// Base URL of the ecomsbd API.
  ///
  /// The default is the Android emulator's alias for the host machine's
  /// loopback, which is what a developer running the backend locally needs.
  static const String apiBaseUrl = String.fromEnvironment(
    'ECOMSBD_API_BASE_URL',
    defaultValue: 'http://10.0.2.2:8000',
  );

  static const supabaseUrl = String.fromEnvironment('SUPABASE_URL');
  static const supabaseAnonKey = String.fromEnvironment('SUPABASE_ANON_KEY');
  static const authRedirectUrl = 'com.ecomsbd.app://auth/callback';

  static const String apiVersionPrefix = '/v1';

  // Keep this aligned with the backend flag. Off unless explicitly enabled.
  static const bool phoneOtpLoginEnabled = false;

  /// "Email me a code instead" (D17). Off until the Supabase "Magic Link"
  /// e-mail carries the code (`docs/email-templates/README.md`).
  static const bool emailCodeLoginEnabled = bool.fromEnvironment(
    'EMAIL_CODE_LOGIN',
  );

  /// Native Sign in with Apple, offered on iOS only. Android has no native
  /// Apple sign-in, and its hosted fallback needs an Apple Services ID that
  /// is not configured, so the button stays off there.
  static bool get appleSignInEnabled =>
      !kIsWeb && defaultTargetPlatform == TargetPlatform.iOS;

  // Public OAuth identifiers, never client secrets. Android uses the web
  // client id as serverClientId so the ID token is minted for the backend.
  static const String googleServerClientId = String.fromEnvironment(
    'GOOGLE_CLIENT_ID_WEB',
  );
  static const String googleIosClientId = String.fromEnvironment(
    'GOOGLE_CLIENT_ID_IOS',
  );

  /// Host of the ecomsbd web workspace.
  ///
  /// Store and channel setup — a sign-in at Shopify or Meta, WooCommerce or
  /// website keys — is done there, and the app links to its real pages. The
  /// public host redirects workspace paths here (`apps/web/next.config.ts`).
  static const String webDashboardHost = 'app.ecomsbd.com';

  /// Host of the public site: privacy policy, account deletion and support.
  static const String legalPagesHost = 'ecomsbd.com';

  /// Only a directly distributed APK sets
  /// `--dart-define=ECOMSBD_DIRECT_BUILD=true`. Every other build (Google
  /// Play, App Store, the default) tells the API it is a store build, which is
  /// the restrictive claim the server always believes: no out-of-app payment
  /// option (bKash / Nagad TrxID, bKash web) is offered (master spec §27.1).
  static const bool directBuild = bool.fromEnvironment('ECOMSBD_DIRECT_BUILD');

  /// Sentry DSN. Empty disables reporting.
  static const String sentryDsn = String.fromEnvironment('ECOMSBD_SENTRY_DSN');

  /// Displayed product name. Locked.
  static const String appName = 'ecomsbd';

  static const Duration connectTimeout = Duration(seconds: 12);
  static const Duration receiveTimeout = Duration(seconds: 25);

  /// Whether the API is reached over plain HTTP.
  ///
  /// True only for local development against an emulator host. The Android
  /// manifest sets `usesCleartextTraffic="false"`, so a release build cannot
  /// talk to an http:// endpoint even if one is configured.
  static bool get isInsecureEndpoint => apiBaseUrl.startsWith('http://');

  static bool get isDebugBuild => kDebugMode;
}
