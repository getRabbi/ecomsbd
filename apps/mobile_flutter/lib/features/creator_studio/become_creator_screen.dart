import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/auth/auth_models.dart';
import '../../design/components/pills.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../auth/login_parts.dart';
import 'creator_onboarding.dart';

/// "Become a creator" (V5 WP-M1.1), opened from More while creator sign-up is
/// open: creates the creator workspace and switches this session to it. The
/// shop is untouched; the shop switcher goes back to it.
class BecomeCreatorScreen extends ConsumerStatefulWidget {
  const BecomeCreatorScreen({super.key});

  @override
  ConsumerState<BecomeCreatorScreen> createState() =>
      _BecomeCreatorScreenState();
}

class _BecomeCreatorScreenState extends ConsumerState<BecomeCreatorScreen> {
  bool _busy = false;
  String? _error;

  /// The Studio this person has already, from the web or another phone.
  Future<void> _open(String tenantId) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    final ok = await ref
        .read(authControllerProvider.notifier)
        .selectShop(tenantId);
    if (!mounted) return;
    if (ok) return Navigator.of(context).pop();
    setState(() {
      _busy = false;
      _error = ref.read(authControllerProvider).error?.displayMessage;
    });
  }

  @override
  Widget build(BuildContext context) {
    final mine = ref
        .watch(authControllerProvider)
        .profile
        ?.tenants
        .where((t) => t.kind == WorkspaceKind.creator)
        .firstOrNull;
    return EcomsbdScaffold(
      topBar: GlassTopBar(
        leading: GlassBackPill(onPressed: () => Navigator.of(context).pop()),
        actions: const <Widget>[],
      ),
      child: ListView(
        padding: EdgeInsets.fromLTRB(
          EcomsbdSpacing.page,
          EcomsbdLayout.shellTopPadding(context),
          EcomsbdSpacing.page,
          EcomsbdSpacing.xl,
        ),
        children: <Widget>[
          PageHeader(
            title: context.tr('mkt.become.title'),
            description: context.tr('mkt.become.body'),
          ),
          if (mine == null)
            CreatorOnboarding(onChanged: () => Navigator.of(context).pop())
          else
            FilledButton(
              onPressed: _busy ? null : () => unawaited(_open(mine.id)),
              child: Text(context.tr('setup.finish')),
            ),
          if (_error != null) Missing(_error!),
        ],
      ),
    );
  }
}
