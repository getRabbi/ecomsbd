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

/// Creator onboarding (V5 WP-M1.1, ≤ 60 s on 360×800).
///
/// One step at a time, in the order the API names: handle → niches →
/// channel → districts → terms. Each answer is saved at once, so the phone
/// and the web resume where the creator stopped.
class CreatorOnboarding extends ConsumerStatefulWidget {
  const CreatorOnboarding({
    required this.profile,
    required this.onChanged,
    super.key,
  });

  final CreatorProfile profile;
  final VoidCallback onChanged;

  @override
  ConsumerState<CreatorOnboarding> createState() => _CreatorOnboardingState();
}

class _CreatorOnboardingState extends ConsumerState<CreatorOnboarding> {
  final TextEditingController _handle = TextEditingController();
  final TextEditingController _url = TextEditingController();
  final TextEditingController _followers = TextEditingController();
  late Set<String> _niches = widget.profile.niches.toSet();
  late Set<String> _districts = widget.profile.districts.toSet();
  String _platform = channelPlatforms.first;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _handle.text = widget.profile.handle ?? '';
  }

  @override
  void dispose() {
    _handle.dispose();
    _url.dispose();
    _followers.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final repo = ref.read(marketRepositoryProvider);
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      switch (widget.profile.nextStep) {
        case CreatorStep.handle:
          await repo.updateProfile(<String, dynamic>{
            'handle': _handle.text.trim(),
          });
        case CreatorStep.niches:
          await repo.updateProfile(<String, dynamic>{
            'niches': _niches.toList(),
          });
        case CreatorStep.channels:
          await repo.addChannel(
            platform: _platform,
            url: _url.text.trim(),
            followers: int.tryParse(_followers.text) ?? 0,
          );
        case CreatorStep.districts:
          await repo.updateProfile(<String, dynamic>{
            'audience_districts': _districts.toList(),
          });
        case CreatorStep.terms:
          await repo.acceptTerms(widget.profile.termsVersion);
        case CreatorStep.done:
          break;
      }
      widget.onChanged();
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.displayMessage);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  bool get _ready => switch (widget.profile.nextStep) {
    CreatorStep.handle => _handle.text.trim().length >= 3,
    CreatorStep.niches => _niches.length >= 3,
    CreatorStep.channels => _url.text.trim().isNotEmpty,
    CreatorStep.districts => _districts.isNotEmpty,
    CreatorStep.terms => true,
    CreatorStep.done => false,
  };

  @override
  Widget build(BuildContext context) {
    final step = widget.profile.nextStep;
    final bangla = activeAppLocale == AppLocale.bn;
    final Widget body = switch (step) {
      CreatorStep.handle => LabelledField(
        label: context.tr('mkt.onb.handle'),
        hint: context.tr('mkt.onb.handleHint'),
        controller: _handle,
        inputFormatters: <TextInputFormatter>[
          FilteringTextInputFormatter.allow(RegExp('[a-zA-Z0-9_.]')),
          LengthLimitingTextInputFormatter(24),
        ],
        onChanged: (_) => setState(() {}),
      ),
      CreatorStep.niches => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(context.tr('mkt.onb.niches'), style: EcomsbdType.body),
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
        ],
      ),
      CreatorStep.channels => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(context.tr('mkt.onb.channel'), style: EcomsbdType.body),
          const SizedBox(height: 8),
          DropdownButton<String>(
            value: _platform,
            isExpanded: true,
            items: <DropdownMenuItem<String>>[
              for (final platform in channelPlatforms)
                DropdownMenuItem<String>(
                  value: platform,
                  child: Text(platform.replaceAll('_', ' ').toLowerCase()),
                ),
            ],
            onChanged: (value) =>
                setState(() => _platform = value ?? _platform),
          ),
          const SizedBox(height: 8),
          LabelledField(
            label: context.tr('mkt.onb.url'),
            controller: _url,
            keyboardType: TextInputType.url,
            onChanged: (_) => setState(() {}),
          ),
          const SizedBox(height: 8),
          LabelledField(
            label: context.tr('mkt.onb.followers'),
            controller: _followers,
            keyboardType: TextInputType.number,
            inputFormatters: <TextInputFormatter>[
              FilteringTextInputFormatter.digitsOnly,
            ],
          ),
        ],
      ),
      CreatorStep.districts => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(context.tr('mkt.onb.districts'), style: EcomsbdType.body),
          const SizedBox(height: 8),
          ChipPicker(
            options: popularDistricts.map((d) => (d, d)),
            picked: _districts,
            onChanged: (value) => setState(() => _districts = value),
          ),
        ],
      ),
      CreatorStep.terms => Text(
        context.tr('mkt.onb.terms'),
        style: EcomsbdType.body,
      ),
      CreatorStep.done => const SizedBox.shrink(),
    };
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: <Widget>[
          Text(context.tr('mkt.onb.title'), style: EcomsbdType.sectionTitle),
          const SizedBox(height: 4),
          Text(
            context.tr('mkt.onb.step', <String, Object?>{'n': step.index + 1}),
            style: EcomsbdType.caption.copyWith(color: EcomsbdColors.muted),
          ),
          const SizedBox(height: EcomsbdSpacing.md),
          body,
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
              onPressed: _busy || !_ready ? null : () => unawaited(_save()),
              child: Text(
                context.tr(
                  step == CreatorStep.terms ? 'mkt.onb.accept' : 'mkt.onb.next',
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// Pick any number from a list of (value, label).
class ChipPicker extends StatelessWidget {
  const ChipPicker({
    required this.options,
    required this.picked,
    required this.onChanged,
    super.key,
  });

  final Iterable<(String, String)> options;
  final Set<String> picked;
  final ValueChanged<Set<String>> onChanged;

  @override
  Widget build(BuildContext context) => Wrap(
    spacing: 8,
    runSpacing: 8,
    children: <Widget>[
      for (final (value, label) in options)
        FilterChip(
          label: Text(label),
          selected: picked.contains(value),
          onSelected: (on) => onChanged(
            on
                ? <String>{...picked, value}
                : picked.difference(<String>{value}),
          ),
        ),
    ],
  );
}
