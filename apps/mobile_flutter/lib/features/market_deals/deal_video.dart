import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:video_player/video_player.dart';

import '../../data/market/deals.dart';
import '../../design/components/surfaces.dart';
import '../../design/tokens.dart';
import '../../l10n/app_locale.dart';
import '../../l10n/app_strings.dart';
import '../../widgets/brand/ecoms_logo_loader.dart';

/// A deal's video on its page: the first photo with a play mark.
class DealVideoCard extends ConsumerWidget {
  const DealVideoCard({required this.deal, super.key});

  final FeedDeal deal;

  @override
  Widget build(BuildContext context, WidgetRef ref) => Padding(
    padding: const EdgeInsets.only(bottom: EcomsbdSpacing.md),
    child: GlassCard(
      child: VideoPoster(
        key: const ValueKey<String>('deal-video'),
        poster: deal.posterUrl,
        title: deal.title(bangla: activeAppLocale == AppLocale.bn),
        load: () => ref.read(dealsRepositoryProvider).videoUrl(deal.slug),
      ),
    ),
  );
}

/// A picture with a play mark; a tap opens the video. Nothing of the video loads before.
/// With [onTap] the tap does that instead: an intro video opens in YouTube.
class VideoPoster extends StatelessWidget {
  const VideoPoster({
    required this.poster,
    required this.title,
    this.load,
    this.onTap,
    super.key,
  }) : assert((load == null) != (onTap == null), 'one way to play it');

  final String? poster;
  final String title;

  /// Asked at the tap: a link to a video works for an hour. `null`: it is gone.
  final Future<String?> Function()? load;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final poster = this.poster;
    return Semantics(
      button: true,
      label: context.tr('deal.video.play'),
      child: InkWell(
        onTap:
            onTap ??
            () => unawaited(
              Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => VideoScreen(title: title, load: load!),
                ),
              ),
            ),
        child: AspectRatio(
          aspectRatio: 16 / 9,
          child: Stack(
            alignment: Alignment.center,
            fit: StackFit.expand,
            children: <Widget>[
              if (poster != null)
                Image.network(
                  poster,
                  fit: BoxFit.cover,
                  errorBuilder: (_, _, _) => const SizedBox.shrink(),
                ),
              const Center(
                child: CircleAvatar(
                  radius: 28,
                  backgroundColor: Colors.black54,
                  child: Icon(
                    Icons.play_arrow_rounded,
                    color: Colors.white,
                    size: 36,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// The video, alone on the screen: tap to pause and go on.
class VideoScreen extends StatefulWidget {
  const VideoScreen({required this.title, required this.load, super.key});

  final String title;
  final Future<String?> Function() load;

  @override
  State<VideoScreen> createState() => _VideoScreenState();
}

class _VideoScreenState extends State<VideoScreen> {
  VideoPlayerController? _player;
  bool _failed = false;

  @override
  void initState() {
    super.initState();
    unawaited(_open());
  }

  @override
  void dispose() {
    unawaited(_player?.dispose());
    super.dispose();
  }

  Future<void> _open() async {
    setState(() => _failed = false);
    VideoPlayerController? player;
    try {
      final url = await widget.load();
      if (!mounted) return;
      if (url == null) throw StateError('there is no video any more');
      player = VideoPlayerController.networkUrl(Uri.parse(url));
      await player.initialize();
      if (!mounted) {
        await player.dispose();
        return;
      }
      setState(() => _player = player);
      await player.play();
    } on Object {
      // Whatever the player or the network says, the person needs one answer.
      if (mounted) setState(() => _failed = true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final player = _player;
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        backgroundColor: Colors.black,
        foregroundColor: Colors.white,
        title: Text(widget.title, overflow: TextOverflow.ellipsis),
      ),
      body: SafeArea(
        child: Center(
          child: _failed
              ? Column(
                  mainAxisSize: MainAxisSize.min,
                  children: <Widget>[
                    Text(
                      context.tr('deal.video.failed'),
                      textAlign: TextAlign.center,
                      style: EcomsbdType.body.copyWith(color: Colors.white),
                    ),
                    const SizedBox(height: EcomsbdSpacing.sm),
                    FilledButton(
                      onPressed: () => unawaited(_open()),
                      child: Text(context.tr('common.retry')),
                    ),
                  ],
                )
              : player == null
              ? const EcomsLogoLoader(size: 72)
              : ValueListenableBuilder<VideoPlayerValue>(
                  valueListenable: player,
                  builder: (context, value, child) => GestureDetector(
                    onTap: () => unawaited(
                      value.isPlaying ? player.pause() : player.play(),
                    ),
                    child: Stack(
                      alignment: Alignment.center,
                      children: <Widget>[
                        AspectRatio(
                          aspectRatio: value.aspectRatio,
                          child: child,
                        ),
                        if (!value.isPlaying)
                          const Icon(
                            Icons.play_circle_fill_rounded,
                            color: Colors.white70,
                            size: 72,
                          ),
                        Positioned(
                          left: 0,
                          right: 0,
                          bottom: 0,
                          child: VideoProgressIndicator(
                            player,
                            allowScrubbing: true,
                          ),
                        ),
                      ],
                    ),
                  ),
                  child: VideoPlayer(player),
                ),
        ),
      ),
    );
  }
}
