import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../data/market/market.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../shared/inputs.dart';
import 'creator_onboarding.dart';
import 'intro_part.dart';

/// Who the creator is to shops, at the top of the Studio's Profile tab: the
/// handle, the niches and the audience picked at the start can be changed here.
/// Hidden until the profile is complete (Home asks the questions then).
class CreatorProfileCard extends ConsumerStatefulWidget {
  const CreatorProfileCard({super.key});

  @override
  ConsumerState<CreatorProfileCard> createState() => _CreatorProfileCardState();
}

class _CreatorProfileCardState extends ConsumerState<CreatorProfileCard> {
  final TextEditingController _handle = TextEditingController();
  Set<String> _niches = <String>{};
  Set<String> _districts = <String>{};
  bool _editing = false;
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _handle.dispose();
    super.dispose();
  }

  void _edit(CreatorProfile profile) => setState(() {
    _handle.text = profile.handle ?? '';
    _niches = profile.niches.toSet();
    _districts = profile.districts.toSet();
    _error = null;
    _editing = true;
  });

  Future<void> _save(CreatorProfile profile) async {
    final changes = profileChanges(
      profile,
      handle: _handle.text,
      niches: _niches,
      districts: _districts,
    );
    if (changes.isEmpty) return setState(() => _editing = false);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref.read(marketRepositoryProvider).updateProfile(changes);
      ref.invalidate(creatorProfileProvider);
      if (mounted) setState(() => _editing = false);
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final profile = ref.watch(creatorProfileProvider).asData?.value;
    if (profile == null || profile.nextStep != CreatorStep.done) {
      return const SizedBox.shrink();
    }
    return GlassCard(
      key: const ValueKey<String>('creator-profile'),
      margin: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(profile.displayName, style: EcomsbdType.sectionTitle),
          if (_editing)
            ..._form(context, profile)
          else ...<Widget>[
            if (profile.handle != null)
              Text('@${profile.handle}', style: EcomsbdType.caption),
            const SizedBox(height: 8),
            OutlinedButton(
              key: const ValueKey<String>('profile-edit'),
              onPressed: () => _edit(profile),
              child: Text(context.tr('mkt.profile.edit')),
            ),
            IntroPart(profile),
          ],
        ],
      ),
    );
  }

  List<Widget> _form(BuildContext context, CreatorProfile profile) {
    final bangla = activeAppLocale == AppLocale.bn;
    return <Widget>[
      const SizedBox(height: EcomsbdSpacing.md),
      LabelledField(
        key: const ValueKey<String>('profile-handle'),
        label: context.tr('mkt.onb.handle'),
        controller: _handle,
        inputFormatters: <TextInputFormatter>[
          FilteringTextInputFormatter.allow(RegExp('[a-zA-Z0-9_.]')),
          LengthLimitingTextInputFormatter(24),
        ],
      ),
      const SizedBox(height: 4),
      Text(context.tr('mkt.profile.handleHint'), style: EcomsbdType.caption),
      const SizedBox(height: EcomsbdSpacing.md),
      Text(context.tr('mkt.profile.niches'), style: EcomsbdType.bodyStrong),
      const SizedBox(height: 8),
      ref
          .watch(creatorNichesProvider)
          .when(
            data: (niches) => ChipPicker(
              options: niches.map(
                (n) => (n.slug, bangla ? n.nameBn : n.nameEn),
              ),
              picked: _niches,
              onChanged: (value) => setState(() => _niches = value),
            ),
            loading: () => const Center(child: EcomsLogoLoader(size: 48)),
            error: (_, _) => Text(context.tr('mkt.loadFailed')),
          ),
      const SizedBox(height: EcomsbdSpacing.md),
      Text(context.tr('mkt.onb.districts'), style: EcomsbdType.bodyStrong),
      const SizedBox(height: 8),
      ChipPicker(
        // The web lists all 64: one picked there shows here too.
        options: <String>{
          ...popularDistricts,
          ...profile.districts,
        }.map((d) => (d, d)),
        picked: _districts,
        onChanged: (value) => setState(() => _districts = value),
      ),
      if (_error != null) ...<Widget>[
        const SizedBox(height: 8),
        Text(
          _error!,
          style: EcomsbdType.caption.copyWith(color: EcomsbdColors.red),
        ),
      ],
      const SizedBox(height: EcomsbdSpacing.md),
      FilledButton(
        key: const ValueKey<String>('profile-save'),
        onPressed: _busy ? null : () => unawaited(_save(profile)),
        child: Text(context.tr('common.save')),
      ),
    ];
  }
}
