import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../creator_studio/discovery_feed.dart';

/// V6 WP-H6.2 on the phone: what a paid-work list showed and what was opened
/// (spec §2.10.12), sent to `POST /v1/hire/events` like V5's deal events. The
/// surfaces are the API's (`backend/app/discovery/hire/signals.py`; a test reads it).

/// Surface → what it shows there.
const hireSurfaces = <String, String>{
  'opportunities': 'campaign_id',
  'explore': 'creator_handle',
  'spotlight': 'creator_handle',
  'brief_creators': 'creator_handle',
};

/// One batch per open screen; leaving it sends what waits.
final hireEventsProvider = Provider.autoDispose<DiscoveryEvents>((ref) {
  final api = ref.watch(apiClientProvider);
  final events = DiscoveryEvents.to(
    (batch) =>
        api.post('/hire/events', body: <String, dynamic>{'events': batch}),
  );
  ref.onDispose(events.dispose);
  return events;
});

extension HireEvents on DiscoveryEvents {
  void hireSeen(String surface, String id) {
    if (!seenOnce(surface, id)) return;
    track(<String, dynamic>{
      'type': 'impression',
      'surface': surface,
      hireSurfaces[surface]!: id,
    });
  }

  /// Sent at once: the reader may leave the list for good.
  void hireOpened(String surface, String id) {
    track(<String, dynamic>{
      'type': 'open',
      'surface': surface,
      hireSurfaces[surface]!: id,
    });
    flush();
  }
}

/// Counts [child] as seen once it stayed half visible for a second.
class HireSeen extends ConsumerWidget {
  const HireSeen({
    required this.surface,
    required this.id,
    required this.child,
    super.key,
  });

  final String surface;
  final String id;
  final Widget child;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final events = ref.watch(hireEventsProvider);
    return ImpressionProbe(
      onSeen: () => events.hireSeen(surface, id),
      child: child,
    );
  }
}
