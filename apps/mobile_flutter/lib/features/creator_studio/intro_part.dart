import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api/api_error.dart';
import '../../core/video.dart';
import '../../data/market/market.dart';
import '../../design/tokens.dart';
import '../market_deals/deal_video.dart';
import '../market_v2/mv_ui.dart';

/// The creator's own intro video, in their profile card: what to say, the file, and what
/// became of it. While the switch is off there is nothing to add; one that is there can
/// still be removed.
class IntroPart extends ConsumerStatefulWidget {
  const IntroPart(this.profile, {super.key});

  final CreatorProfile profile;

  @override
  ConsumerState<IntroPart> createState() => _IntroPartState();
}

class _IntroPartState extends ConsumerState<IntroPart> {
  bool _busy = false;

  /// How much of the file went; `null` while it is only being checked.
  int? _sent;
  bool _asking = false;
  VideoProblem? _problem;
  String? _error;
  CancelToken? _cancel;

  @override
  void dispose() {
    _cancel?.cancel();
    super.dispose();
  }

  void _show(VoidCallback change) {
    if (mounted) setState(change);
  }

  Future<void> _run(
    Future<void> Function(MarketRepository repository) work,
  ) async {
    final repository = ref.read(marketRepositoryProvider);
    setState(() {
      _busy = true;
      _sent = null;
      _problem = null;
      _error = null;
    });
    try {
      await work(repository);
      if (mounted) ref.invalidate(creatorProfileProvider);
    } on ApiError catch (error) {
      _show(() => _error = error.displayMessage);
    } on DioException catch (error) {
      if (!CancelToken.isCancel(error)) {
        _show(() => _problem = VideoProblem.upload);
      }
    } on Object {
      // The phone could not read the file.
      _show(() => _problem = VideoProblem.upload);
    } finally {
      _show(() {
        _busy = false;
        _asking = false;
        _cancel = null;
      });
    }
  }

  Future<void> _pick() => _run((repository) async {
    final picker = ref.read(videoPickerProvider);
    final storage = ref.read(storageDioProvider);
    final path = await picker.pick();
    if (path == null || !mounted) return;
    final cancel = CancelToken();
    setState(() => _cancel = cancel);
    try {
      final video = await PhoneVideo.open(path);
      final problem = video == null ? VideoProblem.type : video.problem;
      if (video == null || problem != null) {
        return _show(() => _problem = problem);
      }
      await repository.sendIntro(
        video,
        storage: storage,
        cancel: cancel,
        onSent: (percent) => _show(() => _sent = percent),
      );
    } finally {
      await picker.forget();
    }
  });

  Future<void> _remove() => _run((repository) async {
    await repository.removeIntro();
    if (mounted) mvToast(context, context.mv('mv.intro.removed'));
  });

  @override
  Widget build(BuildContext context) {
    final CreatorProfile(:intro, :introEnabled) = widget.profile;
    final shown = intro?.url != null;
    if (!introEnabled && !shown) return const SizedBox.shrink();
    final limits = <String, Object?>{
      'seconds': maxIntroSeconds,
      'mb': maxIntroBytes ~/ 1000000,
    };
    final sent = _sent;
    final sending = sent != null && sent < 100;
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
            VideoPoster(
              key: const ValueKey<String>('intro-video'),
              poster: widget.profile.avatarUrl,
              title: context.mv('mv.intro.title'),
              load: () async =>
                  (await ref.read(marketRepositoryProvider).profile())
                      .intro
                      ?.url,
            )
          else ...<Widget>[
            Text(context.mv('mv.intro.tips'), style: EcomsbdType.bodyStrong),
            for (var tip = 1; tip <= 4; tip += 1)
              Text('• ${context.mv('mv.intro.tip$tip')}'),
          ],
          if (introEnabled)
            Text(context.mv('mv.intro.warn'), style: EcomsbdType.bodyStrong),
          if (_asking) ...<Widget>[
            Text(
              context.mv('mv.intro.removeAsk'),
              style: EcomsbdType.bodyStrong,
            ),
            MvButton(
              context.mv('mv.intro.removeYes'),
              key: const ValueKey<String>('intro-remove-yes'),
              onPressed: _busy ? null : () => unawaited(_remove()),
            ),
            MvLink(
              context.mv('mv.cancel'),
              onPressed: _busy ? null : () => setState(() => _asking = false),
            ),
          ] else if (_busy) ...<Widget>[
            Semantics(
              liveRegion: true,
              child: Text(
                sending
                    ? context.mv('mv.intro.sending', <String, Object?>{
                        'n': sent,
                      })
                    : context.mv('mv.intro.checking'),
              ),
            ),
            LinearProgressIndicator(value: sending ? sent / 100 : null),
            // Once all of it went there is nothing left to stop.
            if (_cancel != null && (sent ?? 0) < 100)
              MvLink(
                context.mv('mv.cancel'),
                key: const ValueKey<String>('intro-cancel'),
                onPressed: () => _cancel?.cancel(),
              ),
          ] else ...<Widget>[
            if (introEnabled)
              MvButton(
                context.mv(shown ? 'mv.intro.replace' : 'mv.intro.pick'),
                key: const ValueKey<String>('intro-pick'),
                look: MvLook.main,
                onPressed: () => unawaited(_pick()),
              ),
            if (shown)
              MvLink(
                context.mv('mv.intro.remove'),
                key: const ValueKey<String>('intro-remove'),
                onPressed: () => setState(() => _asking = true),
              ),
          ],
          if (_problem case final VideoProblem problem)
            MvNote(
              context.mv('mv.intro.err.${problem.name}', limits),
              key: const ValueKey<String>('intro-problem'),
              bad: true,
            ),
          if (_error case final String error) MvNote(error, bad: true),
          if (introEnabled)
            Text(
              context.mv('mv.intro.limits', limits),
              style: EcomsbdType.caption,
            ),
        ],
      ),
    );
  }
}
