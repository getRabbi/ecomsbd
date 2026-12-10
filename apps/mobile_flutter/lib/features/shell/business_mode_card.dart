import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../data/auth/auth_models.dart';
import '../../data/commerce/commerce_providers.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';

/// WP-S5: the business dashboard, one free and reversible tap away. Shown on
/// Home and at the top of More while the shop is in Network mode; the same
/// card as the web's Seller Home. Turning it on changes navigation only.
class BusinessModeCard extends ConsumerStatefulWidget {
  const BusinessModeCard({super.key});

  @override
  ConsumerState<BusinessModeCard> createState() => _BusinessModeCardState();
}

class _BusinessModeCardState extends ConsumerState<BusinessModeCard> {
  bool _busy = false;
  String? _error;

  Future<void> _turnOn() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    final error = await ref
        .read(authControllerProvider.notifier)
        .setWorkspaceMode(WorkspaceMode.full);
    if (!mounted) return;
    setState(() {
      _busy = false;
      _error = error?.displayMessage;
    });
  }

  @override
  Widget build(BuildContext context) {
    if (ref.watch(workspaceModeProvider) != WorkspaceMode.networkSimple) {
      return const SizedBox.shrink();
    }
    final profile = ref.watch(authControllerProvider).profile;
    final canChange = profile?.permissions.contains('settings.manage') ?? false;
    return Padding(
      padding: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
      child: GlassCard(
        key: const ValueKey<String>('business-mode-card'),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: <Widget>[
            Text(context.tr('mode.bizTitle'), style: EcomsbdType.bodyStrong),
            const SizedBox(height: 6),
            Text(context.tr('mode.bizBody'), style: EcomsbdType.body),
            const SizedBox(height: 6),
            Text(context.tr('mode.bizNote'), style: EcomsbdType.caption),
            if (_error != null) ...<Widget>[
              const SizedBox(height: 8),
              Text(
                _error!,
                style: EcomsbdType.caption.copyWith(color: EcomsbdColors.red),
              ),
            ],
            const SizedBox(height: EcomsbdSpacing.md),
            SizedBox(
              width: double.infinity,
              child: FilledButton(
                onPressed: _busy || !canChange
                    ? null
                    : () => unawaited(_turnOn()),
                child: Text(
                  context.tr(_busy ? 'mode.turningOn' : 'mode.turnOn'),
                ),
              ),
            ),
            if (!canChange) ...<Widget>[
              const SizedBox(height: 6),
              Text(context.tr('mode.ownerOnly'), style: EcomsbdType.caption),
            ],
          ],
        ),
      ),
    );
  }
}
