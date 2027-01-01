import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../auth/email_auth_screen.dart';
import '../auth/login_parts.dart';
import '../shared/inputs.dart';
import 'first_steps_screen.dart';

/// Two questions open a shop (D25): its name and what it sells most. The
/// pickup address and phone are asked at the first parcel, a courier can be
/// linked whenever the seller is ready.
class ShopSetupScreen extends ConsumerStatefulWidget {
  const ShopSetupScreen({required this.onComplete, this.onCreator, super.key});

  final VoidCallback onComplete;

  /// "Here to create content?", while the role can still change.
  final VoidCallback? onCreator;

  @override
  ConsumerState<ShopSetupScreen> createState() => _ShopSetupScreenState();
}

class _ShopSetupScreenState extends ConsumerState<ShopSetupScreen> {
  final TextEditingController _name = TextEditingController();
  final FocusNode _nameFocus = FocusNode();
  String? _category;
  String? _nameProblem;
  String? _kindProblem;

  /// The API's own category values. These are contract, not copy: only the
  /// label the seller reads is translated, keyed off the value.
  static const List<String> _categories = <String>[
    'CLOTHING',
    'COSMETICS',
    'ELECTRONICS',
    'HOME',
    'FOOD',
    'JEWELLERY',
    'BABY',
    'BOOKS',
    'OTHER',
  ];

  @override
  void dispose() {
    _name.dispose();
    _nameFocus.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final made = ref.read(authControllerProvider).tenantId != null;
    final noName = !made && _name.text.trim().length < 2;
    final noKind = !made && _category == null;
    setState(() {
      _nameProblem = noName ? context.tr('setup.noShopName') : null;
      _kindProblem = noKind ? context.tr('setup.noKind') : null;
    });
    if (noName) _nameFocus.requestFocus();
    if (noName || noKind) return;
    FocusScope.of(context).unfocus();
    final controller = ref.read(authControllerProvider.notifier);
    // A retry after the completion request failed must not create another shop.
    final created =
        made ||
        await controller.createShop(<String, dynamic>{
          'name': _name.text.trim(),
          'business_category': _category,
        });
    if (!created) return;
    if (await controller.completeOnboarding() && mounted) widget.onComplete();
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(authControllerProvider);
    return AuthPage(
      title: context.tr('setup.shop'),
      line: context.tr('setup.shopLine'),
      children: <Widget>[
        LabelledField(
          key: const Key('shop-name'),
          label: context.tr('setup.shopName'),
          controller: _name,
          focusNode: _nameFocus,
          hint: context.tr('setup.shopSame'),
          enabled: !state.isBusy,
          onChanged: (_) => setState(() => _nameProblem = null),
        ),
        if (_nameProblem != null) Missing(_nameProblem!),
        const SizedBox(height: EcomsbdSpacing.md),
        Text(context.tr('setup.sell'), style: EcomsbdType.label),
        const SizedBox(height: EcomsbdSpacing.xs),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: <Widget>[
            for (final category in _categories)
              ChoiceChip(
                key: Key('kind-$category'),
                label: Text(context.tr('setup.kind.$category')),
                selected: _category == category,
                onSelected: (_) => setState(() {
                  _category = category;
                  _kindProblem = null;
                }),
              ),
          ],
        ),
        if (_kindProblem != null) Missing(_kindProblem!),
        if (state.error != null) AuthProblem(error: state.error!),
        const SizedBox(height: EcomsbdSpacing.lg),
        FilledButton(
          key: const Key('shop-open'),
          onPressed: state.isBusy ? null : _submit,
          child: state.isBusy
              ? const EcomsLogoLoader(size: 26)
              : Text(context.tr('setup.openShop')),
        ),
        const SizedBox(height: EcomsbdSpacing.sm),
        Text(
          context.tr('setup.later'),
          style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
        ),
        if (widget.onCreator != null)
          Asked(
            question: context.tr('setup.toCreator'),
            answer: context.tr('setup.toCreatorGo'),
            onPressed: state.isBusy ? null : widget.onCreator,
          ),
        const LogOutLine(),
      ],
    );
  }
}
