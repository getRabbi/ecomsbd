import 'dart:convert';

import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/data/auth/auth_controller.dart';
import 'package:ecomsbd/data/auth/provider_sign_in.dart';
import 'package:ecomsbd/features/auth/email_auth_screen.dart';
import 'package:ecomsbd/features/auth/verification_screen.dart';
import 'package:ecomsbd/features/onboarding/first_steps_screen.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/login_strings.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../data/auth_harness.dart';
import '../data/fake_api.dart';

void main() {
  late AuthHarness h;
  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    h = AuthHarness();
  });
  tearDown(() {
    h.dispose();
  });

  Widget app(Widget screen, {AppLocale locale = AppLocale.en}) => ProviderScope(
    overrides: [
      authControllerProvider.overrideWith((ref) => h.controller),
      authRepositoryProvider.overrideWithValue(h.repository),
    ],
    child: MaterialApp(
      locale: locale.locale,
      supportedLocales: const <Locale>[Locale('bn'), Locale('en')],
      localizationsDelegates: const <LocalizationsDelegate<Object>>[
        AppStrings.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      home: screen,
    ),
  );

  Future<void> show(
    WidgetTester tester,
    Widget screen, {
    AppLocale locale = AppLocale.en,
  }) async {
    activeAppLocale = locale;
    addTearDown(() => activeAppLocale = AppLocale.en);
    await h.controller.restore();
    await tester.pumpWidget(app(screen, locale: locale));
    await tester.pumpAndSettle();
  }

  Finder key(String name) => find.byKey(Key(name));
  Finder said(String word) => find.text(loginEn[word]!);

  Future<void> press(WidgetTester tester, Finder what) async {
    await tester.ensureVisible(what);
    await tester.pump();
    await tester.tap(what);
    // Not pumpAndSettle: the button's loader never rests while it waits.
    for (var i = 0; i < 12; i++) {
      await tester.pump(const Duration(milliseconds: 50));
    }
  }

  group('log in', () {
    testWidgets('Android offers e-mail and Google, nothing that is off', (
      tester,
    ) async {
      await show(tester, const EmailAuthScreen());
      expect(find.byType(TextField), findsNWidgets(2));
      expect(said('login.google'), findsOneWidget);
      expect(find.textContaining('Apple'), findsNothing);
      expect(find.textContaining('phone', findRichText: true), findsNothing);
      // The code by e-mail stays away until its switch is on (D17).
      expect(key('auth-code'), findsNothing);
    });

    testWidgets('iOS adds Apple beside Google and e-mail', (tester) async {
      debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
      try {
        await show(tester, const EmailAuthScreen());
        expect(find.byType(TextField), findsNWidgets(2));
        expect(said('login.google'), findsOneWidget);
        expect(said('login.apple'), findsOneWidget);
        await press(tester, key('auth-apple'));
        expect(h.provider.requested, <SignInProvider>[SignInProvider.apple]);
      } finally {
        debugDefaultTargetPlatformOverride = null;
      }
    });

    testWidgets('the button is never pale and says what is missing', (
      tester,
    ) async {
      await show(tester, const EmailAuthScreen());
      await press(tester, key('auth-submit'));
      expect(said('login.fullEmail'), findsOneWidget);
      await tester.enterText(key('auth-email'), 'seller@gmial.com');
      await press(tester, key('auth-submit'));
      expect(said('login.noPassword'), findsOneWidget);
      expect(h.transport.requests, isEmpty);

      // A slip in the domain is one tap to put right (D22).
      await press(tester, key('auth-meant'));
      expect(find.text('seller@gmail.com'), findsOneWidget);
      expect(key('auth-meant'), findsNothing);
    });

    testWidgets('after three wrong passwords Google and the code come first', (
      tester,
    ) async {
      await show(tester, const EmailAuthScreen(codeLogin: true));
      await tester.enterText(key('auth-email'), 'seller@example.com');
      await tester.enterText(key('auth-password'), 'not this one');
      double top(Finder what) => tester.getTopLeft(what).dy;
      for (var i = 0; i < 3; i++) {
        expect(key('auth-still'), findsNothing);
        expect(top(key('auth-code')), greaterThan(top(key('auth-submit'))));
        h.transport.failCode = 'invalid_credentials';
        await press(tester, key('auth-submit'));
      }
      expect(key('auth-still'), findsOneWidget);
      expect(top(key('auth-code')), lessThan(top(key('auth-email'))));
      expect(find.text('not this one'), findsOneWidget);
    });

    testWidgets('the way used last time is marked', (tester) async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      await show(tester, const EmailAuthScreen());
      expect(key('auth-last'), findsNothing);
      await press(tester, said('login.google'));
      expect(h.provider.requested, <SignInProvider>[SignInProvider.google]);
      // A new visit on the same phone.
      await tester.pumpWidget(app(const EmailAuthScreen(key: Key('again'))));
      await tester.pumpAndSettle();
      expect(key('auth-last'), findsOneWidget);
    });
  });

  group('create an account', () {
    testWidgets('the role comes first and goes with the account', (
      tester,
    ) async {
      await show(tester, const EmailAuthScreen(mode: EmailAuthMode.register));
      await press(tester, key('auth-submit'));
      expect(said('signup.noRole'), findsOneWidget);
      // Google waits for the role too.
      await press(tester, said('login.google'));
      expect(h.provider.requested, isEmpty);

      await press(tester, key('role-creator'));
      await tester.enterText(key('auth-email'), 'rima@example.com');
      await tester.enterText(key('auth-password'), 'short');
      await press(tester, key('auth-submit'));
      expect(said('login.tooShort'), findsOneWidget);
      await tester.enterText(key('auth-password'), 'long enough');
      await press(tester, key('auth-submit'));
      final sent = h.transport.requests.single;
      expect(sent.url.path, '/auth/v1/signup');
      expect(
        ((jsonDecode(sent.body) as Map)['data'] as Map)['signup_intent'],
        'creator',
      );
    });

    testWidgets(
      'the code: 8 numbers, Bangla digits, a new one after a minute',
      (tester) async {
        await h.controller.restore();
        await h.controller.register('seller@example.com', 'strong password');
        await tester.pumpWidget(app(VerificationScreen(onContinue: () {})));
        await tester.pumpAndSettle();
        expect(h.controller.state.stage, AuthStage.signedOut);
        expect(find.textContaining('seller@example.com'), findsOneWidget);

        // The countdown runs from the first code.
        OutlinedButton again() => tester.widget(key('code-again'));
        expect(again().onPressed, isNull);
        await tester.pump(const Duration(seconds: 61));
        expect(again().onPressed, isNotNull);
        await press(tester, key('code-again'));
        expect(h.transport.requests.last.url.path, '/auth/v1/resend');
        expect(again().onPressed, isNull);

        await tester.enterText(key('code-box'), '১২৩');
        await press(tester, key('code-submit'));
        expect(
          find.text(loginEn['code.short']!.replaceAll('{n}', '3')),
          findsOneWidget,
        );
        await tester.enterText(key('code-box'), '১২৩৪-৫৬৭৮');
        await tester.pump();
        expect(find.text('12345678'), findsOneWidget);
        await press(tester, key('code-submit'));
        expect(
          h.transport.requests.map((r) => r.url.path),
          contains('/auth/v1/verify'),
        );
        expect(h.controller.state.verificationEmail, isNull);
        await tester.pumpWidget(const SizedBox());
      },
    );
  });

  testWidgets('an old reset link shows no form, only the way to a new one', (
    tester,
  ) async {
    await show(
      tester,
      const EmailAuthScreen(mode: EmailAuthMode.resetPassword),
    );
    expect(find.byType(TextField), findsNothing);
    expect(said('fresh.ask'), findsOneWidget);
    expect(h.transport.requests, isEmpty);
  });

  group('first steps', () {
    /// Logged in with no workspace; the API remembers the role it is given.
    Future<void> logIn(
      WidgetTester tester, {
      String? role,
      bool creators = true,
    }) async {
      var kept = role;
      var shop = false;
      h.adapter
        ..on(
          'GET',
          '/me',
          (_) => FakeReply(<String, dynamic>{
            'user_id': 'user-1',
            'session_id': 'session-1',
            'tenant_id': shop ? 'shop-1' : null,
            'role': shop ? 'OWNER' : null,
            'permissions': const <String>[],
            'needs_onboarding': true,
            'market_creator_signup': creators,
            'signup_intent': kept,
            'tenants': const <dynamic>[],
          }),
        )
        ..on('PUT', '/me/signup-intent', (request) {
          kept = (request.jsonBody['role'] as String).toUpperCase();
          return const FakeReply(<String, dynamic>{});
        })
        ..on('POST', '/tenants', (_) {
          shop = true;
          return const FakeReply(<String, dynamic>{'id': 'shop-1'});
        })
        ..onJson('POST', '/auth/select-tenant', const {});
      final done = h.controller.login('seller@example.com', 'strong password');
      for (var i = 0; i < 12; i++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(await done, isTrue);
    }

    testWidgets('somebody without a role is asked, and can change it', (
      tester,
    ) async {
      await logIn(tester);
      await tester.pumpWidget(app(FirstStepsScreen(onComplete: () {})));
      await tester.pumpAndSettle();
      await press(tester, key('role-seller'));
      expect(key('shop-name'), findsOneWidget);
      await press(tester, said('setup.toCreatorGo'));
      expect(key('setup-next'), findsOneWidget);
      expect(
        h.adapter.to('PUT', '/me/signup-intent').map((r) => r.jsonBody['role']),
        <String>['seller', 'creator'],
      );
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('a shop opens with its name and what it sells', (tester) async {
      await logIn(tester, role: 'SELLER');
      await tester.pumpWidget(app(FirstStepsScreen(onComplete: () {})));
      await tester.pumpAndSettle();
      await press(tester, key('shop-open'));
      expect(said('setup.noShopName'), findsOneWidget);
      expect(said('setup.noKind'), findsOneWidget);
      await tester.enterText(
        find.descendant(of: key('shop-name'), matching: find.byType(TextField)),
        'Example Shop',
      );
      await press(tester, key('kind-HOME'));
      await press(tester, key('shop-open'));
      final made = h.adapter.requests
          .where((r) => r.method == 'POST' && r.body is Map)
          .map((r) => r.jsonBody)
          .where((body) => body.containsKey('business_category'));
      expect(made.single, <String, dynamic>{
        'name': 'Example Shop',
        'business_category': 'HOME',
      });
    });

    testWidgets('while creators cannot join there is nothing to choose', (
      tester,
    ) async {
      await logIn(tester, creators: false);
      await tester.pumpWidget(app(FirstStepsScreen(onComplete: () {})));
      await tester.pumpAndSettle();
      expect(key('shop-name'), findsOneWidget);
      expect(said('setup.toCreatorGo'), findsNothing);
    });
  });

  // The smallest phone, in the larger text many people use.
  for (final locale in AppLocale.values) {
    for (final (name, screen) in <(String, Widget)>[
      ('log in', const EmailAuthScreen(codeLogin: true)),
      ('sign up', const EmailAuthScreen(mode: EmailAuthMode.register)),
      ('forgotten', const EmailAuthScreen(mode: EmailAuthMode.forgotPassword)),
      (
        'new password',
        const EmailAuthScreen(
          mode: EmailAuthMode.resetPassword,
          resetToken: 'sdk-recovery',
        ),
      ),
      ('role', FirstStepsScreen(onComplete: () {})),
    ]) {
      testWidgets('$name fits 360×800 at 130% (${locale.name})', (
        tester,
      ) async {
        tester.view.physicalSize = const Size(360, 800) * 3;
        tester.view.devicePixelRatio = 3;
        tester.platformDispatcher.textScaleFactorTestValue = 1.3;
        addTearDown(tester.view.reset);
        addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
        await show(tester, screen, locale: locale);
        expect(tester.takeException(), isNull);
      });
    }
  }
}
