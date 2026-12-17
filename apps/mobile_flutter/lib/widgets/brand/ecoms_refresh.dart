import 'package:flutter/material.dart';

import 'ecoms_logo_loader.dart';

/// Pull to refresh with the hopping logo in place of the spinning circle.
///
/// The gesture, its distances and its semantics are Flutter's own
/// [RefreshIndicator]; only the picture is ours.
class EcomsRefresh extends StatefulWidget {
  const EcomsRefresh({
    required this.onRefresh,
    required this.child,
    super.key,
    this.edgeOffset = 0,
  });

  final RefreshCallback onRefresh;

  /// Where the logo hangs from: below a floating top bar.
  final double edgeOffset;

  final Widget child;

  @override
  State<EcomsRefresh> createState() => _EcomsRefreshState();
}

class _EcomsRefreshState extends State<EcomsRefresh> {
  bool _shown = false;

  void _onStatus(RefreshIndicatorStatus? status) {
    final shown = switch (status) {
      RefreshIndicatorStatus.armed ||
      RefreshIndicatorStatus.snap ||
      RefreshIndicatorStatus.refresh => true,
      _ => false,
    };
    if (shown != _shown && mounted) {
      setState(() => _shown = shown);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Stack(
      fit: StackFit.passthrough,
      children: <Widget>[
        RefreshIndicator.noSpinner(
          onRefresh: widget.onRefresh,
          onStatusChange: _onStatus,
          child: widget.child,
        ),
        if (_shown)
          Positioned(
            top: widget.edgeOffset + 12,
            left: 0,
            right: 0,
            child: const IgnorePointer(child: Center(child: _RefreshBadge())),
          ),
      ],
    );
  }
}

class _RefreshBadge extends StatelessWidget {
  const _RefreshBadge();

  @override
  Widget build(BuildContext context) {
    return const DecoratedBox(
      decoration: BoxDecoration(
        color: Colors.white,
        shape: BoxShape.circle,
        boxShadow: <BoxShadow>[
          BoxShadow(
            color: Color(0x2411161D),
            blurRadius: 18,
            offset: Offset(0, 6),
          ),
        ],
      ),
      child: Padding(
        padding: EdgeInsets.all(8),
        child: EcomsLogoLoader(size: 40),
      ),
    );
  }
}
