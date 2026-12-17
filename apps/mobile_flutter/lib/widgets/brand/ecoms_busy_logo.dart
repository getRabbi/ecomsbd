import 'package:flutter/material.dart';

import '../../design/tokens.dart';
import '../../l10n/app_strings.dart';
import 'ecoms_logo_loader.dart';

/// The running logo in the middle of the screen while something the seller
/// asked for (a save, a sync) is on its way.
///
/// Takes no room where it is placed, so a list does not jump when the work
/// starts, and lets touches through. It eases in late, so a quick answer never
/// shows it. The website shows the same card.
class EcomsBusyLogo extends StatefulWidget {
  const EcomsBusyLogo({super.key});

  @override
  State<EcomsBusyLogo> createState() => _EcomsBusyLogoState();
}

class _EcomsBusyLogoState extends State<EcomsBusyLogo> {
  final OverlayPortalController _portal = OverlayPortalController();

  @override
  void initState() {
    super.initState();
    _portal.show();
  }

  @override
  Widget build(BuildContext context) {
    final label = context.tr('common.loading');
    return OverlayPortal(
      controller: _portal,
      overlayChildBuilder: (context) => IgnorePointer(
        child: Center(
          child: TweenAnimationBuilder<double>(
            tween: Tween<double>(begin: 0, end: 1),
            duration: const Duration(milliseconds: 320),
            curve: const Interval(0.5, 1, curve: Curves.easeOut),
            builder: (context, shown, child) =>
                Opacity(opacity: shown, child: child),
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: Colors.white.withValues(alpha: 0.96),
                borderRadius: BorderRadius.circular(22),
                boxShadow: const <BoxShadow>[
                  BoxShadow(
                    color: Color(0x2E11161D),
                    blurRadius: 40,
                    offset: Offset(0, 16),
                  ),
                ],
              ),
              child: Padding(
                padding: const EdgeInsets.fromLTRB(22, 18, 22, 12),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: <Widget>[
                    const EcomsLogoLoader(size: 64),
                    const SizedBox(height: EcomsbdSpacing.xs),
                    ExcludeSemantics(
                      child: Text(label, style: EcomsbdType.caption),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
      // Not zero: a list treats a child with no height as off screen.
      child: const SizedBox(height: 0.01),
    );
  }
}
