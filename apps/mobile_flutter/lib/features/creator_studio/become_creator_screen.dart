import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../data/auth/auth_models.dart';
import '../../data/market/market.dart';
import '../../design/components/pills.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../shared/inputs.dart';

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
  final TextEditingController _name = TextEditingController();

  /// WP-M6.3: the handle of the creator who invited this person (optional;
  /// a handle that does not resolve is ignored by the API).
  final TextEditingController _invitedBy = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _name.text = ref.read(authControllerProvider).profile?.displayName ?? '';
  }

  @override
  void dispose() {
    _name.dispose();
    _invitedBy.dispose();
    super.dispose();
  }

  Future<void> _create() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final existing = ref
          .read(authControllerProvider)
          .profile
          ?.tenants
          .where((t) => t.kind == WorkspaceKind.creator);
      final tenantId = existing != null && existing.isNotEmpty
          ? existing.first.id
          : await ref
                .read(marketRepositoryProvider)
                .createCreatorWorkspace(
                  _name.text.trim(),
                  referrerHandle: _invitedBy.text,
                );
      await ref.read(authControllerProvider.notifier).selectShop(tenantId);
      if (mounted) Navigator.of(context).pop();
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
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
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: <Widget>[
                LabelledField(
                  label: context.tr('mkt.become.name'),
                  controller: _name,
                  onChanged: (_) => setState(() {}),
                ),
                const SizedBox(height: 8),
                LabelledField(
                  label: context.tr('growth.ref.invitedBy'),
                  controller: _invitedBy,
                ),
                if (_error != null) ...<Widget>[
                  const SizedBox(height: 8),
                  Text(
                    _error!,
                    style: EcomsbdType.caption.copyWith(
                      color: EcomsbdColors.red,
                    ),
                  ),
                ],
                const SizedBox(height: EcomsbdSpacing.md),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton(
                    onPressed: _busy || _name.text.trim().length < 2
                        ? null
                        : () => unawaited(_create()),
                    child: Text(context.tr('mkt.become.create')),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
