import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/data/analytics/analytics_providers.dart';
import 'package:ecomsbd/data/auth/auth_controller.dart';
import 'package:ecomsbd/data/auth/auth_models.dart';
import 'package:ecomsbd/data/hire/explore.dart';
import 'package:ecomsbd/data/hire/work.dart';
import 'package:ecomsbd/data/market/market.dart';
import 'package:ecomsbd/data/market/trust.dart';
import 'package:ecomsbd/design/components/pills.dart';
import 'package:ecomsbd/design/components/navigation.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/core/device/kom_effect.dart';
import 'package:ecomsbd/data/network/seller_home.dart';
import 'package:ecomsbd/features/creator_studio/studio_phone_home.dart';
import 'package:ecomsbd/features/creator_studio/studio_tab.dart';
import 'package:ecomsbd/features/menu/network_more_screen.dart';
import 'package:ecomsbd/features/network/seller_phone_home.dart';
import 'package:ecomsbd/features/network/shop_profile_screen.dart';
import 'package:ecomsbd/features/splash/splash_screen.dart';
import 'package:ecomsbd/features/market_seller/creators_tab.dart';
import 'package:ecomsbd/features/shell/main_shell.dart';
import 'package:ecomsbd/features/shell/shell_tabs.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/app_strings_data.dart';
import 'package:ecomsbd/l10n/market_strings.dart';
import 'package:ecomsbd/l10n/network_phone_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// Network-first P7: the shell follows the workspace kind only (no modes).
///
/// * A shop lands in the network: Home · Creators · Deals · Messages · More;
///   its Workstation is its own area with the business tabs and "← Network".
/// * A creator workspace: Home · Opportunities · My work · Earnings · Profile,
///   and no shop actions in the top bar.
/// * The splash stays until the profile is known.
/// * Every new screen fits 360×800 in English and Bangla.

Map<String, dynamic> _profileJson({
  String kind = 'SELLER',
  bool? market,
  String? tab,
  String? mode,
  String? intent,
  bool workstation = false,
  List<String> permissions = const <String>[],
}) => <String, dynamic>{
  'workstation_used': workstation,
  'user_id': 'user-1',
  'session_id': 'session-1',
  'masked_phone': null,
  'locale': 'en',
  'tenant_id': 'shop-1',
  'role': 'OWNER',
  'permissions': permissions,
  'needs_onboarding': false,
  'tenants': <Map<String, dynamic>>[
    <String, dynamic>{
      'id': 'shop-1',
      'name': 'Noor Fashion',
      'role': 'OWNER',
      'onboarding_complete': true,
      'kind': kind,
      if (mode != null) 'workspace_mode': mode,
    },
  ],
  if (market != null) 'market_available': market,
  if (tab != null) 'market_seller_tab': tab,
  if (intent != null) 'signup_intent': intent,
};

AccountProfile _profile({
  String kind = 'SELLER',
  bool? market,
  String? tab,
  String? mode,
  String? intent,
  bool workstation = false,
  List<String> permissions = const <String>[],
}) => AccountProfile.fromJson(
  _profileJson(
    kind: kind,
    market: market,
    tab: tab,
    mode: mode,
    intent: intent,
    workstation: workstation,
    permissions: permissions,
  ),
);

/// A signed-in controller holding [profile]; nothing is fetched.
class _Profiled extends AuthController {
  _Profiled(super.repository, AccountProfile profile)
    : super(providerSignIn: FakeProviderSignIn()) {
    state = AuthState(stage: AuthStage.ready, profile: profile);
  }
}

Widget _app(
  Widget home,
  AppLocale locale,
  List<Override> overrides, {
  EffectsMode effects = EffectsMode.reduced,
}) {
  activeAppLocale = locale;
  return ProviderScope(
    key: UniqueKey(),
    overrides: <Override>[
      effectsModeProvider.overrideWith((ref) => effects),
      // V6: the Creators tab asks whether hires are on for the signed-in role.
      hireAvailableProvider.overrideWithValue(true),
      // M1 tabs read the market API; these tests are about the shell.
      creatorProfileProvider.overrideWith(
        (ref) async => const CreatorProfile(
          displayName: 'Rima',
          nextStep: CreatorStep.done,
          termsVersion: 'v1',
        ),
      ),
      creatorNichesProvider.overrideWith(
        (ref) async => const <MarketCategory>[],
      ),
      marketSettingsProvider.overrideWith(
        (ref) async => const MarketSettings(joined: true, termsVersion: 'v1'),
      ),
      marketListingsProvider.overrideWith(
        (ref) async => const <MarketListing>[],
      ),
      ...overrides,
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
  );
}

Future<void> _pump(
  WidgetTester tester,
  Widget home, {
  AppLocale locale = AppLocale.en,
  List<Override> overrides = const <Override>[],
  EffectsMode effects = EffectsMode.reduced,
}) async {
  tester.view.physicalSize = referencePhone * 3;
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  addTearDown(() => activeAppLocale = AppLocale.en);
  await tester.pumpWidget(_app(home, locale, overrides, effects: effects));
  await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
}

/// The shell for [profile], with the fake commerce server a shop's tabs read.
Future<void> _pumpShell(
  WidgetTester tester,
  AccountProfile profile, {
  AppLocale locale = AppLocale.en,
  AuthHarness? harness,
  Widget home = const MainShell(),
  List<Override> overrides = const <Override>[],
  EffectsMode effects = EffectsMode.reduced,
}) async {
  final commerce = CommerceHarness();
  final auth = harness ?? AuthHarness();
  final controller = _Profiled(auth.repository, profile);
  addTearDown(() async {
    await settle(tester, frames: 3);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump();
    await commerce.dispose();
    // The provider scope disposes the overridden controller with itself.
    if (controller.mounted) controller.dispose();
    auth.dispose();
  });
  await _pump(
    tester,
    home,
    locale: locale,
    effects: effects,
    overrides: <Override>[
      ...commerce.overrides,
      authControllerProvider.overrideWith((ref) => controller),
      unreadNotificationCountProvider.overrideWith((ref) async => 0),
      ...overrides,
    ],
  );
}

Finder get _bar => find.byType(BottomGlassNavigation<ShellTab>);

Finder _inBar(String label) =>
    find.descendant(of: _bar, matching: find.text(label));

void main() {
  group('shellTabs', () {
    test('a shop lands in the network: Home · Creators · Deals · Messages · '
        'More', () {
      expect(shellTabs(kind: WorkspaceKind.seller), <ShellTab>[
        MainDestination.home,
        MarketDestination.creators,
        MarketDestination.deals,
        MarketDestination.messages,
        MainDestination.more,
      ]);
    });

    test('the Workstation is its own area with the business tabs', () {
      expect(
        shellTabs(kind: WorkspaceKind.seller, area: ShellArea.workstation),
        MainDestination.values,
      );
    });

    test('a creator workspace gets the Studio tabs in either area', () {
      for (final area in ShellArea.values) {
        expect(shellTabs(kind: WorkspaceKind.creator, area: area), <ShellTab>[
          MarketDestination.home,
          MarketDestination.opportunities,
          MarketDestination.work,
          MarketDestination.earnings,
          MarketDestination.profile,
        ]);
      }
    });
  });

  group('profile', () {
    test('reads the market fields, and an older API means off', () {
      final on = _profile(market: true, tab: 'MORE');
      expect(on.marketAvailable, isTrue);
      expect(on.marketSellerTab, 'MORE');
      final old = _profile();
      expect(old.marketAvailable, isFalse);
      expect(old.marketSellerTab, 'TAB');
      expect(shellTabsFor(old).last, MainDestination.more);
      expect(shellTabsFor(old)[1], MarketDestination.creators);
      expect(old.workstationUsed, isFalse);
      expect(_profile(workstation: true).workstationUsed, isTrue);
      expect(
        shellTabsFor(_profile(kind: 'CREATOR')).first,
        MarketDestination.home,
      );
    });
  });

  group('strings', () {
    test('every market tab and string exists in English and Bangla', () {
      expect(marketBn.keys.toSet(), marketEn.keys.toSet());
      for (final destination in MarketDestination.values) {
        final key = 'mkt.tab.${destination.name}';
        expect(englishStrings[key], isNotNull, reason: key);
        expect(banglaStrings[key], isNotNull, reason: key);
        expect(
          englishStrings['mkt.studio.${destination.name}'] ??
              englishStrings['mkt.creators.soon'],
          isNotNull,
        );
      }
      expect(banglaStrings['mkt.tab.creators'], 'ক্রিয়েটর');
    });
  });

  group('360×800', () {
    for (final locale in AppLocale.values) {
      testWidgets('the Creators tab fits (${locale.name})', (tester) async {
        await _pump(
          tester,
          const Scaffold(body: CreatorsTab(section: CreatorsSection.deals)),
          locale: locale,
        );
        expect(tester.takeException(), isNull);
        expect(
          find.text(
            locale == AppLocale.en
                ? 'Create your first deal — it takes 2 minutes.'
                : 'প্রথম ডিল তৈরি করুন — ২ মিনিট লাগবে।',
          ),
          findsOneWidget,
        );
      });

      for (final destination in <MarketDestination>[
        MarketDestination.feed,
        MarketDestination.deals,
        MarketDestination.earnings,
        MarketDestination.inbox,
        MarketDestination.profile,
        MarketDestination.home,
        MarketDestination.opportunities,
        MarketDestination.work,
      ]) {
        testWidgets(
          'the Studio ${destination.name} tab fits (${locale.name})',
          (tester) async {
            // V6: the deals tab also lists paid work (Opportunities, My hires).
            final hire = destination == MarketDestination.deals;
            await _pump(
              tester,
              Scaffold(body: StudioTab(destination: destination)),
              locale: locale,
              overrides: <Override>[
                creatorHireProvider.overrideWithValue(hire),
              ],
            );
            expect(tester.takeException(), isNull);
            if (hire) {
              expect(
                find.byKey(const ValueKey<String>('studio-opportunities')),
                findsOneWidget,
              );
            }
          },
        );
      }
    }
  });

  for (final locale in AppLocale.values) {
    for (final (home, kind, key) in <(Widget, String, String)>[
      (SellerPhoneHome(onNavigate: (_) {}), 'SELLER', 'today-reviews'),
      (
        SingleChildScrollView(child: StudioPhoneHome(onNavigate: (_) {})),
        'CREATOR',
        'reviews-to-write',
      ),
    ]) {
      for (final n in <int>[3, 0]) {
        testWidgets('$n reviews to write on a $kind Home (${locale.name})', (
          tester,
        ) async {
          await _pumpShell(
            tester,
            _profile(kind: kind),
            locale: locale,
            home: Scaffold(body: home),
            overrides: <Override>[
              reviewCountProvider.overrideWith((ref) async => n),
            ],
          );
          expect(tester.takeException(), isNull);
          final row = find.byKey(ValueKey<String>(key));
          expect(row, n == 0 ? findsNothing : findsOneWidget);
          if (n > 0) {
            expect(
              find.descendant(
                of: row,
                matching: find.textContaining(
                  locale == AppLocale.bn ? '৩টি রিভিউ' : 'Reviews to write (3)',
                ),
              ),
              findsOneWidget,
            );
          }
        });
      }
    }
  }

  group('MainShell', () {
    testWidgets('the splash stays until the profile is known', (tester) async {
      final auth = AuthHarness();
      addTearDown(() async {
        await tester.pumpWidget(const SizedBox.shrink());
        auth.dispose();
      });
      await _pump(
        tester,
        const MainShell(),
        overrides: <Override>[
          authControllerProvider.overrideWith((ref) => auth.controller),
        ],
      );
      expect(find.byType(SplashScreen), findsOneWidget);
      expect(_bar, findsNothing);
    });

    testWidgets('a shop sees the network tabs and the Workstation button', (
      tester,
    ) async {
      await _pumpShell(tester, _profile());
      for (final label in <String>[
        'Home',
        'Creators',
        'Deals',
        'Messages',
        'More',
      ]) {
        expect(_inBar(label), findsOneWidget, reason: label);
      }
      expect(_inBar('Orders'), findsNothing);
      expect(find.byType(SellerPhoneHome), findsOneWidget);
      expect(
        find.byKey(const ValueKey<String>('open-workstation')),
        findsOneWidget,
      );
      // Never used: the button offers to set the Workstation up.
      expect(find.byTooltip('Set up Workstation · free'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('Workstation opens its own area; ← Network comes back', (
      tester,
    ) async {
      await _pumpShell(tester, _profile(workstation: true));
      expect(find.byTooltip('Workstation'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey<String>('open-workstation')));
      await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
      for (final label in <String>['Home', 'Orders', 'Inbox', 'Money']) {
        expect(_inBar(label), findsOneWidget, reason: label);
      }
      expect(
        find.byKey(const ValueKey<String>('back-to-network')),
        findsOneWidget,
      );
      expect(find.byType(SellerPhoneHome), findsNothing);

      await tester.tap(find.byKey(const ValueKey<String>('back-to-network')));
      await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
      expect(_inBar('Creators'), findsOneWidget);
      expect(find.byType(SellerPhoneHome), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('More: Payments, Shop profile, Campaigns, Hires, Settings, '
        'Workstation', (tester) async {
      await _pumpShell(tester, _profile());
      await tester.tap(_inBar('More'));
      await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
      expect(find.byType(NetworkMoreScreen), findsOneWidget);
      for (final key in <String>[
        'more-payments',
        'more-shop-profile',
        'more-campaigns',
        'more-hires',
        'more-settings',
        'more-workstation',
      ]) {
        expect(
          find.byKey(ValueKey<String>(key), skipOffstage: false),
          findsOneWidget,
          reason: key,
        );
      }
      await tester.tap(find.byKey(const ValueKey<String>('more-workstation')));
      await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
      expect(_inBar('Orders'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    for (final locale in AppLocale.values) {
      testWidgets('every network tab fits 360×800 (${locale.name})', (
        tester,
      ) async {
        await _pumpShell(tester, _profile(), locale: locale);
        if (locale == AppLocale.bn) {
          expect(
            find.text(
              'ক্রিয়েটররা আপনার হয়ে বিক্রি করেন। কমিশন দেবেন শুধু ডেলিভারি হলে।',
            ),
            findsOneWidget,
          );
        }
        for (final tab in <ShellTab>[
          MarketDestination.creators,
          MarketDestination.deals,
          MarketDestination.messages,
          MainDestination.more,
          MainDestination.home,
        ]) {
          await tester.tap(
            find.descendant(of: _bar, matching: find.byIcon(tab.icon)),
          );
          await settle(
            tester,
            frames: 6,
            step: const Duration(milliseconds: 50),
          );
          expect(tester.takeException(), isNull, reason: '$tab');
        }
      });
    }

    for (final locale in AppLocale.values) {
      testWidgets(
        'a creator workspace gets the Studio shell (${locale.name})',
        (tester) async {
          await _pumpShell(tester, _profile(kind: 'CREATOR'), locale: locale);
          for (final destination in <MarketDestination>[
            MarketDestination.home,
            MarketDestination.opportunities,
            MarketDestination.work,
            MarketDestination.earnings,
            MarketDestination.profile,
          ]) {
            expect(
              find.descendant(
                of: _bar,
                matching: find.byIcon(destination.icon),
              ),
              findsOneWidget,
            );
          }
          expect(find.byType(StudioTab), findsOneWidget);
          expect(find.byType(StudioPhoneHome), findsOneWidget);
          // No new order, search or bell in the top bar: those are the
          // shop's (the Studio feed has its own deal search, Phase M5).
          final top = find.byType(GlassTopBar);
          expect(top, findsOneWidget);
          expect(
            find.descendant(of: top, matching: find.byIcon(Icons.add_rounded)),
            findsNothing,
          );
          expect(
            find.descendant(
              of: top,
              matching: find.byIcon(Icons.search_rounded),
            ),
            findsNothing,
          );
          expect(tester.takeException(), isNull);

          for (final destination in <MarketDestination>[
            MarketDestination.earnings,
            MarketDestination.profile,
          ]) {
            await tester.tap(
              find.descendant(
                of: _bar,
                matching: find.byIcon(destination.icon),
              ),
            );
            await settle(
              tester,
              frames: 6,
              step: const Duration(milliseconds: 50),
            );
            expect(tester.takeException(), isNull);
          }
          expect(find.byType(KomEffectSwitch), findsOneWidget);
        },
      );
    }
  });

  // G3: in full mode BackdropFilter stays on the chrome only (top pills and
  // bar, bottom navigation, sheets): at most 4 on Home, Orders, Studio and
  // Deals.
  group('BackdropFilter budget', () {
    int blurs(WidgetTester tester) =>
        find.byType(BackdropFilter, skipOffstage: false).evaluate().length;

    testWidgets('network Home and Deals', (tester) async {
      await _pumpShell(tester, _profile(), effects: EffectsMode.full);
      expect(blurs(tester), lessThanOrEqualTo(4), reason: 'Home');
      await tester.tap(_inBar('Deals'));
      await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
      expect(blurs(tester), lessThanOrEqualTo(4), reason: 'Deals');
    });

    testWidgets('Workstation Orders', (tester) async {
      await _pumpShell(
        tester,
        _profile(),
        effects: EffectsMode.full,
        home: const MainShell(initialTab: MainDestination.orders),
      );
      expect(blurs(tester), lessThanOrEqualTo(4));
    });

    testWidgets('Studio Home', (tester) async {
      await _pumpShell(
        tester,
        _profile(kind: 'CREATOR'),
        effects: EffectsMode.full,
      );
      expect(blurs(tester), lessThanOrEqualTo(4));
    });

    testWidgets('reduced mode has none', (tester) async {
      await _pumpShell(tester, _profile());
      expect(blurs(tester), 0);
    });
  });

  group('shop profile', () {
    for (final locale in AppLocale.values) {
      testWidgets('fits 360×800 and shows the saved fields (${locale.name})', (
        tester,
      ) async {
        await _pump(
          tester,
          const ShopProfileScreen(),
          locale: locale,
          overrides: <Override>[
            shopProfileProvider.overrideWith(
              (ref) async => <String, dynamic>{
                'about_en': 'Handmade kurtis from Dhaka.',
                'city': 'Dhaka',
              },
            ),
          ],
        );
        expect(find.text('Handmade kurtis from Dhaka.'), findsOneWidget);
        expect(find.byKey(const ValueKey<String>('sp-save')), findsOneWidget);
        expect(tester.takeException(), isNull);
      });
    }
  });

  group('seller today', () {
    test('only real, non-zero jobs, in the order to do them', () {
      expect(const SellerToday().jobs, isEmpty);
      expect(const SellerToday(unread: 2, toShip: 3).jobs, <(TodayJob, int)>[
        (TodayJob.ship, 3),
        (TodayJob.messages, 2),
      ]);
    });

    test('strings exist in English and Bangla', () {
      expect(networkPhoneBn.keys.toSet(), networkPhoneEn.keys.toSet());
    });
  });
}
