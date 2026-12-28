import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../data/market/market.dart';
import '../../data/network/seller_home.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../hire/hire_page.dart';
import '../market_v2/shop_page_screen.dart';

/// The shop profile creators see (network-first P5 on the phone): about in
/// both languages, what the shop sells, city and links. The API checks every
/// field; its message is shown as it comes. Photos stay on the web for now.
class ShopProfileScreen extends ConsumerStatefulWidget {
  const ShopProfileScreen({super.key});

  /// The fields, in the order they show, with their labels.
  static const List<(String, String, int)> fields = <(String, String, int)>[
    ('about_en', 'np.sp.aboutEn', 1000),
    ('about_bn', 'np.sp.aboutBn', 1000),
    ('shop_category', 'np.sp.category', 60),
    ('city', 'np.sp.city', 80),
    ('facebook_page', 'np.sp.facebook', 200),
    ('website', 'np.sp.website', 200),
  ];

  @override
  ConsumerState<ShopProfileScreen> createState() => _ShopProfileScreenState();
}

class _ShopProfileScreenState extends ConsumerState<ShopProfileScreen> {
  final Map<String, TextEditingController> _controllers =
      <String, TextEditingController>{
        for (final (key, _, _) in ShopProfileScreen.fields)
          key: TextEditingController(),
      };
  bool _filled = false;
  bool _busy = false;

  @override
  void dispose() {
    for (final controller in _controllers.values) {
      controller.dispose();
    }
    super.dispose();
  }

  void _fill(Map<String, dynamic> settings) {
    if (_filled) return;
    _filled = true;
    for (final entry in _controllers.entries) {
      entry.value.text = settings[entry.key] as String? ?? '';
    }
  }

  Future<void> _save() async {
    setState(() => _busy = true);
    final messenger = ScaffoldMessenger.of(context);
    final saved = context.tr('np.sp.saved');
    try {
      await ref
          .read(sellerNetworkRepositoryProvider)
          .saveShopProfile(<String, dynamic>{
            for (final entry in _controllers.entries)
              entry.key: entry.value.text.trim().isEmpty
                  ? null
                  : entry.value.text.trim(),
          });
      ref.invalidate(shopProfileProvider);
      messenger.showSnackBar(SnackBar(content: Text(saved)));
    } on Object catch (error) {
      messenger.showSnackBar(SnackBar(content: Text(errorText(error))));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// The network's categories by name. The field was free text with the names
  /// as suggestions: a saved name is its category, other words stay as they are.
  Widget _categoryField(String label, List<MarketCategory> kinds) {
    final bangla = activeAppLocale == AppLocale.bn;
    final controller = _controllers['shop_category']!;
    var value = controller.text.trim();
    for (final kind in kinds) {
      if (value == kind.nameEn || value == kind.nameBn) value = kind.slug;
    }
    final known = kinds.any((kind) => kind.slug == value);
    return DropdownButtonFormField<String>(
      key: const ValueKey<String>('sp-shop_category'),
      initialValue: value.isEmpty ? null : value,
      isExpanded: true,
      decoration: InputDecoration(labelText: label),
      items: <DropdownMenuItem<String>>[
        if (value.isNotEmpty && !known)
          DropdownMenuItem<String>(value: value, child: Text(value)),
        for (final kind in kinds)
          DropdownMenuItem<String>(
            value: kind.slug,
            child: Text(kind.name(bangla: bangla)),
          ),
      ],
      onChanged: (picked) => controller.text = picked ?? '',
    );
  }

  @override
  Widget build(BuildContext context) {
    final profile = ref.watch(shopProfileProvider);
    final kinds =
        ref.watch(marketCategoriesProvider).valueOrNull ??
        const <MarketCategory>[];
    return HirePage(
      key: const ValueKey<String>('shop-profile'),
      title: context.tr('np.shopProfile'),
      description: context.tr('np.shopProfileSub'),
      children: profile.when(
        data: (settings) {
          _fill(settings);
          return <Widget>[
            OutlinedButton.icon(
              key: const ValueKey<String>('sp-preview'),
              onPressed: () => unawaited(
                Navigator.of(context).push(
                  MaterialPageRoute<void>(
                    builder: (_) => const ShopPageScreen(),
                  ),
                ),
              ),
              icon: const Icon(Icons.visibility_outlined),
              label: Text(context.tr('mv.sp.previewCta')),
            ),
            GlassCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: <Widget>[
                  for (final (key, label, max) in ShopProfileScreen.fields)
                    Padding(
                      padding: const EdgeInsets.only(bottom: EcomsbdSpacing.sm),
                      child: key == 'shop_category' && kinds.isNotEmpty
                          ? _categoryField(context.tr(label), kinds)
                          : TextField(
                              key: ValueKey<String>('sp-$key'),
                              controller: _controllers[key],
                              maxLength: max,
                              minLines: key.startsWith('about') ? 3 : 1,
                              maxLines: key.startsWith('about') ? 6 : 1,
                              keyboardType:
                                  key == 'website' || key == 'facebook_page'
                                  ? TextInputType.url
                                  : TextInputType.text,
                              decoration: InputDecoration(
                                labelText: context.tr(label),
                              ),
                            ),
                    ),
                  Text(context.tr('np.sp.photos'), style: EcomsbdType.caption),
                  const SizedBox(height: EcomsbdSpacing.sm),
                  FilledButton(
                    key: const ValueKey<String>('sp-save'),
                    onPressed: _busy ? null : () => unawaited(_save()),
                    child: Text(context.tr('np.sp.save')),
                  ),
                ],
              ),
            ),
          ];
        },
        loading: () => const <Widget>[Center(child: EcomsLogoLoader(size: 72))],
        error: (error, _) => <Widget>[GlassCard(child: Text(errorText(error)))],
      ),
    );
  }
}
