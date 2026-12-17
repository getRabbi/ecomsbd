import 'package:ecomsbd/l10n/app_strings.dart';
import 'package:ecomsbd/widgets/brand/ecoms_busy_logo.dart';
import 'package:ecomsbd/widgets/brand/ecoms_logo_loader.dart';
import 'package:ecomsbd/widgets/brand/ecoms_refresh.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _app(Widget body, {String locale = 'en'}) => MaterialApp(
  locale: Locale(locale),
  supportedLocales: const <Locale>[Locale('en'), Locale('bn')],
  localizationsDelegates: const <LocalizationsDelegate<dynamic>>[
    AppStrings.delegate,
    ...GlobalMaterialLocalizations.delegates,
  ],
  home: Scaffold(body: body),
);

void main() {
  testWidgets('a busy screen shows the logo mid-screen and nothing moves', (
    tester,
  ) async {
    Widget list({required bool busy}) => _app(
      ListView(
        children: <Widget>[
          if (busy) const EcomsBusyLogo(),
          TextButton(onPressed: () {}, child: const Text('row')),
        ],
      ),
      locale: 'bn',
    );
    await tester.pumpWidget(list(busy: false));
    final before = tester.getRect(find.text('row'));
    await tester.pumpWidget(list(busy: true));
    await tester.pump(const Duration(milliseconds: 400));
    expect(tester.getRect(find.text('row')).top, closeTo(before.top, 0.1));
    expect(find.text('লোড হচ্ছে…'), findsOneWidget);
    final logo = tester.getCenter(find.byType(EcomsLogoLoader));
    expect(logo.dx, closeTo(400, 1));
    expect(logo.dy, closeTo(300, 30));

    await tester.pumpWidget(list(busy: false));
    expect(find.byType(EcomsLogoLoader), findsNothing);
  });

  testWidgets('pull to refresh hops the logo until the answer', (tester) async {
    var refreshed = 0;
    await tester.pumpWidget(
      _app(
        EcomsRefresh(
          onRefresh: () async {
            refreshed++;
            await Future<void>.delayed(const Duration(seconds: 1));
          },
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            children: const <Widget>[SizedBox(height: 900, child: Text('a'))],
          ),
        ),
      ),
    );
    expect(find.byType(EcomsLogoLoader), findsNothing);
    await tester.fling(find.text('a'), const Offset(0, 400), 1000);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    expect(refreshed, 1);
    expect(find.byType(EcomsLogoLoader), findsOneWidget);
    expect(find.byType(RefreshProgressIndicator), findsNothing);
    await tester.pump(const Duration(seconds: 2));
    await tester.pump(const Duration(seconds: 1));
    expect(find.byType(EcomsLogoLoader), findsNothing);
  });
}
