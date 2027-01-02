import 'dart:async';

import 'package:ecomsbd/data/last_answers.dart';
import 'package:ecomsbd/data/auth/auth_models.dart';
import 'package:ecomsbd/data/hire/work.dart' show creatorHireProvider;
import 'package:ecomsbd/design/components/navigation.dart';
import 'package:ecomsbd/features/creator_studio/studio_phone_home.dart';
import 'package:ecomsbd/features/creator_studio/studio_tab.dart';
import 'package:ecomsbd/features/seller/home_tab.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'commerce_harness.dart';
import 'market_v2_harness.dart';
import 'seller_final_harness.dart';

/// Home opens with what the API kept of its last answer, until the real one is here.

const _home = '/market/seller-home';
const _refused = FakeReply(<String, dynamic>{
  'code': 'NOT_FOUND',
  'message_en': 'Not here',
  'message_bn': 'নেই',
  'retryable': false,
}, statusCode: 404);

void main() {
  testWidgets('the shop sees its last Home at once, then the new one', (
    tester,
  ) async {
    final real = Completer<FakeReply>();
    final api = await pumpSeller(
      tester,
      SellerHomeTab(onNavigate: (_) {}),
      routes: (api) => api
        ..onJson('POST', '/app/last', <String, dynamic>{
          '/v1$_home': homeJson(needs: <J>[], sold: false, missing: <String>[]),
        })
        ..on('GET', _home, (_) => real.future),
    );
    await rest(tester);
    expect(find.byKey(const ValueKey<String>('home-post')), findsOneWidget);
    expect(find.byKey(const ValueKey<String>('need-SEND')), findsNothing);
    expect(api.to('POST', '/app/last').single.body, <String, dynamic>{
      'requests': <String>['/v1$_home'],
    });

    real.complete(FakeReply(homeJson()));
    await rest(tester);
    expect(find.byKey(const ValueKey<String>('need-SEND')), findsOneWidget);
    expect(api.to('GET', _home).length, 1);
    await leave(tester);
  });

  testWidgets('a read that failed says so: no old Home in its place', (
    tester,
  ) async {
    final real = Completer<FakeReply>();
    await pumpSeller(
      tester,
      SellerHomeTab(onNavigate: (_) {}),
      routes: (api) => api
        ..onJson('POST', '/app/last', <String, dynamic>{
          '/v1$_home': homeJson(),
        })
        ..on('GET', _home, (_) => real.future),
    );
    await rest(tester);
    expect(find.byKey(const ValueKey<String>('need-SEND')), findsOneWidget);
    real.complete(_refused);
    await rest(tester);
    expect(find.textContaining('Not here'), findsOneWidget);
    expect(find.byKey(const ValueKey<String>('need-SEND')), findsNothing);
    await leave(tester);
  });

  testWidgets('an older server or an answer of another shape: Home as before', (
    tester,
  ) async {
    for (final reply in <FakeReply>[
      _refused,
      const FakeReply(<String, dynamic>{
        '/v1$_home': <String, dynamic>{'setup': 7},
      }),
    ]) {
      await pumpSeller(
        tester,
        SellerHomeTab(onNavigate: (_) {}),
        routes: (api) => api.on('POST', '/app/last', (_) => reply),
      );
      await rest(tester);
      expect(find.byKey(const ValueKey<String>('need-SEND')), findsOneWidget);
    }
    await leave(tester);
  });

  Future<void> studio(
    WidgetTester tester,
    String nextStep,
    Completer<FakeReply> real,
  ) => pumpV2(
    tester,
    const StudioTab(destination: MarketDestination.home),
    profile: profileJson(kind: 'CREATOR'),
    overrides: <Override>[creatorHireProvider.overrideWithValue(true)],
    routes: (api) => api
      ..onJson('POST', '/app/last', <String, dynamic>{
        '/v1/market/creator/profile': <String, dynamic>{
          'display_name': 'Rima Test',
          'handle': 'rimatest',
          'next_step': nextStep,
          'terms_version': 'v1',
        },
        '/v1/market/today': todayJson(seller: false),
      })
      ..on('GET', '/market/today', (_) => real.future)
      ..on('GET', '/market/creator/profile', (_) => real.future),
  );

  testWidgets('a creator sees the Studio at once; setting it up never starts '
      'from an old profile', (tester) async {
    final real = Completer<FakeReply>();
    await studio(tester, 'DONE', real);
    await rest(tester);
    expect(find.byType(StudioPhoneHome), findsOneWidget);
    expect(find.textContaining('Rima'), findsWidgets);
    real.complete(_refused);
    await rest(tester);
    expect(find.byType(StudioPhoneHome), findsNothing);

    await studio(tester, 'HANDLE', Completer<FakeReply>());
    await rest(tester);
    expect(find.byType(StudioPhoneHome), findsNothing);
    expect(find.byType(EditableText), findsNothing);
    await leave(tester);
  });

  test('the feed is asked for in the words the screen uses', () {
    expect(homeReads(WorkspaceKind.seller), <String>[_home]);
    final reads = homeReads(WorkspaceKind.creator);
    expect(reads.length, lessThanOrEqualTo(12));
    expect(reads.last, '/discovery/feed?surface=home&platform=android');
  });
}
