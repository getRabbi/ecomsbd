import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../data/market/market.dart';
import '../../design/tokens.dart';
import '../market_v2/mv_ui.dart';
import '../market_v2/profile_parts.dart';

/// The creator's own intro video, in their profile card: what to say, the link to it on
/// YouTube, and what became of it. While the switch is off there is nothing to add; one
/// that is there can still be removed.
class IntroPart extends ConsumerStatefulWidget {
  const IntroPart(this.profile, {super.key});

  final CreatorProfile profile;

  @override
  ConsumerState<IntroPart> createState() => _IntroPartState();
}

class _IntroPartState extends ConsumerState<IntroPart> {
  /// What was typed stays after an error.
  final TextEditingController _link = TextEditingController();
  bool _busy = false;
  bool _changing = false;
  bool _asking = false;
  String? _error;

  @override
  void dispose() {
    _link.dispose();
    super.dispose();
  }

  Future<void> _run(
    Future<void> Function(MarketRepository repository) work, {
    String? done,
  }) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await work(ref.read(marketRepositoryProvider));
      if (!mounted) return;
      if (done != null) mvToast(context, done);
      _link.clear();
      _changing = false;
      ref.invalidate(creatorProfileProvider);
    } on ApiError catch (error) {
      // Why a link cannot be shown and what to do: the API says it, in both languages.
      _error = error.displayMessage;
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
          _asking = false;
        });
      }
    }
  }

  void _save() {
    final link = _link.text.trim();
    if (_busy || link.isEmpty) return;
    unawaited(_run((repository) => repository.saveIntro(link)));
  }

  void _remove() => unawaited(
    _run(
      (repository) => repository.removeIntro(),
      done: context.mv('mv.intro.removed'),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final CreatorProfile(:intro, :introEnabled) = widget.profile;
    final youtubeId = intro?.youtubeId;
    final shown = youtubeId != null;
    if (!introEnabled && !shown) return const SizedBox.shrink();
    final adding = introEnabled && (!shown || _changing);
    return Padding(
      key: const ValueKey<String>('intro-part'),
      padding: const EdgeInsets.only(top: EcomsbdSpacing.md),
      child: MvColumn(
        gap: 10,
        children: <Widget>[
          Text(context.mv('mv.intro.title'), style: EcomsbdType.bodyStrong),
          Text(context.mv('mv.intro.hint'), style: EcomsbdType.caption),
          if (intro != null)
            MvNote(
              context.mv(
                introEnabled ? 'mv.intro.${intro.state}' : 'mv.intro.off',
              ),
              key: const ValueKey<String>('intro-state'),
            ),
          if (shown)
            IntroPoster(youtubeId: youtubeId, photo: widget.profile.avatarUrl)
          else ...<Widget>[
            Text(context.mv('mv.intro.tips'), style: EcomsbdType.bodyStrong),
            for (var tip = 1; tip <= 4; tip += 1)
              Text('• ${context.mv('mv.intro.tip$tip')}'),
          ],
          if (introEnabled)
            Text(context.mv('mv.intro.warn'), style: EcomsbdType.bodyStrong),
          if (adding) ...<Widget>[
            for (var step = 1; step <= 3; step += 1)
              Text('$step. ${context.mv('mv.intro.step$step')}'),
            TextField(
              key: const ValueKey<String>('intro-url'),
              controller: _link,
              enabled: !_busy,
              autofocus: shown,
              autocorrect: false,
              enableSuggestions: false,
              keyboardType: TextInputType.url,
              textInputAction: TextInputAction.done,
              onSubmitted: (_) => _save(),
              decoration: InputDecoration(
                labelText: context.mv('mv.intro.link'),
                hintText: 'https://youtu.be/…',
              ),
            ),
          ],
          // Under the field it is about.
          if (_error case final String error)
            MvNote(
              error,
              key: const ValueKey<String>('intro-problem'),
              bad: true,
            ),
          if (_busy)
            Semantics(
              liveRegion: true,
              child: Text(context.mv('mv.intro.checking')),
            )
          else if (adding) ...<Widget>[
            MvButton.main(
              context.mv('mv.intro.save'),
              key: const ValueKey<String>('intro-save'),
              onPressed: _save,
            ),
            if (shown)
              MvLink(
                context.mv('mv.cancel'),
                onPressed: () => setState(() {
                  _changing = false;
                  _error = null;
                }),
              ),
          ] else if (_asking) ...<Widget>[
            Text(
              context.mv('mv.intro.removeAsk'),
              style: EcomsbdType.bodyStrong,
            ),
            MvButton(
              context.mv('mv.intro.removeYes'),
              key: const ValueKey<String>('intro-remove-yes'),
              onPressed: _remove,
            ),
            MvLink(
              context.mv('mv.cancel'),
              onPressed: () => setState(() => _asking = false),
            ),
          ] else ...<Widget>[
            if (introEnabled)
              MvButton.main(
                context.mv('mv.intro.change'),
                key: const ValueKey<String>('intro-change'),
                onPressed: () => setState(() => _changing = true),
              ),
            MvLink(
              context.mv('mv.intro.remove'),
              key: const ValueKey<String>('intro-remove'),
              onPressed: () => setState(() => _asking = true),
            ),
          ],
        ],
      ),
    );
  }
}
