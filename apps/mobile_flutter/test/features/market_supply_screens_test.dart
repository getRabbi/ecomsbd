import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/data/auth/auth_controller.dart';
import 'package:ecomsbd/data/auth/auth_models.dart';
import 'package:ecomsbd/data/market/market.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/creator_studio/become_creator_screen.dart';
import 'package:ecomsbd/features/creator_studio/creator_onboarding.dart';
import 'package:ecomsbd/features/creator_studio/profile_card.dart';
import 'package:ecomsbd/features/market_seller/creators_tab.dart';
import 'package:ecomsbd/features/market_seller/post_listing_screen.dart';
import 'package:ecomsbd/features/menu/more_screen.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/listings_strings.dart';
import 'package:ecomsbd/l10n/login_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// V5 Phase M1 screens on the phone (WP-M1.1, WP-M1.5):
///
/// * creator onboarding, one step at a time, saves each answer;
/// * the seller's Join card (owner only) and the deal wizard's first step;
/// * "Become a creator";
/// * every screen fits 360×800 in English and Bangla;
/// * the advisor math matches spec Appendix A.

AccountProfile _profile({
  List<String> permissions = const <String>['settings.manage'],
  bool creatorSignup = true,
  bool hire = false,
}) => AccountProfile.fromJson(<String, dynamic>{
  'user_id': 'user-1',
  'session_id': 'session-1',
  'masked_phone': null,
  'display_name': 'Rima',
  'locale': 'en',
  'tenant_id': 'shop-1',
  'role': 'OWNER',
  'permissions': permissions,
  'needs_onboarding': false,
  'market_available': true,
  'market_creator_signup': creatorSignup,
  'hire_available': hire,
  'tenants': const <Map<String, dynamic>>[
    <String, dynamic>{
      'id': 'shop-1',
      'name': 'Noor Fashion',
      'role': 'OWNER',
      'onboarding_complete': true,
      'kind': 'SELLER',
    },
  ],
});

class _Profiled extends AuthController {
  _Profiled(super.repository, AccountProfile profile)
    : super(providerSignIn: FakeProviderSignIn()) {
    state = AuthState(stage: AuthStage.ready, profile: profile);
  }
}

/// A screen over a fake API: routes on [AuthHarness.adapter].
Future<AuthHarness> _pump(
  WidgetTester tester,
  Widget home, {
  AppLocale locale = AppLocale.en,
  AccountProfile? profile,
  void Function(AuthHarness)? routes,
}) async {
  final auth = AuthHarness();
  routes?.call(auth);
  final controller = _Profiled(auth.repository, profile ?? _profile());
  tester.view.physicalSize = referencePhone * 3;
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  addTearDown(() async {
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump();
    if (controller.mounted) controller.dispose();
    auth.dispose();
    activeAppLocale = AppLocale.en;
  });
  activeAppLocale = locale;
  await tester.pumpWidget(
    ProviderScope(
      key: UniqueKey(),
      overrides: <Override>[
        effectsModeProvider.overrideWith((ref) => EffectsMode.reduced),
        authControllerProvider.overrideWith((ref) => controller),
        marketRepositoryProvider.overrideWithValue(
          MarketRepository(auth.repository.api),
        ),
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
        home: home,
      ),
    ),
  );
  await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
  return auth;
}

CreatorProfile _creator(CreatorStep step) => CreatorProfile(
  displayName: 'Rima',
  nextStep: step,
  termsVersion: 'v1',
  handle: step == CreatorStep.handle ? null : 'rima',
);

const _niches = <String, dynamic>{
  'next_step': 'NICHES',
  'niches': <Map<String, dynamic>>[
    <String, dynamic>{
      'slug': 'mens-fashion',
      'name_en': "Men's fashion",
      'name_bn': 'ছেলেদের ফ্যাশন',
    },
    <String, dynamic>{
      'slug': 'kids',
      'name_en': 'Kids & baby',
      'name_bn': 'শিশু ও বেবি',
    },
    <String, dynamic>{
      'slug': 'beauty-skincare',
      'name_en': 'Beauty & skincare',
      'name_bn': 'বিউটি ও স্কিনকেয়ার',
    },
  ],
};

const _free = <String, dynamic>{'handle': 'rima', 'state': 'free'};

void main() {
  group('advisor math (Appendix A)', () {
    const inputs = AdviceInputs(
      pricePaisa: 100000,
      costPaisa: 55000,
      deliveryChargePaisa: 9000,
      codFeePaisa: 1000,
      returnLossPaisa: 11000,
      feeShare: 0.2,
      estimated: <String>[],
    );

    test('profit and break-even at 10%', () {
      expect(inputs.profitAt(1000), 23000);
      expect(inputs.breakEvenAt(1000)!.toStringAsFixed(3), '0.324');
      expect(inputs.breakEvenAt(5000), isNull);
    });

    test('a profile reads its next step', () {
      expect(
        CreatorProfile.fromJson(const <String, dynamic>{
          'next_step': 'CHANNELS',
        }).nextStep,
        CreatorStep.channels,
      );
      expect(
        CreatorProfile.fromJson(const <String, dynamic>{}).nextStep,
        CreatorStep.done,
      );
    });
  });

  group('creator onboarding', () {
    for (final locale in AppLocale.values) {
      for (final step in <CreatorStep>[
        CreatorStep.handle,
        CreatorStep.niches,
        CreatorStep.channels,
        CreatorStep.districts,
        CreatorStep.terms,
      ]) {
        testWidgets('${step.name} fits 360×800 (${locale.name})', (
          tester,
        ) async {
          await _pump(
            tester,
            Scaffold(
              body: ListView(
                children: <Widget>[
                  CreatorOnboarding(profile: _creator(step), onChanged: () {}),
                ],
              ),
            ),
            locale: locale,
            routes: (auth) => auth.adapter
              ..onJson('GET', '/market/creator/onboarding', _niches)
              ..onJson('GET', '/creators/handle', _free),
          );
          expect(tester.takeException(), isNull);
          expect(find.byType(FilledButton), findsOneWidget);
        });
      }
    }

    test('only what the creator changed is sent', () {
      const saved = CreatorProfile(
        displayName: 'Rima',
        nextStep: CreatorStep.done,
        termsVersion: 'v1',
        handle: 'rima',
        niches: <String>['kids'],
        districts: <String>['Dhaka'],
      );
      Map<String, dynamic> changes({
        String handle = 'rima',
        Set<String> niches = const <String>{'kids'},
        Set<String> districts = const <String>{'Dhaka'},
      }) => profileChanges(
        saved,
        handle: handle,
        niches: niches,
        districts: districts,
      );
      expect(changes(), isEmpty);
      expect(changes(handle: ' @Rima '), isEmpty);
      expect(changes(handle: 'rima.styles'), <String, dynamic>{
        'handle': 'rima.styles',
      });
      expect(changes(districts: <String>{'Dhaka', 'Sylhet'}), <String, dynamic>{
        'audience_districts': <String>['Dhaka', 'Sylhet'],
      });
    });

    for (final locale in AppLocale.values) {
      testWidgets('a creator changes the niches later (${locale.name})', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          Scaffold(
            body: ListView(children: const <Widget>[CreatorProfileCard()]),
          ),
          locale: locale,
          routes: (auth) => auth.adapter
            ..onJson('GET', '/market/creator/profile', <String, dynamic>{
              'handle': 'rima',
              'display_name': 'Rima Styles and Everyday Fashion',
              'niches': <String>['kids'],
              // Picked on the web, where all 64 districts are listed.
              'audience_districts': <String>['Dhaka', 'Bhola'],
              'next_step': 'DONE',
              'terms_version': 'v1',
            })
            ..onJson('GET', '/market/creator/onboarding', _niches)
            ..onJson('PATCH', '/market/creator/profile', <String, dynamic>{
              'handle': 'rima',
              'display_name': 'Rima',
              'next_step': 'DONE',
            }),
        );
        expect(find.text('@rima'), findsOneWidget);
        await tester.tap(find.byKey(const ValueKey<String>('profile-edit')));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(tester.takeException(), isNull);
        expect(find.text('Bhola'), findsOneWidget);
        await tester.tap(
          find.text(
            locale == AppLocale.bn ? 'ছেলেদের ফ্যাশন' : "Men's fashion",
          ),
        );
        await settle(tester);
        final save = find.byKey(const ValueKey<String>('profile-save'));
        await scrollTo(tester, save);
        await tester.ensureVisible(save);
        await settle(tester);
        await tester.tap(save);
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter.to('PATCH', '/market/creator/profile').single.jsonBody,
          <String, dynamic>{
            'niches': <String>['kids', 'mens-fashion'],
          },
        );
        expect(tester.takeException(), isNull);
      });
    }

    testWidgets('the handle step saves and moves on', (tester) async {
      var changed = 0;
      final auth = await _pump(
        tester,
        Scaffold(
          body: ListView(
            children: <Widget>[
              CreatorOnboarding(
                profile: _creator(CreatorStep.handle),
                onChanged: () => changed++,
              ),
            ],
          ),
        ),
        routes: (auth) => auth.adapter
          ..on(
            'GET',
            '/creators/handle',
            (request) => FakeReply(<String, dynamic>{
              'handle': request.query['name'],
              'state': request.query['name'] == 'rima' ? 'taken' : 'free',
            }),
          )
          ..onJson('GET', '/market/creator/onboarding', _niches)
          ..onJson('PATCH', '/market/creator/profile', <String, dynamic>{
            'handle': 'rima.styles',
            'display_name': 'Rima',
            'next_step': 'NICHES',
          }),
      );
      await settle(tester, frames: 12, step: const Duration(milliseconds: 50));
      String state() =>
          tester.widget<Text>(find.byKey(const Key('handle-state'))).data!;

      // The name offered from "Rima" belongs to somebody else.
      expect(state(), loginEn['setup.handle.taken']);
      await tester.tap(find.byKey(const Key('setup-next')));
      await settle(tester, frames: 3);
      expect(auth.adapter.to('PATCH', '/market/creator/profile'), isEmpty);

      await tester.enterText(
        find.byType(TextFormField).at(1),
        'ecomsbd.com/@Rima Styles',
      );
      await settle(tester, frames: 12, step: const Duration(milliseconds: 50));
      expect(state(), loginEn['setup.handle.free']);
      await tester.tap(find.byKey(const Key('setup-next')));
      await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
      final sent = auth.adapter.to('PATCH', '/market/creator/profile');
      expect(sent.single.jsonBody, <String, dynamic>{'handle': 'rima.styles'});
      expect(changed, 1);
      expect(find.text(loginEn['setup.topics']!), findsOneWidget);
    });

    testWidgets('the button says what is missing, step by step', (
      tester,
    ) async {
      final auth = await _pump(
        tester,
        Scaffold(
          body: ListView(
            children: <Widget>[
              CreatorOnboarding(
                profile: _creator(CreatorStep.niches),
                onChanged: () {},
              ),
            ],
          ),
        ),
        routes: (auth) => auth.adapter
          ..onJson('GET', '/market/creator/onboarding', _niches)
          ..onJson('PATCH', '/market/creator/profile', const {})
          ..onJson('POST', '/market/creator/channels', const {})
          ..onJson('POST', '/market/creator/terms', const {}),
      );
      Future<void> next() async {
        final button = find.byKey(const Key('setup-next'));
        await tester.ensureVisible(button);
        await tester.pump();
        await tester.tap(button);
        await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
      }

      Finder said(String key) => find.text(loginEn[key]!);
      await next();
      expect(said('setup.noTopics'), findsOneWidget);
      for (final topic in <String>[
        "Men's fashion",
        'Kids & baby',
        'Beauty & skincare',
      ]) {
        await tester.tap(find.text(topic));
        await tester.pump();
      }
      expect(said('setup.noTopics'), findsNothing);
      await next();

      await next();
      expect(said('setup.noLink'), findsOneWidget);
      await tester.enterText(
        find.byType(TextFormField).first,
        'https://facebook.com/rima',
      );
      await tester.enterText(find.byType(TextFormField).last, '১২,০০০');
      await next();
      final posts = auth.adapter.requests.where((r) => r.method == 'POST');
      expect(posts.last.jsonBody.values, contains(12000));

      await next();
      expect(said('setup.noViewers'), findsOneWidget);
      await tester.tap(said('setup.all'));
      await next();
      expect(said('setup.noAgree'), findsOneWidget);
      await tester.tap(find.byType(Checkbox));
      await next();
      final districts =
          auth.adapter
                  .to('PATCH', '/market/creator/profile')
                  .last
                  .jsonBody['audience_districts']
              as List<dynamic>;
      expect(districts, hasLength(64));
      expect(tester.takeException(), isNull);
    });
  });

  group('seller', () {
    for (final locale in AppLocale.values) {
      testWidgets('the owner sees the Join card and joins (${locale.name})', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          const Scaffold(body: CreatorsTab()),
          locale: locale,
          routes: (auth) {
            auth.adapter.onJson('GET', '/market/settings', <String, dynamic>{
              'joined': false,
              'terms_version': 'v1',
            });
            auth.adapter.onJson(
              'POST',
              '/market/settings/join',
              <String, dynamic>{'joined': true, 'terms_version': 'v1'},
            );
            auth.adapter.onJson('GET', '/market/listings', <String, dynamic>{
              'items': <Object>[],
            });
          },
        );
        expect(tester.takeException(), isNull);
        expect(
          find.text(
            locale.locale.languageCode == 'en'
                ? 'Accept and join'
                : 'মেনে নিয়ে যোগ দিন',
          ),
          findsOneWidget,
        );
        await tester.tap(find.byType(FilledButton));
        await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
        expect(auth.adapter.to('POST', '/market/settings/join'), hasLength(1));
      });
    }

    testWidgets('a member who is not the owner is told who can join', (
      tester,
    ) async {
      await _pump(
        tester,
        const Scaffold(body: CreatorsTab()),
        profile: _profile(permissions: const <String>['market.view']),
        routes: (auth) => auth.adapter.onJson(
          'GET',
          '/market/settings',
          <String, dynamic>{'joined': false, 'terms_version': 'v1'},
        ),
      );
      expect(
        find.text('Only the shop owner can accept the marketplace terms.'),
        findsOneWidget,
      );
      expect(find.byType(FilledButton), findsNothing);
    });

    testWidgets('a joined shop lists its deals', (tester) async {
      // Network-first P7: the deals live on the Deals tab.
      await _pump(
        tester,
        const Scaffold(body: CreatorsTab(section: CreatorsSection.deals)),
        routes: (auth) {
          auth.adapter.onJson('GET', '/market/settings', <String, dynamic>{
            'joined': true,
            'terms_version': 'v1',
          });
          auth.adapter.onJson('GET', '/market/listings', <String, dynamic>{
            'items': <Map<String, dynamic>>[
              <String, dynamic>{
                'id': 'l1',
                'title_en': 'Cotton Panjabi',
                'status': 'ACTIVE',
                'display_price_paisa': 100000,
                'terms': <String, dynamic>{'rate_bps': 1200},
              },
            ],
          });
        },
      );
      expect(find.text('Cotton Panjabi'), findsOneWidget);
      expect(find.textContaining('৳120 / delivered order'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    // The API decides per user: the global flag, or the sign-up allowlist.
    for (final open in <bool>[true, false]) {
      testWidgets('More ${open ? 'offers' : 'hides'} Become a creator', (
        tester,
      ) async {
        final auth = AuthHarness();
        addTearDown(auth.dispose);
        await pumpCommerceScreen(
          tester,
          const MoreScreen(),
          harness: CommerceHarness(
            extraOverrides: <Override>[
              authControllerProvider.overrideWith(
                (ref) =>
                    _Profiled(auth.repository, _profile(creatorSignup: open)),
              ),
            ],
          ),
        );
        await tester.enterText(find.byType(TextField), 'creator');
        await settle(tester);
        expect(
          find.text('Become a creator'),
          open ? findsOneWidget : findsNothing,
        );
      });
    }

    for (final locale in AppLocale.values) {
      testWidgets(
        'Post a listing: seven steps, one per screen, at 360 (${locale.name})',
        (tester) async {
          await _pump(
            tester,
            const PostListingScreen(),
            locale: locale,
            routes: (auth) {
              auth.adapter.onJson('GET', '/products', <String, dynamic>{
                'items': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'id': 'p1',
                    'name': 'Cotton Panjabi',
                    'default_selling_price_paisa': 100000,
                  },
                ],
              });
              auth.adapter.onJson(
                'GET',
                '/market/categories',
                <String, dynamic>{
                  'items': <Map<String, dynamic>>[
                    <String, dynamic>{
                      'slug': 'mens-fashion',
                      'name_en': "Men's fashion",
                      'name_bn': 'ছেলেদের ফ্যাশন',
                    },
                  ],
                },
              );
              auth.adapter.onJson('GET', '/market/settings', <String, dynamic>{
                'joined': true,
                'terms_version': '2026-01',
              });
            },
          );
          expect(tester.takeException(), isNull);
          // Step 1: Sell through creators is picked; every next step fits.
          for (var step = 1; step < 7; step++) {
            await tester.tap(find.byKey(const ValueKey<String>('ls-next')));
            await settle(tester);
            expect(tester.takeException(), isNull, reason: 'step $step');
          }
          // Publishing without a product sends the seller back to step 2.
          await tester.tap(find.byKey(const ValueKey<String>('ls-next')));
          await settle(tester);
          expect(tester.takeException(), isNull);
          expect(find.text('Cotton Panjabi'), findsOneWidget);
        },
      );

      for (final open in <bool>[true, false]) {
        testWidgets('Get content made is ${open ? 'open' : 'early access'} '
            '(${locale.name})', (tester) async {
          await _pump(
            tester,
            const PostListingScreen(),
            locale: locale,
            profile: _profile(
              permissions: const <String>['hire.manage'],
              hire: open,
            ),
          );
          await tester.tap(
            find.byKey(const ValueKey<String>('ls-goal-content')),
          );
          await settle(tester);
          final strings = locale == AppLocale.bn ? listingsBn : listingsEn;
          expect(
            find.text(strings['ls.early']!),
            open ? findsNothing : findsOneWidget,
          );
          expect(
            find.byKey(const ValueKey<String>('ls-content-go')),
            open ? findsOneWidget : findsNothing,
          );
          expect(tester.takeException(), isNull);
        });
      }

      testWidgets('Become a creator fits (${locale.name})', (tester) async {
        await _pump(tester, const BecomeCreatorScreen(), locale: locale);
        expect(tester.takeException(), isNull);
        expect(find.byType(FilledButton), findsOneWidget);
      });
    }
  });
}
