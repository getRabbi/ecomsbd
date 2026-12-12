import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/data/analytics/analytics_providers.dart';
import 'package:ecomsbd/data/auth/auth_controller.dart';
import 'package:ecomsbd/data/auth/auth_models.dart';
import 'package:ecomsbd/data/hire/explore.dart';
import 'package:ecomsbd/data/hire/work.dart';
import 'package:ecomsbd/data/market/market.dart';
import 'package:ecomsbd/design/components/pills.dart';
import 'package:ecomsbd/design/components/navigation.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/creator_studio/studio_tab.dart';
import 'package:ecomsbd/features/shell/business_mode_card.dart';
import 'package:ecomsbd/features/market_seller/creators_tab.dart';
import 'package:ecomsbd/features/shell/main_shell.dart';
import 'package:ecomsbd/features/shell/shell_tabs.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/app_strings_data.dart';
import 'package:ecomsbd/l10n/market_strings.dart';
import 'package:ecomsbd/l10n/workspace_mode_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// V5 WP-M0.5: the shell follows the workspace kind and the market flag.
///
/// * A shop with the market off keeps Home · Orders · Inbox · Money · More.
/// * `market_enabled` + `MARKET_SELLER_TAB=TAB`: Creators takes Money's slot
///   and Money is pinned at the top of More; `MORE` keeps Money and pins
///   Creators instead.
/// * A creator workspace: Home · Opportunities · My work · Earnings · Profile, and no
///   shop actions in the top bar.
/// * Every new screen fits 360×800 in English and Bangla.

Map<String, dynamic> _profileJson({
  String kind = 'SELLER',
  bool? market,
  String? tab,
  String? mode,
  String? intent,
  List<String> permissions = const <String>[],
}) => <String, dynamic>{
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
  List<String> permissions = const <String>[],
}) => AccountProfile.fromJson(
  _profileJson(
    kind: kind,
    market: market,
    tab: tab,
    mode: mode,
    intent: intent,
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

Widget _app(Widget home, AppLocale locale, List<Override> overrides) {
  activeAppLocale = locale;
  return ProviderScope(
    key: UniqueKey(),
    overrides: <Override>[
      effectsModeProvider.overrideWith((ref) => EffectsMode.reduced),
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
}) async {
  tester.view.physicalSize = referencePhone * 3;
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  addTearDown(() => activeAppLocale = AppLocale.en);
  await tester.pumpWidget(_app(home, locale, overrides));
  await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
}

/// The shell for [profile], with the fake commerce server a shop's tabs read.
Future<void> _pumpShell(
  WidgetTester tester,
  AccountProfile profile, {
  AppLocale locale = AppLocale.en,
  AuthHarness? harness,
}) async {
  // The shell reads the shop's mode from the signed-in controller below.
  final commerce = CommerceHarness(fixedWorkspaceMode: false);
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
    const MainShell(),
    locale: locale,
    overrides: <Override>[
      ...commerce.overrides,
      authControllerProvider.overrideWith((ref) => controller),
      unreadNotificationCountProvider.overrideWith((ref) async => 0),
    ],
  );
}

Finder get _bar => find.byType(BottomGlassNavigation<ShellTab>);

Finder _inBar(String label) =>
    find.descendant(of: _bar, matching: find.text(label));

void main() {
  group('shellTabs', () {
    test('a shop with the market off keeps its five tabs', () {
      for (final tab in <String>['TAB', 'MORE']) {
        expect(
          shellTabs(
            kind: WorkspaceKind.seller,
            marketAvailable: false,
            sellerTab: tab,
          ),
          MainDestination.values,
        );
        expect(
          morePins(
            kind: WorkspaceKind.seller,
            marketAvailable: false,
            sellerTab: tab,
          ),
          isEmpty,
        );
      }
      expect(shellTabsFor(null), MainDestination.values);
    });

    test('TAB: Creators takes the Money slot; Money is pinned in More', () {
      expect(
        shellTabs(
          kind: WorkspaceKind.seller,
          marketAvailable: true,
          sellerTab: 'TAB',
        ),
        <ShellTab>[
          MainDestination.home,
          MainDestination.orders,
          MarketDestination.creators,
          MainDestination.inbox,
          MainDestination.more,
        ],
      );
      expect(
        morePins(
          kind: WorkspaceKind.seller,
          marketAvailable: true,
          sellerTab: 'TAB',
        ),
        <MorePin>[MorePin.money],
      );
    });

    test('MORE: the five stay and Creators is pinned in More', () {
      expect(
        shellTabs(
          kind: WorkspaceKind.seller,
          marketAvailable: true,
          sellerTab: 'more',
        ),
        MainDestination.values,
      );
      expect(
        morePins(
          kind: WorkspaceKind.seller,
          marketAvailable: true,
          sellerTab: 'MORE',
        ),
        <MorePin>[MorePin.creators],
      );
    });

    test('a creator workspace gets the Studio tabs, whatever the flag', () {
      for (final market in <bool>[true, false]) {
        expect(
          shellTabs(
            kind: WorkspaceKind.creator,
            marketAvailable: market,
            sellerTab: 'TAB',
          ),
          // WP "Two personas": the Creator Studio's own five.
          <ShellTab>[
            MarketDestination.home,
            MarketDestination.opportunities,
            MarketDestination.work,
            MarketDestination.earnings,
            MarketDestination.profile,
          ],
        );
        expect(
          morePins(
            kind: WorkspaceKind.creator,
            marketAvailable: market,
            sellerTab: 'TAB',
          ),
          isEmpty,
        );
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
      expect(shellTabsFor(old), MainDestination.values);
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
          const Scaffold(body: CreatorsTab()),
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

  group('MainShell', () {
    testWidgets('a shop with the market off shows exactly its five tabs', (
      tester,
    ) async {
      await _pumpShell(tester, _profile(market: false));
      for (final label in <String>[
        'Home',
        'Orders',
        'Inbox',
        'Money',
        'More',
      ]) {
        expect(_inBar(label), findsOneWidget, reason: label);
      }
      expect(_inBar('Creators'), findsNothing);
      expect(tester.takeException(), isNull);
    });

    testWidgets('TAB: Creators in the bar, Money pinned at the top of More', (
      tester,
    ) async {
      await _pumpShell(tester, _profile(market: true, tab: 'TAB'));
      expect(_inBar('Creators'), findsOneWidget);
      expect(_inBar('Money'), findsNothing);

      await tester.tap(_inBar('Creators'));
      await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
      expect(find.byType(CreatorsTab), findsOneWidget);

      await tester.tap(_inBar('More'));
      await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
      expect(
        find.descendant(
          of: find.byType(ListView).last,
          matching: find.text('Money'),
        ),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    });

    testWidgets('MORE: Money stays in the bar, Creators pinned in More', (
      tester,
    ) async {
      await _pumpShell(tester, _profile(market: true, tab: 'MORE'));
      expect(_inBar('Money'), findsOneWidget);
      expect(_inBar('Creators'), findsNothing);

      await tester.tap(_inBar('More'));
      await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
      expect(find.text('Creators'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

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

          await tester.tap(
            find.descendant(
              of: _bar,
              matching: find.byIcon(MarketDestination.earnings.icon),
            ),
          );
          await settle(
            tester,
            frames: 6,
            step: const Duration(milliseconds: 50),
          );
          expect(tester.takeException(), isNull);
        },
      );
    }
  });

  // WP-S5: a shop that started from the public site sees the creator network
  // alone until it turns the business dashboard on (free, reversible, and
  // navigation only).
  group('Network mode', () {
    test('tabs: Home · Orders · Creators · Money · More', () {
      expect(
        shellTabs(
          kind: WorkspaceKind.seller,
          marketAvailable: true,
          sellerTab: 'MORE',
          mode: WorkspaceMode.networkSimple,
        ),
        <ShellTab>[
          MainDestination.home,
          MainDestination.orders,
          MarketDestination.creators,
          MainDestination.money,
          MainDestination.more,
        ],
      );
      // Creator deals off: no Creators tab, nothing pinned.
      expect(
        shellTabs(
          kind: WorkspaceKind.seller,
          marketAvailable: false,
          sellerTab: 'TAB',
          mode: WorkspaceMode.networkSimple,
        ),
        <ShellTab>[
          MainDestination.home,
          MainDestination.orders,
          MainDestination.money,
          MainDestination.more,
        ],
      );
      expect(
        morePins(
          kind: WorkspaceKind.seller,
          marketAvailable: true,
          sellerTab: 'TAB',
          mode: WorkspaceMode.networkSimple,
        ),
        isEmpty,
      );
    });

    test('the mode is read per shop; a Studio and an older API are full', () {
      expect(
        _profile(mode: 'NETWORK_SIMPLE').workspaceMode,
        WorkspaceMode.networkSimple,
      );
      expect(_profile().workspaceMode, WorkspaceMode.full);
      expect(
        _profile(kind: 'CREATOR', mode: 'NETWORK_SIMPLE').workspaceMode,
        WorkspaceMode.full,
      );
      expect(
        shellTabsFor(_profile(kind: 'CREATOR', mode: 'NETWORK_SIMPLE')).first,
        MarketDestination.home,
      );
      // Network / Business is offered only where it means something.
      expect(_profile().offersModeSwitch, isFalse);
      expect(_profile(mode: 'NETWORK_SIMPLE').offersModeSwitch, isTrue);
      expect(_profile(market: true).offersModeSwitch, isTrue);
      expect(_profile(intent: 'SELLER').offersModeSwitch, isTrue);
      expect(_profile(kind: 'CREATOR', market: true).offersModeSwitch, isFalse);
    });

    test('More keeps the network tools alone', () {
      for (final key in <String>[
        'menu.courierAccounts',
        'menu.settings',
        'menu.team',
      ]) {
        expect(moreToolShown(key, WorkspaceMode.networkSimple), isTrue);
      }
      for (final key in <String>['menu.products', 'menu.expenses']) {
        expect(moreToolShown(key, WorkspaceMode.networkSimple), isFalse);
        expect(moreToolShown(key, WorkspaceMode.full), isTrue);
      }
      expect(workspaceModeBn.keys.toSet(), workspaceModeEn.keys.toSet());
    });

    for (final locale in AppLocale.values) {
      testWidgets('the shell and the Turn on card fit (${locale.name})', (
        tester,
      ) async {
        await _pumpShell(
          tester,
          _profile(
            market: true,
            mode: 'NETWORK_SIMPLE',
            permissions: const <String>['settings.manage'],
          ),
          locale: locale,
        );
        for (final destination in <ShellTab>[
          MainDestination.home,
          MainDestination.orders,
          MarketDestination.creators,
          MainDestination.money,
          MainDestination.more,
        ]) {
          expect(
            find.descendant(of: _bar, matching: find.byIcon(destination.icon)),
            findsOneWidget,
          );
        }
        expect(
          find.descendant(
            of: _bar,
            matching: find.byIcon(MainDestination.inbox.icon),
          ),
          findsNothing,
        );
        expect(find.byType(BusinessModeCard), findsOneWidget);
        expect(
          find.byKey(const ValueKey<String>('business-mode-card')),
          findsOneWidget,
        );
        expect(tester.takeException(), isNull);
      });
    }

    testWidgets('More lists the network tools and the Turn on card', (
      tester,
    ) async {
      await _pumpShell(tester, _profile(mode: 'NETWORK_SIMPLE'));
      await tester.tap(_inBar('More'));
      await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
      expect(find.text('Courier accounts'), findsOneWidget);
      expect(find.text('Products & stock'), findsNothing);
      // Without settings.manage the card says who can turn it on.
      expect(
        find.text(workspaceModeEn['mode.ownerOnly']!, skipOffstage: false),
        findsWidgets,
      );
      expect(tester.takeException(), isNull);
    });

    testWidgets('Turn on switches to Business: the whole dashboard', (
      tester,
    ) async {
      final auth = AuthHarness();
      auth.adapter.onJson('PATCH', '/workspace/mode', <String, dynamic>{
        'mode': 'FULL',
      });
      auth.adapter.onJson(
        'GET',
        '/me',
        _profileJson(
          market: true,
          tab: 'TAB',
          mode: 'FULL',
          permissions: const <String>['settings.manage'],
        ),
      );
      await _pumpShell(
        tester,
        _profile(
          market: true,
          tab: 'TAB',
          mode: 'NETWORK_SIMPLE',
          permissions: const <String>['settings.manage'],
        ),
        harness: auth,
      );
      expect(_inBar('Money'), findsOneWidget);

      await tester.tap(find.text('Turn on'));
      await settle(tester, frames: 8, step: const Duration(milliseconds: 50));

      final sent = auth.adapter.to('PATCH', '/workspace/mode');
      expect(sent, hasLength(1));
      expect(sent.single.body, <String, dynamic>{'mode': 'FULL'});
      // TAB layout of a FULL shop with the market on: Creators takes Money's
      // slot and Inbox is back.
      expect(_inBar('Inbox'), findsOneWidget);
      expect(_inBar('Money'), findsNothing);
      // The card is gone: the shop is no longer in Network mode.
      expect(
        find.byKey(const ValueKey<String>('business-mode-card')),
        findsNothing,
      );
      expect(tester.takeException(), isNull);
    });
  });
}
