import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../autopilot/autopilot_screen.dart';
import '../billing/plans_card.dart';

/// One shop switch from `GET /shop/switches` (launch run 19).
typedef ShopSwitchView = ({
  String key,
  bool available,
  bool enabled,
  String? blocker,
  bool readOnly,
});

/// The platform's per-shop ceilings, named in the switch hints.
typedef ShopLimits = ({int voicePerDay, int aiPerMonth, int autopilotPerDay});

/// The order the switches are shown in.
const switchOrder = <String>[
  'voice_calls',
  'ai_parse',
  'bdcourier',
  'confirmation_sms_link',
  'sms_call_line',
  'callback_sms',
  'autopilot',
];

const _blockers = <String>{
  'NOT_AVAILABLE',
  'INTRO_NEEDED',
  'NO_CONTACT',
  'KEY_REQUIRED',
  'TEST_REQUIRED',
};

/// The `sw.b.*` string for a blocker; an unknown one reads "not available".
String? blockerStringKey(String? blocker) {
  if (blocker == null || blocker.isEmpty) return null;
  return _blockers.contains(blocker) ? 'sw.b.$blocker' : 'sw.b.NOT_AVAILABLE';
}

/// A switch can always be turned off; on only while the platform offers it.
bool canChangeSwitch(ShopSwitchView item) =>
    !item.readOnly && (item.available || item.enabled);

int? capFor(String key, ShopLimits limits) => switch (key) {
  'voice_calls' => limits.voicePerDay,
  'ai_parse' => limits.aiPerMonth,
  'autopilot' => limits.autopilotPerDay,
  _ => null,
};

({List<ShopSwitchView> switches, ShopLimits limits}) parseShopSwitches(
  Map<String, dynamic> body,
) {
  final limits = (body['limits'] as Map?) ?? const {};
  int number(String key) => (limits[key] as num?)?.toInt() ?? 0;
  return (
    switches: [
      for (final raw
          in (body['switches'] as List? ?? const []).whereType<Map>())
        (
          key: '${raw['key']}',
          available: raw['available'] == true,
          enabled: raw['enabled'] == true,
          blocker: raw['blocker'] as String?,
          readOnly: raw['read_only'] == true,
        ),
    ],
    limits: (
      voicePerDay: number('voice_calls_per_shop_per_day'),
      aiPerMonth: number('ai_readings_per_shop_per_month'),
      autopilotPerDay: number('autopilot_orders_per_shop_per_day'),
    ),
  );
}

/// Settings → Features: the shop's own opt-in switches (`GET/PATCH
/// /shop/switches`), owner or manager only. Everything is off until the shop
/// turns it on.
final shopSwitchesProvider =
    FutureProvider.autoDispose<
      ({List<ShopSwitchView> switches, ShopLimits limits})
    >((ref) async {
      final api = ref.watch(apiClientProvider);
      return parseShopSwitches(await api.get('/shop/switches'));
    });

class ShopSwitchesScreen extends ConsumerStatefulWidget {
  const ShopSwitchesScreen({super.key});

  @override
  ConsumerState<ShopSwitchesScreen> createState() => _ShopSwitchesScreenState();
}

class _ShopSwitchesScreenState extends ConsumerState<ShopSwitchesScreen> {
  bool _busy = false;

  String _errorText(Object error) {
    final bn = context.strings.locale == AppLocale.bn;
    return error is ApiError
        ? (bn ? error.messageBn : error.messageEn)
        : context.tr('sw.loadFailed');
  }

  Future<void> _change(String key, bool enabled) async {
    setState(() => _busy = true);
    final messenger = ScaffoldMessenger.of(context);
    try {
      await ref
          .read(apiClientProvider)
          .patch('/shop/switches', body: {'key': key, 'enabled': enabled});
      if (mounted) {
        messenger.showSnackBar(SnackBar(content: Text(context.tr('sw.saved'))));
      }
    } catch (error) {
      if (mounted) {
        messenger.showSnackBar(SnackBar(content: Text(_errorText(error))));
      }
    } finally {
      ref.invalidate(shopSwitchesProvider);
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(shopSwitchesProvider);
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('sw.title'))),
      body: state.when(
        loading: () => const Center(child: EcomsLogoLoader(size: 72)),
        error: (error, _) => Center(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Text(
              error is ApiError && error.statusCode == 403
                  ? context.tr('sw.readOnly')
                  : _errorText(error),
              textAlign: TextAlign.center,
            ),
          ),
        ),
        data: (value) {
          final byKey = {for (final item in value.switches) item.key: item};
          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              Text(context.tr('sw.intro')),
              const SizedBox(height: 12),
              const CreditBars(kinds: <String>['CALLS']),
              for (final key in switchOrder)
                if (byKey[key] case final ShopSwitchView item)
                  _SwitchCard(
                    key: ValueKey('sw.$key'),
                    item: item,
                    cap: capFor(key, value.limits),
                    busy: _busy,
                    onChanged: (on) => _change(key, on),
                  ),
            ],
          );
        },
      ),
    );
  }
}

class _SwitchCard extends StatelessWidget {
  const _SwitchCard({
    super.key,
    required this.item,
    required this.cap,
    required this.busy,
    required this.onChanged,
  });

  final ShopSwitchView item;
  final int? cap;
  final bool busy;
  final ValueChanged<bool> onChanged;

  @override
  Widget build(BuildContext context) {
    final vars = <String, Object?>{'cap': cap ?? ''};
    final blocker = blockerStringKey(item.blocker);
    final status = blocker != null ? Text(context.tr(blocker)) : null;
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            ListTile(
              title: Text(context.tr('sw.${item.key}.title')),
              subtitle: Text(context.tr('sw.${item.key}.hint', vars)),
            ),
            if (item.readOnly)
              ListTile(
                title: Text(context.tr(item.enabled ? 'sw.on' : 'sw.off')),
                subtitle: status,
                trailing: TextButton(
                  onPressed: () => Navigator.of(context).push(
                    MaterialPageRoute<void>(
                      builder: (_) => const AutopilotScreen(),
                    ),
                  ),
                  child: Text(context.tr('sw.autopilot.open')),
                ),
              )
            else
              SwitchListTile(
                title: Text(context.tr(item.enabled ? 'sw.on' : 'sw.off')),
                subtitle: status,
                value: item.enabled,
                onChanged: !busy && canChangeSwitch(item) ? onChanged : null,
              ),
          ],
        ),
      ),
    );
  }
}
