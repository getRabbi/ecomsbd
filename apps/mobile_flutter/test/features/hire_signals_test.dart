import 'dart:io';

import 'package:ecomsbd/features/creator_studio/discovery_feed.dart';
import 'package:ecomsbd/features/hire/hire_seen.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

/// V6 WP-H6.2 on the phone: a list reports what stayed on screen, once, and what
/// was opened; the surfaces are the API's.

void main() {
  test('the surfaces and their subject are the API’s', () {
    final api = File(
      '../../backend/app/discovery/hire/signals.py',
    ).readAsStringSync();
    final block = RegExp(
      r'^SURFACES = \{([^}]*)\}',
      multiLine: true,
    ).firstMatch(api)!.group(1)!;
    const subject = <String, String>{
      'BRIEF': 'campaign_id',
      'CREATOR': 'creator_handle',
    };
    expect(hireSurfaces, <String, String>{
      for (final m in RegExp(r'"(\w+)": (\w+)').allMatches(block))
        m.group(1)!: subject[m.group(2)]!,
    });
  });

  testWidgets('a card counts once after a second, an open at once', (
    tester,
  ) async {
    final sent = <Map<String, dynamic>>[];
    late DiscoveryEvents events;
    await tester.pumpWidget(
      ProviderScope(
        overrides: <Override>[
          hireEventsProvider.overrideWith((ref) {
            events = DiscoveryEvents.to((batch) async => sent.addAll(batch));
            ref.onDispose(events.dispose);
            return events;
          }),
        ],
        child: MaterialApp(
          home: ListView(
            children: const <Widget>[
              HireSeen(
                surface: 'opportunities',
                id: 'c1',
                child: SizedBox(height: 100, child: Text('near')),
              ),
              SizedBox(height: 2000),
              HireSeen(
                surface: 'opportunities',
                id: 'c2',
                child: SizedBox(height: 100, child: Text('far')),
              ),
            ],
          ),
        ),
      ),
    );
    await tester.pump(const Duration(milliseconds: 500));
    events.flush();
    expect(sent, isEmpty);
    await tester.pump(const Duration(milliseconds: 700));
    events
      ..hireSeen('opportunities', 'c1')
      ..flush();
    expect(
      sent.map((e) => (e['type'], e['campaign_id'], e['surface'])),
      <(String, String, String)>[('impression', 'c1', 'opportunities')],
    );
    expect(sent.single['id'], isNotEmpty);
    events.hireOpened('explore', 'rima');
    await tester.pump();
    expect(sent.last['type'], 'open');
    expect(sent.last['creator_handle'], 'rima');
    expect(sent.last.containsKey('campaign_id'), isFalse);
  });
}
