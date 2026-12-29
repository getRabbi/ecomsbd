import 'package:ecomsbd/app/providers.dart';
import 'package:ecomsbd/core/money.dart';
import 'package:ecomsbd/data/auth/auth_controller.dart';
import 'package:ecomsbd/data/auth/auth_models.dart';
import 'package:ecomsbd/data/market/deals.dart';
import 'package:ecomsbd/data/market/discovery.dart';
import 'package:ecomsbd/data/market/market.dart';
import 'package:ecomsbd/data/market/trust.dart';
import 'package:ecomsbd/design/glass.dart';
import 'package:ecomsbd/design/theme.dart';
import 'package:ecomsbd/features/creator_studio/earnings_view.dart';
import 'package:ecomsbd/features/creator_studio/studio_deals.dart';
import 'package:ecomsbd/features/market_deals/contract_tile.dart';
import 'package:ecomsbd/features/market_deals/deal_inbox.dart';
import 'package:ecomsbd/features/market_deals/order_creator_line.dart';
import 'package:ecomsbd/features/market_seller/seller_deals_screens.dart';
import 'package:ecomsbd/l10n/app_locale.dart';
import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/l10n/deal_strings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../data/auth_harness.dart';
import '../helpers.dart';
import 'commerce_harness.dart';

/// V5 Phase M2 screens on the phone (WP-M2.5):
///
/// * deal detail (take with one confirm), My deals (the feed is Phase M5's,
///   `discovery_screens_test.dart`);
/// * the deal chat with the masking notice and an offer to answer;
/// * the seller's contracts and requests (approve in one tap);
/// * every screen fits 360×800 in English and Bangla.

AccountProfile _profile(String kind) =>
    AccountProfile.fromJson(<String, dynamic>{
      'user_id': 'user-1',
      'session_id': 'session-1',
      'masked_phone': null,
      'display_name': 'Rima',
      'locale': 'en',
      'tenant_id': 'ws-1',
      'role': 'OWNER',
      'permissions': const <String>['market.view', 'market.manage'],
      'needs_onboarding': false,
      'market_available': true,
      'market_creator_signup': true,
      'tenants': <Map<String, dynamic>>[
        <String, dynamic>{
          'id': 'ws-1',
          'name': 'Rima',
          'role': 'OWNER',
          'onboarding_complete': true,
          'kind': kind,
        },
      ],
    });

class _Profiled extends AuthController {
  _Profiled(super.repository, AccountProfile profile)
    : super(providerSignIn: FakeProviderSignIn()) {
    state = AuthState(stage: AuthStage.ready, profile: profile);
  }
}

Future<AuthHarness> _pump(
  WidgetTester tester,
  Widget home, {
  AppLocale locale = AppLocale.en,
  String kind = 'CREATOR',
  void Function(AuthHarness)? routes,
}) async {
  final auth = AuthHarness();
  routes?.call(auth);
  final controller = _Profiled(auth.repository, _profile(kind));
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
        dealsRepositoryProvider.overrideWithValue(
          DealsRepository(auth.repository.api),
        ),
        discoveryRepositoryProvider.overrideWithValue(
          DiscoveryRepository(auth.repository.api),
        ),
        earningsRepositoryProvider.overrideWithValue(
          EarningsRepository(auth.repository.api),
        ),
        trustRepositoryProvider.overrideWithValue(
          TrustRepository(auth.repository.api),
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

const _listing = <String, dynamic>{
  'id': 'listing-1',
  'slug': 'cotton-panjabi-abc123',
  'title_en': 'Cotton Panjabi for Eid with a long descriptive title',
  'title_bn': 'ঈদের কটন পাঞ্জাবি, লম্বা বর্ণনামূলক শিরোনাম',
  'display_price_paisa': 100000,
  'status': 'ACTIVE',
  'deal_mode': 'OPEN',
};

Map<String, dynamic> _contract({
  String status = 'ACTIVE',
  String listingStatus = 'ACTIVE',
}) => <String, dynamic>{
  'id': 'contract-1',
  'listing_id': 'listing-1',
  'listing': <String, dynamic>{..._listing, 'status': listingStatus},
  'counterpart': <String, dynamic>{
    'name': 'Noor Fashion House',
    'handle': 'rimastyles',
    'level': 1,
  },
  'source': 'OPEN_TAKE',
  'status': status,
  'terms': <String, dynamic>{'basis': 'PERCENT', 'rate_bps': 1000},
  'per_delivered_paisa': 10000,
  'pending_terms': <String, dynamic>{'basis': 'PERCENT', 'rate_bps': 800},
  'links': <Map<String, dynamic>>[
    <String, dynamic>{'id': 'l1', 'code': 'AB12CD3', 'active': true},
  ],
  'promo_code': <String, dynamic>{
    'code': 'RIMASTYLES',
    'editable': true,
    'active': true,
  },
  'clicks': <String, dynamic>{'total': 14, 'human': 12},
};

const _feed = <String, dynamic>{
  'items': <Map<String, dynamic>>[
    <String, dynamic>{
      'id': 'listing-1',
      'slug': 'cotton-panjabi-abc123',
      'title_en': 'Cotton Panjabi for Eid with a long descriptive title',
      'title_bn': 'ঈদের কটন পাঞ্জাবি',
      'seller_name': 'Noor Fashion',
      'display_price_paisa': 100000,
      'per_delivered_paisa': 10000,
      'deal_mode': 'OPEN',
      'my_contract_status': null,
    },
  ],
  'next_offset': null,
};

FeedDeal get _deal => FeedDeal.fromJson(
  (_feed['items']! as List<dynamic>).first as Map<String, dynamic>,
);

Map<String, dynamic> _sponsored(
  String id,
  String state, {
  required String side,
  int changeRequests = 0,
}) => <String, dynamic>{
  'id': 'msg-$id',
  'kind': 'SPONSORED',
  'from': 'SELLER',
  'mine': side == 'SELLER',
  'body': 'SPONSORED 50000',
  'offer_state': state == 'OFFERED' ? 'OPEN' : 'ACCEPTED',
  'sponsorship': <String, dynamic>{
    'id': id,
    'state': state,
    'side': side,
    'fee_paisa': 50000,
    'platform_fee_paisa': side == 'SELLER' ? 10000 : null,
    'seller_cost_paisa': side == 'SELLER' ? 60000 : null,
    'tds_paisa': 0,
    'creator_net_paisa': 50000,
    'brief': 'Show the panjabi on Eid, with the price in the caption',
    'brief_masked': false,
    'post_due_days': 7,
    'offer_expires_at': '2026-12-20T10:00:00Z',
    'post_due_at': state == 'OFFERED' ? null : '2026-12-13T10:00:00Z',
    'review_due_at': state == 'POST_SUBMITTED' ? '2026-12-09T10:00:00Z' : null,
    'post': state == 'POST_SUBMITTED'
        ? <String, dynamic>{
            'id': 'post-1',
            'url': 'https://facebook.com/rimastyles/posts/1',
            'platform': 'FACEBOOK_PAGE',
          }
        : null,
    'change_requests': changeRequests,
    'change_note': null,
  },
};

Map<String, dynamic> _threadPage(
  List<Map<String, dynamic>> items, {
  bool sponsoredOffers = false,
}) => <String, dynamic>{
  'thread': <String, dynamic>{
    'id': 'thread-1',
    'listing': _listing,
    'counterpart': <String, dynamic>{'name': 'Noor Fashion'},
    'unread': 0,
  },
  'masking': false,
  'sponsored_offers': sponsoredOffers,
  'mask_notice': <String, dynamic>{'en': 'n', 'bn': 'n'},
  'items': items,
};

void main() {
  test('WP-M6.4: each side gets only its own sponsored steps', () {
    Sponsorship view(String state, String side, [int changes = 0]) =>
        DealMessage.fromJson(
          _sponsored('s', state, side: side, changeRequests: changes),
        ).sponsorship!;
    expect(sponsorActions(view('OFFERED', 'CREATOR')), <String>[
      'accept',
      'decline',
    ]);
    expect(sponsorActions(view('OFFERED', 'SELLER')), <String>['withdraw']);
    expect(sponsorActions(view('FUNDED', 'CREATOR')), <String>[
      'post',
      'cancel',
    ]);
    expect(sponsorActions(view('POST_SUBMITTED', 'SELLER')), <String>[
      'approve',
      'changes',
    ]);
    expect(
      sponsorActions(view('POST_SUBMITTED', 'SELLER', sponsorMaxChanges)),
      <String>['approve'],
    );
    expect(sponsorActions(view('RELEASED', 'CREATOR')), isEmpty);
    expect(view('OFFERED', 'CREATOR').platformFeePaisa, 0);
  });

  test('rates and offers read the way people type them', () {
    expect(
      rateLabel(const <String, dynamic>{'basis': 'PERCENT', 'rate_bps': 1250}),
      '12.5%',
    );
    expect(
      rateLabel(const <String, dynamic>{'basis': 'PERCENT', 'rate_bps': 1000}),
      '10%',
    );
    expect(
      rateLabel(const <String, dynamic>{
        'basis': 'FIXED',
        'fixed_paisa_per_unit': 5000,
      }),
      '৳50',
    );
    expect(percentOffer('15'), <String, dynamic>{
      'basis': 'PERCENT',
      'rate_bps': 1500,
    });
    expect(percentOffer('0'), isNull);
    expect(percentOffer('abc'), isNull);
    expect(shareLink('AB12CD3'), 'https://ecomsbd.com/go/AB12CD3');
    final contract = Contract.fromJson(_contract());
    expect(contract.linkCode, 'AB12CD3');
    expect(contract.humanClicks, 12);
    // The shop paused its deal: the contract still runs, its link does not.
    expect(contract.offAir, isFalse);
    expect(
      Contract.fromJson(_contract(listingStatus: 'PAUSED')).offAir,
      isTrue,
    );
    expect(
      Contract.fromJson(
        _contract(status: 'ENDED', listingStatus: 'PAUSED'),
      ).offAir,
      isFalse,
    );
  });

  for (final locale in AppLocale.values) {
    group('creator (${locale.name})', () {
      testWidgets('taking an OPEN deal asks once, then calls take', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          DealDetailScreen(deal: _deal),
          locale: locale,
          routes: (auth) {
            auth.adapter.onJson(
              'GET',
              '/market/listings/listing-1/me',
              <String, dynamic>{
                'deal_mode': 'OPEN',
                'ready': true,
                'eligibility_problem': null,
                'contract': null,
              },
            );
            auth.adapter.onJson(
              'POST',
              '/market/listings/listing-1/take',
              _contract(),
            );
          },
        );
        expect(tester.takeException(), isNull);
        await tester.tap(find.byType(FilledButton));
        await settle(tester, frames: 4, step: const Duration(milliseconds: 50));
        expect(tester.takeException(), isNull);
        await tester.tap(find.byType(FilledButton));
        await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter.to('POST', '/market/listings/listing-1/take'),
          hasLength(1),
        );
        // Leaving sends the deal page's dwell signal (Phase M5); let it land.
        await tester.pumpWidget(const SizedBox.shrink());
        await settle(tester, frames: 4, step: const Duration(milliseconds: 50));
      });

      testWidgets('My deals shows the contract with its share panel', (
        tester,
      ) async {
        await _pump(
          tester,
          const Scaffold(body: SingleChildScrollView(child: MyDealsView())),
          locale: locale,
          routes: (auth) {
            auth.adapter.onJson('GET', '/market/invites', <String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{
                  'id': 'invite-1',
                  'listing': _listing,
                  'counterpart': <String, dynamic>{'name': 'Noor Fashion'},
                  'state': 'PENDING',
                  'terms': <String, dynamic>{
                    'basis': 'PERCENT',
                    'rate_bps': 1500,
                    'customer_discount_bps': 1000,
                  },
                  'per_delivered_paisa': 13500,
                },
              ],
            });
            auth.adapter
              ..onJson('GET', '/market/contracts', <String, dynamic>{
                'items': <Map<String, dynamic>>[_contract()],
              })
              ..on(
                'POST',
                '/market/invites/invite-1/accept',
                (_) => const FakeReply(<String, dynamic>{
                  'code': 'conflict',
                  'message_en': 'This deal is full',
                  'message_bn': 'এই ডিল পূর্ণ',
                }, statusCode: 409),
              )
              ..onJson(
                'GET',
                '/market/listings/listing-1/me',
                <String, dynamic>{
                  'deal_mode': 'INVITE',
                  'ready': true,
                  'invite': <String, dynamic>{'id': 'invite-1'},
                },
              );
          },
        );
        expect(tester.takeException(), isNull);
        expect(find.textContaining('AB12CD3'), findsOneWidget);
        expect(find.textContaining('RIMASTYLES'), findsOneWidget);
        // The invite says what one delivered order pays, and a refused yes
        // is not silent.
        final invite = find.textContaining('15% · ');
        expect(invite, findsOneWidget);
        expect(tester.widget<Text>(invite).data, contains('৳135'));
        final strings = locale == AppLocale.bn ? dealBn : dealEn;
        expect(
          find.text(
            strings['deal.inbox.with.discount']!.replaceAll('{rate}', '10'),
          ),
          findsOneWidget,
        );
        await tester.tap(find.text(strings['deal.invite.accept']!));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(
          find.textContaining(
            locale == AppLocale.bn ? 'এই ডিল পূর্ণ' : 'This deal is full',
          ),
          findsOneWidget,
        );
        // The deal can be read before the answer.
        await tester.tap(find.text(strings['deal.open']!));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(find.byType(DealDetailScreen), findsOneWidget);
        expect(tester.takeException(), isNull);
        await tester.pumpWidget(const SizedBox.shrink());
        await settle(tester, frames: 4, step: const Duration(milliseconds: 50));
      });

      testWidgets('a deal with a video plays it on a tap, from a fresh link', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          DealDetailScreen(
            deal: FeedDeal.fromJson(const <String, dynamic>{
              ..._listing,
              'video_seconds': 24,
            }),
          ),
          locale: locale,
          routes: (auth) {
            auth.adapter
              ..onJson(
                'GET',
                '/market/listings/listing-1/me',
                <String, dynamic>{'deal_mode': 'OPEN', 'ready': true},
              )
              ..onJson(
                'GET',
                '/market/deals/cotton-panjabi-abc123',
                <String, dynamic>{
                  'video_url': 'https://bucket.example.test/v.mp4',
                },
              );
          },
        );
        expect(
          auth.adapter.to('GET', '/market/deals/cotton-panjabi-abc123'),
          isEmpty,
        );
        await tester.ensureVisible(
          find.byKey(const ValueKey<String>('deal-video')),
        );
        await tester.tap(find.byKey(const ValueKey<String>('deal-video')));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter.to('GET', '/market/deals/cotton-panjabi-abc123'),
          hasLength(1),
        );
        // No player on a test machine: the person is told, and can try again.
        final strings = locale == AppLocale.bn ? dealBn : dealEn;
        expect(find.text(strings['deal.video.failed']!), findsOneWidget);
        expect(tester.takeException(), isNull);
        await tester.pumpWidget(const SizedBox.shrink());
        await settle(tester, frames: 4, step: const Duration(milliseconds: 50));
      });

      testWidgets('the share panel hands out the photos and the video', (
        tester,
      ) async {
        await _pump(
          tester,
          const Scaffold(
            body: SharePanel(
              title: 'Panjabi',
              code: 'AB12CD3',
              contractId: 'c1',
            ),
          ),
          locale: locale,
          routes: (auth) => auth.adapter.onJson(
            'GET',
            '/market/contracts/c1/media',
            <String, dynamic>{
              'photos': <String>['https://bucket.example.test/1.jpg'],
              'video': 'https://bucket.example.test/v.mp4',
            },
          ),
        );
        await tester.tap(find.byKey(const ValueKey<String>('deal-files')));
        await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
        final strings = locale == AppLocale.bn ? dealBn : dealEn;
        expect(find.text(strings['deal.share.video']!), findsOneWidget);
        expect(
          find.text(strings['deal.share.photo']!.replaceAll('{n}', '1')),
          findsOneWidget,
        );
      });

      testWidgets('an invite to a full deal says so and offers only Dismiss', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          const Scaffold(body: SingleChildScrollView(child: MyDealsView())),
          locale: locale,
          routes: (auth) {
            auth.adapter
              ..onJson('GET', '/market/invites', <String, dynamic>{
                'items': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'id': 'invite-1',
                    'listing': _listing,
                    'counterpart': <String, dynamic>{'name': 'Noor Fashion'},
                    'state': 'PENDING',
                    'deal_full': true,
                  },
                ],
              })
              ..onJson('GET', '/market/contracts', <String, dynamic>{
                'items': <Map<String, dynamic>>[],
              })
              ..onJson(
                'POST',
                '/market/invites/invite-1/decline',
                <String, dynamic>{},
              );
          },
        );
        final strings = locale == AppLocale.bn ? dealBn : dealEn;
        expect(find.text(strings['deal.invite.full']!), findsOneWidget);
        expect(find.text(strings['deal.invite.accept']!), findsNothing);
        await tester.tap(find.text(strings['deal.invite.dismiss']!));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter.to('POST', '/market/invites/invite-1/decline'),
          hasLength(1),
        );
        expect(tester.takeException(), isNull);
        await tester.pumpWidget(const SizedBox.shrink());
        await settle(tester, frames: 4, step: const Duration(milliseconds: 50));
      });

      testWidgets('a paused deal says so and offers no link', (tester) async {
        for (final side in <String>['CREATOR', 'SELLER']) {
          await _pump(
            tester,
            Scaffold(
              body: SingleChildScrollView(
                child: ContractTile(
                  contract: Contract.fromJson(
                    _contract(listingStatus: 'PAUSED'),
                  ),
                  side: side,
                  onChanged: () {},
                ),
              ),
            ),
            locale: locale,
          );
          final strings = locale == AppLocale.bn ? dealBn : dealEn;
          expect(find.text(strings['deal.offAir.$side']!), findsOneWidget);
          expect(
            find.textContaining(strings['deal.status.PAUSED']!),
            findsOneWidget,
          );
          expect(find.byType(SharePanel), findsNothing);
          expect(tester.takeException(), isNull);
        }
      });

      testWidgets('the chat shows the masking notice and answers an offer', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          const ThreadScreen(threadId: 'thread-1'),
          locale: locale,
          routes: (auth) {
            auth.adapter.onJson(
              'GET',
              '/market/threads/thread-1/messages',
              <String, dynamic>{
                'thread': <String, dynamic>{
                  'id': 'thread-1',
                  'listing': _listing,
                  'counterpart': <String, dynamic>{'name': 'Noor Fashion'},
                  'unread': 0,
                },
                'masking': true,
                'mask_notice': <String, dynamic>{
                  'en': 'Numbers can be shared once the deal starts',
                  'bn': 'ডিল শুরু হওয়ার পর নম্বর শেয়ার করা যাবে',
                },
                'items': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'id': 'm1',
                    'kind': 'TEXT',
                    'from': 'CREATOR',
                    'mine': true,
                    'body': 'Amar number ••••',
                    'body_masked': true,
                  },
                  <String, dynamic>{
                    'id': 'm2',
                    'kind': 'OFFER',
                    'from': 'SELLER',
                    'mine': false,
                    'body': 'OFFER PERCENT 1500',
                    'offer_terms': <String, dynamic>{
                      'basis': 'PERCENT',
                      'rate_bps': 1500,
                      'tiers': <Map<String, dynamic>>[
                        <String, dynamic>{
                          'min_delivered_in_month': 20,
                          'rate_bps': 1775,
                        },
                      ],
                      'customer_discount_bps': 550,
                      'cap_paisa_per_order': 20050,
                      'new_customer_bonus_paisa': 0,
                    },
                    'offer_state': 'OPEN',
                  },
                ],
              },
            );
            auth.adapter.onJson(
              'POST',
              '/market/messages/m2/offer/accept',
              <String, dynamic>{'contract_id': 'contract-1'},
            );
          },
        );
        expect(tester.takeException(), isNull);
        expect(
          find.textContaining(
            locale == AppLocale.bn ? 'ডিল শুরু' : 'Numbers can be shared',
          ),
          findsOneWidget,
        );
        // What stays of the deal is on the card, before anyone accepts.
        expect(
          find.text(
            locale == AppLocale.bn
                ? 'মাসে 20টি ডেলিভারির পর 17.75% · কোডে ক্রেতার ছাড় 5.5% · '
                      'অর্ডারপ্রতি সর্বোচ্চ ৳200.5'
                : '17.75% after 20 delivered in a month · '
                      'buyers get 5.5% off with the code · '
                      'at most ৳200.5 an order',
          ),
          findsOneWidget,
        );
        await tester.tap(
          find.text(locale == AppLocale.bn ? 'গ্রহণ' : 'Accept'),
        );
        await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter.to('POST', '/market/messages/m2/offer/accept'),
          hasLength(1),
        );
      });

      testWidgets(
        'WP-M6.3: a suggested reply fills the box and sends nothing',
        (tester) async {
          const replies = <String>[
            'Ji, 12% possible. Sample lagbe?',
            'Thanks! Ami deal ta review kore janacchi, ektu somoy din please.',
            'Kobe theke post korte parben?',
          ];
          final auth = await _pump(
            tester,
            const ThreadScreen(threadId: 'thread-1'),
            locale: locale,
            routes: (auth) {
              auth.adapter
                ..onJson(
                  'GET',
                  '/market/threads/thread-1/messages',
                  <String, dynamic>{
                    'thread': <String, dynamic>{
                      'id': 'thread-1',
                      'listing': _listing,
                      'counterpart': <String, dynamic>{'name': 'Noor Fashion'},
                      'unread': 0,
                    },
                    'masking': true,
                    'smart_replies': true,
                    'mask_notice': <String, dynamic>{'en': 'n', 'bn': 'n'},
                    'items': <Map<String, dynamic>>[
                      <String, dynamic>{
                        'id': 'm1',
                        'kind': 'TEXT',
                        'from': 'SELLER',
                        'mine': false,
                        'body': 'Rate ta ki 12% kora jabe?',
                        'body_masked': false,
                      },
                    ],
                  },
                )
                ..onJson(
                  'POST',
                  '/market/threads/thread-1/smart-replies',
                  <String, dynamic>{'replies': replies},
                );
            },
          );
          expect(tester.takeException(), isNull);
          final suggest = find.byKey(const Key('smart-replies'));
          await tester.ensureVisible(suggest);
          await tester.tap(suggest);
          await settle(
            tester,
            frames: 6,
            step: const Duration(milliseconds: 50),
          );
          expect(tester.takeException(), isNull);
          expect(
            auth.adapter.to('POST', '/market/threads/thread-1/smart-replies'),
            hasLength(1),
          );
          final second = find.text(replies[1]);
          await tester.ensureVisible(second);
          await tester.tap(second);
          await tester.pump();
          final box = tester.widget<TextField>(
            find.byWidgetPredicate(
              (w) => w is TextField && w.controller?.text == replies[1],
            ),
          );
          expect(box.controller!.text, replies[1]);
          // Picking never sends: only the Send button does.
          expect(
            auth.adapter.to('POST', '/market/threads/thread-1/messages'),
            isEmpty,
          );
        },
      );

      testWidgets('WP-M6.4: a creator accepts a sponsored offer and posts', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          const ThreadScreen(threadId: 'thread-1'),
          locale: locale,
          routes: (auth) {
            auth.adapter
              ..onJson(
                'GET',
                '/market/threads/thread-1/messages',
                _threadPage(<Map<String, dynamic>>[
                  _sponsored('s1', 'OFFERED', side: 'CREATOR'),
                  _sponsored('s2', 'FUNDED', side: 'CREATOR'),
                ]),
              )
              ..onJson(
                'POST',
                '/market/sponsorships/s1/accept',
                <String, dynamic>{'id': 's1'},
              )
              ..onJson(
                'POST',
                '/market/sponsorships/s2/post',
                <String, dynamic>{'id': 's2'},
              );
          },
        );
        expect(tester.takeException(), isNull);
        expect(find.byKey(const Key('sponsor-approve')), findsNothing);
        expect(find.byKey(const Key('sponsored-offer')), findsNothing);
        final accept = find.byKey(const Key('sponsor-accept'));
        await tester.ensureVisible(accept);
        await tester.tap(accept);
        await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter.to('POST', '/market/sponsorships/s1/accept'),
          hasLength(1),
        );
        final url = find.byKey(const Key('sponsor-post-url'));
        await tester.ensureVisible(url);
        await tester.enterText(url, 'facebook.com/rimastyles/posts/7');
        await tester.pump();
        final post = find.byKey(const Key('sponsor-post'));
        await tester.ensureVisible(post);
        await tester.tap(post);
        await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
        final sent = auth.adapter.to('POST', '/market/sponsorships/s2/post');
        expect(sent, hasLength(1));
        expect(sent.single.jsonBody['url'], 'facebook.com/rimastyles/posts/7');
        expect(sent.single.jsonBody['platform'], 'FACEBOOK_PAGE');
        expect(tester.takeException(), isNull);
      });
    });

    group('seller (${locale.name})', () {
      testWidgets('WP-M6.4: the seller approves a post and offers another', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          const ThreadScreen(threadId: 'thread-1'),
          locale: locale,
          kind: 'SELLER',
          routes: (auth) {
            auth.adapter
              ..onJson(
                'GET',
                '/market/threads/thread-1/messages',
                _threadPage(<Map<String, dynamic>>[
                  _sponsored('s3', 'POST_SUBMITTED', side: 'SELLER'),
                ], sponsoredOffers: true),
              )
              ..onJson(
                'POST',
                '/market/sponsorships/s3/approve',
                <String, dynamic>{'id': 's3'},
              )
              ..onJson(
                'POST',
                '/market/threads/thread-1/sponsored-offers',
                <String, dynamic>{'id': 'msg-s4'},
              );
          },
        );
        expect(tester.takeException(), isNull);
        expect(find.textContaining('৳600'), findsOneWidget);
        final approve = find.byKey(const Key('sponsor-approve'));
        await tester.ensureVisible(approve);
        await tester.tap(approve);
        await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter.to('POST', '/market/sponsorships/s3/approve'),
          hasLength(1),
        );
        final open = find.byKey(const Key('sponsored-offer'));
        await tester.ensureVisible(open);
        await tester.tap(open);
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        await tester.enterText(find.byKey(const Key('sponsor-fee')), '500');
        await tester.enterText(
          find.byKey(const Key('sponsor-brief')),
          'Show the panjabi on Eid',
        );
        await tester.pump();
        await tester.tap(find.byKey(const Key('sponsor-send')));
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        final offered = auth.adapter.to(
          'POST',
          '/market/threads/thread-1/sponsored-offers',
        );
        expect(offered, hasLength(1));
        expect(offered.single.jsonBody['fee_paisa'], 50000);
        expect(offered.single.jsonBody['post_due_days'], 7);
        expect(tester.takeException(), isNull);
      });
      testWidgets('the deal that waits for a review comes first, open', (
        tester,
      ) async {
        final auth = await _pump(
          tester,
          const SellerContractsScreen(),
          locale: locale,
          kind: 'SELLER',
          routes: (auth) => auth.adapter
            ..onJson('GET', '/market/contracts', <String, dynamic>{
              'items': <Map<String, dynamic>>[
                <String, dynamic>{..._contract(), 'id': 'running'},
                <String, dynamic>{..._contract(status: 'ENDED'), 'id': 'done'},
              ],
            })
            ..onJson('GET', '/market/reviews/pending', <String, dynamic>{
              'enabled': true,
              'items': <Map<String, dynamic>>[
                <String, dynamic>{'contract_id': 'done'},
              ],
            })
            ..onJson('GET', '/market/contracts/done/review', <String, dynamic>{
              'enabled': true,
              'state': 'OPEN',
              'opens_at': '2026-12-01T00:00:00Z',
              'closes_at': '2099-01-01T00:00:00Z',
              'can_write': true,
              'tags': <String>[],
              'mine': null,
              'theirs': null,
              'theirs_submitted': false,
            }),
        );
        await settle(tester, frames: 8, step: const Duration(milliseconds: 50));
        expect(tester.takeException(), isNull);
        expect(
          find.byKey(const ValueKey<String>('hire-review-write')),
          findsOneWidget,
        );
        expect(
          tester
              .getTopLeft(find.byKey(const ValueKey<String>('contract-done')))
              .dy,
          lessThan(
            tester
                .getTopLeft(
                  find.byKey(const ValueKey<String>('contract-running')),
                )
                .dy,
          ),
        );
        // The other deal's reviews are read only when somebody asks.
        expect(
          auth.adapter.to('GET', '/market/contracts/running/review'),
          isEmpty,
        );
      });

      testWidgets('contracts fit 360×800', (tester) async {
        await _pump(
          tester,
          const SellerContractsScreen(),
          locale: locale,
          kind: 'SELLER',
          routes: (auth) =>
              auth.adapter.onJson('GET', '/market/contracts', <String, dynamic>{
                'items': <Map<String, dynamic>>[_contract(status: 'PAUSED')],
              }),
        );
        expect(tester.takeException(), isNull);
      });

      testWidgets('an application is approved in one tap', (tester) async {
        final auth = await _pump(
          tester,
          const SellerRequestsScreen(),
          locale: locale,
          kind: 'SELLER',
          routes: (auth) {
            auth.adapter.onJson(
              'GET',
              '/market/applications',
              <String, dynamic>{
                'items': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'id': 'app-1',
                    'listing': _listing,
                    'counterpart': <String, dynamic>{
                      'name': 'Rima Styles',
                      'handle': 'rimastyles',
                    },
                    'state': 'PENDING',
                    'note': 'I post Eid looks every week',
                  },
                ],
              },
            );
            auth.adapter.onJson(
              'GET',
              '/market/sample-requests',
              <String, dynamic>{'items': <Map<String, dynamic>>[]},
            );
            auth.adapter.onJson(
              'POST',
              '/market/applications/app-1/approve',
              <String, dynamic>{'contract_id': 'contract-1'},
            );
          },
        );
        expect(tester.takeException(), isNull);
        await tester.tap(find.byIcon(Icons.check_circle_outline_rounded));
        await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
        expect(
          auth.adapter.to('POST', '/market/applications/app-1/approve'),
          hasLength(1),
        );
      });
    });
  }

  test('the hold countdown counts whole days', () {
    final now = DateTime.utc(2026, 12, 10);
    expect(daysUntil(DateTime.utc(2026, 12, 13), now: now), 3);
    expect(daysUntil(DateTime.utc(2026, 12, 12, 1), now: now), 3);
    expect(daysUntil(DateTime.utc(2026, 12, 1), now: now), 0);
    expect(daysUntil(null, now: now), 0);
  });

  const summary = <String, dynamic>{
    'buckets': <String, dynamic>{
      'tracked': <String, dynamic>{'count': 2, 'amount_paisa': 20000},
      'on_hold': <String, dynamic>{'count': 1, 'amount_paisa': 10000},
      'due': <String, dynamic>{'count': 3, 'amount_paisa': 1234567},
      'paid': <String, dynamic>{'count': 1, 'amount_paisa': 100000},
    },
    'hires_paid': <String, dynamic>{'count': 2, 'amount_paisa': 300000},
    'open_clawbacks_paisa': 5000,
    'months': <Map<String, dynamic>>[
      <String, dynamic>{'month': '2026-07', 'earned_paisa': 0},
      <String, dynamic>{'month': '2026-08', 'earned_paisa': 1000},
      <String, dynamic>{'month': '2026-09', 'earned_paisa': 50000},
      <String, dynamic>{'month': '2026-10', 'earned_paisa': 80000},
      <String, dynamic>{'month': '2026-11', 'earned_paisa': 120000},
      <String, dynamic>{'month': '2026-12', 'earned_paisa': 30000},
    ],
    'next_releases': <Map<String, dynamic>>[
      <String, dynamic>{
        'commission_id': 'c1',
        'hold_until': '2030-01-01T00:00:00Z',
        'amount_paisa': 10000,
      },
    ],
  };

  for (final locale in AppLocale.values) {
    testWidgets(
      'earnings fit 360×800 with every state named (${locale.name})',
      (tester) async {
        await _pump(
          tester,
          const Scaffold(body: SingleChildScrollView(child: EarningsView())),
          locale: locale,
          routes: (auth) {
            auth.adapter.onJson('GET', '/market/earnings/summary', summary);
            auth.adapter.onJson(
              'GET',
              '/market/attributions',
              <String, dynamic>{
                'items': <Map<String, dynamic>>[
                  <String, dynamic>{
                    'id': 'a1',
                    'order_number': 'NF-20261210-0001',
                    'district': 'Dhaka',
                    'items': <Map<String, dynamic>>[
                      <String, dynamic>{'name': 'Cotton Panjabi', 'qty': 1},
                    ],
                    'commissions': <Map<String, dynamic>>[
                      <String, dynamic>{
                        'id': 'c1',
                        'state': 'EARNED',
                        'net_to_creator_paisa': 10000,
                        'estimate': false,
                        'hold_until': '2030-01-01T00:00:00Z',
                      },
                    ],
                  },
                ],
              },
            );
            auth.adapter.onJson('GET', '/market/contracts', <String, dynamic>{
              'items': <Map<String, dynamic>>[_contract()],
            });
          },
        );
        expect(tester.takeException(), isNull);
        expect(find.byType(CustomPaint), findsWidgets);
        expect(find.textContaining('NF-20261210-0001'), findsOneWidget);
        // What shops paid straight for hires is money received too.
        expect(find.text(const Money(400000).format()), findsOneWidget);
        expect(
          find.text(
            AppStrings(locale).t('earn.hires', <String, Object?>{'n': 2}),
          ),
          findsOneWidget,
        );
      },
    );
  }

  testWidgets('a seller approves a claim and sees the creator on an order', (
    tester,
  ) async {
    final auth = await _pump(
      tester,
      const Scaffold(
        body: SingleChildScrollView(
          child: Column(
            children: <Widget>[
              SizedBox(height: 600, child: SellerRequestsScreen()),
              _ReadsAuth(),
              OrderCreatorLine(orderId: 'order-1'),
            ],
          ),
        ),
      ),
      kind: 'SELLER',
      routes: (auth) {
        auth.adapter.onJson('GET', '/market/applications', <String, dynamic>{
          'items': <Map<String, dynamic>>[],
        });
        auth.adapter.onJson('GET', '/market/sample-requests', <String, dynamic>{
          'items': <Map<String, dynamic>>[],
        });
        auth.adapter.onJson(
          'GET',
          '/market/attribution-claims',
          <String, dynamic>{
            'items': <Map<String, dynamic>>[
              <String, dynamic>{
                'id': 'claim-1',
                'order_number': 'NF-0042',
                'creator_handle': 'rimastyles',
                'state': 'PENDING',
              },
            ],
          },
        );
        auth.adapter.onJson(
          'POST',
          '/market/attribution-claims/claim-1/decide',
          <String, dynamic>{'id': 'claim-1', 'state': 'APPROVED'},
        );
        auth.adapter.onJson(
          'GET',
          '/market/orders/order-1/attribution',
          <String, dynamic>{
            'attribution': <String, dynamic>{
              'method': 'CODE',
              'creator': <String, dynamic>{
                'name': 'Rima',
                'handle': 'rimastyles',
              },
            },
            'commissions': <Map<String, dynamic>>[
              <String, dynamic>{
                'state': 'EARNED',
                'seller_cost_paisa': 12000,
                'estimate': false,
              },
            ],
          },
        );
      },
    );
    expect(tester.takeException(), isNull);
    // The claim row and the order's creator line.
    expect(find.text('@rimastyles'), findsNWidgets(2));
    await tester.tap(find.byIcon(Icons.check_circle_outline_rounded));
    await settle(tester, frames: 6, step: const Duration(milliseconds: 50));
    expect(
      auth.adapter.to('POST', '/market/attribution-claims/claim-1/decide'),
      hasLength(1),
    );
  });
}

/// Reads the auth controller first, as the app's shell does, so screens that
/// show market lines only to a signed-in member see one.
class _ReadsAuth extends ConsumerWidget {
  const _ReadsAuth();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    ref.watch(authControllerProvider);
    return const SizedBox.shrink();
  }
}
