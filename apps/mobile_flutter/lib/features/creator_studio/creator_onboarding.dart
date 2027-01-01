import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../app/providers.dart';
import '../../core/api/api_error.dart';
import '../../data/market/creator_setup.dart';
import '../../data/market/districts.dart';
import '../../data/market/market.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';
import '../auth/login_parts.dart';
import '../shared/inputs.dart';

/// Platform names stay in English letters in both languages (D12).
const Map<String, String> _channelNames = <String, String>{
  'FACEBOOK_PAGE': 'Facebook Page',
  'FACEBOOK_PROFILE': 'Facebook',
  'INSTAGRAM': 'Instagram',
  'TIKTOK': 'TikTok',
  'YOUTUBE': 'YouTube',
  'WHATSAPP_CHANNEL': 'WhatsApp Channel',
};

/// The screen for the API's next step: name, topics, channel, viewers (D26).
int _screenFor(CreatorStep step) => switch (step) {
  CreatorStep.handle => 0,
  CreatorStep.niches => 1,
  CreatorStep.channels => 2,
  CreatorStep.districts || CreatorStep.terms || CreatorStep.done => 3,
};

/// A creator's four first steps (D26, ≤ 60 s on 360×800).
///
/// Each answer is saved at once, so the phone and the web resume where the
/// creator stopped. Without a [profile] there is no creator workspace yet: the
/// first step makes it.
class CreatorOnboarding extends ConsumerStatefulWidget {
  const CreatorOnboarding({
    required this.onChanged,
    this.profile,
    this.onSeller,
    super.key,
  });

  final CreatorProfile? profile;

  /// An answer was saved: read the profile again.
  final VoidCallback onChanged;

  /// "Here to sell? Set up a shop", while the role can still change.
  final VoidCallback? onSeller;

  @override
  ConsumerState<CreatorOnboarding> createState() => _CreatorOnboardingState();
}

class _CreatorOnboardingState extends ConsumerState<CreatorOnboarding> {
  CreatorProfile? get _profile => widget.profile;
  late int _at = _screenFor(_profile?.nextStep ?? CreatorStep.handle);

  late final _name = TextEditingController(
    text:
        _profile?.displayName ??
        ref.read(authControllerProvider).profile?.displayName ??
        '',
  );
  late final _handle = TextEditingController(
    text: _profile?.handle ?? handleFrom(_name.text),
  );
  late bool _handleTyped = _profile?.handle != null;

  /// The creator who invited this person; a handle that does not resolve is
  /// ignored by the API (WP-M6.3).
  final _invitedBy = TextEditingController();
  final _nameFocus = FocusNode();
  final _handleFocus = FocusNode();
  final _urlFocus = FocusNode();

  /// What the API said about the name in the box: `free`, `taken`, `reserved`,
  /// `format`; `checking` and `unknown` are ours.
  String? _state;
  Timer? _pause;

  late Set<String> _niches = _profile?.niches.toSet() ?? <String>{};
  String _platform = channelPlatforms.first;
  final _url = TextEditingController();
  final _followers = TextEditingController();
  late Set<String> _districts = _profile?.districts.toSet() ?? <String>{};
  late bool _more = _districts.any((d) => !mainDistricts.contains(d));
  bool _agree = false;

  /// The workspace made here; trying again must not make a second one.
  String? _made;
  bool _busy = false;

  /// What is missing, as the key of its sentence.
  String? _missing;
  String? _error;

  @override
  void initState() {
    super.initState();
    if (_at == 0) _check();
  }

  @override
  void dispose() {
    _pause?.cancel();
    for (final box in [_name, _handle, _invitedBy, _url, _followers]) {
      box.dispose();
    }
    for (final focus in [_nameFocus, _handleFocus, _urlFocus]) {
      focus.dispose();
    }
    super.dispose();
  }

  /// Asks whether the name is free, 400 ms after the last letter.
  void _check() {
    _pause?.cancel();
    final asked = _handle.text;
    if (asked.isEmpty || _profile?.handle != null) {
      _state = null;
      return;
    }
    if (!handleShaped(asked)) {
      _state = 'format';
      return;
    }
    _state = 'checking';
    _pause = Timer(const Duration(milliseconds: 400), () async {
      final said = await ref.read(marketRepositoryProvider).handleState(asked);
      if (mounted && _handle.text == asked) setState(() => _state = said);
    });
  }

  void _changed(VoidCallback change) => setState(() {
    change();
    _missing = null;
    _error = null;
  });

  String? _wrong() => switch (_at) {
    0 =>
      _name.text.trim().length < 2
          ? 'setup.noName'
          : _handle.text.isEmpty ||
                const {'format', 'taken', 'reserved'}.contains(_state)
          ? 'setup.noHandle'
          : null,
    1 => _niches.length < topicsMin ? 'setup.noTopics' : null,
    2 => _url.text.trim().isEmpty ? 'setup.noLink' : null,
    _ =>
      _districts.isEmpty
          ? 'setup.noViewers'
          : !_agree
          ? 'setup.noAgree'
          : null,
  };

  Future<void> _saveWho() async {
    final repo = ref.read(marketRepositoryProvider);
    final auth = ref.read(authRepositoryProvider);
    final made = _profile == null
        ? _made ??= await repo.createCreatorWorkspace(
            _name.text.trim(),
            referrerHandle: _invitedBy.text,
          )
        : null;
    if (made != null) await auth.selectTenant(made);
    final changes = <String, dynamic>{
      if (_name.text.trim() != _profile?.displayName)
        'display_name': _name.text.trim(),
      if (_profile?.handle == null) 'handle': _handle.text,
    };
    if (changes.isNotEmpty) await repo.updateProfile(changes);
    if (made != null) {
      await ref.read(authControllerProvider.notifier).selectShop(made);
    }
  }

  Future<void> _next() async {
    final repo = ref.read(marketRepositoryProvider);
    final missing = _wrong();
    setState(() {
      _missing = missing;
      _error = null;
    });
    if (missing != null) {
      switch (missing) {
        case 'setup.noName':
          _nameFocus.requestFocus();
        case 'setup.noHandle':
          _handleFocus.requestFocus();
        case 'setup.noLink':
          _urlFocus.requestFocus();
      }
      return;
    }
    setState(() => _busy = true);
    try {
      switch (_at) {
        case 0:
          await _saveWho();
        case 1:
          await repo.updateProfile(<String, dynamic>{
            'niches': _niches.toList(),
          });
        case 2:
          await repo.addChannel(
            platform: _platform,
            url: _url.text.trim(),
            followers: followerCount(_followers.text),
          );
        default:
          await repo.updateProfile(<String, dynamic>{
            'audience_districts': _districts.toList(),
          });
          await repo.acceptTerms(_profile!.termsVersion);
      }
      if (!mounted) return;
      if (_at < 3) setState(() => _at++);
      widget.onChanged();
    } on ApiError catch (error) {
      if (!mounted) return;
      final reason = error.details?['field'] == 'handle'
          ? '${error.details?['reason']}'
          : '';
      setState(() {
        if (const {'taken', 'reserved', 'format'}.contains(reason)) {
          _state = reason;
          _missing = 'setup.noHandle';
        } else {
          _error = error.displayMessage;
        }
      });
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final title = <String>[
      'setup.who',
      'setup.topics',
      'setup.channel',
      'setup.viewers',
    ][_at];
    final muted = EcomsbdType.caption.copyWith(color: EcomsbdColors.muted);
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          StepBars(at: _at, of: 4),
          const SizedBox(height: 6),
          Text(context.tr('setup.at', {'n': inWords(_at + 1)}), style: muted),
          const SizedBox(height: EcomsbdSpacing.sm),
          Semantics(
            header: true,
            child: Text(context.tr(title), style: EcomsbdType.sectionTitle),
          ),
          const SizedBox(height: 4),
          Text(
            context.tr('${title}Line', {'n': inWords(_niches.length)}),
            style: EcomsbdType.body.copyWith(color: EcomsbdColors.muted),
          ),
          const SizedBox(height: EcomsbdSpacing.md),
          ...switch (_at) {
            0 => _who(context),
            1 => _topics(context),
            2 => _channel(context),
            _ => _viewers(context),
          },
          // The name's own line says what is wrong with it.
          if (_missing case final missing? when missing != 'setup.noHandle')
            Missing(context.tr(missing)),
          if (_error case final error?) Missing(error),
          const SizedBox(height: EcomsbdSpacing.md),
          Row(
            children: <Widget>[
              if (_at > 0 && _profile != null) ...<Widget>[
                OutlinedButton(
                  key: const Key('setup-back'),
                  onPressed: _busy ? null : () => _changed(() => _at--),
                  child: Text(context.tr('setup.back')),
                ),
                const SizedBox(width: EcomsbdSpacing.xs),
              ],
              Expanded(
                child: FilledButton(
                  key: const Key('setup-next'),
                  onPressed: _busy ? null : () => unawaited(_next()),
                  child: _busy
                      ? const EcomsLogoLoader(size: 26)
                      : Text(
                          context.tr(_at == 3 ? 'setup.finish' : 'setup.next'),
                        ),
                ),
              ),
            ],
          ),
          if (widget.onSeller != null && _at == 0)
            Asked(
              question: context.tr('setup.toSeller'),
              answer: context.tr('setup.toSellerGo'),
              onPressed: _busy ? null : widget.onSeller,
            ),
        ],
      ),
    );
  }

  List<Widget> _who(BuildContext context) {
    final state = _state ?? (_missing == 'setup.noHandle' ? 'format' : null);
    return <Widget>[
      LabelledField(
        label: context.tr('setup.name'),
        controller: _name,
        focusNode: _nameFocus,
        onChanged: (value) => _changed(() {
          if (_handleTyped) return;
          _handle.text = handleFrom(value);
          _check();
        }),
      ),
      const SizedBox(height: EcomsbdSpacing.sm),
      LabelledField(
        label: context.tr('setup.handle'),
        controller: _handle,
        focusNode: _handleFocus,
        enabled: _profile?.handle == null,
        prefix: 'ecomsbd.com/@',
        inputFormatters: <TextInputFormatter>[
          TextInputFormatter.withFunction((_, next) {
            final name = asHandle(next.text);
            return name == next.text
                ? next
                : TextEditingValue(
                    text: name,
                    selection: TextSelection.collapsed(offset: name.length),
                  );
          }),
        ],
        onChanged: (value) => _changed(() {
          _handleTyped = value.isNotEmpty;
          _check();
        }),
      ),
      if (state != null)
        Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Semantics(
            liveRegion: true,
            child: Text(
              context.tr('setup.handle.$state'),
              key: const Key('handle-state'),
              style: EcomsbdType.caption.copyWith(
                color: switch (state) {
                  'free' => EcomsbdColors.green,
                  'taken' || 'reserved' => EcomsbdColors.red,
                  'format' when _missing != null => EcomsbdColors.red,
                  _ => EcomsbdColors.muted,
                },
              ),
            ),
          ),
        ),
      if (_profile == null) ...<Widget>[
        const SizedBox(height: EcomsbdSpacing.sm),
        LabelledField(
          label: context.tr('growth.ref.invitedBy'),
          controller: _invitedBy,
        ),
      ],
    ];
  }

  List<Widget> _topics(BuildContext context) => <Widget>[
    ref
        .watch(creatorNichesProvider)
        .when(
          data: (niches) => ChipPicker(
            options: niches.map(
              (n) => (
                n.slug,
                activeAppLocale == AppLocale.bn ? n.nameBn : n.nameEn,
              ),
            ),
            picked: _niches,
            onChanged: (value) => _changed(() {
              if (value.length <= topicsMax) _niches = value;
            }),
          ),
          loading: () => const Center(child: EcomsLogoLoader(size: 48)),
          error: (_, _) => TextButton(
            onPressed: () => ref.invalidate(creatorNichesProvider),
            child: Text(context.tr('common.retry')),
          ),
        ),
  ];

  List<Widget> _channel(BuildContext context) => <Widget>[
    ChipPicker(
      options: channelPlatforms.map((p) => (p, _channelNames[p] ?? p)),
      picked: <String>{_platform},
      onChanged: (value) => _changed(
        () => _platform = value.firstWhere(
          (p) => p != _platform,
          orElse: () => _platform,
        ),
      ),
    ),
    const SizedBox(height: EcomsbdSpacing.sm),
    LabelledField(
      label: context.tr('setup.link'),
      controller: _url,
      focusNode: _urlFocus,
      keyboardType: TextInputType.url,
      onChanged: (_) => _changed(() {}),
    ),
    const SizedBox(height: EcomsbdSpacing.sm),
    LabelledField(
      label: context.tr('setup.followers'),
      controller: _followers,
      keyboardType: TextInputType.number,
    ),
  ];

  List<Widget> _viewers(BuildContext context) {
    final everywhere = _districts.length == districtBn.length;
    final bangla = activeAppLocale == AppLocale.bn;
    return <Widget>[
      ChipPicker(
        options: <(String, String)>[
          ('', context.tr('setup.all')),
          for (final name in <String>[
            ...mainDistricts,
            if (_more)
              ...districtBn.keys.where((d) => !mainDistricts.contains(d)),
          ])
            (name, bangla ? districtBn[name]! : name),
        ],
        picked: everywhere ? const <String>{''} : _districts,
        onChanged: (value) => _changed(() {
          if (everywhere) {
            _districts = value.difference(const <String>{''});
          } else {
            _districts = value.contains('') ? districtBn.keys.toSet() : value;
          }
        }),
      ),
      if (!_more)
        Align(
          alignment: AlignmentDirectional.centerStart,
          child: TextButton(
            key: const Key('setup-more'),
            onPressed: () => setState(() => _more = true),
            child: Text(context.tr('setup.more')),
          ),
        ),
      TickLine(
        key: const Key('setup-agree'),
        value: _agree,
        text: context.tr('setup.agree'),
        onChanged: (on) => _changed(() => _agree = on),
      ),
      Align(
        alignment: AlignmentDirectional.centerStart,
        child: TextButton(
          onPressed: () => unawaited(openSitePage('/terms')),
          child: Text(context.tr('setup.rules')),
        ),
      ),
    ];
  }
}

/// How far somebody is: green behind, orange here, grey ahead.
class StepBars extends StatelessWidget {
  const StepBars({required this.at, required this.of, super.key});

  final int at;
  final int of;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: Row(
      spacing: 6,
      children: <Widget>[
        for (var i = 0; i < of; i++)
          Expanded(
            child: Container(
              height: 5,
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(3),
                color: i < at
                    ? EcomsbdColors.green
                    : i == at
                    ? EcomsbdColors.orange
                    : EcomsbdColors.line,
              ),
            ),
          ),
      ],
    ),
  );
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
